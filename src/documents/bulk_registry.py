"""One descriptor per document bulk operation."""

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
