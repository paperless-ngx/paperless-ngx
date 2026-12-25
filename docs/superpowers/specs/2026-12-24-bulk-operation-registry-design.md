# Bulk operation registry

**Date:** 2026-12-24
**Status:** Design, not implemented. No implementation plan yet.
**Checked against:** `dev` at `a33bc003d`. Line numbers drift, so this document names functions instead.

Replaces the 2026-06-16 registry spec and plan (one class per operation) and the untracked `IDEA_bulk_operation_registry.md` from November (one descriptor row per operation). The November shape won. See [What was kept from each](#what-was-kept-from-each).

## Problem

Bulk operations now all run through one Celery task (#14711, #14773), but the facts about a single operation are still spread over four files.

| Fact                                                                 | Where it lives on `dev`                                                                                                                      |
| -------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Can it be queued                                                     | `QUEUED_OPERATIONS` in `bulk_operations.py`                                                                                                  |
| Which field is audited                                               | `MODIFIED_FIELDS` and `LEGACY_MODIFIED_FIELDS` in `bulk_operations.py`                                                                       |
| Is it atomic with its audit entries, and does it report affected ids | implied by `operation in MODIFIED_FIELDS`, which picks one of two executor bodies                                                            |
| Does it take `user` / `trigger_source`                               | `USER_OPERATIONS` and `TRIGGER_SOURCE_OPERATIONS`, applied once in `queue_bulk_operation` (`views.py`) and again in `execute_bulk_operation` |
| Ownership / add / delete permission                                  | three `method in [bulk_edit.x, ...]` conditions in `has_document_operation_permissions` (`permissions.py`)                                   |
| Extra global permission                                              | `if operation == "run_workflow"` in the executor, and again in the serializer                                                                |
| Supports `all=true`, single document only                            | `BulkEditSerializer.validate`                                                                                                                |
| Name to function                                                     | the `elif` chain in `BulkEditSerializer.validate_method`, `getattr(bulk_edit, operation)` in the executor, `method.__name__` in the view     |

Forgetting one of these fails quietly. An operation missing from the ownership list simply does not check ownership.

## Goals

- One row per operation holds the facts above, and every consumer reads the row.
- Permission rules sit next to the operation they apply to, and can be read as a table.
- One executor body and one place that injects `user` and `trigger_source`.

## Non-goals

- Changing any permission outcome, accepted method, parameter, default, error message or response. The one exception is noted under Executor.
- Changing the functions in `bulk_edit.py` in the first phase.
- Moving parameter validation out of the serializers. See Decisions.
- Third-party registration of operations.
- Database-specific behavior of any kind.

## Approaches

1. **One class per operation** (June). Each class owns a parameter serializer, a `required_permissions()` method and an `execute()` wrapper. Everything is in one place, but it is a lot of code for what is mostly data, and it rewrites every validator along with the permission rules.
2. **One descriptor row per operation** (November). A frozen dataclass, with a flag for the permissions it requires and small named predicates for the ones that depend on parameters. Validation stays where it is. **Chosen**: it removes the scattered sets and lists with much less churn, and the permission rules read as a table.
3. **Leave it alone.** The sets now sit together in `bulk_operations.py`, which is better than June. The permission lists, the duplicated injection and the two executor bodies remain, and `run_zone_ocr` has since had to be added to several of them.

## Decisions

1. **The registry is a new module, `src/documents/bulk_registry.py`.** It imports nothing from `documents` at runtime, only under `TYPE_CHECKING`. `permissions.py`, `bulk_operations.py`, `serialisers.py` and `views.py` all need it, and `bulk_operations.py` already imports `permissions.py`, so putting it in `bulk_operations.py` would create an import cycle.
2. **The descriptor stores a name, not a function.** The function is resolved with `getattr(bulk_edit, op.name)` at call time. Many existing tests patch `bulk_edit.<fn>`, and a reference captured at import time would bypass those patches.
3. **The task payload is unchanged in phase 1.** It carries the operation name as a plain string (`op.name.value`), not the enum member or the descriptor, so the message does not depend on the registry's classes.
4. **Parameter validation stays in the serializers.** The June spec moved it into 16 per-operation serializers. Since then the validators have changed considerably, and the dedicated endpoints already have their own serializers. The eight legacy methods on `bulk_edit` are marked for removal with API v9, so porting their validators would be work on code that is due to be deleted.
5. **The `method` `ChoiceField` keeps its explicit list.** The registry has 19 operations and the generic endpoint accepts 17. `merge_as_versions` and `run_zone_ocr` are only reachable through their own endpoints and must stay that way. With an explicit list, forgetting to add an operation makes it unreachable, which is the safe way to fail. It also keeps the OpenAPI enum and its order identical.
6. **Object-level checks are not modelled.** `run_zone_ocr` checks `view_ocrtemplate` on the chosen template. That needs a database lookup and applies to one operation, so it stays as an explicit check in the executor.

7. **Enums where a mistake matters, plain bools elsewhere.** The typing baselines are out of date, so a wrong `Literal` or string can go unnoticed, while a misspelled enum member fails when the code runs. Operation names are a `StrEnum` and permission requirements are a `Flag`. `audit_field` is only a `Literal`, since it is written once per row. `needs_user`, `needs_trigger_source`, `metadata_edit` and `supports_all` are independent yes/no facts, so they stay bools.

## Design

### Descriptor

```python
from collections.abc import Callable
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Flag
from enum import StrEnum
from enum import auto
from typing import TYPE_CHECKING
from typing import Any
from typing import Literal

if TYPE_CHECKING:
    from django.contrib.auth.models import User

    from documents.models import PaperlessTask

Params = Mapping[str, Any]
Predicate = Callable[[Params], bool]
AuditField = Literal[
    "correspondent",
    "document_type",
    "storage_path",
    "tags",
    "custom_fields",
    "deleted_at",
    "checksum",
]


class BulkOperationName(StrEnum):
    """Each value is also the name of the function in documents.bulk_edit."""

    SET_CORRESPONDENT = "set_correspondent"
    SET_DOCUMENT_TYPE = "set_document_type"
    SET_STORAGE_PATH = "set_storage_path"
    ADD_TAG = "add_tag"
    REMOVE_TAG = "remove_tag"
    MODIFY_TAGS = "modify_tags"
    MODIFY_CUSTOM_FIELDS = "modify_custom_fields"
    SET_PERMISSIONS = "set_permissions"
    DELETE = "delete"
    REPROCESS = "reprocess"
    RUN_WORKFLOW = "run_workflow"
    RUN_ZONE_OCR = "run_zone_ocr"
    MERGE_AS_VERSIONS = "merge_as_versions"
    ROTATE = "rotate"
    MERGE = "merge"
    SPLIT = "split"
    DELETE_PAGES = "delete_pages"
    EDIT_PDF = "edit_pdf"
    REMOVE_PASSWORD = "remove_password"


class Requires(Flag):
    """What a caller needs on top of change_document, which is always required."""

    NONE = 0
    OWNER = auto()  # must own every root document, or it has no owner
    ADD = auto()
    DELETE = auto()
    VIEW_WORKFLOW = auto()


# OWNER is absent because it is checked against the documents
REQUIRED_PERMISSIONS: dict[Requires, str] = {
    Requires.ADD: "documents.add_document",
    Requires.DELETE: "documents.delete_document",
    Requires.VIEW_WORKFLOW: "documents.view_workflow",
}


def deleting_originals(p: Params) -> bool:
    return bool(p.get("delete_originals"))


def creating_document(p: Params) -> bool:
    return not p.get("update_document")


def replacing_original(p: Params) -> bool:
    return bool(p.get("delete_original")) and not p.get("update_document")


@dataclass(frozen=True, slots=True, kw_only=True)
class BulkOperation:
    name: BulkOperationName

    # Execution
    audit_field: AuditField | None = None  # None writes no audit entry
    # Runs in one transaction with its audit entries and reports the documents
    # it changed, which are then updated after commit
    metadata_edit: bool = False
    needs_user: bool = False
    needs_trigger_source: bool = False

    # Permissions
    requires: Requires = Requires.NONE
    requires_if: tuple[tuple[Predicate, Requires], ...] = ()

    # Limits applied by the generic bulk_edit endpoint
    supports_all: bool = True
    single_document_label: str | None = None  # set when only one document is allowed

    def requirements(self, parameters: Params) -> Requires:
        result = self.requires
        for applies, extra in self.requires_if:
            if applies(parameters):
                result |= extra
        return result

    def call_kwargs(
        self,
        parameters: Params,
        *,
        user: "User",
        trigger_source: "PaperlessTask.TriggerSource",
    ) -> dict[str, Any]:
        kwargs = dict(parameters)
        if self.needs_user:
            kwargs["user"] = user
        if self.needs_trigger_source:
            kwargs["trigger_source"] = trigger_source
        return kwargs
```

`metadata_edit` replaces November's separate `atomic` and `reports_affected` flags. They were set together on every row, so one flag says the same thing without allowing a combination nobody has designed.

Unconditional requirements are plain data in `requires`. Only those that depend on the parameters need a function, in `requires_if`, and they can only add requirements, never remove one.

### Table

```python
def _metadata(
    name: BulkOperationName,
    audit_field: AuditField | None,
    *,
    requires: Requires = Requires.NONE,
) -> BulkOperation:
    return BulkOperation(
        name=name,
        audit_field=audit_field,
        metadata_edit=True,
        requires=requires,
    )


def _pdf(
    name: BulkOperationName,
    *,
    requires: Requires,
    requires_if: tuple[tuple[Predicate, Requires], ...] = (),
    supports_all: bool = True,
    single_document_label: str | None = None,
) -> BulkOperation:
    return BulkOperation(
        name=name,
        needs_user=True,
        needs_trigger_source=True,
        requires=requires,
        requires_if=requires_if,
        supports_all=supports_all,
        single_document_label=single_document_label,
    )


OPERATIONS: dict[BulkOperationName, BulkOperation] = {
    op.name: op
    for op in (
        _metadata(BulkOperationName.SET_CORRESPONDENT, "correspondent"),
        _metadata(BulkOperationName.SET_DOCUMENT_TYPE, "document_type"),
        _metadata(BulkOperationName.SET_STORAGE_PATH, "storage_path"),
        _metadata(BulkOperationName.ADD_TAG, "tags"),
        _metadata(BulkOperationName.REMOVE_TAG, "tags"),
        _metadata(BulkOperationName.MODIFY_TAGS, "tags"),
        _metadata(BulkOperationName.MODIFY_CUSTOM_FIELDS, "custom_fields"),
        _metadata(BulkOperationName.SET_PERMISSIONS, None, requires=Requires.OWNER),
        BulkOperation(
            name=BulkOperationName.DELETE,
            audit_field="deleted_at",
            requires=Requires.OWNER | Requires.DELETE,
        ),
        BulkOperation(name=BulkOperationName.REPROCESS, audit_field="checksum"),
        BulkOperation(
            name=BulkOperationName.RUN_WORKFLOW,
            requires=Requires.OWNER | Requires.VIEW_WORKFLOW,
        ),
        # Queues no consume tasks, so takes no trigger_source
        BulkOperation(name=BulkOperationName.RUN_ZONE_OCR, needs_user=True),
        # Sources stop being documents of their own, hence DELETE.
        # Queues no consume tasks, so takes no trigger_source
        BulkOperation(
            name=BulkOperationName.MERGE_AS_VERSIONS,
            needs_user=True,
            requires=Requires.OWNER | Requires.DELETE,
        ),
        _pdf(BulkOperationName.ROTATE, requires=Requires.OWNER),
        _pdf(
            BulkOperationName.MERGE,
            requires=Requires.ADD,
            requires_if=((deleting_originals, Requires.OWNER | Requires.DELETE),),
            supports_all=False,
        ),
        _pdf(
            BulkOperationName.SPLIT,
            requires=Requires.ADD,
            requires_if=((deleting_originals, Requires.OWNER | Requires.DELETE),),
            supports_all=False,
            single_document_label="Split",
        ),
        _pdf(
            BulkOperationName.DELETE_PAGES,
            requires=Requires.OWNER,
            supports_all=False,
            single_document_label="Delete pages",
        ),
        _pdf(
            BulkOperationName.EDIT_PDF,
            requires=Requires.OWNER,
            requires_if=(
                (creating_document, Requires.ADD),
                (replacing_original, Requires.DELETE),
            ),
            supports_all=False,
            single_document_label="Edit PDF",
        ),
        _pdf(
            BulkOperationName.REMOVE_PASSWORD,
            requires=Requires.OWNER,
            requires_if=(
                (creating_document, Requires.ADD),
                (replacing_original, Requires.DELETE),
            ),
            supports_all=False,
        ),
    )
}
```

Two parameter names are easy to mix up: `merge` and `split` use `delete_originals`, while `edit_pdf` and `remove_password` use `delete_original`. The enums do not catch a mix-up inside a predicate, so the permission matrix test has to.

### Permissions

`has_document_operation_permissions` takes `operation: BulkOperation` instead of the untyped `method`. The inactive user, superuser, root document and `change_document` handling is untouched. The three conditions become:

```python
if not has_perms:
    return False
requirements = operation.requirements(parameters)
if Requires.OWNER in requirements and not user_is_owner_of_all_documents:
    return False
return user.has_perms(
    [
        permission
        for requirement, permission in REQUIRED_PERMISSIONS.items()
        if requirement in requirements
    ],
)
```

The local `from documents import bulk_edit` import goes away.

### Serializer

- `validate_method` returns `OPERATIONS[BulkOperationName(method)]`. The `ChoiceField` has already rejected unknown names. The `redo_ocr` branch is unreachable today for the same reason, and is dropped.
- `validate()` uses `op.supports_all` and `op.single_document_label`, keeping the current messages: `This method does not support all=true.` and `<label> method only supports one document`.
- The single document check must still run before the validators that read `attrs["documents"][0]`.
- The dispatch to the `_validate_parameters_*` helpers stays, comparing `op.name` with `BulkOperationName` members instead of function identity.
- The `ChoiceField` lists the 17 accepted names explicitly. Passing the whole enum would expose `merge_as_versions` and `run_zone_ocr`.
- `run_workflow` keeps its own `view_workflow` check in the serializer, because that produces the specific 403 message the API returns today.

### Views

- `queue_bulk_operation`, `_queue_bulk_operation` and `_execute_document_action` take a `BulkOperation` instead of a function.
- `queue_bulk_operation` binds against `op.call_kwargs(...)`, and puts `op.name.value` and the original `parameters` in the payload. It still rejects `update_callback` in the parameters until phase 2 removes the callback.
- The callers to convert are `BulkEditView`, the eight views that call `_execute_document_action` (rotate, merge, merge as versions, delete, reprocess, zone OCR, edit PDF, remove password), and the single-document `run_zone_ocr` action on the document viewset, which calls `queue_bulk_operation` directly.

### Executor

```python
try:
    op = OPERATIONS[BulkOperationName(operation)]
except (KeyError, ValueError) as e:
    raise ValueError(f"Unsupported bulk operation: {operation}") from e
user = User.objects.get(pk=user_id)
# permission check, then the run_zone_ocr template check

audit_field = op.audit_field if settings.AUDIT_LOG_ENABLED else None
affected_ids: list[int] = []
kwargs = op.call_kwargs(parameters, user=user, trigger_source=trigger_source)
if op.metadata_edit:
    kwargs["update_callback"] = affected_ids.extend

with (
    set_actor(user) if settings.AUDIT_LOG_ENABLED else nullcontext(),
    transaction.atomic() if op.metadata_edit else nullcontext(),
):
    old_values = snapshot_field(document_ids, audit_field) if audit_field else {}
    getattr(bulk_edit, op.name)(document_ids, **kwargs)
    if audit_field:
        _write_audit_entries(op, user, document_ids, audit_field, old_values)
if affected_ids:
    bulk_update_documents(list(dict.fromkeys(affected_ids)))
```

- `_write_audit_entries` is the one copy of the `LogEntry` loop that exists twice today.
- `set_actor` must stay behind `AUDIT_LOG_ENABLED`. Existing tests assert this, and the November sketch had lost it.
- The operations that are not metadata edits must not be wrapped in a transaction. They queue consume tasks and move files.
- The executor's separate `run_workflow` check disappears into `has_document_operation_permissions`. **This is the one visible change:** if a user loses `view_workflow` between queuing and running, the failed task says "Insufficient permissions to execute bulk operation" instead of "Insufficient permissions to run this workflow".

### What gets deleted

`QUEUED_OPERATIONS`, `MODIFIED_FIELDS`, `LEGACY_MODIFIED_FIELDS`, `USER_OPERATIONS`, `TRIGGER_SOURCE_OPERATIONS`, the `validate_method` chain, the three permission lists, the second executor body, the second audit loop and the second copy of the argument injection.

`BULK_OPERATION_TASK_NAME` and the `documents.bulk_edit.delete` entry in `signals/handlers.py` stay. `delete` is still a task of its own, used by the PDF operations.

## Testing

- **Permission matrix first.** Before refactoring, add a parametrized test that posts to the real endpoints and asserts 200 or 403 for each operation, across the relevant `delete_originals`, `delete_original` and `update_document` values, for users missing exactly one requirement. It must pass on unmodified `dev` and then unchanged after the refactor. Existing tests cover some of these cases, so fill the gaps instead of repeating them.
- `run_zone_ocr` needs a case showing that it does **not** require ownership, since that is the easiest rule to change by accident.
- Existing API and executor tests should pass unedited, since they patch `bulk_edit.<fn>` and assert on the payload. No test uses `validate_method`, `has_document_operation_permissions` or the removed sets directly. Setting `__name__` on mocks becomes unnecessary but harmless.
- Use `DocumentFactory` for new tests. Do not add tests that merely assert the registry matches the module or the `ChoiceField`.

## Phases

Each phase is its own PR and useful by itself.

1. **Registry.** Everything above.
2. **Return a result instead of taking a callback.** The metadata functions return the ids they changed, which removes `update_callback`, its guard in `queue_bulk_operation`, and the branch in `_finish_metadata_edit`. On `dev` only the executor and tests call these functions, so the fallback in `_finish_metadata_edit` that queues the update itself can go too, with test updates. A `failed` list could later let `rotate` and similar report failures per document.
3. **API examples.** One `OpenApiExample` per accepted method on the `bulk_edit` schema. `parameters` is a bare `DictField`, so the schema currently tells callers nothing about what each method expects. This does not depend on the registry and can be done at any time.
4. **Typed parameters.** A `TypedDict` per operation, which could eventually replace the runtime `signature(...).bind(...)` check.

### Deferred: resolving `all=true` in the task

Today the view resolves `all=true` to a full list of ids and puts it in the Celery payload, which is a large message on a big library. November folded a fix into its first phase by sending the filters and resolving them in the worker. It is separate here because it changes behavior and has open problems:

- Resolution lives in `DocumentSelectionMixin`, raises DRF errors, and would need extracting before a worker could call it.
- Bad queries, invalid filters and permission failures return 400 or 403 today. They would become a 200 followed by a failed task unless the view still validates up front.
- The selection could change between the click and the run. For `delete`, that means deleting documents the user never saw.
- Processing in chunks conflicts with metadata edits being atomic with their audit entries.
- The task tracking handler reads `document_ids` from the payload to record `document_count`.

Measure the payload on a large library before deciding whether this is worth doing. Storing the resolved ids outside the message may be simpler, and keeps the selection exactly as the user saw it.

## Related issues, not part of this work

- The audit loop writes an entry for every selected document, even when the value did not change. Skipping those is a behavior change, and `test_reprocess_keeps_bulk_audit_entry` currently expects an entry with equal values.
- The structural checks in `merge_as_versions` run in the worker, so an invalid request returns 200 and then fails. A non-locking check in its serializer could return a 400 again.
- `rotate` and similar operations can stop partway, leaving some documents changed.

## Risks

- **A wrong row is a permission bypass.** The table was compared with the current function (see below), and the matrix test guards the change itself.
- **Overlap with the `views.py` / `serialisers.py` split** (`2026-08-13-views-serialisers-split-design.md`). Both touch the bulk edit views and serializers. Whichever lands second needs rebasing, and they should not be in progress together.

## Verification so far

A throwaway script ran the descriptor and table code from this document against the source on `dev` at `a33bc003d`, with Django stubbed out:

- The 19 operations, their audit fields and their execution flags match the existing sets exactly.
- The `all=true` and single document limits match `BulkEditSerializer.validate`.
- The permission rules gave the same result as the real `has_document_operation_permissions`, plus the executor's `run_workflow` check, in all 32,832 combinations of operation, relevant parameters, global permissions, ownership and object permission.

The rewritten serializer, view and executor code is a sketch. It has not been run, and neither has the test suite.

## What was kept from each

- **From November:** the descriptor, predicates, call-time lookup, shared argument injection, single executor body and the later phases.
- **From June:** the `all=true` and single document limits as data, the permission test written before the refactor, the strict no-contract-change rule, and the API examples.
- **Dropped:** June's per-operation classes and parameter serializers, and deriving the `ChoiceField` from the registry. November's payload change is deferred.
- **New since both:** `run_zone_ocr`, the workflow permission that November listed as missing, the separate module, and the enums.
