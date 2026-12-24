# Consume folder watcher redesign

Date: 2026-12-08
Status: draft, awaiting review
Code: `src/documents/management/commands/document_consumer.py`, `src/documents/consumer.py`, `src/documents/data_models.py`
Builds on: branch `fix/consumer-queued-name-reuse` (GH #14965), whose `QueuedFile` fingerprint this design reuses.

## Why

The v3 consumer (PR #11753) replaced inotify `CLOSE_WRITE | MOVED_TO` with `watchfiles` and a stat-based stability check. Two problems followed.

1. **It consumes files that scanners haven't finished writing.** `watchfiles` has no close event, so "done" is guessed from size and mtime being quiet for `CONSUMER_STABILITY_DELAY`. Scanners pause longer than any sane delay: the HP 4302 in D14985 writes a 15-byte PDF header, pauses about 6.8 s, then writes the rest. D13939 still fails roughly 1 in 15-20 at a 60 s delay. Raising the delay slows every scan and still isn't reliable. Same root cause in #13616, #14219 / D14220, D11587, #1279.
2. **The watch loop is more complicated than it needs to be.** The loop breaks out of `watch()` after every batch to change `rust_timeout`. Each new watcher adopts the folder's current contents as its baseline, so files arriving in between are never reported (#13011). Patching that added a periodic full rescan, a `cap_for_rescan` clamp, a duplicated timeout calculation, and `queued` pruning in two places. The tracker also keeps both event times and stat snapshots and branches on `Change` type, when `stat()` alone tells it everything.

The goal is a consumer that is simpler to reason about and decides "is this file finished" from the file itself, so that users stop having to tune a delay per scanner.

## Goals

- Never queue a file whose format shows it is truncated, unless it has stayed that way for a long ceiling (then queue it so it fails visibly).
- Queue complete files quickly (about 1 s after the last write for formats we can check), restoring the near-instant v2 behaviour.
- Formats we can't check behave exactly as today (`CONSUMER_STABILITY_DELAY`).
- Decide "is this file ours" by MIME type, the same way the consume task does, not by extension.
- One long-lived watcher. No watcher recreation, no gap.
- Keep the #13511 (stray events on a queued file) and #14965 (name reuse) fixes.
- Core decision logic testable without threads or real time.

## Non-goals

- Close events. watchfiles drops them (its `src/lib.rs` event match falls through to a catch-all for `Access(Close(Write))`), and a direct inotify listener is Linux-only, local-disk-only, and not proof of completion anyway (a second write handle can still be open, per the D14985 comment). Revisit only if the completeness check proves too slow in practice.
- An open-file-handle check (`/proc/*/fd`). In the common setup Samba runs on the host and paperless in a container, so it can't see the writer.
- Read-only consume folders, per-owner folders, retry/delete buttons in the UI (D11347, D2177, D10581). Low demand, separate work.
- Auto-resolving stale "Needs attention" tasks (D14628). Mostly prevented by this design; any remaining work is separate.
- A plugin hook for completeness checks. See Plugins.

## Anti-goals

- A new user-facing setting per behaviour. The tick and the incomplete ceiling are constants, not new env vars.
- Regressing anything that works today for a format we can't check, or for a third-party parser's formats.

## Approaches considered

1. **Keep the current loop, add a completeness check.** Smallest diff, fixes the scanner problem, but keeps the watcher recreation, the gap, the rescan-as-a-patch and the duplicated timeout logic. Rejected: the complexity is the other half of the problem.
2. **Bring back inotify close events (v2 style) beside watchfiles.** Near-instant on local Linux disks. But it does nothing on CIFS/NFS client mounts, does nothing for polling, and close is per handle, not per upload. Rejected as the primary mechanism; listed under non-goals.
3. **One long-lived watcher, decisions from the file on disk, format-aware completeness, MIME-based support.** (Chosen.) Events only mean "look at this path". Each tick, pending files are judged by stat, MIME type and a per-format completeness check. Works the same for native events, polling, local disks and network shares.

## Design

### 1. One long-lived watcher

Call `watch()` once and iterate it for the life of the command:

```python
self.stop_flag.clear()  # class-level Event, as today
first = True
for changes in watch(
    directory,
    watch_filter=None,
    rust_timeout=TICK_MS,
    yield_on_timeout=True,
    force_polling=use_polling,
    poll_delay_ms=poll_delay_ms,
    recursive=recursive,
    stop_event=self.stop_flag,
):
    if first:
        state.observe(startup_scan(directory, recursive))
        first = False
    state.observe(path for _change, path in changes)
    for path in state.tick(now=monotonic()):
        queue(path)
```

Two details in that loop are deliberate:

- **`watch_filter=None`, with the name filter applied in `observe`.** When every change in a batch is filtered out, watchfiles doesn't yield, and `rust_timeout` starts over with the next raw batch (`watchfiles/main.py:146-152`). A file matching an ignore pattern that keeps changing (a long `.part` download, a scanner's `.tmp` while the previous scan is pending) would then stop the loop from ticking at all. The independent review reproduced this: appending to an ignored file every 200 ms gave 0 yields in 8 s.
- **The startup scan runs inside the first iteration.** watchfiles only creates the native watcher on the generator's first `next()` (`main.py:127`), so a scan before the loop leaves a window where a new file is neither scanned nor reported. Scanning after the watcher exists closes it; a file seen by both is harmless since `pending` is a dict.

`tick()` runs on every yield, not just on timeouts, so under event load ticks can be well under a second apart. Nothing depends on the gap between ticks: `UNKNOWN` and the ceiling use elapsed time, and `COMPLETE` relies on the format check.

`TICK_MS` is a constant, 1000 ms (my call; it only bounds how often pending files are re-checked when no events arrive). Investigation (watchfiles 1.3.0):

| Scenario                                                     | Created | Seen | Missed |
| ------------------------------------------------------------ | ------- | ---- | ------ |
| native, 300-file burst, Python busy 2 s per tick             | 300     | 300  | 0      |
| native, 40 files trickling in, 1 s work per tick             | 40      | 40   | 0      |
| polling 2000 ms, `rust_timeout` 500 ms                       | 20      | 20   | 0      |
| polling 1000 ms, `rust_timeout` 1000 ms, 1.5 s work per tick | 50      | 50   | 0      |
| polling 5000 ms, `rust_timeout` 200 ms                       | 10      | 10   | 0      |

The Rust side buffers changes while Python works, and a `rust_timeout` shorter than the poll interval is harmless (latency is bounded by the poll interval, nothing is lost). So the current "timeout must be at least 3x the poll interval" rule can go, and so can the `--testing` flag: its only job was picking short timeouts so the loop would notice the stop flag, and watchfiles already checks `stop_event` every 50 ms. Tests stop the command through the existing class-level `stop_flag` and can shorten the tick by overriding a class attribute.

Why wake on a timer at all: a file's last write is its last event. Once a pending file goes quiet, nothing else will wake the loop to notice it has been quiet long enough, so the tick timeout is what brings the loop back to finish it. When nothing is pending, a wake-up is one cheap loop iteration. Blocking forever when idle would mean changing `rust_timeout`, which is exactly what forced the watcher recreation.

**No periodic rescan.** It existed to catch files that landed while the watcher was being recreated (#13011), and with one long-lived watcher that window is gone. The other things it might cover don't need it:

- Enqueue failures (broker down, D13923): a failed publish leaves the file in `pending`, so the next tick retries it.
- A consume folder spanning filesystems (#13146: a CIFS share mounted inside a local folder gets no native events): the fix is polling, and the startup warning in section 8 says so. A 5-minute rescan would only hide the misconfiguration behind slow consumption.
- inotify queue overflow, which watchfiles drops (notify emits `EventKind::Other` with `Flag::Rescan`, watchfiles has no arm for it, watchfiles#348): never reported in paperless. notify's thread drains the queue continuously, independent of Python, and the default limit is 16,384 queued events.

The startup scan runs once, in the first loop iteration (above).

### 2. Name filter, applied in `observe`

`ConsumerFilter` keeps the name-based rules (`DEFAULT_IGNORE_PATTERNS`, `DEFAULT_IGNORE_DIRS`, user `CONSUMER_IGNORE_PATTERNS` / `CONSUMER_IGNORE_DIRS`) and drops the extension check. At event time the file may be empty or partial, so the name filter can't decide support. That moves into the tick. It is called from `observe` rather than passed to `watch()` (section 1).

Add default ignore patterns for temp-then-rename writers, which the extension check used to catch for free (`scan.pdf.tmp` sniffs as `application/pdf`, and a complete temp file would otherwise be queued under the temp name, then renamed away, reproducing the #13511 "File not found" failure):

```python
[
    r"(?i)\.(tmp|temp|part|partial|filepart|crdownload|download)$",
    r"^~\$",  # Office lock files
]
```

The patterns need `(?i)`: watchfiles compiles them without `re.IGNORECASE`, which is why the existing defaults list both `.DS_Store` and `.DS_STORE`.

Also ignore hidden files (`^\.`), decided with the maintainer. There is no hidden-file rule today: `ConsumerFilter` passes its own `ignore_entity_patterns`, which replaces watchfiles' defaults, and none of them match a leading dot. The extension check is what drops rsync's `.scan.pdf.Ab12Cd` temp files today; without it they sniff as PDF. Ignoring dot-files covers rsync and most other temp writers in one rule. The cost is that a hidden `.scan.pdf` is no longer consumed, a behaviour change to document. Syncthing's `.syncthing.*.tmp` is caught either way.

**Apply the name rules to every path component, not just the file name.** watchfiles' `BaseFilter` checks `ignore_dirs` against every component but `ignore_entity_patterns` only against the last one (`filters.py`, `__call__`). So `^\.` would reject `consume/.hidden` itself but accept `consume/.hidden/scan.pdf`, and the same goes for any user pattern meant for a folder name. The filter checks each component of the path _relative to the consumption directory_ (absolute components would break a consume folder under, say, `~/.local/share/`), and the startup scan and `observe`'s directory walk prune ignored folders instead of descending into them.

### 3. State and the tick

The core is a plain class with no threads or I/O of its own; stat, MIME detection, completeness and the clock are injected so tests can drive it deterministically.

```python
@dataclass
class Pending:
    snapshot: StatSnapshot  # size, mtime_ns
    unchanged_since: float  # monotonic time snapshot last changed
    retry_after: float = 0.0  # set after a failed publish
    consumable: bool | None = None  # is_consumable result for this snapshot
    mime: str | None = None  # MIME type for this snapshot


class ConsumerState:
    pending: dict[Path, Pending]
    queued: dict[Path, QueuedFile]  # from fix/consumer-queued-name-reuse
    ignored: dict[Path, StatSnapshot]  # unsupported, logged once

    def observe(self, paths: Iterable[Path]) -> None: ...
    def tick(self, now: float) -> list[Path]: ...
```

`observe` ignores the change type entirely. For each path:

1. If the name filter rejects it, skip it.
2. If it's in `queued` and `QueuedFile.matches()` is true, skip it (#13511). If it's in `queued` but doesn't match, including because it's gone, drop the stale entry (#14965) and continue. This has to come before the regular-file check, so that a deleted path clears its entry. Otherwise the same bytes dropped in again later would match the stale fingerprint and be skipped forever.
3. If it's in `ignored` and its stat still matches, skip it. Otherwise, including if it's gone, drop the entry and continue.
4. If it's gone, also drop every `queued` and `ignored` key under it (`key.is_relative_to(path)`), then stop. Moving, renaming or deleting a subfolder produces a native delete event for the folder only, not the files inside, so without this their entries would stay forever, and the same bytes reappearing later would be skipped.
5. If it's a directory and `CONSUMER_RECURSIVE` is on, walk it and observe each file in it. A folder moved or renamed into the consume folder produces one native event for the folder and none for the files inside (the review confirmed: 0 of 3 files reported after `mv dir/ consume/`; polling saw all 3). Today the periodic rescan rescues those files, so without this step they would wait for a restart. In polling mode every add or delete inside a subfolder also reports the subfolder as modified, so it gets walked again; that's redundant but cheap (one `stat()` per file, plus a checksum only for a queued file whose mtime moved), and accepted. Anything else that isn't a regular file is skipped.
6. Add it to `pending` with no snapshot, or leave its existing entry alone. `observe` doesn't stat; the next tick takes the first snapshot.

`tick`, for each pending path:

| Condition                                               | Action                                                        |
| ------------------------------------------------------- | ------------------------------------------------------------- |
| file gone, or no longer a regular file                  | drop from `pending`                                           |
| no snapshot yet, or stat differs from snapshot          | update snapshot, `unchanged_since = now`, don't read the file |
| size 0                                                  | wait (placeholder rule from PR #14047)                        |
| `now < retry_after`                                     | wait (a recent publish failed)                                |
| MIME type not supported, unchanged < `STABILITY_DELAY`  | wait (it may still become supported, see below)               |
| MIME type not supported, unchanged >= `STABILITY_DELAY` | move to `ignored`, log once at info                           |
| `COMPLETE`                                              | queue                                                         |
| `UNKNOWN`, unchanged >= `STABILITY_DELAY`               | queue (today's behaviour)                                     |
| `INCOMPLETE`, unchanged >= `INCOMPLETE_CEILING`         | queue with a warning, so it fails where the user sees it      |
| otherwise                                               | wait                                                          |

`mime` and `consumable` are computed once per snapshot and cleared whenever the snapshot changes, so a file waiting out `STABILITY_DELAY` or the ceiling doesn't re-run libmagic, parser scoring (which can hit the database, see section 4) or the registry's INFO log every tick. Only the completeness check, a 1-3 KB read, repeats.

If the file is gone by the time it's read (`FileNotFoundError`, a delete or rename racing the `stat()`), drop it quietly, same as the "file gone" row. For any other `OSError` while reading (permissions, a share hiccup), the file stays in `pending` and a warning is logged once for that path. It isn't moved to `ignored`, because fixing permissions changes neither size nor mtime, so the file would never come back.

MIME detection and the completeness check only run once stat matches the previous tick's snapshot, so a growing file costs one `stat()` per tick. That match is also all the quiet time a `COMPLETE` file needs: the format check is the signal, so there is no extra settle delay.

Queuing captures a `QueuedFile` (size, mtime_ns, checksum) and moves the path from `pending` to `queued` only if the Celery publish succeeded (as today, D13923 / PR #13935). A failed publish leaves it in `pending` with `retry_after = now + max(STABILITY_DELAY, 1.0)`, so a down broker means one retry (and one logged exception) per file every few seconds rather than every tick.

Constant (my call, not a setting):

- `INCOMPLETE_CEILING = max(300.0, 2 * STABILITY_DELAY)` seconds. Long enough for any scanner pause seen in reports, short enough that a cancelled scan surfaces in minutes.

### 4. MIME-based support

One shared function decides support, used by both the watcher and the consume task, so they can't disagree:

```python
def is_consumable(mime: str, path: Path) -> bool:
    if (
        get_parser_registry().get_parser_for_file(
            mime,
            path.name,
            path=path,
            allow_remote=True,
        )
        is not None
    ):
        return True
    return is_recoverable_pdf(mime, path)


def is_recoverable_pdf(mime: str, path: Path) -> bool:
    # The task repairs PDFs with a wrong MIME type via qpdf (consumer.py:439)
    return (
        path.suffix.lower() == ".pdf"
        and mime in settings.CONSUMER_PDF_RECOVERABLE_MIME_TYPES
    )
```

`is_consumable` takes the real path and is only called once the file is stat-stable, so `score()` sees the same file the task would see. Calling it with `path=None` would permanently ignore files from a third-party parser whose `score()` declines without a path. It passes `allow_remote=True` because the watcher is asking "could anything parse this?". The task's own value can't be matched: it depends on `remote_ocr`, which workflows set (`consumer.py:470-472`), and workflows haven't run at watch time. The `.pdf` exception is the one place an extension still matters; it exists today in the task and must be kept or that feature silently stops working. The builder may move the task's existing check to call `is_recoverable_pdf`.

When `is_recoverable_pdf` is what made the file consumable, the completeness check uses the PDF checker, not the (empty) `application/octet-stream` entry. Otherwise a zero-filled, preallocated `scan.pdf`, which sniffs as `octet-stream`, would skip the PDF check and be queued after `STABILITY_DELAY`.

**This brings the database into the watch loop.** Today the watcher only calls `get_supported_file_extensions()`, which never touches the database. `get_parser_for_file(..., allow_remote=True)` calls `RemoteParser.score()`, which reads `ApplicationConfiguration` through `RemoteEngineConfig.from_app_config()`. In a long-lived process that risks a stale-connection error after idle periods or a database restart, so call `db.close_old_connections()` before `is_consumable`, as `_tags_from_path` already does. The per-snapshot cache in section 3 keeps this to one call per stable file. That also keeps the registry's INFO log for third-party matches (`registry.py`, around line 398) to one line per file.

A `score()` that reads the file may see a partial one only if a format with no completeness check is judged stable too early, which is today's behaviour. A wrong "unsupported" answer isn't permanent either: the `ignored` entry is dropped as soon as the file's fingerprint changes.

MIME detection uses `magic.from_file(path, mime=True)`, the same as `ConsumableDocument.__post_init__` and the consumer. libmagic on partial files (prefixes of the real corpus):

| Format             | Bytes needed for the final MIME type                  |
| ------------------ | ----------------------------------------------------- |
| PDF, JPEG, TIFF    | 8                                                     |
| PNG, WebP, HEIC    | 16                                                    |
| BMP                | 32                                                    |
| ODF (odt, ods)     | 128 (`application/zip` or `octet-stream` before that) |
| OOXML (docx, xlsx) | 64 typical, up to 2048                                |

So scanner formats are recognised from the first bytes. Office files and preallocated (zero-filled) files sniff as `application/octet-stream` until written, which is why an unsupported type waits for `STABILITY_DELAY` before being ignored, and why `ignored` entries are re-checked when their fingerprint changes.

`inode/x-empty` is the size-0 case, already handled.

### 5. Completeness checks

A table keyed by MIME type in a new module (`documents/completeness.py`, my call on the name). Each checker reads only what it needs (tail or header) and returns `COMPLETE`, `INCOMPLETE` or `UNKNOWN`. A checker returns `INCOMPLETE` only on positive evidence of truncation; anything ambiguous is `UNKNOWN`, which falls back to today's behaviour.

| MIME type                                                                                             | Check                                                                                                                                                                                                                                  | Result if it fails |
| ----------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| `application/pdf`                                                                                     | last 1 KB, after stripping whitespace and NULs, ends with `%%EOF`; if `/Linearized ... /L n` is in the first 2 KB, size >= n; if a `startxref` precedes that `%%EOF`, its offset is > 0 and < size (no `startxref` at all is accepted) | `INCOMPLETE`       |
| `image/png`                                                                                           | file ends with the `IEND` chunk including CRC                                                                                                                                                                                          | `INCOMPLETE`       |
| everything else (JPEG, TIFF, WebP, BMP, HEIC, GIF, office, text, HTML, CSV, email, RTF, plugin types) | none                                                                                                                                                                                                                                   | `UNKNOWN`          |

JPEG is `UNKNOWN` too. An "ends with `FF D9`" check accepts a file cut right after an embedded EXIF thumbnail, which ends with its own `FF D9` (the second review reproduced this with a synthetic file). Making it safe means walking the marker segments, and there's no report of half-written JPEGs to justify that. Motion photos, which append video after the image, would have needed special handling as well.

TIFF is `UNKNOWN` even though scanners write it. The prototype IFD walk passed the prefix sweep, but the review found two ways it accepts a file still being written: libtiff writes a placeholder header with a first-IFD offset of 0 while page 1 is written (the walk then has nothing to check), and a writer adding pages one at a time leaves a valid finished TIFF at every page boundary, which no prefix sweep can catch because those states aren't prefixes of the final file. TIFF keeps today's `STABILITY_DELAY` behaviour until a report shows it needs more.

Otherwise, only the formats scanners actually produce get a check. The others can be added later if a report shows they need it; the prototype checkers already covered WebP (RIFF size field), BMP (header size field), HEIC (box sizes) and the ZIP-based office formats (end-of-central-directory record) with zero false positives in the corpus test, so those checks are known to work. GIF would need a real block walk: a trailer-byte check gave false positives because `0x3B` occurs in image data.

Two regex pitfalls the prototype hit, to avoid in the production version: the `startxref` match must be anchored to the end of the stripped tail (`startxref\s+(\d+)\s+%%EOF$`), otherwise a tail like `startxref 123 %%EOF ... %%EOF` validates the earlier one; and the `/Linearized ... /L n` match must stay inside one dictionary (`[^<>]*` instead of `.*?` with `re.S`), otherwise it can pair `/Linearized` with an unrelated `/L` from another object. Production code seeks and reads only the 2 KB header and 1 KB tail, never the whole file.

**Corpus results** (prototype checkers over 3,365 PDFs and ~290 images/office files on this machine, each cut at ~45 lengths including every earlier `%%EOF` position; 161,334 PDF prefixes):

- Complete files judged complete: 3,363 / 3,365 PDFs; all PNG, JPEG, TIFF, WebP, BMP, HEIC, ZIP-based files.
- The two PDFs that fail are genuinely odd: one has a MIME multipart boundary appended after `%%EOF` (bad extraction), one has no trailing `%%EOF` at all. Both would wait for the ceiling and then be queued, same as a truncated file.
- Truncated files judged complete: **zero**, except PDF prefixes that end exactly at an earlier `%%EOF` (403 prefixes, from the 423 files with incremental updates). Those prefixes are valid earlier revisions of the document, so no format check can tell them apart from a finished file.
- Before tightening, a loose PDF check (`%%EOF` anywhere in the last 1 KB) let through 76 prefixes cut just after an earlier revision, and a loose PNG check (`IEND` in tail) let through prefixes missing the CRC. The table above is the tightened version.

The earlier-revision case is the only known false "complete". It would only matter for a scanner that writes page 1 as a complete PDF and appends later pages as incremental updates. No report shows a scanner doing that, so nothing is designed around it.

### 6. Task-side fingerprint check

Pass the `QueuedFile` to the task as a new optional field on `ConsumableDocument` (default `None`, so API uploads and mail are unaffected, and tasks pickled before an upgrade unpickle with the class default). Since workers unpickle it, `QueuedFile` moves out of the management command into `documents/data_models.py`. Only the watcher attaches it; `--oneshot` doesn't, because no watcher is running to queue the file again after a stop.

In the consume task, when a fingerprint is present, **check once, at the very start of `ConsumerPreflightPlugin.run()`**: before it sends the STARTED progress (`consumer.py:1251`), and before `pre_check_duplicate`, which with `CONSUMER_DELETE_DUPLICATES` deletes the original (`consumer.py:1218`). STARTED creates a status entry and a "document detected" notification in the UI that only SUCCESS or FAILED closes, so stopping after it would leave a stuck entry. The plugin order (`tasks.py:204`) runs preflight, then ASN, collate, barcode and workflow plugins, and only then `ConsumerPlugin`, which makes the working copy. Several of those act on the original, so the check has to come first. Preflight already hashes the original for duplicate detection (`pre_check_duplicate`, `consumer.py:1192`); compute that checksum once and compare it to the fingerprint.

- Checksum differs: the file changed between queueing and consumption.
- File missing (`pre_check_file_exists`): it was renamed away or already consumed.

Either way, raise `StopConsumeTaskError` with an info-level reason instead of failing (my call). There is no "stopped" status: the task returns `ConsumeFileStoppedResult` and is recorded as a successful task with the reason in `result_data` (`signals/handlers.py`), so it doesn't land in "Needs attention". No document, original left alone. The watcher sees the change and queues it again. This turns the #13511 / #9277 / #1760 double-queue class into a quiet stop instead of a "File not found" failure, whatever the watcher gets wrong.

The deletes of the original (`consumer.py:804`, `:1218`, `barcodes.py:234`, `double_sided.py:67`, `:131`) stay as they are.

### 7. Startup and `--oneshot`

Today the startup scan queues every existing file immediately, with no stability check, so a file mid-write at startup gets consumed. New behaviour: in watch mode, the startup scan feeds `pending` like any event.

`--oneshot` (not used by the Docker image; for scripts) stays a single quick pass, my call: collect files with the same name filter, size, and `is_consumable` rules as watch mode; if there are none, exit. Otherwise stat them, wait one tick (1 s), stat again. Queue files that didn't change and are `COMPLETE` or `UNKNOWN` (no `STABILITY_DELAY` wait, matching today). Leave files that changed or are `INCOMPLETE` in place and list them in the log. It never waits for the ceiling, so it returns in about a second as it does today.

### 8. Startup warnings

Two cheap checks at startup, warnings only (my call: refusing to start would break setups that work today):

- **Network filesystem without polling.** Read `/proc/mounts`, find the mount for the consume folder and any mounts below it. If any is `cifs`, `smb3`, `nfs`, `nfs4`, `fuse.sshfs` or similar and `CONSUMER_POLLING_INTERVAL` is 0, warn that native events won't fire there. Verified that a Docker bind mount shows the host filesystem type in the container's `/proc/mounts` (a host ext4 folder showed as `ext4`, not `overlay`), so this works inside the container. Details: decode the octal escapes `/proc/mounts` uses in paths (`\040` for a space and so on); pick the longest mount point the consume folder is under, so a local `/` doesn't mask a CIFS `/mnt/nas`; only look at mounts _below_ the folder when `CONSUMER_RECURSIVE` is on; skip the check in `--oneshot` mode and where `/proc/mounts` doesn't exist. Evidence: #13146, D9118, D12203, D13847.
- **Ignore patterns that match everything.** Patterns are regexes searched against the file name (watchfiles' `DefaultFilter` uses `re.search`). Test each user pattern against a few neutral names (for example `alpha_0001.pdf`, `beta_2026.jpg`, `gamma.png`); warn only if it matches _all_ of them, so a legitimate pattern like `scan` doesn't trigger it. A pattern that isn't a valid regex at all (a glob like `*.pdf` raises `re.error: nothing to repeat`) is logged as an error naming the pattern and skipped, instead of crashing the consumer at startup. Evidence: #13487, D13847 (`._*` as a regex matches every name).

## Behaviour changes to document

- Complete PDFs and PNGs are consumed about 1 s after the last write instead of after `CONSUMER_STABILITY_DELAY`. The delay now only applies to formats without a check.
- Files with a missing or wrong extension are consumed if their content is supported. That includes anything that sniffs as `text/plain`: a `.log`, `.md`, `.ini` or `README` dropped in the folder is now consumed, where the extension list used to exclude it.
- With Tika disabled, Office files (`.docx`, `.odt` and so on) are logged and ignored instead of being queued to fail, because Tika's `score()` returns `None` when it's off. Today the extension list includes them regardless.
- Files whose content isn't supported are logged once and left in the folder, instead of being queued to fail. Less noise in "Needs attention".
- A truncated file is held for up to `INCOMPLETE_CEILING` before being queued (and failing).
- Files present at startup get the same checks as new files.
- New default ignore patterns for temp suffixes and hidden files. A hidden `.scan.pdf` is no longer consumed.
- A folder moved into a recursive consume folder has its files picked up immediately instead of at the next periodic rescan.

## Plugins

A third-party parser's MIME types are supported through the registry in `is_consumable`. With no completeness checker they return `UNKNOWN` and use `CONSUMER_STABILITY_DELAY`, which is exactly today's behaviour, so installing a plugin can't make the consumer worse. The consumer process already runs plugin discovery (`get_parser_registry()`).

No plugin hook for completeness in this work. If one is wanted later, it must be a separate optional protocol detected with `getattr`, not a new method on `ParserProtocol`: that protocol is `runtime_checkable`, so adding a method would break `isinstance` for every existing plugin.

## Testing

- `ConsumerState` unit tests with injected clock, stat, MIME and completeness functions: every row of the tick table, #13511, #14965, unsupported-then-supported (preallocated file, including a preallocated `.pdf` hitting the recovery exception), temp-name rename, enqueue failure retry with backoff, unreadable file staying pending, a directory observed in recursive mode.
- Completeness checker tests: for each format, a complete sample is `COMPLETE` and every strict prefix is not `COMPLETE` (sweep ~45 cut lengths per file, plus every earlier `%%EOF` position for PDFs, where a cut exactly at an earlier revision's end is the known exception).
- Task tests for the fingerprint check: a changed or missing file stops quietly.
- A handful of end-to-end watcher tests with real file system events (native and polling), replacing most of today's timing-based thread tests. Today's suite is 85 tests taking about 45 s. Include: a folder moved into the consume folder, a file created right as the command starts, and a pending file finishing while an ignored file keeps changing.

## Rollout

Suggested PR order:

1. `fix/consumer-queued-name-reuse` (#14965), already in progress.
2. Single long-lived watcher and `ConsumerState` with stat-only decisions (no behaviour change except the gap disappearing and startup files getting a stability check).
3. MIME-based support and the name-only filter, including temp-suffix ignores and the `.pdf` recovery exception.
4. Completeness checks.
5. Task-side fingerprint check.
6. Startup warnings (independent, can go any time).

## Left to the builder

- Module and class names.
- Whether the task's inline `.pdf` recovery condition (`consumer.py:438-484`) calls `is_recoverable_pdf`. The task still needs its own `get_parser_for_file(..., allow_remote=allow_remote)` call to get the parser class, so it doesn't call `is_consumable`.
- Path handling: normalize every path with `Path(p).resolve()` in `observe` (watchfiles yields strings, the startup scan yields `Path`s), as today.
- `ConsumableDocument.__post_init__` runs libmagic inside the publish call, so a file deleted between `QueuedFile.capture` and the publish shows up as an exception there. Treat `FileNotFoundError` from it as "gone" (debug log, drop) rather than a failed publish with a traceback.
- Exact log wording and levels beyond what's stated.

## Validation

midgethoen (D14985) offered to test. Running the PDF check against their scanner's files, and the completeness-check PR on their setup, is the real-world confirmation.
