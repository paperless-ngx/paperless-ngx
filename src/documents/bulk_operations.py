"""Queued document bulk operations."""

from contextlib import nullcontext
from typing import Any

from auditlog.context import set_actor
from celery import shared_task
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from documents import bulk_edit
from documents.bulk_registry import OPERATIONS
from documents.bulk_registry import BulkOperation
from documents.bulk_registry import BulkOperationName
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import OcrTemplate
from documents.models import PaperlessTask
from documents.permissions import has_document_operation_permissions
from documents.permissions import has_perms_owner_aware
from documents.tasks import bulk_update_documents


def snapshot_field(doc_ids: list[int], field: str) -> dict[int, Any]:
    """
    Returns each document's current value of field, for the audit log.

    Tags and custom fields are one row per value, so they are gathered
    into a sorted list of pks per document (empty when there are none).
    Reading them through Document.values() instead would join those rows
    and return one arbitrary value per document.
    """
    if field == "tags":
        rows = (
            Document.tags.through.objects.filter(document_id__in=doc_ids)
            .order_by("tag_id")
            .values_list("document_id", "tag_id")
        )
    elif field == "custom_fields":
        rows = (
            CustomFieldInstance.objects.filter(document_id__in=doc_ids)
            .order_by("pk")
            .values_list("document_id", "pk")
        )
    else:
        return dict(
            Document.objects.filter(pk__in=doc_ids).values_list("pk", field),
        )

    values: dict[int, list[int]] = {doc_id: [] for doc_id in doc_ids}
    for doc_id, pk in rows:
        values[doc_id].append(pk)
    return values


def _write_audit_entries(
    op: BulkOperation,
    user: User,
    document_ids: list[int],
    audit_field: str,
    old_values: dict[int, Any],
) -> None:
    from auditlog.models import LogEntry

    new_values = snapshot_field(document_ids, audit_field)
    for doc in Document.objects.filter(pk__in=document_ids):
        LogEntry.objects.log_create(
            instance=doc,
            changes={audit_field: [old_values[doc.pk], new_values[doc.pk]]},
            action=LogEntry.Action.UPDATE,
            actor=user,
            additional_data={"reason": f"Bulk edit: {op.name}"},
        )


@shared_task
def execute_bulk_operation(
    operation: str,
    document_ids: list[int],
    parameters: dict,
    user_id: int,
    trigger_source: str = PaperlessTask.TriggerSource.API_UPLOAD,
) -> dict:
    try:
        op = OPERATIONS[BulkOperationName(operation)]
    except (KeyError, ValueError) as e:
        raise ValueError(f"Unsupported bulk operation: {operation}") from e
    user = User.objects.get(pk=user_id)
    if not has_document_operation_permissions(
        user=user,
        documents=document_ids,
        method=getattr(bulk_edit, op.name),
        parameters=parameters,
    ):
        raise PermissionDenied("Insufficient permissions to execute bulk operation")

    if operation == "run_workflow" and not user.has_perm("documents.view_workflow"):
        raise PermissionDenied("Insufficient permissions to run this workflow")

    if operation == "run_zone_ocr" and parameters.get("template") is not None:
        template = OcrTemplate.objects.filter(pk=parameters["template"]).first()
        if template is not None and not has_perms_owner_aware(
            user,
            "view_ocrtemplate",
            template,
        ):
            raise PermissionDenied("Insufficient permissions to run this OCR template")

    audit_field = op.audit_field if settings.AUDIT_LOG_ENABLED else None
    affected_ids: list[int] = []
    kwargs = op.call_kwargs(parameters, user=user, trigger_source=trigger_source)
    if op.metadata_edit:
        kwargs["update_callback"] = affected_ids.extend

    # Metadata writes and their audit entries are kept together. Follow-up
    # processing runs after commit, within this same tracked task.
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
    return {"operation": operation, "document_count": len(document_ids)}
