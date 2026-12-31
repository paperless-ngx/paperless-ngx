from __future__ import annotations

import logging
import tempfile
import uuid
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Literal
from typing import NamedTuple

from celery import chord
from celery import group
from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Case
from django.db.models import F
from django.db.models import Max
from django.db.models import OuterRef
from django.db.models import Q
from django.db.models import Subquery
from django.db.models import When
from django.db.models.functions import Coalesce
from django.utils import timezone

from documents import pdf_ops
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentMetadataOverrides
from documents.data_models import DocumentSource
from documents.models import Correspondent
from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import DocumentType
from documents.models import OcrTemplate
from documents.models import PaperlessTask
from documents.models import StoragePath
from documents.models import Tag
from documents.permissions import PermissionsSpec
from documents.permissions import set_permissions_for_objects
from documents.plugins.helpers import DocumentsStatusManager
from documents.tasks import bulk_update_documents
from documents.tasks import consume_file
from documents.tasks import remove_document_from_index
from documents.tasks import run_workflows_for_documents
from documents.tasks import update_document_content_maybe_archive_file
from documents.versioning import get_latest_version_for_root
from documents.versioning import get_root_document
from documents.versioning import latest_version
from documents.versioning import versions_newest_first
from documents.zone_ocr import get_templates_for_document
from documents.zone_ocr import run_zone_extraction
from documents.zone_ocr import zone_results_written

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Mapping

    from django.contrib.auth.models import User

if settings.AUDIT_LOG_ENABLED:
    from auditlog.models import LogEntry

logger: logging.Logger = logging.getLogger("paperless.bulk_edit")

SourceMode = Literal["latest_version", "explicit_selection"]


class SourceModeChoices:
    LATEST_VERSION: SourceMode = "latest_version"
    EXPLICIT_SELECTION: SourceMode = "explicit_selection"


class ResolvedDocPair(NamedTuple):
    root_doc: Document
    source_doc: Document


@shared_task(bind=True)
def restore_archive_serial_numbers_task(
    self,
    backup: dict[int, int | None],
    *args,
    **kwargs,
) -> None:
    restore_archive_serial_numbers(backup)


def release_archive_serial_numbers(doc_ids: list[int]) -> dict[int, int | None]:
    """
    Clears ASNs on documents that are about to be replaced so new documents
    can be assigned ASNs without uniqueness collisions. Returns a backup map
    of doc_id -> previous ASN for potential restoration.
    """
    qs = Document.objects.filter(
        id__in=doc_ids,
        archive_serial_number__isnull=False,
    ).only("pk", "archive_serial_number")
    backup = dict(qs.values_list("pk", "archive_serial_number"))
    qs.update(archive_serial_number=None)
    logger.info(f"Released archive serial numbers for documents {list(backup.keys())}")
    return backup


def restore_archive_serial_numbers(backup: dict[int, int | None]) -> None:
    """
    Restores ASNs using the provided backup map, intended for
    rollback when replacement consumption fails.
    """
    for doc_id, asn in backup.items():
        Document.objects.filter(pk=doc_id).update(archive_serial_number=asn)
    logger.info(f"Restored archive serial numbers for documents {list(backup.keys())}")


def _resolve_root_and_source_doc(
    doc: Document,
    *,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
) -> ResolvedDocPair:
    root_doc = get_root_document(doc)

    if source_mode == SourceModeChoices.EXPLICIT_SELECTION:
        return ResolvedDocPair(root_doc=root_doc, source_doc=doc)

    # Version IDs are explicit by default, only a selected root resolves to latest
    if doc.root_document_id is not None:
        return ResolvedDocPair(root_doc=root_doc, source_doc=doc)

    return ResolvedDocPair(
        root_doc=root_doc,
        source_doc=get_latest_version_for_root(root_doc),
    )


def _scratch_path(name: str) -> Path:
    """A path inside a fresh directory under SCRATCH_DIR."""
    return Path(tempfile.mkdtemp(dir=settings.SCRATCH_DIR)) / name


def _finish_metadata_edit(
    document_ids: list[int],
    update_callback: Callable[[list[int]], None] | None,
) -> None:
    if update_callback is not None:
        update_callback(document_ids)
    else:
        bulk_update_documents.apply_async(
            kwargs={"document_ids": document_ids},
            headers={"trigger_source": PaperlessTask.TriggerSource.SYSTEM},
        )


def set_correspondent(
    doc_ids: list[int],
    correspondent: Correspondent,
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    if correspondent:
        correspondent = Correspondent.objects.only("pk").get(id=correspondent)

    qs = (
        Document.objects.filter(Q(id__in=doc_ids) & ~Q(correspondent=correspondent))
        .select_related("correspondent")
        .only("pk", "correspondent__id")
    )
    affected_docs = list(qs.values_list("pk", flat=True))
    qs.update(correspondent=correspondent)

    _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def set_storage_path(
    doc_ids: list[int],
    storage_path: StoragePath,
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    if storage_path:
        storage_path = StoragePath.objects.only("pk").get(id=storage_path)

    qs = (
        Document.objects.filter(
            Q(id__in=doc_ids) & ~Q(storage_path=storage_path),
        )
        .select_related("storage_path")
        .only("pk", "storage_path__id")
    )
    affected_docs = list(qs.values_list("pk", flat=True))
    qs.update(storage_path=storage_path)

    _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def set_document_type(
    doc_ids: list[int],
    document_type: DocumentType,
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    if document_type:
        document_type = DocumentType.objects.only("pk").get(id=document_type)

    qs = (
        Document.objects.filter(Q(id__in=doc_ids) & ~Q(document_type=document_type))
        .select_related("document_type")
        .only("pk", "document_type__id")
    )
    affected_docs = list(qs.values_list("pk", flat=True))
    qs.update(document_type=document_type)

    _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def add_tag(
    doc_ids: list[int],
    tag: int,
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    tag_obj = Tag.objects.get(pk=tag)
    tags_to_add = [tag_obj, *tag_obj.get_ancestors()]

    DocumentTagRelationship = Document.tags.through
    to_create = []
    affected_docs: set[int] = set()

    for t in tags_to_add:
        qs = Document.objects.filter(Q(id__in=doc_ids) & ~Q(tags__id=t.id)).only("pk")
        doc_ids_missing_tag = list(qs.values_list("pk", flat=True))
        affected_docs.update(doc_ids_missing_tag)
        to_create.extend(
            DocumentTagRelationship(document_id=doc, tag_id=t.id)
            for doc in doc_ids_missing_tag
        )

    if to_create:
        DocumentTagRelationship.objects.bulk_create(to_create)

    if affected_docs:
        _finish_metadata_edit(list(affected_docs), update_callback)

    return "OK"


def remove_tag(
    doc_ids: list[int],
    tag: int,
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    tag_obj = Tag.objects.get(pk=tag)
    tag_ids = [tag_obj.id, *tag_obj.get_descendants_pks()]

    DocumentTagRelationship = Document.tags.through
    qs = DocumentTagRelationship.objects.filter(
        document_id__in=doc_ids,
        tag_id__in=tag_ids,
    )
    affected_docs = list(qs.values_list("document_id", flat=True).distinct())
    qs.delete()

    if affected_docs:
        _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def modify_tags(
    doc_ids: list[int],
    add_tags: list[int],
    remove_tags: list[int],
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    qs = Document.objects.filter(id__in=doc_ids).only("pk")
    affected_docs = list(qs.values_list("pk", flat=True))
    DocumentTagRelationship = Document.tags.through

    hierarchy = Tag.get_hierarchy()
    expanded_add_tags = hierarchy.with_ancestors(
        Tag.objects.filter(pk__in=add_tags).values_list("pk", flat=True),
    )
    expanded_remove_tags = hierarchy.with_descendants(
        Tag.objects.filter(pk__in=remove_tags).values_list("pk", flat=True),
    )

    with transaction.atomic():
        if expanded_remove_tags:
            DocumentTagRelationship.objects.filter(
                document_id__in=affected_docs,
                tag_id__in=expanded_remove_tags,
            ).delete()

        to_create = []
        if expanded_add_tags:
            existing_pairs = set(
                DocumentTagRelationship.objects.filter(
                    document_id__in=affected_docs,
                    tag_id__in=expanded_add_tags,
                ).values_list("document_id", "tag_id"),
            )

            to_create = [
                DocumentTagRelationship(document_id=doc, tag_id=tag)
                for doc in affected_docs
                for tag in expanded_add_tags
                if (doc, tag) not in existing_pairs
            ]

            if to_create:
                DocumentTagRelationship.objects.bulk_create(
                    to_create,
                    ignore_conflicts=True,
                )

    if affected_docs:
        _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def modify_custom_fields(
    doc_ids: list[int],
    add_custom_fields: list[int] | dict,
    remove_custom_fields: list[int],
    *,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    qs = Document.objects.filter(id__in=doc_ids).only("pk")
    affected_docs = list(qs.values_list("pk", flat=True))
    # Ensure add_custom_fields is a list of (int, value) tuples, supports old API
    add_custom_fields = (
        [(int(field), value) for field, value in add_custom_fields.items()]
        if isinstance(add_custom_fields, dict)
        else [(int(field), None) for field in add_custom_fields]
    )

    # Resolved once, instead of re-querying the same field for every document
    custom_fields_by_id: dict[int, CustomField] = CustomField.objects.in_bulk(
        [field_id for field_id, _ in add_custom_fields],
    )
    # Passed to update_or_create() below rather than a bare id, so the FK is
    # cached on the created instance and auditlog's post_save receiver does
    # not reload it per row. Only needed for additions. content is deferred:
    # the one field here that is both large and unused.
    docs_by_id: dict[int, Document] = (
        Document.objects.defer("content").in_bulk(affected_docs)
        if add_custom_fields
        else {}
    )
    for field_id, value in add_custom_fields:
        custom_field = custom_fields_by_id[field_id]
        value_field = CustomFieldInstance.TYPE_TO_DATA_STORE_NAME_MAP[
            custom_field.data_type
        ]
        is_doclink = custom_field.data_type == CustomField.FieldDataType.DOCUMENTLINK
        for doc_id in affected_docs:
            if is_doclink and value and doc_id in value:
                # Prevent self-linking
                continue
            if is_doclink:
                # Before the update, which overwrites the links being removed
                reflect_doclinks(docs_by_id[doc_id], custom_field, value)
            CustomFieldInstance.objects.update_or_create(
                document=docs_by_id[doc_id],
                field=custom_field,
                defaults={value_field: value},
            )

    # For doc link fields that are being removed, remove symmetrical links.
    # select_related avoids a per-instance reload of the document and field.
    for doclink_being_removed_instance in CustomFieldInstance.objects.filter(
        document_id__in=affected_docs,
        field__id__in=remove_custom_fields,
        field__data_type=CustomField.FieldDataType.DOCUMENTLINK,
        value_document_ids__isnull=False,
    ).select_related("field", "document"):
        for target_doc_id in doclink_being_removed_instance.value:
            remove_doclink(
                document=doclink_being_removed_instance.document,
                field=doclink_being_removed_instance.field,
                target_doc_id=target_doc_id,
            )

    # Finally, remove the custom fields
    CustomFieldInstance.objects.filter(
        document_id__in=affected_docs,
        field_id__in=remove_custom_fields,
    ).hard_delete()

    _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


@shared_task
def delete(doc_ids: list[int]) -> Literal["OK"]:
    try:
        root_ids = (
            Document.objects.filter(id__in=doc_ids, root_document__isnull=True)
            .values_list("id", flat=True)
            .distinct()
        )
        version_ids = (
            Document.objects.filter(root_document_id__in=root_ids)
            .exclude(id__in=doc_ids)
            .values_list("id", flat=True)
            .distinct()
        )
        delete_ids = list({*doc_ids, *version_ids})

        Document.objects.filter(id__in=delete_ids).delete(transaction_id=uuid.uuid4())

        from documents.search import get_backend

        with get_backend().batch_update() as batch:
            for id in delete_ids:
                batch.remove(id)

        status_mgr = DocumentsStatusManager()
        status_mgr.send_documents_deleted(delete_ids)
    except Exception as e:
        if "Data too long for column" in str(e):
            logger.warning(
                "Detected a possible incompatible database column. See https://docs.paperless-ngx.com/troubleshooting/#convert-uuid-field",
            )
        logger.error(f"Error deleting documents: {e!s}")
        raise

    return "OK"


def reprocess(doc_ids: list[int], *, remote_ocr: bool = False) -> Literal["OK"]:
    """
    Re-run parsing for the given documents.

    Consumption workflows do not run here, so ``remote_ocr`` is how the user
    asks for the remote engine when it is not configured to handle everything.

    A root document with versions reprocesses its latest version, which is the
    file whose content, archive and thumbnail are shown for it.
    """
    newest_version_id = versions_newest_first(
        Document.objects.filter(root_document=OuterRef("pk")),
    ).values("id")[:1]
    source_ids = (
        Document.objects.filter(id__in=doc_ids)
        .annotate(
            source_id=Case(
                When(root_document__isnull=False, then=F("id")),
                default=Coalesce(Subquery(newest_version_id), F("id")),
            ),
        )
        .order_by()
        .values_list("source_id", flat=True)
        .distinct()
    )
    for source_id in source_ids:
        update_document_content_maybe_archive_file.apply_async(
            kwargs={"document_id": source_id, "remote_ocr": remote_ocr},
            headers={"trigger_source": PaperlessTask.TriggerSource.MANUAL},
        )

    return "OK"


def run_workflow(
    doc_ids: list[int],
    workflow: int,
    *,
    filter_documents: bool = True,
) -> Literal["OK"]:
    """
    Manually run a single workflow against the given documents.

    Called from the tracked bulk operation task.
    """
    run_workflows_for_documents(
        document_ids=doc_ids,
        workflow_id=workflow,
        filter_documents=filter_documents,
    )
    return "OK"


def set_permissions(
    doc_ids: list[int],
    set_permissions: PermissionsSpec,
    *,
    owner: User | None = None,
    merge: bool = False,
    update_callback: Callable[[list[int]], None] | None = None,
) -> Literal["OK"]:
    qs = Document.objects.filter(id__in=doc_ids).select_related("owner")

    if merge:
        # If merging, only set owner for documents that don't have an owner
        qs.filter(owner__isnull=True).update(owner=owner)
    else:
        qs.update(owner=owner)

    affected_docs = list(qs.values_list("pk", flat=True))
    set_permissions_for_objects(
        permissions=set_permissions,
        model=Document,
        pks=affected_docs,
        merge=merge,
    )

    _finish_metadata_edit(affected_docs, update_callback)

    return "OK"


def rotate(
    doc_ids: list[int],
    degrees: int,
    *,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
) -> Literal["OK"]:
    logger.info(
        f"Attempting to rotate {len(doc_ids)} documents by {degrees} degrees.",
    )
    docs_by_id = {
        doc.id: doc
        for doc in Document.objects.select_related("root_document").filter(
            id__in=doc_ids,
        )
    }
    docs_by_root_id: dict[int, ResolvedDocPair] = {}
    for doc_id in doc_ids:
        doc = docs_by_id.get(doc_id)
        if doc is None:
            continue
        pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)
        docs_by_root_id.setdefault(pair.root_doc.id, pair)

    failed_ids = []
    for pair in docs_by_root_id.values():
        if pair.source_doc.mime_type != "application/pdf":
            logger.warning(
                f"Document {pair.root_doc.id} is not a PDF, skipping rotation.",
            )
            continue
        try:
            # Write rotated output to a temp file and create a new version via consume pipeline
            filepath: Path = (
                Path(tempfile.mkdtemp(dir=settings.SCRATCH_DIR))
                / f"{pair.root_doc.id}_rotated.pdf"
            )
            pdf_ops.rotate_pdf(pair.source_doc.source_path, filepath, degrees)

            # Preserve metadata/permissions via overrides; mark as new version
            overrides = DocumentMetadataOverrides().from_document(pair.root_doc)
            if user is not None:
                overrides.actor_id = user.id

            consume_file.apply_async(
                kwargs={
                    "input_doc": ConsumableDocument(
                        source=DocumentSource.ConsumeFolder,
                        original_file=filepath,
                        root_document_id=pair.root_doc.id,
                    ),
                    "overrides": overrides,
                },
                headers={"trigger_source": trigger_source},
            )
            logger.info(
                f"Queued new rotated version for document {pair.root_doc.id} by {degrees} degrees",
            )
        except Exception as e:
            failed_ids.append(pair.root_doc.id)
            logger.exception(f"Error rotating document {pair.root_doc.id}: {e}")

    if failed_ids:
        raise RuntimeError(
            f"Rotation failed for document(s): {failed_ids}. Check logs for details.",
        )

    return "OK"


def merge(
    doc_ids: list[int],
    *,
    metadata_document_id: int | None = None,
    delete_originals: bool = False,
    archive_fallback: bool = False,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
) -> Literal["OK"]:
    logger.info(
        f"Attempting to merge {len(doc_ids)} documents into a single document.",
    )
    qs = Document.objects.select_related("root_document").filter(id__in=doc_ids)
    docs_by_id = {doc.id: doc for doc in qs}
    affected_docs: list[int] = []
    handoff_asn: int | None = None
    with pdf_ops.PdfMerger() as merger:
        # use doc_ids to preserve order
        for doc_id in doc_ids:
            doc = docs_by_id.get(doc_id)
            if doc is None:
                continue
            pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)
            try:
                # archive_path is None when there is no archive version
                archive_path = (
                    pair.source_doc.archive_path
                    if archive_fallback
                    and pair.source_doc.mime_type != "application/pdf"
                    else None
                )
                merger.add(
                    archive_path
                    if archive_path is not None
                    else pair.source_doc.source_path,
                )
                affected_docs.append(doc.id)
                if handoff_asn is None and doc.archive_serial_number is not None:
                    handoff_asn = doc.archive_serial_number
            except Exception as e:
                logger.exception(
                    f"Error merging document {doc.id}, it will not be included in the merge: {e}",
                )
        if len(affected_docs) == 0:
            logger.warning("No documents were merged")
            return "OK"

        filepath = (
            Path(
                tempfile.mkdtemp(dir=settings.SCRATCH_DIR),
            )
            / f"{'_'.join([str(doc_id) for doc_id in affected_docs])[:100]}_merged.pdf"
        )
        merger.save(filepath)

    if metadata_document_id:
        metadata_document = qs.get(id=metadata_document_id)
        if metadata_document is not None:
            overrides: DocumentMetadataOverrides = (
                DocumentMetadataOverrides.from_document(metadata_document)
            )
            overrides.title = metadata_document.title + " (merged)"
            if metadata_document.archive_serial_number is not None:
                handoff_asn = metadata_document.archive_serial_number
        else:
            overrides = DocumentMetadataOverrides()
    else:
        overrides = DocumentMetadataOverrides()

    if user is not None:
        overrides.owner_id = user.id
    if not delete_originals:
        overrides.skip_asn_if_exists = True

    if delete_originals and handoff_asn is not None:
        overrides.asn = handoff_asn

    logger.info("Adding merged document to the task queue.")

    consume_task = consume_file.s(
        input_doc=ConsumableDocument(
            source=DocumentSource.ConsumeFolder,
            original_file=filepath,
        ),
        overrides=overrides,
    ).set(headers={"trigger_source": trigger_source})

    if delete_originals:
        backup = release_archive_serial_numbers(affected_docs)
        logger.info(
            "Queueing removal of original documents after consumption of merged document",
        )
        try:
            consume_task.apply_async(
                link=[delete.si(affected_docs)],
                link_error=[restore_archive_serial_numbers_task.s(backup)],
            )
        except Exception:
            restore_archive_serial_numbers(backup)
            raise
    else:
        consume_task.apply_async()

    return "OK"


def validate_merge_as_versions_state(
    documents: list[Document],
    root_document_id: int,
) -> None:
    if any(document.root_document_id is not None for document in documents):
        raise ValueError("Only top-level documents can be merged as versions.")

    source_ids = [
        document.pk for document in documents if document.pk != root_document_id
    ]
    if Document.global_objects.filter(root_document_id__in=source_ids).exists():
        raise ValueError(
            "Documents with existing versions cannot be merged into another document.",
        )


def merge_as_versions(
    doc_ids: list[int],
    *,
    root_document_id: int,
    version_label: str | None = None,
    user: User | None = None,
) -> Literal["OK"]:
    with transaction.atomic():
        documents = list(
            # Ordered by pk so concurrent merges take the row locks in the same order
            Document.objects.select_for_update()
            .filter(id__in=doc_ids)
            .order_by("id")
            .defer("content"),
        )
        documents_by_id = {document.id: document for document in documents}

        validate_merge_as_versions_state(documents, root_document_id)
        source_ids = [doc_id for doc_id in doc_ids if doc_id != root_document_id]
        root_document = documents_by_id[root_document_id]
        next_version_index = (
            Document.global_objects.filter(
                root_document_id=root_document_id,
            ).aggregate(max_index=Max("version_index"))["max_index"]
            or 0
        )

        # A version gives up its ASN
        source_asns = [
            documents_by_id[source_id].archive_serial_number
            for source_id in source_ids
            if documents_by_id[source_id].archive_serial_number is not None
        ]

        updated_fields = ["root_document", "version_index", "archive_serial_number"]
        if version_label is not None:
            updated_fields.append("version_label")

        for source_id in source_ids:
            next_version_index += 1
            source_document = documents_by_id[source_id]
            source_document.root_document_id = root_document.pk
            source_document.version_index = next_version_index
            source_document.archive_serial_number = None
            if version_label is not None:
                source_document.version_label = version_label

        # bulk_update and not save() to avoid post_save now
        Document.objects.bulk_update(
            [documents_by_id[source_id] for source_id in source_ids],
            updated_fields,
        )

        root_updates = {"modified": timezone.now()}
        if source_asns and root_document.archive_serial_number is None:
            # If a version had one, hand the ASN over, the same as merge() does
            root_updates["archive_serial_number"] = source_asns.pop(0)
            logger.info(
                f"Document {root_document.id} took archive serial number "
                f"{root_updates['archive_serial_number']} from a document merged into it",
            )
        if source_asns:
            logger.warning(
                f"Archive serial number(s) {source_asns} were removed by merging "
                f"those documents as versions of document {root_document.id}",
            )

        Document.objects.filter(pk=root_document.pk).update(**root_updates)

        if settings.AUDIT_LOG_ENABLED:
            # update() doesn't fire auditlog signals, so manual
            LogEntry.objects.log_create(
                instance=root_document,
                changes={"Merged As Versions": ["None", source_ids]},
                action=LogEntry.Action.UPDATE,
                actor=user,
                additional_data={
                    "reason": "Merged as versions",
                    "version_ids": source_ids,
                },
            )

    # One batch rather than a task each
    from documents.search import SearchIndexLockError
    from documents.search import get_backend

    try:
        with get_backend().batch_update() as batch:
            for source_id in source_ids:
                batch.remove(source_id)
    except SearchIndexLockError:
        logger.error(
            f"Search index lock exhausted removing {source_ids}, "
            f"scheduling deferred index removal",
        )
        for source_id in source_ids:
            remove_document_from_index.apply_async(args=[source_id], countdown=60)

    bulk_update_documents.apply_async(
        kwargs={"document_ids": [root_document_id]},
        headers={"trigger_source": PaperlessTask.TriggerSource.SYSTEM},
    )

    # And as far as the frontend is concerned, they're deleted
    status_mgr = DocumentsStatusManager()
    status_mgr.send_documents_deleted(source_ids)

    return "OK"


def split(
    doc_ids: list[int],
    pages: list[list[int]],
    *,
    delete_originals: bool = False,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
) -> Literal["OK"]:
    logger.info(
        f"Attempting to split document {doc_ids[0]} into {len(pages)} documents",
    )
    doc = Document.objects.select_related("root_document").get(id=doc_ids[0])
    pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)

    consume_tasks = []

    try:
        outputs = [
            (
                [pdf_ops.PageSpec(page) for page in split_doc],
                partial(_scratch_path, f"{doc.id}_{split_doc[0]}-{split_doc[-1]}.pdf"),
            )
            for split_doc in pages
        ]
        filepaths = pdf_ops.build_pdfs(pair.source_doc.source_path, outputs)

        for idx, (split_doc, filepath) in enumerate(
            zip(pages, filepaths, strict=True),
        ):
            overrides: DocumentMetadataOverrides = (
                DocumentMetadataOverrides().from_document(doc)
            )
            overrides.title = f"{doc.title} (split {idx + 1})"
            if user is not None:
                overrides.owner_id = user.id
            if not delete_originals:
                overrides.skip_asn_if_exists = True
            logger.info(
                f"Adding split document with pages {split_doc} to the task queue.",
            )
            consume_tasks.append(
                consume_file.s(
                    input_doc=ConsumableDocument(
                        source=DocumentSource.ConsumeFolder,
                        original_file=filepath,
                    ),
                    overrides=overrides,
                ).set(headers={"trigger_source": trigger_source}),
            )

        if delete_originals:
            backup = release_archive_serial_numbers([doc.id])
            logger.info(
                "Queueing removal of original document after consumption of the split documents",
            )
            try:
                chord(
                    header=consume_tasks,
                    body=delete.si([doc.id]),
                ).on_error(
                    restore_archive_serial_numbers_task.s(backup),
                ).apply_async()
            except Exception:
                restore_archive_serial_numbers(backup)
                raise
        else:
            group(consume_tasks).delay()

    except Exception as e:
        logger.exception(f"Error splitting document {doc.id}: {e}")
        raise

    return "OK"


def delete_pages(
    doc_ids: list[int],
    pages: list[int],
    *,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
) -> Literal["OK"]:
    logger.info(
        f"Attempting to delete pages {pages} from {len(doc_ids)} documents",
    )
    doc = Document.objects.select_related("root_document").get(id=doc_ids[0])
    pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)

    try:
        # Produce edited PDF to a temp file and create a new version
        filepath: Path = (
            Path(tempfile.mkdtemp(dir=settings.SCRATCH_DIR))
            / f"{pair.root_doc.id}_pages_deleted.pdf"
        )
        pdf_ops.remove_pages(pair.source_doc.source_path, filepath, pages)

        overrides = DocumentMetadataOverrides().from_document(pair.root_doc)
        if user is not None:
            overrides.actor_id = user.id
        consume_file.apply_async(
            kwargs={
                "input_doc": ConsumableDocument(
                    source=DocumentSource.ConsumeFolder,
                    original_file=filepath,
                    root_document_id=pair.root_doc.id,
                ),
                "overrides": overrides,
            },
            headers={"trigger_source": trigger_source},
        )
        logger.info(
            f"Queued new version for document {pair.root_doc.id} after deleting pages {pages}",
        )
    except Exception as e:
        logger.exception(f"Error deleting pages from document {pair.root_doc.id}: {e}")
        raise

    return "OK"


def edit_pdf(
    doc_ids: list[int],
    operations: list[dict[str, int]],
    *,
    delete_original: bool = False,
    update_document: bool = False,
    include_metadata: bool = True,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
) -> Literal["OK"]:
    """
    Operations is a list of dictionaries describing the final PDF pages.
    Each entry must contain the original page number in `page` and may
    specify `rotate` in degrees and `doc` indicating the output
    document index (for splitting). Pages omitted from the list are
    discarded.
    """

    logger.info(
        f"Editing PDF of document {doc_ids[0]} with {len(operations)} operations",
    )
    doc = Document.objects.select_related("root_document").get(id=doc_ids[0])
    pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)
    try:
        output_count = pdf_ops.validate_page_operations(
            operations,
            single_output=update_document,
        )
        page_specs: list[list[pdf_ops.PageSpec]] = [[] for _ in range(output_count)]
        for op in operations:
            page_specs[op.get("doc", 0)].append(
                pdf_ops.PageSpec(op["page"], op.get("rotate", 0)),
            )

        if update_document:
            # Create a new version from the edited PDF rather than replacing in-place
            (filepath,) = pdf_ops.build_pdfs(
                pair.source_doc.source_path,
                [
                    (
                        page_specs[0],
                        partial(_scratch_path, f"{pair.root_doc.id}_edited.pdf"),
                    ),
                ],
            )
            overrides = (
                DocumentMetadataOverrides().from_document(pair.root_doc)
                if include_metadata
                else DocumentMetadataOverrides()
            )
            if user is not None:
                overrides.owner_id = user.id
                overrides.actor_id = user.id
            consume_file.apply_async(
                kwargs={
                    "input_doc": ConsumableDocument(
                        source=DocumentSource.ConsumeFolder,
                        original_file=filepath,
                        root_document_id=pair.root_doc.id,
                    ),
                    "overrides": overrides,
                },
                headers={"trigger_source": trigger_source},
            )
        else:
            version_filepaths = pdf_ops.build_pdfs(
                pair.source_doc.source_path,
                [
                    (
                        specs,
                        partial(
                            _scratch_path,
                            f"{pair.root_doc.id}_edit_{idx}.pdf",
                        ),
                    )
                    for idx, specs in enumerate(page_specs, start=1)
                ],
            )
            consume_tasks = []
            overrides = (
                DocumentMetadataOverrides().from_document(pair.root_doc)
                if include_metadata
                else DocumentMetadataOverrides()
            )
            if user is not None:
                overrides.owner_id = user.id
                overrides.actor_id = user.id
            if not delete_original:
                overrides.skip_asn_if_exists = True
            if delete_original and output_count == 1:
                overrides.asn = pair.root_doc.archive_serial_number
            for version_filepath in version_filepaths:
                consume_tasks.append(
                    consume_file.s(
                        input_doc=ConsumableDocument(
                            source=DocumentSource.ConsumeFolder,
                            original_file=version_filepath,
                        ),
                        overrides=overrides,
                    ).set(headers={"trigger_source": trigger_source}),
                )

            if delete_original:
                backup = release_archive_serial_numbers([doc.id])
                try:
                    chord(
                        header=consume_tasks,
                        body=delete.si([doc.id]),
                    ).on_error(
                        restore_archive_serial_numbers_task.s(backup),
                    ).apply_async()
                except Exception:
                    restore_archive_serial_numbers(backup)
                    raise
            else:
                group(consume_tasks).delay()

    except Exception as e:
        logger.exception(f"Error editing document {pair.root_doc.id}: {e}")
        raise ValueError(
            f"An error occurred while editing the document: {e}",
        ) from e

    return "OK"


def remove_password(
    doc_ids: list[int],
    password: str,
    *,
    update_document: bool = False,
    delete_original: bool = False,
    include_metadata: bool = True,
    source_mode: SourceMode = SourceModeChoices.LATEST_VERSION,
    user: User | None = None,
    trigger_source: PaperlessTask.TriggerSource = PaperlessTask.TriggerSource.WEB_UI,
    source_paths_by_id: Mapping[int, Path] | None = None,
) -> Literal["OK"]:
    """
    Remove password protection from PDF documents.
    """
    for doc_id in doc_ids:
        doc = Document.objects.select_related("root_document").get(id=doc_id)
        pair = _resolve_root_and_source_doc(doc, source_mode=source_mode)
        try:
            logger.info(
                f"Attempting password removal from document {pair.root_doc.id}",
            )
            # The caller may supply an explicit source path (e.g. the staged
            # file during consumption, before source_path is populated).
            source_path = (source_paths_by_id or {}).get(
                doc.id,
                pair.source_doc.source_path,
            )
            if not pdf_ops.needs_decrypt(source_path):
                logger.info(
                    "Skipping password removal for document %s because the "
                    "source PDF is not encrypted",
                    pair.root_doc.id,
                )
                continue

            filepath = pdf_ops.decrypt_pdf(
                source_path,
                partial(_scratch_path, f"{pair.root_doc.id}_unprotected.pdf"),
                password,
            )

            if update_document:
                # Create a new version rather than modifying the root/original in place.
                overrides = (
                    DocumentMetadataOverrides().from_document(pair.root_doc)
                    if include_metadata
                    else DocumentMetadataOverrides()
                )
                if user is not None:
                    overrides.owner_id = user.id
                    overrides.actor_id = user.id
                consume_file.apply_async(
                    kwargs={
                        "input_doc": ConsumableDocument(
                            source=DocumentSource.ConsumeFolder,
                            original_file=filepath,
                            root_document_id=pair.root_doc.id,
                        ),
                        "overrides": overrides,
                    },
                    headers={"trigger_source": trigger_source},
                )
            else:
                consume_tasks = []
                overrides = (
                    DocumentMetadataOverrides().from_document(pair.root_doc)
                    if include_metadata
                    else DocumentMetadataOverrides()
                )
                if user is not None:
                    overrides.owner_id = user.id
                    overrides.actor_id = user.id

                consume_tasks.append(
                    consume_file.s(
                        input_doc=ConsumableDocument(
                            source=DocumentSource.ConsumeFolder,
                            original_file=filepath,
                        ),
                        overrides=overrides,
                    ).set(headers={"trigger_source": trigger_source}),
                )

                if delete_original:
                    chord(
                        header=consume_tasks,
                        body=delete.si([doc.id]),
                    ).delay()
                else:
                    group(consume_tasks).delay()

        except Exception as e:
            logger.exception(
                f"Error removing password from document {pair.root_doc.id}: {e}",
            )
            raise ValueError(
                f"An error occurred while removing the password: {e}",
            ) from e

    return "OK"


def reflect_doclinks(
    document: Document,
    field: CustomField,
    target_doc_ids: list[int],
) -> None:
    """
    Add or remove 'symmetrical' links to `document` on all `target_doc_ids`
    """

    if target_doc_ids is None:
        target_doc_ids = []

    # Check if any documents are going to be removed from the current list of links and remove the symmetrical links
    current_field_instance = CustomFieldInstance.objects.filter(
        field=field,
        document=document,
    ).first()
    if current_field_instance is not None and current_field_instance.value is not None:
        for doc_id in current_field_instance.value:
            if doc_id not in target_doc_ids:
                remove_doclink(
                    document=document,
                    field=field,
                    target_doc_id=doc_id,
                )

    # Create an instance if target doc doesn't have this field or append it to an existing one
    existing_custom_field_instances = {
        custom_field.document_id: custom_field
        for custom_field in CustomFieldInstance.objects.filter(
            field=field,
            document_id__in=target_doc_ids,
        )
    }
    custom_field_instances_to_create = []
    custom_field_instances_to_update = []
    for target_doc_id in target_doc_ids:
        target_doc_field_instance = existing_custom_field_instances.get(
            target_doc_id,
        )
        if target_doc_field_instance is None:
            custom_field_instances_to_create.append(
                CustomFieldInstance(
                    document_id=target_doc_id,
                    field=field,
                    value_document_ids=[document.id],
                ),
            )
        elif target_doc_field_instance.value is None:
            target_doc_field_instance.value_document_ids = [document.id]
            custom_field_instances_to_update.append(target_doc_field_instance)
        elif document.id not in target_doc_field_instance.value:
            target_doc_field_instance.value_document_ids.append(document.id)
            custom_field_instances_to_update.append(target_doc_field_instance)

    CustomFieldInstance.objects.bulk_create(custom_field_instances_to_create)
    CustomFieldInstance.objects.bulk_update(
        custom_field_instances_to_update,
        ["value_document_ids"],
    )
    Document.objects.filter(id__in=target_doc_ids).update(modified=timezone.now())


def remove_doclink(
    document: Document,
    field: CustomField,
    target_doc_id: int,
) -> None:
    """
    Removes a 'symmetrical' link to `document` from the target document's existing custom field instance
    """
    # select_related: a signal receiver (auditlog) touches .document/.field on
    # the save() below, without this that is a per-call reload query
    target_doc_field_instance = (
        CustomFieldInstance.objects.filter(document_id=target_doc_id, field=field)
        .select_related("document", "field")
        .first()
    )
    if target_doc_field_instance is not None and document.id in (
        target_doc_field_instance.value or []
    ):
        target_doc_field_instance.value.remove(document.id)
        target_doc_field_instance.save()
    Document.objects.filter(id=target_doc_id).update(modified=timezone.now())


def run_zone_ocr(
    doc_ids: list[int],
    *,
    template: int | None = None,
    user: User | None = None,
    resolve_latest: bool = True,
) -> Literal["OK"]:
    """
    Run zone OCR within the tracked bulk operation task, then finish once for
    the root documents that had a value written. Root documents are run on
    their newest version unless resolve_latest is False. Without a template,
    every template matching the document that the user can view is run.

    A failing document is logged and the rest still run; the task then fails.
    """
    selected_template: OcrTemplate | None = None
    if template is not None:
        selected_template = (
            OcrTemplate.objects.filter(pk=template)
            .prefetch_related("zones", "zones__custom_field")
            .first()
        )
        if selected_template is None:
            logger.warning(
                "OCR template %s no longer exists, not running zone OCR",
                template,
            )
            return "OK"

    documents = {d.pk: d for d in Document.objects.filter(pk__in=doc_ids)}
    missing_ids = [pk for pk in dict.fromkeys(doc_ids) if pk not in documents]
    if missing_ids:
        logger.warning("Documents %s not found, skipping zone OCR", missing_ids)

    targets: dict[int, Document] = {}
    for document_id in doc_ids:
        document = documents.get(document_id)
        if document is None:
            continue
        if resolve_latest:
            document = latest_version(document)
        targets.setdefault(document.pk, document)

    written_ids: list[int] = []
    failed_ids: list[int] = []
    try:
        for document in targets.values():
            try:
                templates = (
                    [selected_template]
                    if selected_template is not None
                    else get_templates_for_document(document, requester=user)
                )
                results = run_zone_extraction(document, templates=templates)
                if zone_results_written(results):
                    written_ids.append(get_root_document(document).pk)
            except Exception:
                logger.exception("Zone OCR failed for document %s", document.pk)
                failed_ids.append(document.pk)
    finally:
        if written_ids:
            bulk_update_documents(list(dict.fromkeys(written_ids)))

    if failed_ids:
        raise RuntimeError(
            f"Zone OCR failed for {len(failed_ids)} of {len(targets)} documents",
        )
    return "OK"
