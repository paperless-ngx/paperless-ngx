# File Move Scope: Design

**Date:** 2026-11-03
**Branch base:** `dev`
**Status:** Draft, pending review.
**Motivating report:** discussion #14652 (document saves, trash restores and bulk
edits hang until the webserver is restarted).

## Problem

`update_filename_and_move_files` (`documents/signals/handlers.py`) is a signal
receiver on `post_save` for `Document`, `post_save` for `CustomFieldInstance`,
and `m2m_changed` for `Document.tags.through`. Every time it fires it takes the
global `media.lock`, calls `refresh_from_db()` on the caller's instance,
regenerates the filename, and writes `filename` / `archive_filename` /
`modified` with `QuerySet.update()`.

This has two consequences.

### 1. A cross-resource deadlock that hangs the whole instance

The `m2m_changed` receiver does not filter on `action`, and Django's
`ManyRelatedManager.set()` wraps its remove/add steps in `transaction.atomic`.
A tag PATCH therefore runs the receiver several times inside one open
transaction. The first run's `UPDATE` takes the document row lock, which stays
held until `set()` commits. The next run inside the same transaction then
waits on `media.lock`.

With a concurrent request on the same document (reproduced with a tag PATCH and
a note POST fired together):

1. Thread A (tag PATCH) is inside `tags.set()`. A receiver run has updated the
   row, so A holds the row lock and its transaction is still open.
2. Thread B (note POST) saves the document. Its `post_save` receiver takes
   `media.lock`, then blocks on the `UPDATE` because A holds the row.
3. Thread A's next receiver run blocks on `media.lock`, held by B.

PostgreSQL cannot detect this because one of the two resources is a file lock.
`FileLock` waits forever, so every later request that saves any document
queues behind `media.lock` until the webserver restarts. The reporter's thread
dump and `pg_stat_activity` (one session `active` blocked by one `idle in
transaction`) match this exactly.

The same ordering (row lock held, then wait on `media.lock`) also exists in the
consumer's new-version path (`select_for_update()` on the root, then file
placement under `media.lock`), the archiver, and the hard-delete path of
`empty_trash` (`post_delete` fires inside Django's delete transaction).

### 2. Repeated work for one logical change

One tag PATCH runs the full receiver about five times (`post_save`,
`pre_remove`, `post_remove`, `pre_add`, `post_add`). Each run takes the lock,
queries the row and its related objects for the filename template, and writes
`modified` even when nothing moves. `bulk_update_documents` sends a manual
`post_save` per document, and every workflow save it triggers adds another
run. Nothing coalesces these into one move against the final state.

### Related hazard: stale full saves overwrite the filename

`Document` has no `save()` override. A full `save()` (no `update_fields`) on an
instance loaded before another process moved its file writes the old
`filename` back. The DB then points at a path that no longer exists while the
file sits at the new path. `_path_matches_checksum` recovers this only when the
recomputed path equals the file's actual location. When it does not (for
example the stale save also changed the title), `validate_move` raises and the
DB pointer stays broken.

## Prior art

The workflow runner refactor design (`2026-05-19-workflow-runner-refactor-design.md`,
ideas branch) proposed a `ContextVar` guard that suppresses this receiver for
the duration of a workflow run and invokes the extracted move body once
afterward. It also established that the **DB saves** cannot be deferred
(`run_workflows` refreshes per workflow to avoid clobbering concurrent
`bulk_update_documents` writes); only the **rename** is deferred. This design
generalizes that guard from workflows to every request and task, and keeps the
same rule: saves happen as today, only the rename is deferred.

## Goals

- A document's file is moved at most once per unit of work (request, Celery
  task, or per-item step of a management command), against the final
  committed state.
- No code ever **waits** for `media.lock` while its open transaction holds
  document row locks.
- No sequence of concurrent operations can lose a metadata edit or leave the
  DB pointing at a file that does not exist.
- The rename stays synchronous: it completes before the request returns or the
  task ends. It is not moved to a background task.
- Works under the current sync middleware stack and under a future async one.

## Non-goals

- Deferring DB saves (see Prior art).
- Changing filename generation or templates.
- Making the move body work for pluggable storage backends.

## Design

### Reentrant media lock: `documents/media_lock.py`

```python
@contextmanager
def media_lock(timeout: float = -1) -> Iterator[None]:
    lock = FileLock(settings.MEDIA_LOCK, is_singleton=True)
    with lock.acquire(timeout=timeout):
        yield
```

`is_singleton=True` returns the same `FileLock` instance per path within the
process, and filelock's default `thread_local=True` keeps the hold count per
thread. A thread that already holds `media.lock` re-enters without blocking;
other threads and processes are still excluded. The timeout is passed to
`acquire()`, not the constructor, because a singleton rejects construction
with different parameters.

Every current `FileLock(settings.MEDIA_LOCK)` call site switches to
`media_lock()`: consumer, `mail.py` (`send_email`), `cleanup_document_deletion`,
the archiver, the importer and the exporter. Reentrancy is what lets the
consumer take the lock first (below) while a consumption workflow's email
action, which takes the lock to attach files, still runs inside it.

### Components: `documents/file_moves.py`

**`move_files_for_document(pk)`**

The current receiver body, moved here. It:

1. Checks `filename` with a cheap unlocked query and returns `None` if it is
   empty (the consumer has not placed the file yet). This is safe without the
   lock because `filename`, once set, is never cleared. It keeps filename-less
   saves (most saves during consumption) from touching the lock at all.
2. Acquires `media_lock(timeout=300)`.
3. Loads a fresh instance by pk with `Document.global_objects` (includes
   soft-deleted documents, matching today's `refresh_from_db`). If the row no
   longer exists, logs at debug and returns `None`.
4. Runs the existing compute / validate / move / rollback logic, writing only
   `filename`, `archive_filename` and `modified`, with two corrections:
   - The "no move needed" branch writes through `Document.global_objects`
     (today it uses `Document.objects`, which silently skips a trashed
     document whose file was already moved, leaving its DB path stale).
   - `modified` is written only when `filename` or `archive_filename` actually
     changes. A move request that changes nothing writes nothing, so API
     responses serialized before the flush match the next read, and the
     version recursion does not bump untouched versions.
5. Recurses into version documents.
6. Returns the fresh instance (with its final `filename` / `archive_filename`),
   or `None` if it returned early.

It never reads a caller's in-memory instance, and never calls
`refresh_from_db()` on one.

**`FileMoveCollector`**

Holds a `set[int]` of pending pks, a `threading.Lock`, and a `closed` flag.
`add(pk)` and the flush both take the lock, so the collector is safe if a
future async request adds to it from more than one thread.

**`_active_collector: ContextVar[FileMoveCollector | None]`**

Only the scope context managers call `.set()` / `.reset()`. Everything else
reads it and mutates the collector object. Because every context copy
(`sync_to_async`, `async_to_sync`, `asyncio.create_task`) refers to the same
collector object, adds made in a copied context are visible to the scope that
flushes.

**`defer_file_moves()`** (sync context manager)

- If an open (not closed) collector is already active, yields without doing
  anything. The outermost scope owns the flush.
- Otherwise sets the var to a new collector, yields, and in `finally` resets
  the var, closes the collector, and flushes. A scope with nothing collected
  flushes as a no-op.
- The flush runs immediately when no transaction is open. If the scope closes
  inside `atomic()`, the flush is registered with `transaction.on_commit`.
- "A transaction is open" means the connection has an atomic block that was
  not created by Django's test case machinery (`Atomic._from_testcase`, which
  Django itself uses for `durable` checks). This keeps tests, which run inside
  a wrapping transaction, on the same immediate path as production.

**`adefer_file_moves()`** (async context manager)

Same set/reset as the sync version. The close-and-flush step (including the
transaction check, which must run in the thread that owns the DB connection)
runs through `sync_to_async(thread_sensitive=True)` so the blocking lock never
runs on the event loop. Both managers share the same close and flush helpers.

**`request_file_move(document)`**

If a collector is active and not closed, adds `document.pk`. Otherwise calls
`move_files_for_document(document.pk)` immediately, which is today's behavior,
and copies only `filename` and `archive_filename` from the returned fresh
instance onto `document`. Code that saves and then reads `source_path` on the
same instance outside any scope keeps working, and no other field of the
caller's instance is touched (so unsaved changes are never wiped). Adding to a
closed collector (fire-and-forget work that outlives its scope) therefore
moves immediately instead of being lost.

Inside a scope the caller's instance is not updated after the flush. Within
the scope it stays consistent with the DB and disk (all at the old name), and
after the scope ends the request or task is over.

**`flush_pending_file_moves()`**

Flushes the current collector's pending pks now, leaving the scope open. Used
by long loops that want per-item progress inside a task-wide scope. When a
task runs eagerly inside a request (nested scope), this flushes the request's
collector early. That is harmless: the moves still run after commit (or with
no transaction open), against fresh state.

### Flush

The flush walks the pending pks in sorted order and calls
`move_files_for_document` for each. A version document reached through its
root's recursion and also collected directly is moved by the first call and is
a no-op on the second. `media.lock` is taken per document, not for the whole
flush, so a large flush does not block other requests for its full duration.

### Receivers

`update_filename_and_move_files` keeps its name and its three registrations
(so `document_importer`'s `disable_signal` calls are unchanged), but becomes
thin:

- `m2m_changed` with `reverse=True` (`tag.documents.add(doc)`, where
  `instance` is a `Tag`): returns. No production code uses the reverse form
  today; before, it raised `AttributeError`.
- `m2m_changed`: only `post_add`, `post_remove`, `post_clear` continue.
- `post_save` on `CustomFieldInstance`: keeps the
  `_filename_template_uses_custom_fields` check, then continues with
  `instance.document`.
- Then `request_file_move(instance)`.

`process_cf_select_update` and the version-document recursion call
`move_files_for_document` directly instead of re-entering the receiver.

### Scope boundaries

**Requests: `FileMoveMiddleware`**

Supports both sync and async modes:

```python
class FileMoveMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self.async_mode = iscoroutinefunction(get_response)
        if self.async_mode:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self.async_mode:
            return self.__acall__(request)
        with defer_file_moves():
            return self.get_response(request)

    async def __acall__(self, request):
        async with adefer_file_moves():
            return await self.get_response(request)
```

Listed in the `MIDDLEWARE` literal directly after
`django.middleware.security.SecurityMiddleware` (the optional compression
middleware is still inserted at index 0 ahead of both). With today's stack
(`ApiVersionMiddleware` is sync-only) Django calls it in sync mode; the async
path is covered by its own test.

The flush runs before the middleware returns, so the client still waits for
the move. No API field exposes the stored `filename` (`original_file_name`
reads `original_filename`; `archived_file_name` uses `get_public_filename()`),
and the flush only writes `modified` when a filename column changes, so
responses built before the flush are not stale.

**Celery: `FileMoveScopedTask`**

In `paperless/celery.py`:

```python
class FileMoveScopedTask(Task):
    def __call__(self, *args, **kwargs):
        from documents.file_moves import defer_file_moves

        with defer_file_moves():
            return super().__call__(*args, **kwargs)


app = Celery("paperless", task_cls=FileMoveScopedTask)
```

- The import is function-local because `paperless/__init__.py` imports
  `paperless.celery` before Django apps are loaded.
- All `@shared_task` tasks pick this up through the app's task class. No task
  currently sets `base=`.
- Celery's tracer calls `task.__call__` when it is overridden, so worker
  execution, `apply()` / eager mode and direct calls are all covered. A direct
  call made inside a request nests under the request's scope.
- `__call__` runs inside the tracer's exception handling, so a failing task
  still flushes moves for saves that committed before the failure.

`bulk_update_documents` calls `flush_pending_file_moves()` after each document.

**Management commands: no automatic scope**

Commands are long per-item loops, so they choose their own granularity:

- `document_renamer` calls `move_files_for_document(document.pk)` directly in
  its loop instead of sending a fake `post_save`. Progress reflects real work.
- `document_retagger` wraps each document's iteration in `defer_file_moves()`,
  so the several saves `set_correspondent` / `set_tags` / etc. make become one
  move per document.
- Other commands keep today's immediate behavior (no scope open).

### Single writer for the filename columns

`Document.save()` is overridden with a keyword-only
`write_file_paths: bool = False`. For an existing row
(`not self._state.adding`) with `update_fields is None` and
`write_file_paths=False`, it saves every concrete, non-primary-key,
non-generated, non-deferred field except `filename` and `archive_filename`
(mirroring how Django itself narrows a save on a deferred instance). Callers
that legitimately write those columns pass `write_file_paths=True`, or list
them in `update_fields` explicitly.

The allowed writers are:

- `move_files_for_document` (`QuerySet.update`, under `media.lock`).
- The consumer's file placement (`document.save(write_file_paths=True)`).
- The archiver in `update_document_content_maybe_archive_file`
  (`QuerySet.update`, under `media.lock`).
- Document creation.

`DocumentUpdateFieldsModelSerializer.stale_update_excluded_fields` becomes
redundant and is kept as a second layer of protection. Soft-delete `delete()`
and `restore()` already save with explicit `update_fields` and are unaffected.

Side effect: a full save on a row that another request hard-deleted now raises
`DatabaseError` instead of re-inserting the row as a document with no file.

### Lock ordering rule

**Take `media.lock` first, or not at all.** Code that needs `media.lock` and
also opens a transaction that locks document rows acquires `media.lock` before
opening the transaction. Inside the transaction, further `media_lock()` calls
re-enter without waiting. The mover follows this (lock, then autocommit
writes). Three existing paths are fixed:

- **Consumer** (`consumer.py`): the version path locks the root with
  `select_for_update()` early in its transaction (and on MariaDB even the
  version row's FK check takes a shared lock on the root), then waits on
  `media.lock` for file placement. Fix: the consumer's storage phase runs as
  `defer_file_moves()`, then `media_lock()`, then `transaction.atomic()`, for
  both new documents and versions. Everything inside (version creation,
  `document_consumption_finished` workflows including email actions, file
  placement, saves) runs under the held lock; nested acquisitions re-enter.
  The consumer's own scope makes its receiver moves run after commit and after
  the lock is released (in production it nests under the task's scope).
  Cost: the global lock is held for the consumer's whole DB phase, which
  serializes concurrent consumers' storage phases and delays moves behind it,
  typically for well under a second.
- **Archiver** (`update_document_content_maybe_archive_file`): writes
  `archive_filename` and `content` inside `transaction.atomic()`, then takes
  `media.lock` inside the same block. Fix: `media_lock()` before the atomic
  block, `document.refresh_from_db()` once the lock is held (the instance was
  loaded before a long parse), unique archive filename generated under the
  lock, and the archive / thumbnail moves stay inside the transaction so a
  failed move still rolls back the DB update.
- **Hard delete** (`empty_trash`): `documents.delete()` runs inside Django's
  delete transaction, and `cleanup_document_deletion` takes `media.lock` from
  `post_delete` while the deleted rows are locked. Fix: `empty_trash` takes
  `media_lock()` around the delete; the handler re-enters.

## Safety invariants

Each has a dedicated test.

1. **Lock, then read fresh.** Every move loads the row after acquiring
   `media.lock`, so it starts from the latest committed `filename` and
   metadata. Taking the lock before the load also orders it against hard
   deletion, which now holds the same lock for the whole delete.
2. **Every scope flushes after its own commit.** Scopes never de-duplicate
   against each other. Whichever scope commits the last metadata change
   flushes after that commit, reads the final state, and places the file
   correctly. Earlier flushes can only produce intermediate names that later
   flushes correct. (Skipping a flush because another scope "has it queued"
   would let that other flush read pre-commit state and leave a wrong final
   name.)
3. **The mover writes only `filename`, `archive_filename`, `modified`.** It
   cannot overwrite a metadata edit made by another request.
4. **Disk and DB change together, under the lock.** Move file, update row, and
   on failure move the file back. Concurrent flushes are serialized and each
   sees the previous one's committed `filename`.
5. **Only the allowed writers write the filename columns.** A stale full save
   cannot point the DB at a path that no longer exists.
6. **No code waits for `media.lock` while its transaction holds row locks.**
   Every first (non-reentrant) acquisition happens outside a transaction.

Within a scope, the in-memory instance, the DB and the disk all keep the old
filename until the flush, so code later in the same scope that reads
`source_path` sees a location that exists.

## Error handling

- **Per-document isolation.** Each pk is moved in its own try block. The
  existing `OSError` / `DatabaseError` / `CannotMoveFilesException` rollback
  stays inside the move body. Any other exception is caught per pk, logged
  with a traceback, and the flush continues.
- **The flush never raises.** The DB changes are already committed; failing
  the request or task because of the rename would misreport what happened.
  This is a behavior change from today, where an unexpected receiver exception
  surfaces as a 500 or a failed task.
- **Missing document:** debug log, skip (rolled-back consumer transaction,
  deletion later in the scope).
- **Lock timeout (300 s):** error log, skip that document. The DB and disk stay
  consistent at the old name, and the next save of that document retries.
- **Scope closing inside an open transaction:** flush via `on_commit`. If that
  transaction rolls back, the flush is dropped, including moves for saves that
  committed earlier in the same scope. All boundaries (middleware, task
  `__call__`, commands, the consumer) sit outside transactions, so this only
  happens if an outermost scope is opened inside `atomic()`. Documented, not
  engineered around.
- **Process death between commit and flush:** metadata is saved, the file
  keeps its old name, DB and disk agree. The next save or `document_renamer`
  fixes the name.

In every failure path the worst outcome is a stale filename. No path can leave
the DB pointing at a missing file.

## Testing

Pytest-style tests grouped in classes, using the factories in
`paperless_testing/factories.py`, `mocker` for patches, and GIVEN/WHEN/THEN
docstrings. A test helper, `record_media_lock_acquisitions()`, records every
**first** (non-reentrant) acquisition of `media.lock` together with whether a
real (non test case) transaction was open at that moment. All lock ordering
tests assert that none happened inside a transaction, which works on every DB
backend, including SQLite where `select_for_update` is a no-op.

**Reentrant lock**

- Same thread re-enters without blocking.
- Another thread is excluded while the lock is held.
- A timeout raises `filelock.Timeout`.

**Single-writer save**

- A stale instance's full `save()` does not overwrite a `filename` /
  `archive_filename` changed via `QuerySet.update` after it was loaded.
- `save(write_file_paths=True)` and `save(update_fields=["filename", ...])`
  write them.
- Creation writes both columns.
- A full save after the row was hard-deleted raises instead of re-inserting.

**Mover**

- Reads fresh DB state; a stale caller instance does not affect the path.
- A document without a filename is a no-op and does not take the lock.
- A missing document returns `None`.
- A lock timeout logs and leaves DB and disk consistent at the old name.
- The no-move branch updates a trashed document's filename (recovery case).
- A move request that changes nothing does not write `modified`.

**Scope mechanics**

- No scope: moves immediately; only the caller's filename columns change.
- Inside a scope: nothing moves until exit; afterwards the file is at the final
  path and the DB agrees.
- Nested scopes: the inner exit does not flush, the outer one does.
- Adding to a closed collector moves immediately.
- Scope closing inside `atomic()`: flush runs on commit; nothing moves on
  rollback.
- `flush_pending_file_moves()` flushes early.
- The mover does not clobber metadata: change the correspondent via
  `QuerySet.update` after the scope's own save, exit; the correspondent change
  survives and the path reflects both changes.
- Failure isolation: one pk's move raises, the others still move, the flush
  does not raise.
- A reverse `m2m_changed` does not queue a non-document pk.

**Boundaries**

- Lock ordering through the API (the deadlock regression): a tag + title PATCH
  and a note POST never acquire `media.lock` inside a transaction.
- Sync middleware: after an API PATCH changing tags and title, the file is at
  its final path when the response returns.
- Async middleware: drive `__acall__` with an async `get_response` that saves a
  document through `sync_to_async`; after the await, the file has moved.
- A view that saves and then raises: the exception propagates and the move
  still happens.
- Trash restore, version file moves with a root storage path change, and a
  custom field change through the API end consistent.
- Celery: a task that saves and then raises still flushes the committed
  change; `bulk_update_documents` moves each document.

**Lock-first paths**

- Archiver, consumer (new document and new version), and `empty_trash` never
  acquire `media.lock` inside a transaction.

**Commands**

- `document_renamer` moves each document by a direct call.
- `document_retagger` runs each document inside a scope.

**Existing suites**

The file handling, consumer, workflow, bulk edit and document API tests
already assert final file locations and act as the regression net for "same
end state as before".

## Follow-ups (not in this work)

- `empty_trash` deletes files from `post_delete` inside the delete
  transaction. If that transaction rolled back after a file was removed, the
  DB would point at a missing file. Pre-existing; moving the file cleanup to
  `transaction.on_commit` would close it but changes how existing trash tests
  observe deletion.
- A concurrency test with two real threads on PostgreSQL. The recording tests
  pin the lock ordering deterministically, but nothing exercises real row
  locks.
- Once this lands, the fresh-instance workarounds in
  `workflows/mutations.py` (`apply_assignment_to_document`,
  `apply_removal_to_document`) are no longer needed for correctness and can be
  simplified.
- The workflow runner refactor's own `ContextVar` guard is superseded by this
  mechanism; that design should be updated to use `defer_file_moves()`.
