# File Move Scope Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move a document's files at most once per request, Celery task, or per-item command step, against final committed state, and never wait for `media.lock` while a transaction holds document row locks.

**Architecture:** A reentrant `media_lock()` helper replaces every direct `FileLock(settings.MEDIA_LOCK)`. A new `documents/file_moves.py` owns the extracted move body (`move_files_for_document`) and a `ContextVar`-backed collector scope (`defer_file_moves` / `adefer_file_moves`). The existing signal receiver becomes a thin call to `request_file_move`, which collects inside a scope and moves immediately outside one. Scopes open in a dual-mode request middleware, a custom Celery `Task` base class, the consumer, and per-item in the retagger. `Document.save()` stops writing `filename` / `archive_filename` unless asked. The consumer, archiver and `empty_trash` take `media.lock` before opening their transactions.

**Tech Stack:** Django 5.2, Celery 5.6, asgiref, filelock 3.32, pytest + pytest-django + pytest-mock, factory-boy.

**Spec:** `docs/superpowers/specs/2026-11-03-file-move-scope-design.md`

## Global Constraints

- Work on a branch off `dev` named `fix-file-move-scope`.
- New tests are pytest-style, grouped in classes, with `@pytest.mark.django_db` on the class when DB access is needed, type-annotated fixtures and test signatures, GIVEN/WHEN/THEN docstrings, `mocker` instead of `unittest.mock.patch`, and `pytest.param(..., id=...)` for parametrized cases. Exception: a new test added to an existing `TestCase` class follows that class's style.
- Build model instances with factories from `src/paperless_testing/factories.py`.
- Any test that creates a document with a `filename` uses the `paperless_dirs` fixture (or a class already using `DirectoriesMixin`), so `media.lock` and file operations stay inside the test's temp directory.
- Run tests with `uv run pytest <targets> -o addopts= -p no:cacheprovider`. Never run all of `src/documents/tests` at once; run the targeted files listed in each task.
- Lint with the global `ruff check` and `ruff format` (not `uv run ruff`).
- Commit messages: `Fix:` prefix, a subject line, then a short paragraph stating the problem and a short paragraph stating the solution. No bullet lists, no attribution trailers.
- `llama_index` / `torch` must not be imported at module level anywhere touched.
- The mover's `media.lock` timeout is exactly `300` seconds.
- After Task 2, no code constructs `FileLock(settings.MEDIA_LOCK)` directly; everything goes through `documents.media_lock.media_lock()`.
- No em dashes in code comments, docstrings, or commit messages.

## Review Focus

1. A trashed document restored through `/api/trash/` ends with its DB `filename` pointing at a file that exists. (Test: Task 5.)
2. A root document with a version: changing the root's storage path through the API moves the version's file too, inside the request scope. (Test: Task 5.)
3. A document that has no `filename` yet (still being consumed) saved inside a scope is a silent no-op that never touches the lock. (Tests: Tasks 3 and 4.)
4. A request whose view saves a document and then raises still moves the committed change, and the exception still propagates. (Test: Task 5.)
5. A consumption workflow with an email action still sends its email while the consumer holds `media.lock` (reentrancy), without blocking. (Test: Task 8.)

---

## File Map

| File                                                                                                                   | Responsibility                                                             | Action |
| ---------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------ |
| `src/documents/models.py`                                                                                              | `Document.save()` single-writer override                                   | Modify |
| `src/documents/media_lock.py`                                                                                          | Reentrant `media_lock()`                                                   | Create |
| `src/documents/file_moves.py`                                                                                          | Mover, collector, scopes, transaction helper                               | Create |
| `src/documents/signals/handlers.py`                                                                                    | Receiver becomes thin; body removed; `process_cf_select_update` uses mover | Modify |
| `src/documents/consumer.py`, `mail.py`, `tasks.py`, `management/commands/document_exporter.py`, `document_importer.py` | Switch to `media_lock()`                                                   | Modify |
| `src/paperless/middleware.py`                                                                                          | `FileMoveMiddleware` (sync and async)                                      | Modify |
| `src/paperless/settings/__init__.py`                                                                                   | Register middleware                                                        | Modify |
| `src/paperless/celery.py`                                                                                              | `FileMoveScopedTask`, `task_cls`                                           | Modify |
| `src/documents/management/commands/document_renamer.py`                                                                | Direct mover calls                                                         | Modify |
| `src/documents/management/commands/document_retagger.py`                                                               | Per-document scope                                                         | Modify |
| `src/paperless_testing/locks.py`                                                                                       | `record_media_lock_acquisitions` test helper                               | Create |
| `src/paperless_testing/factories.py`                                                                                   | `CustomFieldFactory`, `CustomFieldInstanceFactory`                         | Modify |
| `src/documents/tests/test_media_lock.py`                                                                               | Reentrant lock tests                                                       | Create |
| `src/documents/tests/test_file_moves.py`                                                                               | Mover, scope, middleware, Celery tests                                     | Create |
| `src/documents/tests/test_models.py`                                                                                   | Single-writer save tests                                                   | Modify |
| Existing tests (listed per task)                                                                                       | Patch targets and explicit file path saves                                 | Modify |

---

### Task 1: Single writer for the filename columns

**Files:**

- Modify: `src/documents/models.py` (class `Document`, add `save` after `delete`, around line 550)
- Modify: `src/documents/consumer.py:765`
- Test: `src/documents/tests/test_models.py`
- Modify (fixups): `src/documents/tests/test_file_handling.py`, `test_bulk_edit.py`, `test_management.py`, `test_sanity_check.py`, `test_share_link_bundles.py`, `test_task_signals.py`, `test_workflows.py`, `src/paperless_ai/tests/test_ai_classifier.py`, `src/paperless_ai/tests/test_embedding.py`, `src/paperless_mail/tests/test_mail.py`

**Interfaces:**

- Produces: `Document.save(self, *, write_file_paths: bool = False, **kwargs: Any) -> None`. For an existing row with `update_fields=None` and `write_file_paths=False`, `filename` and `archive_filename` are not written. Later tasks rely on `document.save(write_file_paths=True)` to write them.

- [ ] **Step 1: Write the failing tests**

Append to `src/documents/tests/test_models.py`. Add imports at the top of the file if missing: `from django.db import DatabaseError`, `from django.db import models`, `from paperless_testing.factories import DocumentFactory`, and under `TYPE_CHECKING`: `from paperless_testing.dirs import PaperlessDirs`.

```python
@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestDocumentFilePathWrites:
    def test_full_save_does_not_write_file_paths(self) -> None:
        """
        GIVEN:
            - A document whose filename columns were changed in the DB after
              an instance was loaded
        WHEN:
            - The stale instance is saved without update_fields
        THEN:
            - The DB filename columns keep the newer values
            - Other fields from the stale instance are written
        """
        doc = DocumentFactory(filename="old.pdf", archive_filename="old.pdf")
        stale = Document.objects.get(pk=doc.pk)
        Document.objects.filter(pk=doc.pk).update(
            filename="new.pdf",
            archive_filename="new-archive.pdf",
        )

        stale.title = "changed"
        stale.save()

        doc.refresh_from_db()
        assert doc.filename == "new.pdf"
        assert doc.archive_filename == "new-archive.pdf"
        assert doc.title == "changed"

    @pytest.mark.parametrize(
        "save_kwargs",
        [
            pytest.param({"write_file_paths": True}, id="write-file-paths"),
            pytest.param(
                {"update_fields": ["filename", "archive_filename"]},
                id="explicit-update-fields",
            ),
        ],
    )
    def test_opt_in_writes_file_paths(self, save_kwargs: dict[str, object]) -> None:
        """
        GIVEN:
            - An existing document
        WHEN:
            - Its filename columns are changed in memory and saved with an
              explicit opt in
        THEN:
            - The DB filename columns are updated
        """
        doc = DocumentFactory(filename="old.pdf", archive_filename="old.pdf")

        doc.filename = "new.pdf"
        doc.archive_filename = "new.pdf"
        doc.save(**save_kwargs)

        doc.refresh_from_db()
        assert doc.filename == "new.pdf"
        assert doc.archive_filename == "new.pdf"

    def test_creation_writes_file_paths(self) -> None:
        """
        GIVEN:
            - A new, unsaved document with filename columns set
        WHEN:
            - It is saved
        THEN:
            - The filename columns are written
        """
        doc = DocumentFactory.build(filename="a.pdf", archive_filename="b.pdf")

        doc.save()

        doc.refresh_from_db()
        assert doc.filename == "a.pdf"
        assert doc.archive_filename == "b.pdf"

    def test_full_save_of_deleted_row_raises(self) -> None:
        """
        GIVEN:
            - An instance whose row was hard-deleted elsewhere
        WHEN:
            - The instance is saved without update_fields
        THEN:
            - A DatabaseError is raised instead of re-inserting the row
        """
        doc = DocumentFactory()
        stale = Document.objects.get(pk=doc.pk)
        # A plain QuerySet bypasses the soft-delete manager, so the row is
        # really gone (as after emptying the trash).
        models.QuerySet(model=Document).filter(pk=doc.pk).delete()

        with pytest.raises(DatabaseError):
            stale.save()

        assert not Document.global_objects.filter(pk=doc.pk).exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_models.py -k TestDocumentFilePathWrites -o addopts= -p no:cacheprovider -v`
Expected: `test_full_save_does_not_write_file_paths` FAILS (filename reverted to `old.pdf`), `write-file-paths` FAILS with `TypeError` (unexpected keyword), `test_full_save_of_deleted_row_raises` FAILS (row re-inserted).

- [ ] **Step 3: Implement the override**

In `src/documents/models.py` add `from typing import Any` next to `from typing import Final`. Inside `class Document`, next to `MAX_STORED_FILENAME_LENGTH`, add:

```python
    # Written only by the file mover, the consumer's file placement and the
    # archiver. A full save() of a stale instance must never write them, or
    # the DB can point at a path the file has already been moved away from.
    FILE_PATH_FIELDS: Final[frozenset[str]] = frozenset(
        {"filename", "archive_filename"},
    )
```

After the `delete` method add:

```python
    def save(self, *, write_file_paths: bool = False, **kwargs: Any) -> None:
        """
        Save the document without writing filename / archive_filename on an
        existing row, unless write_file_paths=True or update_fields names them.

        This mirrors how Django narrows a save on a deferred instance: only the
        loaded, concrete, non-generated, non-primary-key fields are written.
        """
        if (
            not write_file_paths
            and not self._state.adding
            and kwargs.get("update_fields") is None
            and not kwargs.get("force_insert", False)
        ):
            deferred = self.get_deferred_fields()
            kwargs["update_fields"] = [
                field.attname
                for field in self._meta.concrete_fields
                if not field.primary_key
                and not field.generated
                and field.name not in self.FILE_PATH_FIELDS
                and field.attname not in deferred
            ]
        super().save(**kwargs)
```

- [ ] **Step 4: Make the consumer opt in**

In `src/documents/consumer.py` replace the save after file placement (line 765, preceded by the comment "This triggers things like file renaming"):

```python
                        document.save(write_file_paths=True)
```

- [ ] **Step 5: Run the new tests to verify they pass**

Run: `uv run pytest src/documents/tests/test_models.py -k TestDocumentFilePathWrites -o addopts= -p no:cacheprovider -v`
Expected: PASS

- [ ] **Step 6: Fix existing tests that write filename columns through a full save**

Run each line:

```
uv run pytest src/documents/tests/test_file_handling.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_bulk_edit.py src/documents/tests/test_management.py src/documents/tests/test_sanity_check.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_share_link_bundles.py src/documents/tests/test_task_signals.py src/documents/tests/test_workflows.py -o addopts= -p no:cacheprovider
uv run pytest src/paperless_ai/tests/test_ai_classifier.py src/paperless_ai/tests/test_embedding.py src/paperless_mail/tests/test_mail.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_consumer.py src/documents/tests/test_consumer_archive.py -o addopts= -p no:cacheprovider
```

For each failure, find the setup that assigns `.filename` or `.archive_filename` on an instance whose row already exists and then calls `.save()`. Change that call to `.save(write_file_paths=True)`. Locate the candidates with:

```
rg -n "\.(archive_)?filename = " src --glob "test_*.py"
```

Example (`test_management.py`, `TestRenamer.test_rename`):

```python
        doc.filename = generate_filename(doc)
        doc.archive_filename = generate_filename(doc, archive_filename=True)
        doc.save(write_file_paths=True)
```

Example (`test_file_handling.py`, `test_file_renaming`): the `document.save()` directly after `document.filename = generate_filename(document)` becomes `document.save(write_file_paths=True)`. In `test_file_renaming_database_error`, the `document.save()` inside the `mock.patch` block becomes `document.save(write_file_paths=True)` (that save is the first write of the in-memory filename).

Do not change assertions. If a failure is not caused by a filename write through a full save, stop and report it.

- [ ] **Step 7: Re-run all files from Step 6**

Expected: all PASS.

- [ ] **Step 8: Lint and commit**

```bash
ruff check src/documents/models.py src/documents/consumer.py src/documents/tests src/paperless_ai/tests src/paperless_mail/tests
ruff format src/documents/models.py src/documents/consumer.py src/documents/tests src/paperless_ai/tests src/paperless_mail/tests
git add -A src
git commit -m "Fix: stop full document saves from writing file path columns" -m "A full save() of a Document instance loaded before another process moved its file wrote the old filename back. The DB then pointed at a path that no longer existed, and recovery only worked when the recomputed path happened to match the file's real location." -m "Document.save() now leaves filename and archive_filename out of full saves on existing rows. Writers that own those columns opt in with write_file_paths=True or an explicit update_fields. A full save of a row deleted elsewhere now raises instead of re-inserting it."
```

---

### Task 2: Reentrant media lock

**Files:**

- Create: `src/documents/media_lock.py`
- Create: `src/paperless_testing/locks.py`
- Modify: `src/documents/consumer.py:698`, `src/documents/mail.py:51`, `src/documents/signals/handlers.py:342` and `:478`, `src/documents/tasks.py:485`, `src/documents/management/commands/document_exporter.py:331`, `src/documents/management/commands/document_importer.py:647` and `:681`
- Test: `src/documents/tests/test_media_lock.py`

**Interfaces:**

- Produces:
  - `documents.media_lock.media_lock(timeout: float = -1) -> ContextManager[None]`, reentrant per thread; raises `filelock.Timeout` when `timeout >= 0` elapses.
  - `paperless_testing.locks.record_media_lock_acquisitions() -> ContextManager[list[MediaLockAcquisition]]`
  - `paperless_testing.locks.MediaLockAcquisition(in_user_transaction: bool)`
  - `documents.file_moves.in_user_transaction() -> bool` (created here as the first content of `file_moves.py`, because the recorder needs it)

- [ ] **Step 1: Write the failing tests**

Create `src/documents/tests/test_media_lock.py`:

```python
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pytest
from filelock import Timeout

from documents.media_lock import media_lock

if TYPE_CHECKING:
    from paperless_testing.dirs import PaperlessDirs


@pytest.mark.usefixtures("paperless_dirs")
class TestMediaLock:
    def test_same_thread_reenters_without_blocking(self) -> None:
        """
        GIVEN:
            - media.lock held by the current thread
        WHEN:
            - The same thread acquires it again with a zero timeout
        THEN:
            - The nested acquisition succeeds immediately
        """
        with media_lock(), media_lock(timeout=0):
            pass

    def test_other_thread_is_excluded(self) -> None:
        """
        GIVEN:
            - media.lock held by the current thread
        WHEN:
            - Another thread tries to acquire it with a short timeout
        THEN:
            - The other thread times out
            - After release, the other thread can acquire it
        """
        outcomes: list[str] = []

        def try_acquire() -> None:
            try:
                with media_lock(timeout=0.2):
                    outcomes.append("acquired")
            except Timeout:
                outcomes.append("timeout")

        with media_lock():
            worker = threading.Thread(target=try_acquire)
            worker.start()
            worker.join()

        worker = threading.Thread(target=try_acquire)
        worker.start()
        worker.join()

        assert outcomes == ["timeout", "acquired"]

    def test_lock_file_is_the_configured_path(
        self,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - The test's media directory layout
        WHEN:
            - media.lock is acquired
        THEN:
            - The lock file is created at settings.MEDIA_LOCK
        """
        with media_lock():
            assert paperless_dirs.media_lock.exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_media_lock.py -o addopts= -p no:cacheprovider -v`
Expected: collection ERROR, `ModuleNotFoundError: No module named 'documents.media_lock'`.

- [ ] **Step 3: Create the helper**

Create `src/documents/media_lock.py`:

```python
"""
The global media lock, reentrant within a thread.

Code that both needs media.lock and opens a transaction that locks document
rows must take media.lock first, so no transaction ever waits on it while
holding rows. Reentrancy lets code already holding the lock (for example the
consumer) call into code that takes it again (for example a workflow email
action attaching files) without blocking itself.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from django.conf import settings
from filelock import FileLock

if TYPE_CHECKING:
    from collections.abc import Iterator


@contextmanager
def media_lock(timeout: float = -1) -> Iterator[None]:
    """
    Hold settings.MEDIA_LOCK for the block.

    is_singleton returns one FileLock instance per path in this process, and
    the default thread_local=True keeps the hold count per thread, so the
    same thread re-enters while other threads and processes are excluded.
    The timeout goes to acquire() because a singleton rejects construction
    with different parameters. A negative timeout waits forever.
    """
    lock = FileLock(settings.MEDIA_LOCK, is_singleton=True)
    with lock.acquire(timeout=timeout):
        yield
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest src/documents/tests/test_media_lock.py -o addopts= -p no:cacheprovider -v`
Expected: PASS. If `test_other_thread_is_excluded` records `["acquired", "acquired"]`, filelock is sharing one file descriptor across threads for the singleton: stop and report, because the design depends on cross-thread exclusion.

- [ ] **Step 5: Create `in_user_transaction` and the recording helper**

Create `src/documents/file_moves.py` with only this content for now (later tasks add to it):

```python
"""
Document file moves, coalesced to once per unit of work.

Every save that can change a document's generated filename asks for a file
move through request_file_move(). Inside a scope opened by defer_file_moves()
(a request, a Celery task, the consumer, or a per-item command step) the
request is only recorded, and the outermost scope moves each recorded document
once, after its own writes have committed. Outside any scope the move happens
immediately.

The mover always takes media.lock first and then reads the document fresh, so
it starts from the latest committed state and never waits on media.lock while
its own transaction holds document rows.
"""

from __future__ import annotations

from django.db import transaction


def in_user_transaction() -> bool:
    """
    True when the default connection is inside an atomic block that was not
    created by Django's test case machinery.

    Django marks the atomic blocks TestCase (and pytest-django) wrap around
    each test with _from_testcase, the same flag it uses for durable checks.
    Ignoring them keeps tests on the same path as production.
    """
    connection = transaction.get_connection()
    return any(not block._from_testcase for block in connection.atomic_blocks)
```

Create `src/paperless_testing/locks.py`:

```python
"""Record first acquisitions of the global media lock during a test."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

if TYPE_CHECKING:
    from collections.abc import Iterator


@dataclass(frozen=True, slots=True)
class MediaLockAcquisition:
    """One first (non-reentrant) acquisition of settings.MEDIA_LOCK."""

    in_user_transaction: bool


@contextmanager
def record_media_lock_acquisitions() -> Iterator[list[MediaLockAcquisition]]:
    """
    Record every first acquisition of settings.MEDIA_LOCK made in the block.

    Reentrant acquisitions by a thread that already holds the lock never wait,
    so they are not recorded. Each record notes whether a real (non test case)
    transaction was open at that moment, which is the lock ordering hazard.
    Usable from pytest tests and unittest TestCase classes alike.
    """
    from django.conf import settings
    from filelock import BaseFileLock

    from documents.file_moves import in_user_transaction

    records: list[MediaLockAcquisition] = []
    original_acquire = BaseFileLock.acquire

    def recording_acquire(self: BaseFileLock, *args: object, **kwargs: object):
        if Path(self.lock_file) == Path(settings.MEDIA_LOCK) and not self.is_locked:
            records.append(
                MediaLockAcquisition(in_user_transaction=in_user_transaction()),
            )
        return original_acquire(self, *args, **kwargs)

    with mock.patch.object(BaseFileLock, "acquire", recording_acquire):
        yield records
```

Add these imports to the top of `src/documents/tests/test_media_lock.py`:

```python
from django.db import transaction

from documents.file_moves import in_user_transaction
from paperless_testing.locks import record_media_lock_acquisitions
```

and append:

```python
@pytest.mark.django_db
class TestInUserTransaction:
    def test_false_inside_test_case_wrapper(self) -> None:
        """
        GIVEN:
            - The transaction pytest-django wraps around the test
        WHEN:
            - in_user_transaction is called
        THEN:
            - It returns False
        """
        assert in_user_transaction() is False

    def test_true_inside_atomic(self) -> None:
        """
        GIVEN:
            - An atomic block opened by code under test
        WHEN:
            - in_user_transaction is called inside it
        THEN:
            - It returns True
        """
        with transaction.atomic():
            assert in_user_transaction() is True


@pytest.mark.django_db
@pytest.mark.usefixtures("paperless_dirs")
class TestRecordMediaLockAcquisitions:
    def test_records_only_first_acquisitions(self) -> None:
        """
        GIVEN:
            - Nested media.lock acquisitions, the outer one inside a transaction
        WHEN:
            - They are recorded
        THEN:
            - Only the outer, first acquisition is recorded, flagged as inside
              a transaction
        """
        with record_media_lock_acquisitions() as acquisitions:
            with transaction.atomic(), media_lock(), media_lock():
                pass

        assert [a.in_user_transaction for a in acquisitions] == [True]
```

- [ ] **Step 6: Switch every call site to `media_lock()`**

In each file below, add `from documents.media_lock import media_lock`, replace `FileLock(settings.MEDIA_LOCK)` with `media_lock()`, and remove the `from filelock import FileLock` import if it is no longer used in that file:

| File                                                     | Line     | New code                   |
| -------------------------------------------------------- | -------- | -------------------------- |
| `src/documents/consumer.py`                              | 698      | `with media_lock():`       |
| `src/documents/mail.py`                                  | 51       | `with media_lock():`       |
| `src/documents/signals/handlers.py`                      | 342      | `with media_lock():`       |
| `src/documents/signals/handlers.py`                      | 478      | `with media_lock():`       |
| `src/documents/tasks.py`                                 | 485      | `with media_lock():`       |
| `src/documents/management/commands/document_exporter.py` | 331      | `with media_lock(), sink:` |
| `src/documents/management/commands/document_importer.py` | 647, 681 | `with media_lock():`       |

Leave `documents/sanity_checker.py` (it only reads the path) and the search and AI lock files alone. Confirm nothing is left:

```
rg -n "FileLock\(settings\.MEDIA_LOCK" src
```

Expected: no matches.

- [ ] **Step 7: Run the tests**

```
uv run pytest src/documents/tests/test_media_lock.py -o addopts= -p no:cacheprovider -v
uv run pytest src/documents/tests/test_file_handling.py src/documents/tests/test_consumer.py src/documents/tests/test_tasks.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_management_exporter.py src/documents/tests/test_management_importer.py src/documents/tests/test_management.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_workflows.py src/documents/tests/test_api_trash.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 8: Lint and commit**

```bash
ruff check src/documents src/paperless_testing
ruff format src/documents src/paperless_testing
git add -A src
git commit -m "Fix: make the global media lock reentrant within a thread" -m "Every caller built its own FileLock on media.lock, so code already holding it could not call into code that takes it again without blocking itself. That made it impossible to take media.lock before opening a transaction in paths that also attach files or move files inside that transaction." -m "media_lock() hands out one FileLock instance per path with per-thread hold counts, so a thread re-enters while other threads and processes stay excluded. All media.lock call sites now use it."
```

---

### Task 3: Extract the mover into `documents/file_moves.py`

**Files:**

- Modify: `src/documents/file_moves.py`
- Modify: `src/documents/signals/handlers.py` (exception class, `_path_matches_checksum`, receiver body, `process_cf_select_update`)
- Test: `src/documents/tests/test_file_moves.py`
- Modify (patch targets and one assertion): `src/documents/tests/test_file_handling.py`, `src/documents/tests/test_consumer.py`

**Interfaces:**

- Consumes: `Document.save(write_file_paths=...)` (Task 1), `media_lock`, `in_user_transaction`, `record_media_lock_acquisitions` (Task 2).
- Produces:
  - `documents.file_moves.MEDIA_LOCK_TIMEOUT_SECONDS: Final[int] = 300`
  - `documents.file_moves.CannotMoveFilesException(Exception)`
  - `documents.file_moves.move_files_for_document(pk: int) -> Document | None`
  - `documents.file_moves.request_file_move(document: Document) -> None` (in this task: always immediate)

- [ ] **Step 1: Write the failing tests**

Create `src/documents/tests/test_file_moves.py`:

```python
from __future__ import annotations

import datetime
import hashlib
import logging
from typing import TYPE_CHECKING

import pytest
from django.utils import timezone
from filelock import Timeout

from documents.file_moves import move_files_for_document
from documents.file_moves import request_file_move
from documents.models import Document
from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import TagFactory
from paperless_testing.locks import record_media_lock_acquisitions

if TYPE_CHECKING:
    from pytest_django.fixtures import Settings
    from pytest_mock import MockerFixture

    from paperless_testing.dirs import PaperlessDirs

CONTENT = b"original content"


@pytest.fixture
def title_format(settings: Settings) -> None:
    settings.FILENAME_FORMAT = "{title}"


@pytest.fixture
def document(paperless_dirs: PaperlessDirs, title_format: None) -> Document:
    """A document named after its title, with its original on disk."""
    (paperless_dirs.originals_dir / "original.pdf").write_bytes(CONTENT)
    return DocumentFactory(
        title="original",
        filename="original.pdf",
        mime_type="application/pdf",
        checksum=hashlib.sha256(CONTENT).hexdigest(),
    )


@pytest.mark.django_db
class TestMoveFilesForDocument:
    def test_moves_using_fresh_db_state(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A document whose title changed in the DB without any signal
        WHEN:
            - move_files_for_document is called with its pk
        THEN:
            - The file and the DB filename follow the DB title
            - The returned instance carries the final filename
        """
        Document.objects.filter(pk=document.pk).update(title="renamed")

        moved = move_files_for_document(document.pk)

        assert moved is not None
        assert moved.filename == "renamed.pdf"
        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()
        assert not (paperless_dirs.originals_dir / "original.pdf").exists()
        document.refresh_from_db()
        assert document.filename == "renamed.pdf"

    def test_missing_document_returns_none(self, paperless_dirs: PaperlessDirs) -> None:
        """
        GIVEN:
            - A pk with no document row
        WHEN:
            - move_files_for_document is called
        THEN:
            - It returns None without raising
        """
        assert move_files_for_document(999_999) is None

    def test_document_without_filename_skips_lock(
        self,
        paperless_dirs: PaperlessDirs,
        title_format: None,
    ) -> None:
        """
        GIVEN:
            - A document still being consumed (no filename yet)
        WHEN:
            - move_files_for_document is called
        THEN:
            - It returns None, writes nothing, and never takes media.lock
        """
        doc = DocumentFactory(filename=None, mime_type="application/pdf")

        with record_media_lock_acquisitions() as acquisitions:
            assert move_files_for_document(doc.pk) is None

        assert acquisitions == []
        doc.refresh_from_db()
        assert doc.filename is None

    def test_no_change_does_not_write_modified(
        self,
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A document already at its generated path, modified in the past
        WHEN:
            - move_files_for_document is called
        THEN:
            - modified is not written
        """
        past = timezone.now() - datetime.timedelta(days=1)
        Document.objects.filter(pk=document.pk).update(modified=past)

        move_files_for_document(document.pk)

        document.refresh_from_db()
        assert document.modified == past

    def test_trashed_already_moved_document_gets_db_path_fixed(
        self,
        paperless_dirs: PaperlessDirs,
        title_format: None,
    ) -> None:
        """
        GIVEN:
            - A trashed document whose DB filename is stale
            - Its file already sits at the generated path (checksum matches)
        WHEN:
            - move_files_for_document is called
        THEN:
            - The DB filename is updated to where the file is
        """
        (paperless_dirs.originals_dir / "current.pdf").write_bytes(CONTENT)
        doc = DocumentFactory(
            title="current",
            filename="stale.pdf",
            mime_type="application/pdf",
            checksum=hashlib.sha256(CONTENT).hexdigest(),
        )
        doc.delete()

        move_files_for_document(doc.pk)

        assert Document.global_objects.get(pk=doc.pk).filename == "current.pdf"

    def test_lock_timeout_leaves_consistent_state(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
        mocker: MockerFixture,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """
        GIVEN:
            - A document whose title changed in the DB
            - media.lock cannot be acquired
        WHEN:
            - move_files_for_document is called
        THEN:
            - An error is logged and None is returned
            - The lock was requested with the 300 second timeout
            - The DB filename and the file on disk are unchanged
        """
        Document.objects.filter(pk=document.pk).update(title="renamed")
        lock = mocker.patch("documents.file_moves.media_lock")
        lock.return_value.__enter__.side_effect = Timeout("media.lock")

        with caplog.at_level(logging.ERROR, logger="paperless.handlers"):
            assert move_files_for_document(document.pk) is None

        assert "Timed out" in caplog.text
        lock.assert_called_once_with(timeout=300)
        document.refresh_from_db()
        assert document.filename == "original.pdf"
        assert (paperless_dirs.originals_dir / "original.pdf").is_file()


@pytest.mark.django_db
class TestRequestFileMoveWithoutScope:
    def test_moves_immediately_and_syncs_only_file_columns(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - No file move scope is open
            - A caller instance with an unsaved in-memory change
        WHEN:
            - request_file_move is called after the title changed in the DB
        THEN:
            - The file moves immediately
            - The caller's filename is updated
            - The caller's unsaved change is kept
        """
        Document.objects.filter(pk=document.pk).update(title="renamed")
        unsaved = CorrespondentFactory()
        document.correspondent = unsaved

        request_file_move(document)

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()
        assert document.filename == "renamed.pdf"
        assert document.correspondent == unsaved
        assert document.title == "original"


@pytest.mark.django_db
class TestReceiver:
    def test_reverse_m2m_does_not_request_a_move(
        self,
        document: Document,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - A tag
        WHEN:
            - A document is added through the tag's reverse relation
        THEN:
            - No move is requested with the tag as the instance
        """
        tag = TagFactory()
        request = mocker.patch("documents.signals.handlers.request_file_move")

        tag.documents.add(document)

        request.assert_not_called()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider -v`
Expected: collection ERROR, `ImportError: cannot import name 'move_files_for_document' from 'documents.file_moves'`.

- [ ] **Step 3: Add the mover to `documents/file_moves.py`**

Extend the imports of `src/documents/file_moves.py`:

```python
import logging
import shutil
from pathlib import Path
from typing import Final

from django.conf import settings
from django.db import DatabaseError
from django.db import transaction
from django.utils import timezone
from filelock import Timeout

from documents.caching import clear_document_caches
from documents.file_handling import create_source_path_directory
from documents.file_handling import delete_empty_directories
from documents.file_handling import generate_filename
from documents.file_handling import generate_unique_filename
from documents.media_lock import media_lock
from documents.models import Document
from documents.utils import compute_checksum

logger = logging.getLogger("paperless.handlers")

MEDIA_LOCK_TIMEOUT_SECONDS: Final[int] = 300


class CannotMoveFilesException(Exception):
    pass
```

Append below `in_user_transaction`:

```python
def _path_matches_checksum(path: Path, checksum: str | None) -> bool:
    if checksum is None or not path.is_file():
        return False

    return compute_checksum(path) == checksum


def move_files_for_document(pk: int) -> Document | None:
    """
    Move the document's original and archive to the paths its current
    committed state generates, then do the same for its versions.

    Returns the fresh instance with its final filename columns, or None when
    the document does not exist, has no filename yet, or the lock timed out.
    """
    # Cheap check without the lock: most saves during consumption happen
    # before the file is placed. filename, once set, is never cleared, so a
    # non-empty value here stays non-empty under the lock. This goes through
    # values_list() (not the manager's filter()) on purpose.
    filename = (
        Document.global_objects.values_list("filename", flat=True).filter(pk=pk).first()
    )
    if not filename:
        return None

    try:
        with media_lock(timeout=MEDIA_LOCK_TIMEOUT_SECONDS):
            try:
                document = Document.global_objects.get(pk=pk)
            except Document.DoesNotExist:
                logger.debug(f"Document {pk} no longer exists, skipping file move")
                return None
            _move_document_files(document)
    except Timeout:
        logger.error(
            f"Timed out after {MEDIA_LOCK_TIMEOUT_SECONDS}s waiting for "
            f"{settings.MEDIA_LOCK} to move files of document {pk}; the file "
            f"keeps its current name and will be renamed on its next save",
        )
        return None

    # Keep version files in sync with root
    if document.root_document_id is None:
        for version_pk in Document.objects.filter(root_document_id=pk).values_list(
            "pk",
            flat=True,
        ):
            move_files_for_document(version_pk)

    return document
```

Then add `_validate_move` and `_move_document_files` below it, built by moving code out of `src/documents/signals/handlers.py`:

1. Move the nested `validate_move` function (currently defined inside `update_filename_and_move_files`) to module level in `file_moves.py` as `def _validate_move(document: Document, old_path: Path, new_path: Path, root: Path) -> None:`, renaming its `instance` parameter to `document`.
2. Define `def _move_document_files(document: Document) -> None:` and move into it, verbatim, everything inside the current `with FileLock(...)` / `with media_lock():` block of the receiver **after** `instance.refresh_from_db()`: the whole `try:` / `except (OSError, DatabaseError, CannotMoveFilesException)` block and the trailing `delete_empty_directories` calls. Dedent it to function level.
3. In the moved code, rename every `instance` to `document` and every `validate_move(` to `_validate_move(`.
4. Replace the "no move needed" branch (the `if not move_original and not move_archive:` block that builds `updates = {"modified": timezone.now()}` and calls `Document.objects.filter(pk=instance.pk).update(**updates)`) with:

```python
            if not move_original and not move_archive:
                updates: dict[str, object] = {}
                if old_filename != document.filename:
                    updates["filename"] = document.filename
                if old_archive_filename != document.archive_filename:
                    updates["archive_filename"] = document.archive_filename
                if updates:
                    # global_objects so a trashed document's path is fixed too.
                    # modified only changes when a filename column changes.
                    updates["modified"] = timezone.now()
                    Document.global_objects.filter(pk=document.pk).update(**updates)
                return
```

The `return` still skips the trailing cleanup, as before. Leave the move branch's `Document.global_objects.filter(...).update(filename=..., archive_filename=..., modified=...)` and `clear_document_caches(document.pk)` unchanged.

Finally append:

```python
def request_file_move(document: Document) -> None:
    """
    Ask for the document's files to follow its current committed state.

    Moves immediately and copies only the final filename columns onto the
    caller's instance, so code that saves and then reads source_path keeps
    working without any other in-memory field being touched.
    """
    moved = move_files_for_document(document.pk)
    if moved is not None:
        document.filename = moved.filename
        document.archive_filename = moved.archive_filename
```

- [ ] **Step 4: Make the receiver thin**

In `src/documents/signals/handlers.py`:

1. Delete `class CannotMoveFilesException` and `_path_matches_checksum` (now in `file_moves.py`; nothing imports them from `handlers`). Add imports:

```python
from documents.file_moves import move_files_for_document
from documents.file_moves import request_file_move
```

2. Replace the whole body of `update_filename_and_move_files` (keep its three `@receiver` decorators, its name, and the importer comment above it) with:

```python
def update_filename_and_move_files(
    sender,
    instance: Document | CustomFieldInstance,
    **kwargs,
) -> None:
    if kwargs.get("reverse"):
        # tag.documents.add(doc): instance is the Tag, not a Document.
        return
    action = kwargs.get("action")
    if action is not None and action not in {"post_add", "post_remove", "post_clear"}:
        # m2m_changed fires pre_* and post_* actions; only post_* describe the
        # relation state the filename should follow.
        return

    if isinstance(instance, CustomFieldInstance):
        if not _filename_template_uses_custom_fields(instance.document):
            return
        instance = instance.document

    request_file_move(instance)
```

3. In `process_cf_select_update`, replace `update_filename_and_move_files(CustomFieldInstance, cf_instance)` with:

```python
        if _filename_template_uses_custom_fields(cf_instance.document):
            move_files_for_document(cf_instance.document_id)
```

4. Remove imports from `handlers.py` that are now unused (`ruff check` lists them, for example `generate_unique_filename`, `create_source_path_directory`, `compute_checksum`). Keep any still used elsewhere in the file (`shutil`, `Path`, `DatabaseError`, `generate_filename` and `Document` are still used; tests patch `documents.signals.handlers.Path.unlink`).

- [ ] **Step 5: Update existing tests**

Only the removed name breaks; the other existing `documents.signals.handlers.*` patch targets (`Document.objects.filter`, `Document.global_objects.filter`, `shutil.move`) patch shared objects and keep working. Change:

| File                                                                       | Old target                                                  | New target                                           |
| -------------------------------------------------------------------------- | ----------------------------------------------------------- | ---------------------------------------------------- |
| `test_file_handling.py` (two places, around lines 2048 and 2070)           | `documents.signals.handlers.generate_unique_filename`       | `documents.file_moves.generate_unique_filename`      |
| `test_consumer.py` (around line 753, `testFilenameHandlingUnstableFormat`) | `documents.signals.handlers.generate_unique_filename`       | `documents.file_moves.generate_unique_filename`      |
| `test_file_handling.py` (`test_select_cf_updated`)                         | `documents.signals.handlers.update_filename_and_move_files` | `documents.signals.handlers.move_files_for_document` |

In `test_workflows.py` (around line 1006) the patch of `documents.signals.handlers.update_filename_and_move_files` never affected the registered receiver. Leave it as is (the name still exists).

Rewrite `test_no_move_only_save` in `test_file_handling.py`, because a no-op move no longer writes:

```python
    @override_settings(FILENAME_FORMAT="{title}")
    @mock.patch("documents.file_moves.Document.global_objects.filter")
    @mock.patch("documents.file_moves.shutil.move")
    def test_no_move_only_save(self, mock_move, mock_filter) -> None:
        """
        GIVEN:
            - A document with a filename
        WHEN:
            - The document is saved without a change that affects its path
        THEN:
            - The document modified date is updated by the save itself
            - The file is not moved and the mover writes nothing
        """
        with disable_auditlog():
            doc = Document.objects.create(
                title="document",
                filename="document.pdf",
                archive_filename="document.pdf",
                checksum="A",
                archive_checksum="B",
                mime_type="application/pdf",
            )
            original_modified = doc.modified
            Path(doc.source_path).touch()
            Path(doc.archive_path).touch()

            doc.save()
            doc.refresh_from_db()

            mock_filter.assert_not_called()
            self.assertNotEqual(original_modified, doc.modified)
            mock_move.assert_not_called()
```

- [ ] **Step 6: Run the tests**

```
uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider -v
uv run pytest src/documents/tests/test_file_handling.py src/documents/tests/test_consumer.py src/documents/tests/test_workflows.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_bulk_edit.py src/documents/tests/test_management.py src/documents/tests/test_management_importer.py src/documents/tests/test_api_custom_fields.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 7: Lint and commit**

```bash
ruff check src/documents
ruff format src/documents
git add -A src
git commit -m "Fix: extract document file moves out of the signal receiver" -m "The file move receiver refreshed the caller's own instance from the database, which wiped unsaved in-memory changes. It ran on every m2m_changed action including pre_add and pre_remove, wrote modified even when nothing moved, and its no-move branch skipped trashed documents." -m "The move body now lives in documents.file_moves.move_files_for_document. It skips documents without a filename before taking media.lock, then takes the lock with a 300 second timeout, loads a fresh instance by pk, writes only when a filename column changes, and returns the instance. The receiver ignores reverse and pre_* m2m actions and copies just the final filename columns back onto the caller's instance."
```

---

### Task 4: Collector and sync scope

**Files:**

- Modify: `src/documents/file_moves.py`
- Test: `src/documents/tests/test_file_moves.py`

**Interfaces:**

- Consumes: `move_files_for_document`, `in_user_transaction` (Tasks 2 and 3).
- Produces:
  - `documents.file_moves.FileMoveCollector` with `add(pk: int) -> bool`, `take_pending() -> list[int]`, `close() -> list[int]`, attribute `closed: bool`
  - `documents.file_moves.defer_file_moves() -> ContextManager[None]`
  - `documents.file_moves.flush_pending_file_moves() -> None`
  - `documents.file_moves._active_collector: ContextVar[FileMoveCollector | None]`
  - `documents.file_moves._close_and_flush(collector: FileMoveCollector) -> None` (used by Task 5's async scope)
  - `request_file_move(document)` now collects inside an open scope.

- [ ] **Step 1: Write the failing tests**

Add to the imports of `src/documents/tests/test_file_moves.py`:

```python
from collections.abc import Callable
from contextlib import AbstractContextManager

from django.db import transaction

from documents.file_moves import _active_collector
from documents.file_moves import defer_file_moves
from documents.file_moves import flush_pending_file_moves
```

Put the `Callable` and `AbstractContextManager` imports under `TYPE_CHECKING`, together with this alias for the `django_capture_on_commit_callbacks` fixture type (inside the `TYPE_CHECKING` block, since it is only used in annotations):

```python
    OnCommitCapture = Callable[..., AbstractContextManager[list[Callable[[], object]]]]
```

Append:

```python
@pytest.mark.django_db
class TestDeferFileMoves:
    def test_moves_once_on_exit(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - An open file move scope
        WHEN:
            - The document is saved with a new title inside the scope
        THEN:
            - Nothing moves while the scope is open
            - On exit the file and DB filename follow the final title
        """
        with defer_file_moves():
            document.title = "renamed"
            document.save()
            assert (paperless_dirs.originals_dir / "original.pdf").is_file()
            assert Document.objects.get(pk=document.pk).filename == "original.pdf"

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()
        assert not (paperless_dirs.originals_dir / "original.pdf").exists()
        assert Document.objects.get(pk=document.pk).filename == "renamed.pdf"

    def test_nested_scope_defers_to_outer(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A scope nested inside another
        WHEN:
            - The document is saved inside the inner scope and the inner scope exits
        THEN:
            - Nothing moves until the outer scope exits
        """
        with defer_file_moves():
            with defer_file_moves():
                document.title = "renamed"
                document.save()
            assert (paperless_dirs.originals_dir / "original.pdf").is_file()

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_closed_collector_moves_immediately(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A collector that has already been closed (work outliving its scope)
        WHEN:
            - A save asks for a move while that collector is still current
        THEN:
            - The move happens immediately instead of being lost
        """
        with defer_file_moves():
            collector = _active_collector.get()
        assert collector is not None
        token = _active_collector.set(collector)
        try:
            document.title = "renamed"
            document.save()
        finally:
            _active_collector.reset(token)

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_scope_closing_inside_atomic_flushes_on_commit(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
        django_capture_on_commit_callbacks: OnCommitCapture,
    ) -> None:
        """
        GIVEN:
            - A scope opened and closed inside an atomic block
        WHEN:
            - The atomic block commits
        THEN:
            - The move runs only once the commit callbacks run
        """
        with django_capture_on_commit_callbacks(execute=True):
            with transaction.atomic(), defer_file_moves():
                document.title = "renamed"
                document.save()
            assert (paperless_dirs.originals_dir / "original.pdf").is_file()

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_scope_closing_inside_rolled_back_atomic_moves_nothing(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
        django_capture_on_commit_callbacks: OnCommitCapture,
    ) -> None:
        """
        GIVEN:
            - A scope opened and closed inside an atomic block
        WHEN:
            - The atomic block rolls back
        THEN:
            - The title change is gone and the file is not moved
        """

        class Rollback(Exception):
            pass

        with django_capture_on_commit_callbacks(execute=True):
            with pytest.raises(Rollback):
                with transaction.atomic(), defer_file_moves():
                    document.title = "renamed"
                    document.save()
                    raise Rollback

        assert (paperless_dirs.originals_dir / "original.pdf").is_file()
        assert not (paperless_dirs.originals_dir / "renamed.pdf").exists()
        assert Document.objects.get(pk=document.pk).title == "original"

    def test_flush_pending_moves_early(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - An open scope with a pending move
        WHEN:
            - flush_pending_file_moves is called inside the scope
        THEN:
            - The move happens before the scope exits
        """
        with defer_file_moves():
            document.title = "renamed"
            document.save()
            flush_pending_file_moves()
            assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_document_without_filename_in_scope_is_noop(
        self,
        paperless_dirs: PaperlessDirs,
        title_format: None,
    ) -> None:
        """
        GIVEN:
            - A document still being consumed (no filename yet)
        WHEN:
            - It is saved inside a scope and the scope exits
        THEN:
            - Nothing is written, media.lock is never taken, nothing raises
        """
        doc = DocumentFactory(filename=None, mime_type="application/pdf")

        with record_media_lock_acquisitions() as acquisitions:
            with defer_file_moves():
                doc.title = "renamed"
                doc.save()

        assert acquisitions == []
        doc.refresh_from_db()
        assert doc.filename is None

    def test_mover_keeps_metadata_changed_after_save(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
        settings: Settings,
    ) -> None:
        """
        GIVEN:
            - A filename format using correspondent and title
            - A scope in which the title is saved
        WHEN:
            - Another writer changes the correspondent before the scope exits
        THEN:
            - The correspondent change survives the flush
            - The final path reflects both changes
        """
        settings.FILENAME_FORMAT = "{correspondent}/{title}"
        correspondent = CorrespondentFactory(name="acme")

        with defer_file_moves():
            document.title = "renamed"
            document.save()
            Document.objects.filter(pk=document.pk).update(correspondent=correspondent)

        document.refresh_from_db()
        assert document.correspondent == correspondent
        assert document.filename == "acme/renamed.pdf"
        assert (paperless_dirs.originals_dir / "acme" / "renamed.pdf").is_file()

    def test_one_failure_does_not_stop_the_flush(
        self,
        paperless_dirs: PaperlessDirs,
        title_format: None,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - Two documents saved in one scope
            - Moving the first raises an unexpected error
        WHEN:
            - The scope exits
        THEN:
            - The scope does not raise
            - The second document is still moved
        """
        (paperless_dirs.originals_dir / "a.pdf").write_bytes(CONTENT)
        first = DocumentFactory(
            filename="a.pdf", title="a", mime_type="application/pdf"
        )
        (paperless_dirs.originals_dir / "b.pdf").write_bytes(CONTENT)
        second = DocumentFactory(
            filename="b.pdf", title="b", mime_type="application/pdf"
        )

        real_move = move_files_for_document

        def failing_for_first(pk: int) -> Document | None:
            if pk == first.pk:
                raise RuntimeError("boom")
            return real_move(pk)

        mocker.patch(
            "documents.file_moves.move_files_for_document",
            side_effect=failing_for_first,
        )

        with defer_file_moves():
            first.title = "a2"
            first.save()
            second.title = "b2"
            second.save()

        assert (paperless_dirs.originals_dir / "b2.pdf").is_file()
        assert (paperless_dirs.originals_dir / "a.pdf").is_file()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_file_moves.py -k TestDeferFileMoves -o addopts= -p no:cacheprovider -v`
Expected: collection ERROR, `ImportError: cannot import name '_active_collector'`.

- [ ] **Step 3: Implement the collector and scope**

In `src/documents/file_moves.py` add imports:

```python
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
```

Add after `in_user_transaction`:

```python
class FileMoveCollector:
    """Pending document pks for one file move scope."""

    def __init__(self) -> None:
        self._pending: set[int] = set()
        self._lock = threading.Lock()
        self.closed = False

    def add(self, pk: int) -> bool:
        """Record a pending move. Returns False if the collector is closed."""
        with self._lock:
            if self.closed:
                return False
            self._pending.add(pk)
            return True

    def take_pending(self) -> list[int]:
        """Remove and return the pending pks, sorted, leaving the collector open."""
        with self._lock:
            pending = sorted(self._pending)
            self._pending.clear()
            return pending

    def close(self) -> list[int]:
        """Close the collector and return what was still pending, sorted."""
        with self._lock:
            self.closed = True
            pending = sorted(self._pending)
            self._pending.clear()
            return pending


# Only the scope context managers call set() / reset(). Everything else reads
# it and mutates the collector, so adds made in a copied context (thread or
# task hops) are visible to the scope that flushes.
_active_collector: ContextVar[FileMoveCollector | None] = ContextVar(
    "paperless_file_move_collector",
    default=None,
)
```

Add after `move_files_for_document`:

```python
def _flush(pks: list[int]) -> None:
    """Move each document; one failure never stops the rest or raises."""
    for pk in pks:
        try:
            move_files_for_document(pk)
        except Exception:
            logger.exception(f"Unexpected error moving files of document {pk}")


def _flush_after_commit(pks: list[int]) -> None:
    if not pks:
        return
    if in_user_transaction():
        transaction.on_commit(lambda: _flush(pks))
    else:
        _flush(pks)


def _close_and_flush(collector: FileMoveCollector) -> None:
    _flush_after_commit(collector.close())


@contextmanager
def defer_file_moves() -> Iterator[None]:
    """
    Collect file move requests and perform each once when the outermost scope
    exits, after its own writes have committed.
    """
    current = _active_collector.get()
    if current is not None and not current.closed:
        yield
        return

    collector = FileMoveCollector()
    token = _active_collector.set(collector)
    try:
        yield
    finally:
        _active_collector.reset(token)
        _close_and_flush(collector)


def flush_pending_file_moves() -> None:
    """
    Perform the current scope's pending moves now, keeping the scope open.

    When called from a task running eagerly inside a request, this flushes the
    request's collector early, which is harmless: the moves still run after
    commit and against fresh state.
    """
    collector = _active_collector.get()
    if collector is None:
        return
    _flush_after_commit(collector.take_pending())
```

Replace `request_file_move` with:

```python
def request_file_move(document: Document) -> None:
    """
    Ask for the document's files to follow its committed state.

    Inside an open scope the request is recorded and performed when the scope
    ends. Otherwise the move happens now, and only the final filename columns
    are copied onto the caller's instance, so code that saves and then reads
    source_path keeps working without any other in-memory field being touched.
    """
    collector = _active_collector.get()
    if collector is not None and collector.add(document.pk):
        return

    moved = move_files_for_document(document.pk)
    if moved is not None:
        document.filename = moved.filename
        document.archive_filename = moved.archive_filename
```

`_flush` calls `move_files_for_document` through the module global, so the failure test's patch takes effect; its `failing_for_first` closure captured the real function before patching.

- [ ] **Step 4: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider -v
uv run pytest src/documents/tests/test_file_handling.py -o addopts= -p no:cacheprovider
```

Expected: all PASS (existing file handling tests open no scope, so they keep the immediate path).

- [ ] **Step 5: Lint and commit**

```bash
ruff check src/documents/file_moves.py src/documents/tests/test_file_moves.py
ruff format src/documents/file_moves.py src/documents/tests/test_file_moves.py
git add -A src
git commit -m "Fix: collect document file moves per scope and move once on exit" -m "Each save of a document moved its files on the spot, so one logical change could move them several times, and moves could run inside another open transaction." -m "defer_file_moves() opens a ContextVar-backed scope. Inside it, move requests are recorded and the outermost scope moves each document once on exit, or on commit if a transaction is still open. A failing move is logged and does not stop the others. Outside any scope moves stay immediate."
```

---

### Task 5: Request scope middleware (sync and async)

**Files:**

- Modify: `src/documents/file_moves.py` (add `adefer_file_moves`)
- Modify: `src/paperless/middleware.py`
- Modify: `src/paperless/settings/__init__.py:190-203`
- Modify: `src/paperless_testing/factories.py` (add two factories)
- Test: `src/documents/tests/test_file_moves.py`

**Interfaces:**

- Consumes: `_active_collector`, `FileMoveCollector`, `_close_and_flush` (Task 4), `record_media_lock_acquisitions` (Task 2).
- Produces:
  - `documents.file_moves.adefer_file_moves() -> AsyncContextManager[None]`
  - `paperless.middleware.FileMoveMiddleware`
  - `paperless_testing.factories.CustomFieldFactory`, `CustomFieldInstanceFactory`

- [ ] **Step 1: Add the missing factories**

In `src/paperless_testing/factories.py` import `CustomField` and `CustomFieldInstance` from `documents.models` alongside the existing model imports, and add after `DocumentFactory`:

```python
class CustomFieldFactory(TypedModelFactory[CustomField]):
    class Meta:
        model = CustomField

    name = factory.Sequence(lambda n: f"field {n}")
    data_type = CustomField.FieldDataType.STRING


class CustomFieldInstanceFactory(TypedModelFactory[CustomFieldInstance]):
    class Meta:
        model = CustomFieldInstance

    field = factory.SubFactory(CustomFieldFactory)
    document = factory.SubFactory(DocumentFactory)
```

- [ ] **Step 2: Write the failing tests**

Add to the imports of `src/documents/tests/test_file_moves.py`:

```python
from asgiref.sync import async_to_sync
from asgiref.sync import sync_to_async
from django.http import HttpRequest
from django.http import HttpResponse
from django.test import RequestFactory
from rest_framework import status

from documents.models import CustomField
from paperless.middleware import FileMoveMiddleware
from paperless_testing.factories import CustomFieldFactory
from paperless_testing.factories import CustomFieldInstanceFactory
from paperless_testing.factories import StoragePathFactory
```

Under `TYPE_CHECKING` add `from rest_framework.test import APIClient`.

Append:

```python
@pytest.mark.django_db
class TestFileMoveMiddleware:
    def test_sync_mode_flushes_before_returning(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - The middleware wrapping a sync view that renames the document
        WHEN:
            - A request passes through it
        THEN:
            - Nothing moves while the view runs
            - The file is at its final path when the middleware returns
        """

        def view(request: HttpRequest) -> HttpResponse:
            document.title = "renamed"
            document.save()
            assert (paperless_dirs.originals_dir / "original.pdf").is_file()
            return HttpResponse()

        middleware = FileMoveMiddleware(view)
        assert middleware.async_mode is False

        middleware(RequestFactory().get("/"))

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_async_mode_flushes_after_await(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - The middleware wrapping an async view that saves through
              sync_to_async
        WHEN:
            - A request passes through it
        THEN:
            - Nothing moves while the view runs
            - The file is at its final path after the await, so the collector
              survived the context copy into the sync thread
        """

        def rename() -> None:
            document.title = "renamed"
            document.save()

        async def view(request: HttpRequest) -> HttpResponse:
            await sync_to_async(rename)()
            assert (paperless_dirs.originals_dir / "original.pdf").is_file()
            return HttpResponse()

        middleware = FileMoveMiddleware(view)
        assert middleware.async_mode is True

        async_to_sync(middleware)(RequestFactory().get("/"))

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_view_raising_after_save_still_moves(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A view that saves a rename and then raises
        WHEN:
            - A request passes through the middleware
        THEN:
            - The exception propagates
            - The committed rename is still moved
        """

        def view(request: HttpRequest) -> HttpResponse:
            document.title = "renamed"
            document.save()
            raise RuntimeError("view failed")

        with pytest.raises(RuntimeError, match="view failed"):
            FileMoveMiddleware(view)(RequestFactory().get("/"))

        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()


@pytest.mark.django_db
class TestFileMovesThroughApi:
    def test_media_lock_never_taken_inside_a_transaction(
        self,
        admin_client: APIClient,
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A document and a tag
        WHEN:
            - A tag + title PATCH and a note POST are made through the API
        THEN:
            - media.lock is acquired at least once
            - media.lock is never first acquired while a transaction is open,
              which is the lock ordering that let two such requests deadlock
        """
        tag = TagFactory()

        with record_media_lock_acquisitions() as acquisitions:
            response = admin_client.patch(
                f"/api/documents/{document.pk}/",
                {"tags": [tag.pk], "title": "renamed"},
                format="json",
            )
            assert response.status_code == status.HTTP_200_OK
            response = admin_client.post(
                f"/api/documents/{document.pk}/notes/",
                {"note": "a note"},
                format="json",
            )
            assert response.status_code == status.HTTP_200_OK

        assert acquisitions
        assert not any(a.in_user_transaction for a in acquisitions)

    def test_patch_moves_to_final_path(
        self,
        admin_client: APIClient,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A document named after its title
        WHEN:
            - Its title and tags are changed through the API
        THEN:
            - The file is at the final path when the response returns
        """
        response = admin_client.patch(
            f"/api/documents/{document.pk}/",
            {"tags": [TagFactory().pk], "title": "renamed"},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()
        assert Document.objects.get(pk=document.pk).filename == "renamed.pdf"

    def test_trash_restore_keeps_db_and_disk_consistent(
        self,
        admin_client: APIClient,
        document: Document,
    ) -> None:
        """
        GIVEN:
            - A document moved to the trash
        WHEN:
            - It is restored through the trash API
        THEN:
            - Its DB filename points at a file that exists
        """
        admin_client.delete(f"/api/documents/{document.pk}/")

        response = admin_client.post(
            "/api/trash/",
            {"action": "restore", "documents": [document.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        restored = Document.objects.get(pk=document.pk)
        assert restored.source_path.is_file()

    def test_root_storage_path_change_moves_versions(
        self,
        admin_client: APIClient,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A root document with one version, both with files on disk
        WHEN:
            - The root's storage path is changed through the API
        THEN:
            - The root and version files both follow the storage path
        """
        (paperless_dirs.originals_dir / "version.pdf").write_bytes(CONTENT)
        version = DocumentFactory(
            root_document=document,
            title="version",
            filename="version.pdf",
            mime_type="application/pdf",
            checksum=hashlib.sha256(CONTENT).hexdigest(),
        )
        storage_path = StoragePathFactory(path="stored/{{ title }}")

        response = admin_client.patch(
            f"/api/documents/{document.pk}/",
            {"storage_path": storage_path.pk},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        document.refresh_from_db()
        version.refresh_from_db()
        assert document.filename.startswith("stored/")
        assert version.filename.startswith("stored/")
        assert document.source_path.is_file()
        assert version.source_path.is_file()

    def test_custom_field_change_moves_to_final_path(
        self,
        admin_client: APIClient,
        document: Document,
        paperless_dirs: PaperlessDirs,
        settings: Settings,
    ) -> None:
        """
        GIVEN:
            - A filename format that uses a text custom field
            - A document with that field set
        WHEN:
            - The field value is changed through the API
        THEN:
            - The file is at the path for the new value
        """
        settings.FILENAME_FORMAT = (
            "{{ custom_fields|get_cf_value('flavor') }}/{{ title }}"
        )
        field = CustomFieldFactory(
            name="flavor",
            data_type=CustomField.FieldDataType.STRING,
        )
        CustomFieldInstanceFactory(field=field, document=document, value_text="apple")

        response = admin_client.patch(
            f"/api/documents/{document.pk}/",
            {"custom_fields": [{"field": field.pk, "value": "cherry"}]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        document.refresh_from_db()
        assert document.filename == "cherry/original.pdf"
        assert (paperless_dirs.originals_dir / "cherry" / "original.pdf").is_file()
```

Versions generate their names from the root's metadata, so the version's exact filename depends on unique-name collision handling. Assert only the `stored/` prefix and that both files exist, as above.

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_file_moves.py -k "TestFileMoveMiddleware or TestFileMovesThroughApi" -o addopts= -p no:cacheprovider -v`
Expected: collection ERROR, `ImportError: cannot import name 'FileMoveMiddleware'`.

- [ ] **Step 4: Add the async scope**

In `src/documents/file_moves.py` add imports:

```python
from contextlib import asynccontextmanager

from asgiref.sync import sync_to_async
```

and under `TYPE_CHECKING` add `from collections.abc import AsyncIterator`. Append:

```python
@asynccontextmanager
async def adefer_file_moves() -> AsyncIterator[None]:
    """
    Async twin of defer_file_moves().

    The close and flush (including the transaction check, which must run in
    the thread that owns the DB connection) run through sync_to_async so the
    blocking media.lock never runs on the event loop.
    """
    current = _active_collector.get()
    if current is not None and not current.closed:
        yield
        return

    collector = FileMoveCollector()
    token = _active_collector.set(collector)
    try:
        yield
    finally:
        _active_collector.reset(token)
        await sync_to_async(_close_and_flush, thread_sensitive=True)(collector)
```

- [ ] **Step 5: Add the middleware**

In `src/paperless/middleware.py` add imports:

```python
from asgiref.sync import iscoroutinefunction
from asgiref.sync import markcoroutinefunction
```

Append:

```python
class FileMoveMiddleware:
    """
    Open a document file move scope around each request, so every document the
    request changes is moved once, after its writes have committed, before the
    response is returned.

    Supports both sync and async middleware chains.
    """

    sync_capable = True
    async_capable = True

    def __init__(self, get_response) -> None:
        self.get_response = get_response
        self.async_mode = iscoroutinefunction(get_response)
        if self.async_mode:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self.async_mode:
            return self.__acall__(request)

        from documents.file_moves import defer_file_moves

        with defer_file_moves():
            return self.get_response(request)

    async def __acall__(self, request):
        from documents.file_moves import adefer_file_moves

        async with adefer_file_moves():
            return await self.get_response(request)
```

The imports are function-local because `paperless.middleware` is imported while settings load, before Django apps (and `documents.models`) are ready.

- [ ] **Step 6: Register the middleware**

In `src/paperless/settings/__init__.py`:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "paperless.middleware.FileMoveMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
```

(leave the rest of the list unchanged).

- [ ] **Step 7: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider -v
uv run pytest src/documents/tests/test_api_documents.py src/documents/tests/test_api_trash.py src/documents/tests/test_api_custom_fields.py -o addopts= -p no:cacheprovider
uv run pytest src/paperless/tests/test_compression_middleware.py src/paperless/tests/test_auth_middleware.py -o addopts= -p no:cacheprovider
```

Expected: all PASS. If a `test_api_*` file named above does not exist, locate the document, trash and custom field API tests with `rg -l "api/trash/|api/custom_fields/" src/documents/tests` and run those instead.

- [ ] **Step 8: Lint and commit**

```bash
ruff check src/documents/file_moves.py src/paperless/middleware.py src/paperless/settings/__init__.py src/paperless_testing/factories.py src/documents/tests/test_file_moves.py
ruff format src/documents/file_moves.py src/paperless/middleware.py src/paperless/settings/__init__.py src/paperless_testing/factories.py src/documents/tests/test_file_moves.py
git add -A src
git commit -m "Fix: move document files once per request, after its writes commit" -m "A tag PATCH moved files from inside the tags.set() transaction while holding the document row lock. A concurrent save holding media.lock and waiting on that row deadlocked with it, and every later save on the instance queued behind media.lock until the webserver restarted." -m "FileMoveMiddleware opens a file move scope around every request, in sync or async mode, so each changed document is moved once after the view returns and never while a transaction holds row locks."
```

---

### Task 6: Celery task scope and per-document bulk flush

**Files:**

- Modify: `src/paperless/celery.py`
- Modify: `src/documents/tasks.py` (`bulk_update_documents`, around line 324)
- Test: `src/documents/tests/test_file_moves.py`

**Interfaces:**

- Consumes: `defer_file_moves`, `flush_pending_file_moves` (Task 4).
- Produces: `paperless.celery.FileMoveScopedTask(celery.Task)`; `paperless.celery.app` built with `task_cls=FileMoveScopedTask`.

- [ ] **Step 1: Write the failing tests**

Add to the imports of `src/documents/tests/test_file_moves.py`:

```python
from pathlib import Path

from documents.tasks import bulk_update_documents
from paperless.celery import app as celery_app
```

Add at module level (after the fixtures):

```python
@celery_app.task(name="documents.tests.test_file_moves.rename_then_fail")
def rename_then_fail(pk: int, originals_dir: str) -> None:
    """Test-only task: rename the document, check nothing moved yet, then fail."""
    doc = Document.objects.get(pk=pk)
    doc.title = "renamed"
    doc.save()
    assert (Path(originals_dir) / "original.pdf").is_file()
    raise RuntimeError("task failed after saving")
```

Append:

```python
@pytest.mark.django_db
class TestCeleryTaskScope:
    def test_task_class_opens_scope(self) -> None:
        """
        GIVEN:
            - The paperless Celery app
        WHEN:
            - A registered task is inspected
        THEN:
            - It runs through FileMoveScopedTask
        """
        from paperless.celery import FileMoveScopedTask

        assert isinstance(bulk_update_documents, FileMoveScopedTask)

    def test_failing_task_still_moves_committed_change(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A task that renames a document, then raises
        WHEN:
            - The task is applied
        THEN:
            - The task fails with its own error
            - Nothing moved while the task body ran
            - The committed rename is moved when the task ends
        """
        result = rename_then_fail.apply(
            args=[document.pk, str(paperless_dirs.originals_dir)],
        )

        assert result.failed()
        assert isinstance(result.result, RuntimeError)
        assert (paperless_dirs.originals_dir / "renamed.pdf").is_file()

    def test_bulk_update_moves_each_document(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - Two documents whose titles changed in the DB without signals
        WHEN:
            - bulk_update_documents runs for both
        THEN:
            - Each document's file follows its new title
        """
        mocker.patch("documents.search.get_backend")
        (paperless_dirs.originals_dir / "second.pdf").write_bytes(CONTENT)
        second = DocumentFactory(
            title="second",
            filename="second.pdf",
            mime_type="application/pdf",
            checksum=hashlib.sha256(CONTENT).hexdigest(),
        )
        Document.objects.filter(pk=document.pk).update(title="first-renamed")
        Document.objects.filter(pk=second.pk).update(title="second-renamed")

        bulk_update_documents.apply(args=[[document.pk, second.pk]])

        assert (paperless_dirs.originals_dir / "first-renamed.pdf").is_file()
        assert (paperless_dirs.originals_dir / "second-renamed.pdf").is_file()
```

`bulk_update_documents` imports `get_backend` function-locally from `documents.search`, which is why the patch targets `documents.search.get_backend`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_file_moves.py -k TestCeleryTaskScope -o addopts= -p no:cacheprovider -v`
Expected: `test_task_class_opens_scope` FAILS with `ImportError: cannot import name 'FileMoveScopedTask'`. `test_failing_task_still_moves_committed_change` FAILS because the in-task assertion raises `AssertionError` (the save moved immediately), so `result.result` is not a `RuntimeError`. `test_bulk_update_moves_each_document` already passes (moves were immediate before); it guards the per-document flush.

- [ ] **Step 3: Implement the task class**

In `src/paperless/celery.py` change `from celery import Celery` to:

```python
from celery import Celery
from celery import Task
```

Replace `app = Celery("paperless")` with:

```python
class FileMoveScopedTask(Task):
    """
    Run every task inside a document file move scope, so each document a task
    changes is moved once when the task ends, after its writes have committed.
    The scope also flushes when the task raises, for writes that committed
    before the failure.
    """

    def __call__(self, *args, **kwargs):
        # Function-local: this module is imported by paperless/__init__.py
        # before Django apps are loaded.
        from documents.file_moves import defer_file_moves

        with defer_file_moves():
            return super().__call__(*args, **kwargs)


app = Celery("paperless", task_cls=FileMoveScopedTask)
```

- [ ] **Step 4: Flush per document in `bulk_update_documents`**

In `src/documents/tasks.py`, inside `bulk_update_documents`, change the loop to:

```python
    from documents.file_moves import flush_pending_file_moves

    for doc in documents:
        clear_document_caches(doc.pk)
        document_updated.send(
            sender=None,
            document=doc,
            logging_group=uuid.uuid4(),
            skip_ai_index=True,  # bulk path calls update_llm_index once below
        )
        post_save.send(Document, instance=doc, created=False)
        # Move this document's files now rather than at the end of the task,
        # so a long bulk edit makes steady progress.
        flush_pending_file_moves()
```

If `documents.tasks` can import `documents.file_moves` at module level without an import cycle, a module-level import is fine; otherwise keep it function-local as shown.

- [ ] **Step 5: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider -v
uv run pytest src/paperless/tests/test_celery.py src/documents/tests/test_tasks.py src/documents/tests/test_task_signals.py src/documents/tests/test_bulk_edit.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 6: Lint and commit**

```bash
ruff check src/paperless/celery.py src/documents/tasks.py src/documents/tests/test_file_moves.py
ruff format src/paperless/celery.py src/documents/tasks.py src/documents/tests/test_file_moves.py
git add -A src
git commit -m "Fix: move document files once per Celery task" -m "Tasks such as bulk_update_documents moved a document's files once for its manual post_save and again for every save its workflows made, each time taking the global media lock." -m "All tasks now run through FileMoveScopedTask, which opens a file move scope around the task body, including when the task raises. bulk_update_documents flushes after each document so long bulk edits still make steady progress."
```

---

### Task 7: Archiver lock ordering

**Files:**

- Modify: `src/documents/tasks.py` (`update_document_content_maybe_archive_file`, the `with transaction.atomic():` block around line 419 through the inner `with media_lock():` block around line 485)
- Test: `src/documents/tests/test_management.py` (class `TestArchiver`)

**Interfaces:**

- Consumes: `media_lock`, `record_media_lock_acquisitions` (Task 2).
- Produces: nothing new.

- [ ] **Step 1: Write the failing test**

In `src/documents/tests/test_management.py` add `from paperless_testing.locks import record_media_lock_acquisitions` to the imports and add to `TestArchiver` (existing `TestCase` class, so unittest style):

```python
    def test_handle_document_takes_media_lock_outside_transaction(self) -> None:
        """
        GIVEN:
            - A document whose archive version is being generated
        WHEN:
            - update_document_content_maybe_archive_file runs
        THEN:
            - media.lock is acquired
            - media.lock is never first acquired while a transaction holds the
              document row
        """
        doc = self.make_models()
        shutil.copy(sample_file, Path(self.dirs.originals_dir) / f"{doc.id:07}.pdf")

        with record_media_lock_acquisitions() as acquisitions:
            update_document_content_maybe_archive_file(doc.pk)

        self.assertTrue(acquisitions)
        self.assertFalse(any(a.in_user_transaction for a in acquisitions))
        doc.refresh_from_db()
        self.assertIsFile(doc.archive_path)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest src/documents/tests/test_management.py -k test_handle_document_takes_media_lock_outside_transaction -o addopts= -p no:cacheprovider -v`
Expected: FAIL, `any(...)` is True (the lock is first taken inside `transaction.atomic()`).

- [ ] **Step 3: Reorder the lock**

In `update_document_content_maybe_archive_file`:

1. Change `with transaction.atomic():` to:

```python
            # media.lock first, then the transaction: never wait on media.lock
            # while this transaction holds the document row. Also keeps the
            # unique archive filename generation under the lock.
            with media_lock(), transaction.atomic():
                # Loaded before the (long) parse; read current metadata now
                # that the lock is held, for the archive filename.
                document.refresh_from_db()
```

2. At the end of that block, replace

```python
                with media_lock():
                    if parser.get_archive_path():
                        create_source_path_directory(document.archive_path)
                        shutil.move(parser.get_archive_path(), document.archive_path)
                    shutil.move(thumbnail, document.thumbnail_path)
```

with the same statements without the inner `with`, dedented one level so they remain the last statements inside the combined `with` block:

```python
                if parser.get_archive_path():
                    create_source_path_directory(document.archive_path)
                    shutil.move(parser.get_archive_path(), document.archive_path)
                shutil.move(thumbnail, document.thumbnail_path)
```

The moves stay inside the transaction, so a failed move still rolls back the DB update as before.

- [ ] **Step 4: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_management.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_tasks.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 5: Lint and commit**

```bash
ruff check src/documents/tasks.py src/documents/tests/test_management.py
ruff format src/documents/tasks.py src/documents/tests/test_management.py
git add -A src
git commit -m "Fix: take media.lock before the archiver's transaction" -m "The archiver updated the document row inside a transaction and then waited on media.lock. A concurrent file move holding media.lock and updating the same row could deadlock with it, and the unique archive filename was generated outside the lock from an instance loaded before the parse." -m "The archiver now acquires media.lock before opening its transaction, refreshes the document under the lock, and moves the archive and thumbnail inside that block, so it never waits on media.lock while holding the row."
```

---

### Task 8: Consumer takes media.lock first

**Files:**

- Modify: `src/documents/consumer.py` (the `with transaction.atomic():` around line 608, the comment above `document.save(write_file_paths=True)` around line 762)
- Test: `src/documents/tests/test_consumer.py` (class `TestConsumer`)

**Interfaces:**

- Consumes: `media_lock`, `record_media_lock_acquisitions` (Task 2), `defer_file_moves` (Task 4).
- Produces: nothing new.

- [ ] **Step 1: Write the failing tests**

In `src/documents/tests/test_consumer.py` add `from paperless_testing.locks import record_media_lock_acquisitions` to the imports. Add to `TestConsumer` (existing `TestCase` class, unittest style):

```python
@mock.patch("documents.consumer.load_classifier")
def test_consume_takes_media_lock_outside_transaction(self, m) -> None:
    """
    GIVEN:
        - A new document to consume
    WHEN:
        - It is consumed
    THEN:
        - media.lock is acquired
        - media.lock is never first acquired inside a transaction
        - The document's file is in place
    """
    m.return_value = MagicMock()

    with record_media_lock_acquisitions() as acquisitions:
        with self.get_consumer(self.get_test_file()) as consumer:
            consumer.run()

    self.assertTrue(acquisitions)
    self.assertFalse(any(a.in_user_transaction for a in acquisitions))
    document = Document.objects.first()
    assert document is not None
    self.assertIsFile(document.source_path)


@mock.patch("documents.consumer.load_classifier")
def test_consume_version_takes_media_lock_outside_transaction(self, m) -> None:
    """
    GIVEN:
        - An existing root document
    WHEN:
        - A new version of it is consumed (the root row is locked with
          select_for_update inside the consumer's transaction)
    THEN:
        - media.lock is never first acquired inside a transaction
        - The root's modified is bumped
    """
    m.return_value = MagicMock()

    with self.get_consumer(self.get_test_file()) as consumer:
        consumer.run()
    root_doc = Document.objects.first()
    assert root_doc is not None
    original_modified = timezone.now() - datetime.timedelta(days=1)
    Document.objects.filter(pk=root_doc.pk).update(modified=original_modified)

    version_file = self.get_test_file2()
    status = FakeProgressManager(version_file.name, None)
    overrides = DocumentMetadataOverrides(version_label="v2")
    doc = ConsumableDocument(
        DocumentSource.ApiUpload,
        original_file=version_file,
        root_document_id=root_doc.pk,
    )
    preflight = ConsumerPreflightPlugin(
        doc,
        overrides,
        status,  # type: ignore[arg-type]
        self.dirs.scratch_dir,
        "task-id",
    )
    preflight.setup()
    preflight.run()
    consumer = ConsumerPlugin(
        doc,
        overrides,
        status,  # type: ignore[arg-type]
        self.dirs.scratch_dir,
        "task-id",
    )
    consumer.setup()

    try:
        with record_media_lock_acquisitions() as acquisitions:
            consumer.run()
    finally:
        consumer.cleanup()

    self.assertTrue(acquisitions)
    self.assertFalse(any(a.in_user_transaction for a in acquisitions))
    root_doc.refresh_from_db()
    self.assertGreater(root_doc.modified, original_modified)
```

Find an existing consumption-workflow test with an email action in `src/documents/tests/test_workflows.py` (search `WorkflowActionType.EMAIL` together with `DOCUMENT_ADDED` or `CONSUMPTION`). If one exists that runs the consumer, it already covers Review Focus item 5 once Step 3 lands: it must still pass without hanging. If none exists, add this to `TestConsumer`:

```python
    @mock.patch("documents.consumer.load_classifier")
    @mock.patch("documents.mail.EmailMessage.send", return_value=1)
    def test_consumption_workflow_email_runs_under_held_lock(self, send, m) -> None:
        """
        GIVEN:
            - A document added workflow with an email action
        WHEN:
            - A document is consumed (the consumer holds media.lock while
              workflows run)
        THEN:
            - The email action re-enters media.lock and sends without blocking
        """
        m.return_value = MagicMock()
        trigger = WorkflowTrigger.objects.create(
            type=WorkflowTrigger.WorkflowTriggerType.DOCUMENT_ADDED,
        )
        email = WorkflowActionEmail.objects.create(
            subject="added",
            body="body",
            to="someone@example.com",
            include_document=True,
        )
        action = WorkflowAction.objects.create(
            type=WorkflowAction.WorkflowActionType.EMAIL,
            email=email,
        )
        workflow = Workflow.objects.create(name="email on add")
        workflow.triggers.add(trigger)
        workflow.actions.add(action)

        with self.get_consumer(self.get_test_file()) as consumer:
            consumer.run()

        send.assert_called_once()
```

Import `Workflow`, `WorkflowAction`, `WorkflowActionEmail`, `WorkflowTrigger` from `documents.models` if missing. If the email action requires settings (for example `EMAIL_ENABLED`), copy the decorators used by the existing email action tests in `test_workflows.py`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest src/documents/tests/test_consumer.py -k "takes_media_lock_outside_transaction or email_runs_under_held_lock" -o addopts= -p no:cacheprovider -v`
Expected: both `takes_media_lock_outside_transaction` tests FAIL on `assertFalse(any(...))` (the placement lock is first taken inside `transaction.atomic()`). The email test passes (no lock is held around workflows yet); it must still pass after Step 3.

- [ ] **Step 3: Take the lock first and open the consumer's own scope**

In `src/documents/consumer.py` add `from documents.file_moves import defer_file_moves` to the imports. Replace:

```python
                try:
                    with transaction.atomic():
```

with:

```python
                try:
                    # File moves requested by saves in here run once, after
                    # commit and after media.lock is released (in production
                    # this nests under the consume task's scope). media.lock is
                    # taken before the transaction: the version path locks the
                    # root row with select_for_update, and workflows (email
                    # actions) and file placement below take media.lock again,
                    # re-entering instead of waiting while rows are locked.
                    with defer_file_moves(), media_lock(), transaction.atomic():
```

Leave the inner `with media_lock():` around file placement in place (it now re-enters). Replace the comment above `document.save(write_file_paths=True)`:

```python
                        # Don't save with the lock active. Saving will cause the file
                        # renaming logic to acquire the lock as well.
                        # This triggers things like file renaming
```

with:

```python
                        # Any filename follow-up from this save is deferred by
                        # the scope above until after commit.
```

- [ ] **Step 4: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_consumer.py src/documents/tests/test_consumer_archive.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_workflows.py src/documents/tests/test_double_sided.py src/documents/tests/test_barcodes.py -o addopts= -p no:cacheprovider
```

Expected: all PASS, including `test_consume_version_creates_new_version` (root `modified` still bumped). If a listed file does not exist, skip it. If any test hangs, a code path inside the consumer's transaction is creating a `FileLock(settings.MEDIA_LOCK)` that bypasses `media_lock()`: find it with `rg -n "MEDIA_LOCK" src` and convert it.

- [ ] **Step 5: Lint and commit**

```bash
ruff check src/documents/consumer.py src/documents/tests/test_consumer.py
ruff format src/documents/consumer.py src/documents/tests/test_consumer.py
git add -A src
git commit -m "Fix: take media.lock before the consumer's storage transaction" -m "Consuming a new version locked the root document row with select_for_update and then waited on media.lock to place the file, the same lock ordering that let concurrent saves deadlock. On MariaDB even the version row's foreign key check holds a shared lock on the root." -m "The consumer's storage phase now takes media.lock before opening its transaction and runs inside its own file move scope. File placement and workflow email actions inside the transaction re-enter the lock instead of waiting, and filename follow-ups run once after commit."
```

---

### Task 9: `empty_trash` takes media.lock first

**Files:**

- Modify: `src/documents/tasks.py` (`empty_trash`, around line 533)
- Test: `src/documents/tests/test_file_moves.py`

**Interfaces:**

- Consumes: `media_lock`, `record_media_lock_acquisitions` (Task 2).
- Produces: nothing new.

- [ ] **Step 1: Write the failing test**

Add to the imports of `src/documents/tests/test_file_moves.py`: `from documents.tasks import empty_trash`. Append:

```python
@pytest.mark.django_db
class TestEmptyTrashLockOrdering:
    def test_hard_delete_takes_media_lock_outside_transaction(
        self,
        document: Document,
        paperless_dirs: PaperlessDirs,
    ) -> None:
        """
        GIVEN:
            - A trashed document with its file on disk
        WHEN:
            - The trash is emptied for it
        THEN:
            - media.lock is never first acquired inside a transaction
            - The document row and its file are gone
        """
        document.delete()

        with record_media_lock_acquisitions() as acquisitions:
            empty_trash([document.pk])

        assert acquisitions
        assert not any(a.in_user_transaction for a in acquisitions)
        assert not Document.global_objects.filter(pk=document.pk).exists()
        assert not (paperless_dirs.originals_dir / "original.pdf").exists()
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest src/documents/tests/test_file_moves.py -k TestEmptyTrashLockOrdering -o addopts= -p no:cacheprovider -v`
Expected: FAIL, `any(...)` is True (`cleanup_document_deletion` takes the lock from `post_delete` inside Django's delete transaction).

- [ ] **Step 3: Take the lock around the delete**

In `src/documents/tasks.py`, in `empty_trash`, change:

```python
        documents.delete()  # this is effectively a hard delete
```

to:

```python
        # media.lock before Django's delete transaction: post_delete runs
        # cleanup_document_deletion inside it while the rows are locked, and
        # that handler re-enters the lock instead of waiting.
        with media_lock():
            documents.delete()  # this is effectively a hard delete
```

`media_lock` is already imported in `tasks.py` from Task 2.

- [ ] **Step 4: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_file_moves.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_api_trash.py src/documents/tests/test_file_handling.py src/documents/tests/test_tasks.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 5: Lint and commit**

```bash
ruff check src/documents/tasks.py src/documents/tests/test_file_moves.py
ruff format src/documents/tasks.py src/documents/tests/test_file_moves.py
git add -A src
git commit -m "Fix: take media.lock before emptying the trash" -m "Emptying the trash deleted documents inside Django's delete transaction, and the post_delete file cleanup waited on media.lock while the deleted rows were locked. A concurrent file move holding media.lock and updating one of those rows could deadlock with it." -m "empty_trash now holds media.lock around the delete, so the cleanup handler re-enters the lock instead of waiting while rows are locked."
```

---

### Task 10: Management commands

**Files:**

- Modify: `src/documents/management/commands/document_renamer.py`
- Modify: `src/documents/management/commands/document_retagger.py` (loop body around lines 271-334)
- Test: `src/documents/tests/test_management.py` (class `TestRenamer`), `src/documents/tests/test_management_retagger.py`

**Interfaces:**

- Consumes: `move_files_for_document` (Task 3), `defer_file_moves`, `_active_collector` (Task 4).
- Produces: nothing new.

- [ ] **Step 1: Write the failing tests**

In `src/documents/tests/test_management.py` add `from documents.file_moves import move_files_for_document` to the imports, and add to `TestRenamer` (unittest style):

```python
    @override_settings(FILENAME_FORMAT="")
    def test_rename_moves_each_document_by_direct_call(self) -> None:
        """
        GIVEN:
            - Two documents whose filename format changed
        WHEN:
            - document_renamer runs
        THEN:
            - Each document is moved by a direct call, one per document,
              not by a fake post_save signal
            - Both files are at their new paths
        """
        docs = []
        for title in ("first", "second"):
            doc = Document.objects.create(title=title, mime_type="image/jpeg")
            doc.filename = generate_filename(doc)
            doc.save(write_file_paths=True)
            Path(doc.source_path).touch()
            docs.append(doc)

        with (
            override_settings(FILENAME_FORMAT="{title}"),
            mock.patch(
                "documents.management.commands.document_renamer.move_files_for_document",
                wraps=move_files_for_document,
            ) as mover,
        ):
            call_command("document_renamer", skip_checks=True)

        self.assertCountEqual(
            [c.args[0] for c in mover.call_args_list],
            [d.pk for d in docs],
        )
        for doc in docs:
            doc.refresh_from_db()
            self.assertIsFile(doc.source_path)
```

In `src/documents/tests/test_management_retagger.py` add:

```python
@pytest.mark.management
@pytest.mark.django_db
class TestRetaggerFileMoves:
    def test_each_document_is_processed_in_its_own_scope(
        self,
        paperless_dirs: PaperlessDirs,
        settings: Settings,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - Two documents and a filename format using the correspondent
            - A classifier suggestion assigning a correspondent to each
        WHEN:
            - document_retagger runs with --correspondent
        THEN:
            - Each document is processed inside an open file move scope
            - When the second document is processed, the first one's file has
              already moved
            - Both files end at their final paths
        """
        settings.FILENAME_FORMAT = "{correspondent}/{title}"
        (paperless_dirs.originals_dir / "none").mkdir(exist_ok=True)
        for title in ("first", "second"):
            (paperless_dirs.originals_dir / "none" / f"{title}.pdf").write_bytes(b"x")
            DocumentFactory(
                title=title,
                filename=f"none/{title}.pdf",
                mime_type="application/pdf",
            )
        correspondent = CorrespondentFactory(name="acme")
        processed: list[Document] = []
        scope_open: list[bool] = []
        seen_first_moved: list[bool] = []

        def fake_set_correspondent(sender, document, **kwargs):
            scope_open.append(_active_collector.get() is not None)
            # Order-agnostic: on the second call, check the first one's file.
            if processed:
                first = processed[0]
                seen_first_moved.append(
                    (
                        paperless_dirs.originals_dir / "acme" / f"{first.title}.pdf"
                    ).is_file(),
                )
            processed.append(document)
            document.correspondent = correspondent
            document.save(update_fields=("correspondent",))
            return correspondent

        mocker.patch(
            "documents.management.commands.document_retagger.load_classifier",
        )
        mocker.patch(
            "documents.management.commands.document_retagger.set_correspondent",
            side_effect=fake_set_correspondent,
        )

        call_command("document_retagger", "--correspondent", skip_checks=True)

        assert scope_open == [True, True]
        assert seen_first_moved == [True]
        for title in ("first", "second"):
            assert (paperless_dirs.originals_dir / "acme" / f"{title}.pdf").is_file()
```

Add any missing imports to that file: `from documents.file_moves import _active_collector`, `Document`, `CorrespondentFactory`, `DocumentFactory`, and under `TYPE_CHECKING`: `MockerFixture`, `Settings`, `PaperlessDirs`.

- [ ] **Step 2: Run the tests to verify they fail**

```
uv run pytest src/documents/tests/test_management.py -k test_rename_moves_each_document_by_direct_call -o addopts= -p no:cacheprovider -v
uv run pytest src/documents/tests/test_management_retagger.py -k TestRetaggerFileMoves -o addopts= -p no:cacheprovider -v
```

Expected: the renamer test FAILS with `AttributeError` (the command has no `move_files_for_document`). The retagger test FAILS on `scope_open == [True, True]` (no scope is open yet).

- [ ] **Step 3: Update the commands**

`src/documents/management/commands/document_renamer.py`:

```python
from documents.file_moves import move_files_for_document
from documents.management.commands.base import PaperlessCommand
from documents.models import Document


class Command(PaperlessCommand):
    help = "Rename all documents"

    supports_progress_bar = True
    supports_multiprocessing = False

    def handle(self, *args, **options):
        for document in self.track(
            Document.objects.only("pk"),
            description="Renaming...",
        ):
            move_files_for_document(document.pk)
```

`src/documents/management/commands/document_retagger.py`: add `from documents.file_moves import defer_file_moves` to the imports, and wrap the loop body of `for document in self.track_with_stats(...)`, from `suggestion = DocumentSuggestion(document=document)` through `stats.documents_processed += 1`, in a scope. The resulting loop body is:

```python
                # One file move per document, after all of its assignments.
                with defer_file_moves():
                    suggestion = DocumentSuggestion(document=document)

                    if do_correspondent:
                        # ... existing set_correspondent block, indented one level
                    if do_document_type:
                        # ... existing set_document_type block, indented one level
                    if do_tags:
                        # ... existing set_tags block, indented one level
                    if do_storage_path:
                        # ... existing set_storage_path block, indented one level

                    stats.documents_processed += 1

                if suggest:
                    suggestions.append(suggestion)
```

The `# ...` lines stand for the existing statements in each `if` block, unchanged apart from one extra level of indentation.

- [ ] **Step 4: Run the tests to verify they pass**

```
uv run pytest src/documents/tests/test_management.py src/documents/tests/test_management_retagger.py -o addopts= -p no:cacheprovider
```

Expected: all PASS.

- [ ] **Step 5: Lint and commit**

```bash
ruff check src/documents/management/commands src/documents/tests/test_management.py src/documents/tests/test_management_retagger.py
ruff format src/documents/management/commands src/documents/tests/test_management.py src/documents/tests/test_management_retagger.py
git add -A src
git commit -m "Fix: rename and retag documents one file move at a time" -m "document_renamer sent a fake post_save per document to trigger the move, and document_retagger moved a document once for each field it assigned." -m "The renamer calls move_files_for_document directly for each document, so progress reflects real work. The retagger opens a file move scope per document, so each document is moved once after all of its assignments."
```

---

### Task 11: Final regression pass

**Files:** none new.

- [ ] **Step 1: Run the regression suites**

```
uv run pytest src/documents/tests/test_file_moves.py src/documents/tests/test_media_lock.py src/documents/tests/test_models.py src/documents/tests/test_file_handling.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_consumer.py src/documents/tests/test_consumer_archive.py src/documents/tests/test_workflows.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_bulk_edit.py src/documents/tests/test_tasks.py src/documents/tests/test_task_signals.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_management.py src/documents/tests/test_management_retagger.py src/documents/tests/test_management_importer.py src/documents/tests/test_management_exporter.py -o addopts= -p no:cacheprovider
uv run pytest src/documents/tests/test_api_documents.py src/documents/tests/test_api_trash.py src/documents/tests/test_api_bulk_edit.py src/documents/tests/test_api_custom_fields.py -o addopts= -p no:cacheprovider
uv run pytest src/paperless/tests src/paperless_mail/tests/test_mail.py src/paperless_ai/tests/test_ai_classifier.py src/paperless_ai/tests/test_embedding.py -o addopts= -p no:cacheprovider
uv run pytest src/paperless_ai/tests/test_lazy_imports.py -o addopts= -p no:cacheprovider
```

Expected: all PASS. Fix any failure in the code owned by the relevant task, re-run, and commit the fix as a new commit (do not amend).

- [ ] **Step 2: Lint the whole change**

```bash
ruff check src
ruff format --check src
rg -n "FileLock\(settings\.MEDIA_LOCK" src
```

Expected: no lint errors, and no direct `FileLock(settings.MEDIA_LOCK)` construction left.
