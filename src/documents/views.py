import itertools
import logging
import os
import platform
import re
import tempfile
import zipfile
from collections import Counter
from collections import deque
from collections.abc import Callable
from collections.abc import Sequence
from datetime import datetime
from datetime import timedelta
from http import HTTPStatus
from inspect import signature
from itertools import islice
from pathlib import Path
from time import mktime
from time import sleep
from typing import TYPE_CHECKING
from typing import Any
from typing import Final
from typing import NamedTuple
from typing import cast
from unicodedata import normalize
from urllib.parse import quote
from urllib.parse import urlparse

import httpx
import magic
import pathvalidate
from django.conf import settings
from django.contrib.auth.models import Group
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connections
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Avg
from django.db.models import Case
from django.db.models import Count
from django.db.models import IntegerField
from django.db.models import Max
from django.db.models import Model
from django.db.models import OuterRef
from django.db.models import Prefetch
from django.db.models import Q
from django.db.models import QuerySet
from django.db.models import Subquery
from django.db.models import Sum
from django.db.models import When
from django.db.models.functions import Coalesce
from django.db.models.functions import Lower
from django.http import FileResponse
from django.http import Http404
from django.http import HttpRequest
from django.http import HttpResponse
from django.http import HttpResponseBadRequest
from django.http import HttpResponseForbidden
from django.http import HttpResponseRedirect
from django.http import HttpResponseServerError
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.timezone import make_aware
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.decorators.cache import cache_control
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import condition
from django.views.generic import TemplateView
from django_filters.rest_framework import DjangoFilterBackend
from django_filters.utils import translate_validation
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from drf_spectacular.utils import extend_schema_serializer
from drf_spectacular.utils import extend_schema_view
from drf_spectacular.utils import inline_serializer
from langdetect import detect
from packaging import version as packaging_version
from redis import Redis
from rest_framework import parsers
from rest_framework import serializers
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.filters import SearchFilter
from rest_framework.generics import GenericAPIView
from rest_framework.mixins import CreateModelMixin
from rest_framework.mixins import DestroyModelMixin
from rest_framework.mixins import ListModelMixin
from rest_framework.mixins import RetrieveModelMixin
from rest_framework.mixins import UpdateModelMixin
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet
from rest_framework.viewsets import ModelViewSet
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework.viewsets import ViewSet

from documents import bulk_edit
from documents.bulk_download import ArchiveOnlyStrategy
from documents.bulk_download import OriginalAndArchiveStrategy
from documents.bulk_download import OriginalsOnlyStrategy
from documents.bulk_operations import TRIGGER_SOURCE_OPERATIONS
from documents.bulk_operations import USER_OPERATIONS
from documents.bulk_operations import execute_bulk_operation
from documents.caching import get_llm_suggestion_cache
from documents.caching import get_metadata_cache
from documents.caching import get_suggestion_cache
from documents.caching import refresh_llm_suggestions_cache
from documents.caching import refresh_metadata_cache
from documents.caching import refresh_suggestions_cache
from documents.caching import set_llm_suggestions_cache
from documents.caching import set_metadata_cache
from documents.caching import set_suggestions_cache
from documents.classifier import load_classifier
from documents.conditionals import metadata_etag
from documents.conditionals import metadata_last_modified
from documents.conditionals import preview_etag
from documents.conditionals import preview_last_modified
from documents.conditionals import suggestions_etag
from documents.conditionals import suggestions_last_modified
from documents.conditionals import thumbnail_etag
from documents.conditionals import thumbnail_last_modified
from documents.data_models import ConsumableDocument
from documents.data_models import DocumentMetadataOverrides
from documents.data_models import DocumentSource
from documents.file_handling import format_filename
from documents.file_moves import flush_pending_file_moves
from documents.filters import CorrespondentFilterSet
from documents.filters import CustomFieldFilterSet
from documents.filters import DocumentFilterSet
from documents.filters import DocumentsOrderingFilter
from documents.filters import DocumentTypeFilterSet
from documents.filters import EffectiveContentFilter
from documents.filters import ObjectFilter
from documents.filters import PaperlessTaskFilterSet
from documents.filters import PermittedObjectsFilter
from documents.filters import ShareLinkBundleFilterSet
from documents.filters import ShareLinkFilterSet
from documents.filters import StoragePathFilterSet
from documents.filters import TagFilterSet
from documents.filters import TitleContentFilter
from documents.filters import WorkflowFilterSet
from documents.mail import EmailAttachment
from documents.mail import send_email
from documents.matching import match_correspondents
from documents.matching import match_document_types
from documents.matching import match_storage_paths
from documents.matching import match_tags
from documents.models import Correspondent
from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import DocumentType
from documents.models import Note
from documents.models import OcrTemplate
from documents.models import OcrTemplateTarget
from documents.models import OcrTemplateZone
from documents.models import PaperlessTask
from documents.models import SavedView
from documents.models import ShareLink
from documents.models import ShareLinkBundle
from documents.models import StoragePath
from documents.models import Tag
from documents.models import UiSettings
from documents.models import Workflow
from documents.models import WorkflowAction
from documents.models import WorkflowTrigger
from documents.parsers import PageImageFormat
from documents.parsers import ParseError
from documents.parsers import rasterize_pdf_page
from documents.permissions import AcknowledgeTasksPermissions
from documents.permissions import EditOcrTemplatesPermissions
from documents.permissions import PaperlessAdminPermissions
from documents.permissions import PaperlessNotePermissions
from documents.permissions import PaperlessObjectPermissions
from documents.permissions import TrashPermissions
from documents.permissions import ViewDocumentsPermissions
from documents.permissions import ViewOcrTemplatesPermissions
from documents.permissions import annotate_document_count_for_related_queryset
from documents.permissions import get_document_count_filter_for_user
from documents.permissions import get_permission_grantees
from documents.permissions import has_document_operation_permissions
from documents.permissions import has_global_statistics_permission
from documents.permissions import has_perms_owner_aware
from documents.permissions import has_system_status_permission
from documents.permissions import permitted_document_ids
from documents.permissions import permitted_object_ids
from documents.permissions import restrict_queryset_to_visible
from documents.permissions import set_permissions_for_objects
from documents.permissions import user_is_unrestricted
from documents.plugins.date_parsing import get_date_parser
from documents.regex import safe_regex_fullmatch
from documents.schema import generate_object_with_permissions_schema
from documents.search import SearchHit
from documents.serialisers import AcknowledgeTasksViewSerializer
from documents.serialisers import BulkDownloadSerializer
from documents.serialisers import BulkEditObjectsSerializer
from documents.serialisers import BulkEditSerializer
from documents.serialisers import CorrespondentSerializer
from documents.serialisers import CustomFieldSerializer
from documents.serialisers import DeleteDocumentsSerializer
from documents.serialisers import DocumentBarcodeSerializer
from documents.serialisers import DocumentSelectionSerializer
from documents.serialisers import DocumentSerializer
from documents.serialisers import DocumentTypeSerializer
from documents.serialisers import DocumentVersionLabelSerializer
from documents.serialisers import DocumentVersionSerializer
from documents.serialisers import EditPdfDocumentsSerializer
from documents.serialisers import EmailSerializer
from documents.serialisers import MergeDocumentsAsVersionsSerializer
from documents.serialisers import MergeDocumentsSerializer
from documents.serialisers import NoteCreateSerializer
from documents.serialisers import NotesSerializer
from documents.serialisers import OcrErrorSerializer
from documents.serialisers import OcrTemplateSerializer
from documents.serialisers import OcrTemplateTargetTestResultSerializer
from documents.serialisers import OcrTemplateTargetTestSerializer
from documents.serialisers import OcrTemplateTestResultSerializer
from documents.serialisers import OcrTemplateTestSerializer
from documents.serialisers import PostDocumentSerializer
from documents.serialisers import RemovePasswordDocumentsSerializer
from documents.serialisers import ReprocessDocumentsSerializer
from documents.serialisers import RotateDocumentsSerializer
from documents.serialisers import RunTaskSerializer
from documents.serialisers import RunZoneOcrDocumentsSerializer
from documents.serialisers import RunZoneOcrResponseSerializer
from documents.serialisers import RunZoneOcrSerializer
from documents.serialisers import SavedViewSerializer
from documents.serialisers import SearchResultSerializer
from documents.serialisers import SerializerWithPerms
from documents.serialisers import ShareLinkBundleSerializer
from documents.serialisers import ShareLinkSerializer
from documents.serialisers import StoragePathSerializer
from documents.serialisers import StoragePathTestSerializer
from documents.serialisers import TagSerializer
from documents.serialisers import TaskSerializerV9
from documents.serialisers import TaskSerializerV10
from documents.serialisers import TaskSummarySerializer
from documents.serialisers import TrashSerializer
from documents.serialisers import UiSettingsViewSerializer
from documents.serialisers import WorkflowActionSerializer
from documents.serialisers import WorkflowSerializer
from documents.serialisers import WorkflowTriggerSerializer
from documents.signals import document_updated
from documents.tasks import build_share_link_bundle
from documents.tasks import consume_file
from documents.tasks import empty_trash
from documents.tasks import llmindex_index
from documents.tasks import sanity_check
from documents.tasks import train_classifier
from documents.tasks import update_document_parent_tags
from documents.utils import get_boolean
from documents.versioning import VersionResolutionError
from documents.versioning import annotate_effective_content
from documents.versioning import get_latest_version_for_root
from documents.versioning import get_request_version_param
from documents.versioning import get_root_document
from documents.versioning import latest_version_content_prefetch
from documents.versioning import resolve_effective_document
from documents.versioning import resolve_requested_version_for_root
from documents.versioning import version_metadata_prefetch
from documents.versioning import versions_newest_first
from paperless import version
from paperless.celery import app as celery_app
from paperless.config import AIConfig
from paperless.config import GeneralConfig
from paperless.config import RemoteOCRConfig
from paperless.models import ApplicationConfiguration
from paperless.parsers.registry import get_parser_registry
from paperless.parsers.remote import RemoteEngineConfig
from paperless.serialisers import GroupSerializer
from paperless.serialisers import UserSerializer
from paperless.views import StandardPagination
from paperless_ai.exceptions import LLMProviderError
from paperless_ai.exceptions import LLMTimeoutError
from paperless_mail.models import MailAccount
from paperless_mail.models import MailRule
from paperless_mail.oauth import PaperlessMailOAuth2Manager
from paperless_mail.serialisers import MailAccountSerializer
from paperless_mail.serialisers import MailRuleSerializer

if settings.AUDIT_LOG_ENABLED:
    from auditlog.models import LogEntry

if TYPE_CHECKING:
    from paperless_ai.base_model import TaxonomyChoiceDict


logger = logging.getLogger("paperless.api")

# Crossover point for intersect_and_order: below this count use a targeted
# IN-clause query; at or above this count fall back to a full-table scan +
# Python set intersection.  The IN-clause is faster for small result sets but
# degrades on SQLite with thousands of parameters.  PostgreSQL handles large IN
# clauses efficiently, so this threshold mainly protects SQLite users.
_TANTIVY_INTERSECT_THRESHOLD = 5_000
_TANTIVY_SEARCH_PARAM_NAMES = ("text", "title_search", "query", "more_like_id")
_TANTIVY_COMBINABLE_SEARCH_PARAMS = ({"text", "query"}, {"title_search", "query"})

# whoosh-compat's fieldname tagger (used only for SearchMode.QUERY, via the
# whoosh grammar in parse_user_query) is O(n^2) in plain word characters:
# measured at ~0.96s/10k chars, ~3.67s/20k, ~14.4s/40k against the real field
# registry. Django's DATA_UPLOAD_MAX_MEMORY_SIZE default (2.5 MB) does not
# bound this on the POST-body selection-filter path, so an unbounded query
# is a single-request CPU exhaustion vector. 4096 chars caps the worst case
# at roughly 0.16s (quadratic extrapolation from the measurements above),
# far beyond any plausible hand-typed advanced query, while still being fast
# enough to absorb inside a request handler. Applied to all three modes at
# this shared choke point: TEXT and TITLE route through simple_search_tokens
# instead and measure linear even at 20k chars, so the cap is hygiene for
# them, not a fix, but a single limit here is simpler than one exemption.
# Not exposed as a PAPERLESS_* setting: this is a hard security boundary,
# not a tunable, and a raisable ceiling would let a misconfiguration
# reintroduce the exact hazard this exists to close.
_MAX_QUERY_LENGTH: Final[int] = 4096


def _validate_tantivy_search_params(active: list[str]) -> None:
    # may also have a filter query alongside a simple search e.g. relative dates
    if len(active) > 1 and set(active) not in _TANTIVY_COMBINABLE_SEARCH_PARAMS:
        raise ValidationError(
            {
                "detail": _(
                    "Specify only one of text, title_search, query, or more_like_id.",
                ),
            },
        )


def _get_tantivy_query_and_mode(params):
    from documents.search import QueryTooLongError
    from documents.search import SearchMode

    if "text" in params:
        raw, mode = str(params["text"]), SearchMode.TEXT
    elif "title_search" in params:
        raw, mode = str(params["title_search"]), SearchMode.TITLE
    elif "query" in params:
        raw, mode = str(params["query"]), SearchMode.QUERY
    else:
        return None  # pragma: no cover

    filter_query = (
        str(params["query"])
        if mode is not SearchMode.QUERY and "query" in params
        else None
    )
    for value in (raw, filter_query):
        if value is not None and len(value) > _MAX_QUERY_LENGTH:
            raise QueryTooLongError(len(value), _MAX_QUERY_LENGTH)
    return raw, mode, filter_query


def _get_more_like_id(query_params: dict[str, Any], user: User | None) -> int:
    try:
        more_like_doc_id = int(query_params["more_like_id"])
        more_like_doc = Document.objects.select_related(
            "owner",
            "root_document__owner",
        ).get(pk=more_like_doc_id)
    except (TypeError, ValueError, Document.DoesNotExist):
        raise PermissionDenied(_("Invalid more_like_id"))

    if user and not has_perms_owner_aware(
        user,
        "view_document",
        more_like_doc,
    ):
        raise PermissionDenied(_("Insufficient permissions."))

    # Only root documents are indexed, a version stands for its root
    return more_like_doc.root_document_id or more_like_doc.pk


class SearchParams(NamedTuple):
    sort_field_name: str | None
    sort_reverse: bool
    use_tantivy_sort: bool
    page_num: int
    page_size: int


class SearchResultPage(NamedTuple):
    ordered_ids: list[int]
    hits: list[SearchHit]
    page_offset: int


class ResolvedRequestDocs(NamedTuple):
    request_doc: Document
    root_doc: Document


class IndexView(TemplateView):
    template_name = "index.html"

    def get_frontend_language(self):
        if hasattr(
            self.request.user,
            "ui_settings",
        ) and self.request.user.ui_settings.settings.get("language"):
            lang = self.request.user.ui_settings.settings.get("language")
        else:
            lang = get_language()
        # This is here for the following reason:
        # Django identifies languages in the form "en-us"
        # However, angular generates locales as "en-US".
        # this translates between these two forms.
        if "-" in lang:
            first = lang[: lang.index("-")]
            second = lang[lang.index("-") + 1 :]
            return f"{first}-{second.upper()}"
        return lang

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cookie_prefix"] = settings.COOKIE_PREFIX
        context["username"] = self.request.user.username
        context["full_name"] = self.request.user.get_full_name()
        context["styles_css"] = f"frontend/{self.get_frontend_language()}/styles.css"
        context["polyfills_js"] = (
            f"frontend/{self.get_frontend_language()}/polyfills.js"
        )
        context["main_js"] = f"frontend/{self.get_frontend_language()}/main.js"
        context["webmanifest"] = (
            f"frontend/{self.get_frontend_language()}/manifest.webmanifest"
        )
        context["apple_touch_icon"] = (
            f"frontend/{self.get_frontend_language()}/apple-touch-icon.png"
        )
        return context


class PassUserMixin(GenericAPIView[Any]):
    # Pass a user object to serializer.
    # (Comment, not docstring: drf-spectacular would use it as the description
    # of every inheriting view's operations.)

    def get_serializer(self, *args, **kwargs):
        serializer_class = self.get_serializer_class()
        if isinstance(serializer_class, type) and issubclass(
            serializer_class,
            SerializerWithPerms,
        ):
            kwargs.setdefault("user", self.request.user)
            try:
                full_perms = get_boolean(
                    str(self.request.query_params.get("full_perms", "false")),
                )
            except ValueError:
                full_perms = False
            kwargs.setdefault(
                "full_perms",
                full_perms,
            )
        return super().get_serializer(*args, **kwargs)


class BulkPermissionMixin:
    # Prefetch Django-Guardian permissions for a list before serialization, to
    # avoid N+1 queries.

    def get_serializer_context(self):
        """
        Get all permissions of the current list of objects at once and pass them to the serializer.
        This avoid fetching permissions object by object in database.
        """
        context = super().get_serializer_context()

        if getattr(self, "swagger_fake_view", False):
            # Schema generation only needs the serializer shape; without a
            # paginated page we'd otherwise scan the entire queryset below.
            return context

        if getattr(self, "action", None) != "list":
            # Batching only pays off across a page of objects; for single-object
            # actions (retrieve, update, ...) the per-object fallback in
            # get_user_can_change()/get_permissions() is cheap and avoids scanning
            # the whole queryset here.
            return context

        # Check which objects are being paginated
        page = getattr(self, "paginator", None)
        if page and hasattr(page, "page"):
            queryset = page.page.object_list
        elif hasattr(self, "page"):
            queryset = self.page
        else:
            queryset = self.filter_queryset(self.get_queryset())

        context["permission_grantees"] = get_permission_grantees(
            self.queryset.model,
            [obj.pk for obj in queryset],
        )

        return context


class PermissionsAwareDocumentCountMixin(BulkPermissionMixin, PassUserMixin):
    # Mixin to add document count to queryset, permissions-aware if needed.

    # Direct FK/M2M relation name from this model to Document, used for the
    # cheap Count(filter=...) path (Correspondent, DocumentType, StoragePath).
    document_count_related_name: str = "documents"

    # Set both of these instead, for models that only reach Document through
    # an M2M/through-model table (Tag, CustomField). A plain Count(filter=...)
    # over such a relation is fine for a direct FK, but forces a much more
    # expensive plan once an M2M bridge table is involved -- see
    # annotate_document_count_for_related_queryset() for why.
    document_count_through: type[Model] | None = None
    document_count_source_field: str | None = None

    def _get_document_count_source_field(self) -> str:
        if self.document_count_source_field is None:
            msg = (
                "document_count_source_field must be set when "
                "document_count_through is configured"
            )
            raise ValueError(msg)
        return self.document_count_source_field

    def get_document_count_filter(self):
        request = getattr(self, "request", None)
        user = getattr(request, "user", None) if request else None
        return get_document_count_filter_for_user(
            user,
            related_name=self.document_count_related_name,
        )

    def get_queryset(self):
        base_qs = super().get_queryset()

        if self.document_count_through:
            user = getattr(getattr(self, "request", None), "user", None)
            return annotate_document_count_for_related_queryset(
                base_qs,
                through_model=self.document_count_through,
                related_object_field=self._get_document_count_source_field(),
                user=user,
            )

        filter = self.get_document_count_filter()
        return base_qs.annotate(
            document_count=Count(
                self.document_count_related_name,
                filter=filter,
                distinct=True,
            ),
        )


@extend_schema_view(**generate_object_with_permissions_schema(CorrespondentSerializer))
class CorrespondentViewSet(
    PermissionsAwareDocumentCountMixin,
    ModelViewSet[Correspondent],
):
    model = Correspondent

    queryset = Correspondent.objects.select_related("owner").order_by(Lower("name"))

    serializer_class = CorrespondentSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = CorrespondentFilterSet
    ordering_fields = (
        "name",
        "matching_algorithm",
        "match",
        "document_count",
        "last_correspondence",
    )

    def list(self, request, *args, **kwargs):
        if request.query_params.get("last_correspondence", None):
            self.queryset = self.queryset.annotate(
                last_correspondence=Max(
                    "documents__created",
                    filter=self.get_document_count_filter(),
                ),
            )
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        self.queryset = self.queryset.annotate(
            last_correspondence=Max(
                "documents__created",
                filter=self.get_document_count_filter(),
            ),
        )
        return super().retrieve(request, *args, **kwargs)


def _with_tag_descendants(tags: QuerySet[Tag]) -> QuerySet[Tag]:
    """Include every tag that deleting the selected tags will affect."""
    tag_ids = set()
    for tag in tags:
        tag_ids.add(tag.pk)
        tag_ids.update(tag.get_descendants_pks())
    return Tag.objects.filter(pk__in=tag_ids)


@extend_schema_view(**generate_object_with_permissions_schema(TagSerializer))
class TagViewSet(PermissionsAwareDocumentCountMixin, ModelViewSet[Tag]):
    model = Tag
    serializer_class = TagSerializer
    document_count_through = Document.tags.through
    document_count_source_field = "tag_id"

    queryset = Tag.objects.select_related("owner").order_by(
        Lower("name"),
    )

    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = TagFilterSet
    ordering_fields = ("color", "name", "matching_algorithm", "match", "document_count")

    def perform_destroy(self, instance):
        tags = _with_tag_descendants(Tag.objects.filter(pk=instance.pk))
        if tags.exclude(
            pk__in=permitted_object_ids(self.request.user, Tag, "delete_tag"),
        ).exists():
            raise PermissionDenied(_("Insufficient permissions."))
        super().perform_destroy(instance)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["document_count_filter"] = self.get_document_count_filter()
        if hasattr(self, "_children_map"):
            context["children_map"] = self._children_map
        return context

    def list(self, request, *args, **kwargs):
        # Build a children map once to avoid per-parent queries in the serializer.
        queryset = self.filter_queryset(self.get_queryset())
        ordering = OrderingFilter().get_ordering(request, queryset, self) or (
            Lower("name"),
        )
        queryset = queryset.order_by(*ordering)

        all_tags = list(queryset)
        descendant_pks = Tag.get_hierarchy().descendants(t.pk for t in all_tags)

        if descendant_pks:
            user = getattr(getattr(self, "request", None), "user", None)
            children_source = list(
                annotate_document_count_for_related_queryset(
                    Tag.objects.filter(
                        pk__in=descendant_pks | {t.pk for t in all_tags},
                    )
                    .filter(pk__in=permitted_object_ids(user, Tag, "view_tag"))
                    .select_related("owner"),
                    through_model=self.document_count_through,
                    related_object_field=self._get_document_count_source_field(),
                    user=user,
                ).order_by(*ordering),
            )
        else:
            children_source = all_tags

        children_map = {}
        for tag in children_source:
            children_map.setdefault(tag.tn_parent_id, []).append(tag)
        self._children_map = children_map

        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page, many=True)
        response = self.get_paginated_response(serializer.data)
        response.data["display_count"] = len(children_source)
        api_version = int(request.version or settings.REST_FRAMEWORK["DEFAULT_VERSION"])
        if descendant_pks and api_version < 10:
            # Include children in the "all" field, if needed
            response.data["all"] = [tag.pk for tag in children_source]
        return response

    def perform_update(self, serializer):
        old_parent = self.get_object().get_parent()
        tag = serializer.save()
        new_parent = tag.get_parent()
        if new_parent and old_parent != new_parent:
            update_document_parent_tags(tag, new_parent)


@extend_schema_view(**generate_object_with_permissions_schema(DocumentTypeSerializer))
class DocumentTypeViewSet(
    PermissionsAwareDocumentCountMixin,
    ModelViewSet[DocumentType],
):
    model = DocumentType

    queryset = DocumentType.objects.select_related("owner").order_by(Lower("name"))

    serializer_class = DocumentTypeSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = DocumentTypeFilterSet
    ordering_fields = ("name", "matching_algorithm", "match", "document_count")


@extend_schema_serializer(
    component_name="EmailDocumentRequest",
    exclude_fields=("documents",),
)
class EmailDocumentDetailSchema(EmailSerializer):
    pass


@extend_schema_view(
    retrieve=extend_schema(
        description="Retrieve a single document",
        responses={
            200: DocumentSerializer(all_fields=True),
            400: None,
        },
        parameters=[
            OpenApiParameter(
                name="full_perms",
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="fields",
                type=OpenApiTypes.STR,
                many=True,
                location=OpenApiParameter.QUERY,
            ),
        ],
    ),
    download=extend_schema(
        description="Download the document",
        parameters=[
            OpenApiParameter(
                name="original",
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="follow_formatting",
                description="Whether or not to use the filename on disk",
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
            ),
        ],
        responses={200: OpenApiTypes.BINARY},
    ),
    history=extend_schema(
        description="View the document history",
        responses={
            200: inline_serializer(
                name="LogEntry",
                many=True,
                fields={
                    "id": serializers.IntegerField(),
                    "timestamp": serializers.DateTimeField(),
                    "action": serializers.CharField(),
                    "changes": serializers.DictField(),
                    "actor": inline_serializer(
                        name="Actor",
                        fields={
                            "id": serializers.IntegerField(),
                            "username": serializers.CharField(),
                        },
                    ),
                },
            ),
            400: None,
            403: None,
            404: None,
        },
    ),
    metadata=extend_schema(
        description="View the document metadata",
        responses={
            200: inline_serializer(
                name="Metadata",
                fields={
                    "original_checksum": serializers.CharField(),
                    "original_size": serializers.IntegerField(),
                    "original_mime_type": serializers.CharField(),
                    "media_filename": serializers.CharField(),
                    "has_archive_version": serializers.BooleanField(),
                    "original_metadata": serializers.ListField(
                        child=inline_serializer(
                            name="OriginalMetadataEntry",
                            fields={
                                "namespace": serializers.CharField(),
                                "prefix": serializers.CharField(),
                                "key": serializers.CharField(),
                                "value": serializers.CharField(),
                            },
                        ),
                    ),
                    "archive_checksum": serializers.CharField(
                        allow_null=True,
                        required=False,
                    ),
                    "archive_media_filename": serializers.CharField(
                        allow_null=True,
                        required=False,
                    ),
                    "original_filename": serializers.CharField(),
                    "archive_size": serializers.IntegerField(
                        allow_null=True,
                        required=False,
                    ),
                    "archive_metadata": serializers.ListField(
                        child=inline_serializer(
                            name="ArchiveMetadataEntry",
                            fields={
                                "namespace": serializers.CharField(),
                                "prefix": serializers.CharField(),
                                "key": serializers.CharField(),
                                "value": serializers.CharField(),
                            },
                        ),
                        allow_null=True,
                        required=False,
                    ),
                    "lang": serializers.CharField(),
                    "barcodes": DocumentBarcodeSerializer(many=True),
                },
            ),
            HTTPStatus.BAD_REQUEST: None,
            HTTPStatus.FORBIDDEN: None,
            HTTPStatus.NOT_FOUND: None,
        },
    ),
    notes=extend_schema(
        description="View, add, or delete notes for the document",
        methods=["GET", "POST", "DELETE"],
        request=NoteCreateSerializer,
        parameters=[
            OpenApiParameter(
                name="id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Note ID to delete (used only for DELETE requests)",
            ),
        ],
        responses={
            200: NotesSerializer(many=True),
            400: None,
            403: None,
            404: None,
        },
    ),
    suggestions=extend_schema(
        description="View suggestions for the document",
        responses={
            200: inline_serializer(
                name="Suggestions",
                fields={
                    "correspondents": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "tags": serializers.ListField(child=serializers.IntegerField()),
                    "document_types": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "storage_paths": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "dates": serializers.ListField(child=serializers.CharField()),
                },
            ),
            400: None,
            403: None,
            404: None,
        },
    ),
    ai_suggestions=extend_schema(
        description="View AI suggestions for the document",
        responses={
            200: inline_serializer(
                name="AISuggestions",
                fields={
                    "title": serializers.CharField(allow_null=True),
                    "correspondents": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "suggested_correspondents": serializers.ListField(
                        child=serializers.CharField(),
                    ),
                    "tags": serializers.ListField(child=serializers.IntegerField()),
                    "suggested_tags": serializers.ListField(
                        child=serializers.CharField(),
                    ),
                    "document_types": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "suggested_document_types": serializers.ListField(
                        child=serializers.CharField(),
                    ),
                    "storage_paths": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                    "suggested_storage_paths": serializers.ListField(
                        child=serializers.CharField(),
                    ),
                    "dates": serializers.ListField(child=serializers.CharField()),
                },
            ),
            400: None,
            403: None,
            404: None,
        },
    ),
    thumb=extend_schema(
        description="View the document thumbnail",
        responses={200: OpenApiTypes.BINARY},
    ),
    preview=extend_schema(
        description="View the document preview",
        responses={200: OpenApiTypes.BINARY},
    ),
    share_links=extend_schema(
        operation_id="document_share_links",
        description="View share links for the document",
        parameters=[
            OpenApiParameter(
                name="id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
            ),
        ],
        responses={
            200: {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "created": {"type": "string", "format": "date-time"},
                        "expiration": {"type": "string", "format": "date-time"},
                        "slug": {"type": "string"},
                    },
                },
            },
            400: None,
            403: None,
            404: None,
        },
    ),
    email_document=extend_schema(
        description="Email the document to one or more recipients as an attachment.",
        request=EmailDocumentDetailSchema,
        responses={
            200: inline_serializer(
                name="EmailDocumentResponse",
                fields={"message": serializers.CharField()},
            ),
            400: None,
            403: None,
            404: None,
            500: None,
        },
        deprecated=True,
    ),
    email_documents=extend_schema(
        operation_id="email_documents",
        description="Email one or more documents as attachments to one or more recipients.",
        request=EmailSerializer,
        responses={
            200: inline_serializer(
                name="EmailDocumentsResponse",
                fields={"message": serializers.CharField()},
            ),
            400: None,
            403: None,
            404: None,
            500: None,
        },
    ),
)
class DocumentViewSet(
    BulkPermissionMixin,
    PassUserMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
    DestroyModelMixin,
    ListModelMixin,
    GenericViewSet[Document],
):
    model = Document
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        SearchFilter,
        DocumentsOrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = DocumentFilterSet
    search_fields = ("title", "correspondent__name", "effective_content")
    ordering_fields = (
        "id",
        "title",
        "correspondent__name",
        "document_type__name",
        "storage_path__name",
        "created",
        "modified",
        "added",
        "archive_serial_number",
        "num_notes",
        "owner",
        "page_count",
        "custom_field_",
    )

    # Bound the IN clauses used for search results and through-table lookups.
    selection_data_batch_size = 10_000

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Only ASCII digits can be a document id, reject anything else here, before
        # any action calls int() on it
        pk = kwargs.get("pk")
        if pk is not None and not (pk.isascii() and pk.isdigit()):
            raise Http404

    def _get_selection_data_for_queryset(
        self,
        queryset: QuerySet[Document],
        *,
        search_ids: list[int] | None = None,
    ) -> dict[str, list[dict[str, int]]]:
        # Keep permission and filter predicates at document granularity.
        # Reusing the filtered queryset as a subquery for each count is slow.
        rows = (
            queryset.order_by()
            .prefetch_related(None)
            .values_list(
                "pk",
                "correspondent_id",
                "document_type_id",
                "storage_path_id",
            )
        )
        batch_size = self.selection_data_batch_size

        def document_rows():
            if search_ids is None:
                yield from rows.iterator()
            else:
                for start in range(0, len(search_ids), batch_size):
                    yield from rows.filter(
                        pk__in=search_ids[start : start + batch_size],
                    ).iterator()

        correspondents: Counter[int | None] = Counter()
        document_types: Counter[int | None] = Counter()
        storage_paths: Counter[int | None] = Counter()
        document_ids: set[int] = set()
        for pk, correspondent, document_type, storage_path in document_rows():
            # Filters that join multi-valued relations can repeat a document.
            if pk in document_ids:
                continue
            document_ids.add(pk)
            correspondents[correspondent] += 1
            document_types[document_type] += 1
            storage_paths[storage_path] += 1

        tags: Counter[int | None] = Counter()
        custom_fields: Counter[int | None] = Counter()
        ids = iter(document_ids)
        while batch := list(islice(ids, batch_size)):
            for model, field, counts in (
                (Document.tags.through, "tag_id", tags),
                (CustomFieldInstance, "field_id", custom_fields),
            ):
                counts.update(
                    dict(
                        model.objects.filter(document_id__in=batch)
                        .order_by()
                        .values_list(field)
                        .annotate(document_count=Count("document_id")),
                    ),
                )

        def selection(model: type[Model], counts: Counter[int | None]):
            return [
                {"id": pk, "document_count": counts[pk]}
                for pk in model._default_manager.values_list("pk", flat=True)
            ]

        return {
            "selected_correspondents": selection(Correspondent, correspondents),
            "selected_tags": selection(Tag, tags),
            "selected_document_types": selection(DocumentType, document_types),
            "selected_storage_paths": selection(StoragePath, storage_paths),
            "selected_custom_fields": selection(CustomField, custom_fields),
        }

    @classmethod
    def _content_filter_params(cls) -> tuple[str, ...]:
        """
        Query params whose filtering needs effective_content evaluated in SQL
        against every candidate row -- see
        _needs_effective_content_annotation(). Derived rather than
        hand-maintained so a new content-filtering param counts automatically.
        """
        params = [
            name
            for name, f in DocumentFilterSet.declared_filters.items()
            if isinstance(f, (TitleContentFilter, EffectiveContentFilter))
        ]
        if "effective_content" in cls.search_fields:
            params.append(SearchFilter().search_param)
        return tuple(params)

    def _needs_effective_content_annotation(self) -> bool:
        # effective_content is a per-row correlated subquery resolving each
        # document's latest version. Filtering *on* it forces the database to
        # evaluate it for every candidate row before reaching the LIMIT, which
        # the root_document_id self-join makes pathological on MariaDB
        # specifically once real candidate counts get large; otherwise the
        # "versions" prefetch + Document.get_effective_content() resolves only
        # the page that survives pagination. Every param here is deprecated in
        # favor of the Tantivy-backed search endpoint (see filters.py's
        # TitleContentFilter/EffectiveContentFilter docs), so pay that cost
        # only when one is actually used. Blank values don't count, matching
        # how those filters themselves no-op on them -- an empty `?search=`
        # applies no predicate.
        params = self.request.query_params
        return any(
            params.get(param, "").strip() for param in self._content_filter_params()
        )

    def _requested_fields(self) -> list[str] | None:
        # The sparse-fieldset `fields` param, as DynamicFieldsModelSerializer
        # wants it: None means "no restriction, serialize everything", which
        # a blank value means too. get_queryset() and get_serializer() both
        # branch on this, and they have to read it identically -- a queryset
        # that skips the content prefetch for a response that still
        # serializes content reintroduces get_effective_content()'s
        # per-instance fallback.
        fields_param = self.request.query_params.get("fields")
        return fields_param.split(",") if fields_param else None

    def _needs_effective_content_prefetch(self) -> bool:
        # The prefetch spares get_effective_content() a per-instance fallback
        # query, but only earns itself when content can reach the response.
        fields = self._requested_fields()
        return fields is None or "content" in fields

    def get_queryset(self):
        # A correlated subquery avoids the LEFT JOIN + Count() this used to
        # be, which forced a GROUP BY aggregate over every matching document
        # before the query could even be sorted or limited.
        note_count = Subquery(
            Note.objects.filter(document=OuterRef("pk"))
            .order_by()
            .values("document")
            .annotate(count=Count("pk"))
            .values("count"),
            output_field=IntegerField(),
        )
        # No .distinct() here: nothing in this base queryset can produce
        # duplicate document rows (select_related below is all FK-to-PK;
        # permission filtering is a boolean id__in predicate, not a join).
        # M2M-based filters that *do* introduce a join (e.g. tags__id__in)
        # already call .distinct() themselves where they need it -- see
        # ObjectFilter.filter(). A blanket .distinct() here forces the
        # database to fully sort and dedupe every visible document before
        # it can apply LIMIT, which is disastrous at scale.
        prefetches = [
            version_metadata_prefetch(),
            "tags",
            Prefetch(
                "custom_fields",
                queryset=CustomFieldInstance.objects.select_related("field"),
            ),
            # NotesSerializer nests the author, this avoids query per note
            Prefetch("notes", queryset=Note.objects.select_related("user")),
        ]
        if self._needs_effective_content_prefetch():
            prefetches.append(latest_version_content_prefetch())
        queryset = (
            Document.objects.filter(root_document__isnull=True)
            .order_by("-created", "-id")
            .annotate(num_notes=Coalesce(note_count, 0))
            .select_related("correspondent", "storage_path", "document_type", "owner")
            .prefetch_related(*prefetches)
        )
        if self._needs_effective_content_annotation():
            queryset = annotate_effective_content(queryset)
        return queryset

    def get_serializer(self, *args, **kwargs):
        truncate_content = self.request.query_params.get("truncate_content", "False")
        kwargs.setdefault("context", self.get_serializer_context())
        kwargs.setdefault("fields", self._requested_fields())
        kwargs.setdefault("truncate_content", truncate_content.lower() in ["true", "1"])
        try:
            full_perms = get_boolean(
                str(self.request.query_params.get("full_perms", "false")),
            )
        except ValueError:
            full_perms = False
        kwargs.setdefault(
            "full_perms",
            full_perms,
        )
        return super().get_serializer(*args, **kwargs)

    @extend_schema(
        operation_id="documents_root",
        responses=inline_serializer(
            name="DocumentRootResponse",
            fields={
                "root_id": serializers.IntegerField(),
            },
        ),
    )
    @action(methods=["get"], detail=True, url_path="root")
    def root(self, request, pk=None):
        try:
            doc = Document.global_objects.select_related(
                "owner",
                "root_document",
            ).get(pk=pk)
        except Document.DoesNotExist:
            raise Http404

        root_doc = get_root_document(doc)
        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "view_document",
            root_doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        return Response({"root_id": root_doc.id})

    def retrieve(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        response = super().retrieve(request, *args, **kwargs)
        if (
            "version" not in request.query_params
            or not isinstance(response.data, dict)
            or not ({"content", "page_count"} & response.data.keys())
        ):
            return response

        root_doc = self.get_object()
        content_doc = self._resolve_file_doc(root_doc, request)
        if "content" in response.data:
            response.data["content"] = content_doc.content or ""
        if "page_count" in response.data:
            response.data["page_count"] = content_doc.page_count
        return response

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        root_doc = self.get_object()
        content_doc = (
            self._resolve_file_doc(root_doc, request)
            if "version" in request.query_params
            else get_latest_version_for_root(root_doc)
        )
        content_updated = "content" in request.data
        updated_content = request.data.get("content") if content_updated else None

        data = request.data.copy()
        serializer_partial = partial
        if content_updated and content_doc.id != root_doc.id:
            if updated_content is None:
                raise ValidationError({"content": ["This field may not be null."]})
            data.pop("content", None)
            serializer_partial = True

        serializer = self.get_serializer(
            root_doc,
            data=data,
            partial=serializer_partial,
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        # The response must reflect the post-move filename and modified time
        flush_pending_file_moves()

        if content_updated and content_doc.id != root_doc.id:
            content_doc.content = (
                str(updated_content) if updated_content is not None else ""
            )
            content_doc.save(update_fields=["content", "modified"])

        try:
            refreshed_doc = self.get_queryset().get(pk=root_doc.pk)
        except Document.DoesNotExist:
            # Trashed by a concurrent request after our write committed
            raise Http404
        response_data = self.get_serializer(refreshed_doc).data
        if "version" in request.query_params and "content" in response_data:
            response_data["content"] = content_doc.content
        response = Response(response_data)

        from documents.search import get_backend

        document_updated.send(
            sender=self.__class__,
            document=refreshed_doc,
        )

        # Index the final workflow state, including deletion.
        backend = get_backend()
        final_doc = Document.objects.filter(pk=root_doc.pk).first()
        if final_doc is None:
            backend.remove(root_doc.pk)
        else:
            backend.add_or_update(final_doc)

        return response

    def list(self, request, *args, **kwargs):
        if not get_boolean(
            str(request.query_params.get("include_selection_data", "false")),
        ):
            return super().list(request, *args, **kwargs)

        queryset = self.filter_queryset(self.get_queryset())
        selection_data = self._get_selection_data_for_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
            response.data["selection_data"] = selection_data
            return response

        serializer = self.get_serializer(queryset, many=True)
        return Response({"results": serializer.data, "selection_data": selection_data})

    def destroy(self, request, *args, **kwargs):
        from documents.search import get_backend

        get_backend().remove(self.get_object().pk)
        try:
            return super().destroy(request, *args, **kwargs)
        except Exception as e:
            if "Data too long for column" in str(e):
                logger.warning(
                    "Detected a possible incompatible database column. See https://docs.paperless-ngx.com/troubleshooting/#convert-uuid-field",
                )
            logger.error(f"Error deleting document: {e!s}")
            return HttpResponseBadRequest(
                "Error deleting document, check logs for more detail.",
            )

    @staticmethod
    def original_requested(request):
        return (
            "original" in request.query_params
            and request.query_params["original"] == "true"
        )

    def _resolve_file_doc(self, root_doc: Document, request):
        version_requested = get_request_version_param(request) is not None
        resolution = resolve_requested_version_for_root(
            root_doc,
            request,
            include_deleted=version_requested,
        )
        if resolution.error == VersionResolutionError.INVALID:
            raise NotFound("Invalid version parameter")
        if resolution.document is None:
            raise Http404
        return resolution.document

    def _get_effective_file_doc(
        self,
        request_doc: Document,
        root_doc: Document,
        request: Request,
    ) -> Document:
        if (
            request_doc.root_document_id is not None
            and get_request_version_param(request) is None
        ):
            return request_doc
        return self._resolve_file_doc(root_doc, request)

    def _resolve_request_and_root_doc(
        self,
        pk,
        request: Request,
        *,
        include_deleted: bool = False,
    ) -> ResolvedRequestDocs | HttpResponseForbidden:
        manager = Document.global_objects if include_deleted else Document.objects
        try:
            request_doc = manager.select_related(
                "owner",
                "root_document",
            ).get(id=pk)
        except Document.DoesNotExist:
            raise Http404

        root_doc = get_root_document(
            request_doc,
            include_deleted=include_deleted,
        )
        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "view_document",
            root_doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")
        return ResolvedRequestDocs(request_doc=request_doc, root_doc=root_doc)

    def file_response(self, pk, request, disposition):
        resolved = self._resolve_request_and_root_doc(
            pk,
            request,
            include_deleted=True,
        )
        if isinstance(resolved, HttpResponseForbidden):
            return resolved
        file_doc = self._get_effective_file_doc(
            resolved.request_doc,
            resolved.root_doc,
            request,
        )
        return serve_file(
            doc=file_doc,
            use_archive=not self.original_requested(request)
            and file_doc.has_archive_version,
            disposition=disposition,
            follow_formatting=request.query_params.get("follow_formatting", False),
        )

    def get_metadata(self, file, mime_type):
        if not Path(file).is_file():
            return None

        parser_class = get_parser_registry().get_parser_for_file(
            mime_type,
            Path(file).name,
            Path(file),
        )
        if parser_class:
            try:
                with parser_class() as parser:
                    return parser.extract_metadata(file, mime_type)
            except Exception:  # pragma: no cover
                logger.exception(f"Issue getting metadata for {file}")
                return []
        else:  # pragma: no cover
            logger.warning(f"No parser for {mime_type}")
            return []

    def get_filesize(self, filename):
        if Path(filename).is_file():
            return Path(filename).stat().st_size
        return None

    @action(methods=["get"], detail=True, filter_backends=[])
    @method_decorator(cache_control(no_cache=True))
    @method_decorator(
        condition(etag_func=metadata_etag, last_modified_func=metadata_last_modified),
    )
    def metadata(self, request, pk=None):
        resolved = self._resolve_request_and_root_doc(pk, request)
        if isinstance(resolved, HttpResponseForbidden):
            return resolved

        # Choose the effective document (newest version by default,
        # or explicit via ?version=).
        doc = self._get_effective_file_doc(
            resolved.request_doc,
            resolved.root_doc,
            request,
        )

        document_cached_metadata = get_metadata_cache(doc.pk)

        archive_metadata = None
        archive_filesize = (
            self.get_filesize(doc.archive_path) if doc.has_archive_version else None
        )
        if document_cached_metadata is not None:
            original_metadata = document_cached_metadata.original_metadata
            archive_metadata = document_cached_metadata.archive_metadata
            refresh_metadata_cache(doc.pk)
        else:
            original_metadata = self.get_metadata(doc.source_path, doc.mime_type)

            if doc.has_archive_version:
                archive_metadata = self.get_metadata(
                    doc.archive_path,
                    "application/pdf",
                )
            set_metadata_cache(doc, original_metadata, archive_metadata)

        meta = {
            "original_checksum": doc.checksum,
            "original_size": self.get_filesize(doc.source_path),
            "original_mime_type": doc.mime_type,
            "media_filename": doc.filename,
            "has_archive_version": doc.has_archive_version,
            "original_metadata": original_metadata,
            "archive_checksum": doc.archive_checksum,
            "archive_media_filename": doc.archive_filename,
            "original_filename": doc.original_filename,
            "archive_size": archive_filesize,
            "archive_metadata": archive_metadata,
            "barcodes": DocumentBarcodeSerializer(doc.barcodes.all(), many=True).data,
        }

        lang = "en"
        try:
            lang = detect(doc.content)
        except Exception:
            pass
        meta["lang"] = lang

        return Response(meta)

    @action(methods=["get"], detail=True, filter_backends=[])
    @method_decorator(cache_control(no_cache=True))
    @method_decorator(
        condition(
            etag_func=suggestions_etag,
            last_modified_func=suggestions_last_modified,
        ),
    )
    def suggestions(self, request, pk=None):
        doc = get_object_or_404(
            Document.objects.select_related(
                "owner",
                "root_document__owner",
            ).prefetch_related("versions"),
            pk=pk,
        )
        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "change_document",
            doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        document_suggestions = get_suggestion_cache(doc.pk)

        if document_suggestions is not None:
            refresh_suggestions_cache(doc.pk)
            return Response(document_suggestions.suggestions)

        classifier = load_classifier()

        dates = []
        if settings.NUMBER_OF_SUGGESTED_DATES > 0:
            with get_date_parser() as date_parser:
                gen = date_parser.parse(doc.filename, doc.content)
                dates = sorted(
                    {
                        i
                        for i in itertools.islice(
                            gen,
                            settings.NUMBER_OF_SUGGESTED_DATES,
                        )
                    },
                )

        resp_data = {
            "correspondents": [
                c.id for c in match_correspondents(doc, classifier, request.user)
            ],
            "tags": [t.id for t in match_tags(doc, classifier, request.user)],
            "document_types": [
                dt.id for dt in match_document_types(doc, classifier, request.user)
            ],
            "storage_paths": [
                dt.id for dt in match_storage_paths(doc, classifier, request.user)
            ],
            "dates": [date.strftime("%Y-%m-%d") for date in dates if date is not None],
        }

        # Cache the suggestions and the classifier hash for later
        set_suggestions_cache(doc.pk, resp_data, classifier)

        return Response(resp_data)

    @action(
        methods=["get"],
        detail=True,
        filter_backends=[],
        url_path="ai_suggestions",
    )
    @method_decorator(cache_control(no_cache=True))
    def ai_suggestions(self, request, pk=None):
        doc = get_object_or_404(
            Document.objects.select_related(
                "owner",
                "root_document__owner",
            ).prefetch_related("versions"),
            pk=pk,
        )
        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "change_document",
            doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        ai_config = AIConfig()
        if not ai_config.ai_enabled:
            return HttpResponseBadRequest("AI is required for this feature")

        from paperless_ai.ai_classifier import get_ai_document_classification
        from paperless_ai.ai_classifier import get_llm_output_language
        from paperless_ai.matching import extract_unmatched_names
        from paperless_ai.matching import match_correspondents_by_name
        from paperless_ai.matching import match_document_types_by_name
        from paperless_ai.matching import match_storage_paths_by_name
        from paperless_ai.matching import match_tags_by_name
        from paperless_ai.matching import resolve_correspondent_ids
        from paperless_ai.matching import resolve_document_type_ids
        from paperless_ai.matching import resolve_storage_path_ids
        from paperless_ai.matching import resolve_tag_ids

        output_language = get_llm_output_language(
            ai_config=ai_config,
            user=request.user,
        )
        llm_cache_backend = ":".join(
            part
            for part in (
                ai_config.llm_backend,
                ai_config.llm_model,
                ai_config.llm_endpoint,
                output_language,
                f"user={request.user.pk}",
            )
            if part
        )

        cached_llm_suggestions = get_llm_suggestion_cache(
            doc.pk,
            backend=llm_cache_backend,
        )

        if cached_llm_suggestions:
            # Only the raw model choices are cached, never resolved object
            # ids. resolve_choice() below still runs permission filtering
            # freshly for this requester on every request, cache hit or not,
            # so a resolved id cached for one user's visibility can never be
            # handed unfiltered to a second, less-privileged requester of
            # the same (backend + user-keyed) cache entry.
            refresh_llm_suggestions_cache(
                doc.pk,
                backend=llm_cache_backend,
            )
            llm_suggestions = cached_llm_suggestions.suggestions
        else:
            try:
                llm_suggestions = get_ai_document_classification(
                    doc,
                    request.user,
                    output_language,
                )
            except ValueError as exc:
                logger.exception(
                    "Invalid AI configuration while generating suggestions for "
                    "document %s: %s",
                    doc.pk,
                    exc,
                    exc_info=True,
                )
                raise ValidationError(
                    {"ai": [_("Invalid AI configuration.")]},
                ) from exc
            except LLMTimeoutError as exc:
                logger.exception(
                    "AI backend timed out while generating suggestions for "
                    "document %s: %s",
                    doc.pk,
                    exc,
                    exc_info=True,
                )
                return Response(
                    {"ai": [_("AI backend request timed out.")]},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            except LLMProviderError:
                logger.exception(
                    "AI backend rejected the request for document %s",
                    doc.pk,
                )
                return Response(
                    {
                        "ai": [
                            _(
                                "AI backend rejected the request. "
                                "Check logs for details.",
                            ),
                        ],
                    },
                    status=status.HTTP_502_BAD_GATEWAY,
                )
            set_llm_suggestions_cache(
                doc.pk,
                llm_suggestions,
                backend=llm_cache_backend,
            )

        tags_choice: TaxonomyChoiceDict = llm_suggestions["tags"]
        correspondents_choice: TaxonomyChoiceDict = llm_suggestions["correspondents"]
        document_types_choice: TaxonomyChoiceDict = llm_suggestions["document_types"]
        storage_paths_choice: TaxonomyChoiceDict = llm_suggestions["storage_paths"]

        def resolve_choice(
            choice: "TaxonomyChoiceDict",
            resolve_ids: Callable[[list[int], User], list],
            match_names: Callable[[list[str], User], list],
        ) -> list:
            """The ids the model picked from the candidates it was shown, plus
            name matches for the values it proposed as new. The schema allows
            the same object to satisfy both an existing_id and a new_name in
            one valid response, so results are deduplicated by pk (keeping
            first-seen order) rather than trusting the two lookups to be
            disjoint.
            """
            matched = resolve_ids(choice["existing_ids"], request.user) + match_names(
                choice["new_names"],
                request.user,
            )
            seen_ids: set[int] = set()
            deduped = []
            for obj in matched:
                if obj.pk in seen_ids:
                    continue
                seen_ids.add(obj.pk)
                deduped.append(obj)
            return deduped

        matched_tags = resolve_choice(
            tags_choice,
            resolve_tag_ids,
            match_tags_by_name,
        )
        matched_correspondents = resolve_choice(
            correspondents_choice,
            resolve_correspondent_ids,
            match_correspondents_by_name,
        )
        matched_types = resolve_choice(
            document_types_choice,
            resolve_document_type_ids,
            match_document_types_by_name,
        )
        matched_paths = resolve_choice(
            storage_paths_choice,
            resolve_storage_path_ids,
            match_storage_paths_by_name,
        )

        resp_data = {
            "title": llm_suggestions["title"],
            "tags": [t.id for t in matched_tags],
            "suggested_tags": extract_unmatched_names(
                tags_choice["new_names"],
                matched_tags,
            ),
            "correspondents": [c.id for c in matched_correspondents],
            "suggested_correspondents": extract_unmatched_names(
                correspondents_choice["new_names"],
                matched_correspondents,
            ),
            "document_types": [d.id for d in matched_types],
            "suggested_document_types": extract_unmatched_names(
                document_types_choice["new_names"],
                matched_types,
            ),
            "storage_paths": [s.id for s in matched_paths],
            "suggested_storage_paths": extract_unmatched_names(
                storage_paths_choice["new_names"],
                matched_paths,
            ),
            "dates": llm_suggestions["dates"],
        }

        return Response(resp_data)

    @action(methods=["get"], detail=True, filter_backends=[])
    @method_decorator(cache_control(no_cache=True))
    @method_decorator(
        condition(etag_func=preview_etag, last_modified_func=preview_last_modified),
    )
    def preview(self, request, pk=None):
        resolved = self._resolve_request_and_root_doc(pk, request, include_deleted=True)
        if isinstance(resolved, HttpResponseForbidden):
            return resolved

        try:
            file_doc = self._get_effective_file_doc(
                resolved.request_doc,
                resolved.root_doc,
                request,
            )

            return serve_file(
                doc=file_doc,
                use_archive=not self.original_requested(request)
                and file_doc.has_archive_version,
                disposition="inline",
            )
        except FileNotFoundError:
            raise Http404

    @action(methods=["get"], detail=True, filter_backends=[])
    @method_decorator(cache_control(no_cache=True))
    @method_decorator(
        condition(
            etag_func=thumbnail_etag,
            last_modified_func=thumbnail_last_modified,
        ),
    )
    def thumb(self, request, pk=None):
        resolved = self._resolve_request_and_root_doc(pk, request, include_deleted=True)
        if isinstance(resolved, HttpResponseForbidden):
            return resolved

        try:
            file_doc = self._get_effective_file_doc(
                resolved.request_doc,
                resolved.root_doc,
                request,
            )
            handle = file_doc.thumbnail_file

            return FileResponse(handle, content_type="image/webp")
        except FileNotFoundError:
            raise Http404

    @action(methods=["get"], detail=True)
    def download(self, request, pk=None):
        try:
            return self.file_response(pk, request, "attachment")
        except (FileNotFoundError, Document.DoesNotExist):
            raise Http404

    @action(
        methods=["get", "post", "delete"],
        detail=True,
        permission_classes=[PaperlessNotePermissions],
        pagination_class=None,
        filter_backends=[],
    )
    def notes(self, request, pk=None):
        currentUser = request.user
        try:
            doc = (
                Document.objects.select_related("owner", "root_document__owner")
                .only(
                    "pk",
                    "owner__id",
                    "root_document__id",
                    "root_document__owner__id",
                )
                .get(pk=pk)
            )
            if currentUser is not None and not has_perms_owner_aware(
                currentUser,
                "view_document",
                doc,
            ):
                return HttpResponseForbidden("Insufficient permissions to view notes")
        except Document.DoesNotExist:
            raise Http404

        serializer = self.get_serializer(doc)

        if request.method == "GET":
            try:
                notes = serializer.to_representation(doc).get("notes")
                return Response(notes)
            except Exception as e:
                logger.warning(f"An error occurred retrieving notes: {e!s}")
                return Response(
                    {"error": "Error retrieving notes, check logs for more detail."},
                )
        elif request.method == "POST":
            if currentUser is not None and not has_perms_owner_aware(
                currentUser,
                "change_document",
                doc,
            ):
                return HttpResponseForbidden(
                    "Insufficient permissions to create notes",
                )

            note_serializer = NoteCreateSerializer(data=request.data)
            note_serializer.is_valid(raise_exception=True)

            try:
                c = Note.objects.create(
                    document=doc,
                    note=note_serializer.validated_data["note"],
                    format=note_serializer.validated_data["format"],
                    user=currentUser,
                )
                # If audit log is enabled make an entry in the log
                # about this note change
                if settings.AUDIT_LOG_ENABLED:
                    LogEntry.objects.log_create(
                        instance=doc,
                        changes={
                            "Note Added": ["None", c.id],
                        },
                        action=LogEntry.Action.UPDATE,
                    )

                doc.modified = timezone.now()
                doc.save(update_fields=["modified"])

                from documents.search import get_backend

                get_backend().add_or_update(doc)

                notes = serializer.to_representation(doc).get("notes")

                return Response(notes)
            except Exception as e:
                logger.warning(f"An error occurred saving note: {e!s}")
                return Response(
                    {
                        "error": "Error saving note, check logs for more detail.",
                    },
                )
        elif request.method == "DELETE":
            if currentUser is not None and not has_perms_owner_aware(
                currentUser,
                "change_document",
                doc,
            ):
                return HttpResponseForbidden("Insufficient permissions to delete notes")

            note_id = request.GET.get("id")
            if not note_id:
                raise ValidationError({"id": "This field is required."})
            try:
                note_id_int = int(note_id)
            except ValueError:
                raise ValidationError({"id": "A valid integer is required."})
            note = get_object_or_404(Note, id=note_id_int, document=doc)
            if settings.AUDIT_LOG_ENABLED:
                LogEntry.objects.log_create(
                    instance=doc,
                    changes={
                        "Note Deleted": [note.id, "None"],
                    },
                    action=LogEntry.Action.UPDATE,
                )

            note.delete()

            doc.modified = timezone.now()
            doc.save(update_fields=["modified"])

            from documents.search import get_backend

            get_backend().add_or_update(doc)

            notes = serializer.to_representation(doc).get("notes")

            return Response(notes)

        return Response(
            {
                "error": "error",
            },
        )

    @action(methods=["get"], detail=True, filter_backends=[])
    def share_links(self, request, pk=None):
        currentUser = request.user
        try:
            doc = Document.objects.select_related("owner", "root_document__owner").get(
                pk=pk,
            )
            if currentUser is not None and not has_perms_owner_aware(
                currentUser,
                "change_document",
                doc,
            ):
                return HttpResponseForbidden(
                    "Insufficient permissions to add share link",
                )
        except Document.DoesNotExist:
            raise Http404

        if request.method == "GET":
            now = timezone.now()
            links = (
                ShareLink.objects.filter(document=doc)
                .select_related("document")
                .only(
                    "pk",
                    "created",
                    "expiration",
                    "slug",
                    "document__title",
                )
                .exclude(expiration__lt=now)
                .order_by("-created")
            )
            serializer = ShareLinkSerializer(links, many=True)
            return Response(serializer.data)

    @action(methods=["get"], detail=True, name="Audit Trail", filter_backends=[])
    def history(self, request, pk=None):
        if not settings.AUDIT_LOG_ENABLED:
            return HttpResponseBadRequest("Audit log is disabled")
        try:
            doc = Document.objects.select_related("root_document__owner").get(pk=pk)
            root_doc = get_root_document(doc)
            if not request.user.has_perm("auditlog.view_logentry") or (
                root_doc.owner is not None
                and root_doc.owner != request.user
                and not request.user.is_superuser
            ):
                return HttpResponseForbidden(
                    "Insufficient permissions",
                )
        except Document.DoesNotExist:  # pragma: no cover
            raise Http404

        # documents
        entries = [
            {
                "id": entry.id,
                "timestamp": entry.timestamp,
                "action": entry.get_action_display(),
                "changes": entry.changes,
                "actor": (
                    {"id": entry.actor.id, "username": entry.actor.username}
                    if entry.actor
                    else None
                ),
            }
            for entry in LogEntry.objects.get_for_object(doc).select_related(
                "actor",
            )
        ]

        # custom fields
        for entry in LogEntry.objects.get_for_objects(
            doc.custom_fields.all(),
        ).select_related("actor"):
            entries.append(
                {
                    "id": entry.id,
                    "timestamp": entry.timestamp,
                    "action": entry.get_action_display(),
                    "changes": {
                        "custom_fields": {
                            "type": "custom_field",
                            "field": str(entry.object_repr).split(":")[0].strip(),
                            "value": str(entry.object_repr).split(":")[1].strip(),
                        },
                    },
                    "actor": (
                        {"id": entry.actor.id, "username": entry.actor.username}
                        if entry.actor
                        else None
                    ),
                },
            )

        return Response(sorted(entries, key=lambda x: x["timestamp"], reverse=True))

    @extend_schema(
        operation_id="documents_email_document",
        deprecated=True,
    )
    @action(
        methods=["post"],
        detail=True,
        url_path="email",
        permission_classes=[IsAuthenticated, ViewDocumentsPermissions],
    )
    # TODO: deprecated, remove with drop of support for API v9
    def email_document(self, request, pk=None):
        request_data = request.data.copy()
        request_data.setlist("documents", [pk])
        return self.email_documents(request, data=request_data)

    @action(
        methods=["post"],
        detail=False,
        url_path="email",
        serializer_class=EmailSerializer,
        permission_classes=[IsAuthenticated, ViewDocumentsPermissions],
    )
    def email_documents(self, request, data=None):
        serializer = EmailSerializer(data=data or request.data)
        serializer.is_valid(raise_exception=True)

        validated_data = serializer.validated_data
        document_ids = validated_data.get("documents")
        addresses = validated_data.get("addresses").split(",")
        addresses = [addr.strip() for addr in addresses]
        subject = validated_data.get("subject")
        message = validated_data.get("message")
        use_archive_version = validated_data.get("use_archive_version", True)

        documents = Document.objects.filter(pk__in=document_ids)
        if (
            request.user is not None
            and documents.exclude(id__in=permitted_document_ids(request.user)).exists()
        ):
            return HttpResponseForbidden("Insufficient permissions")

        try:
            attachments: list[EmailAttachment] = []
            for doc in documents:
                use_archive = use_archive_version and doc.has_archive_version
                attachments.append(
                    EmailAttachment(
                        path=doc.archive_path if use_archive else doc.source_path,
                        mime_type="application/pdf" if use_archive else doc.mime_type,
                        friendly_name=doc.get_public_filename(archive=use_archive),
                    ),
                )

            send_email(
                subject=subject,
                body=message,
                to=addresses,
                attachments=attachments,
            )

            logger.debug(
                f"Sent documents {[doc.id for doc in documents]} via email to {addresses}",
            )
            return Response({"message": "Email sent"})
        except Exception as e:
            logger.warning(f"An error occurred emailing documents: {e!s}")
            return HttpResponseServerError(
                "Error emailing documents, check logs for more detail.",
            )

    @extend_schema(
        operation_id="documents_update_version",
        request=DocumentVersionSerializer,
        responses={
            200: OpenApiTypes.STR,
        },
    )
    @action(methods=["post"], detail=True, parser_classes=[parsers.MultiPartParser])
    def update_version(self, request, pk=None):
        serializer = DocumentVersionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            request_doc = Document.objects.select_related(
                "owner",
                "root_document",
            ).get(pk=pk)
            root_doc = get_root_document(request_doc)
            if request.user is not None and (
                not request.user.has_perm("documents.change_document")
                or not has_perms_owner_aware(
                    request.user,
                    "change_document",
                    root_doc,
                )
            ):
                return HttpResponseForbidden("Insufficient permissions")
        except Document.DoesNotExist:
            raise Http404

        try:
            doc_name, doc_file = serializer.validated_data.get("document")
            version_label = serializer.validated_data.get("version_label")

            t = int(mktime(datetime.now().timetuple()))

            settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

            temp_file_path = Path(tempfile.mkdtemp(dir=settings.SCRATCH_DIR)) / Path(
                pathvalidate.sanitize_filename(doc_name),
            )

            with temp_file_path.open("wb") as scratch_file:
                for chunk in doc_file.chunks():
                    scratch_file.write(chunk)

            os.utime(temp_file_path, times=(t, t))

            input_doc = ConsumableDocument(
                source=DocumentSource.ApiUpload,
                original_file=temp_file_path,
                root_document_id=root_doc.pk,
            )

            overrides = DocumentMetadataOverrides()
            if version_label:
                overrides.version_label = version_label.strip()
            if request.user is not None:
                overrides.owner_id = request.user.id
                overrides.actor_id = request.user.id

            async_task = consume_file.apply_async(
                kwargs={"input_doc": input_doc, "overrides": overrides},
                headers={"trigger_source": PaperlessTask.TriggerSource.WEB_UI},
            )
            logger.debug(
                f"Updated document {root_doc.id} with new version",
            )
            return Response(async_task.id)
        except Exception as e:
            logger.warning(f"An error occurred updating document: {e!s}")
            return HttpResponseServerError(
                "Error updating document, check logs for more detail.",
            )

    def _get_root_doc_for_version_action(self, pk) -> Document:
        try:
            root_doc = Document.objects.select_related(
                "owner",
                "root_document",
            ).get(pk=pk)
        except Document.DoesNotExist:
            raise Http404
        return get_root_document(root_doc)

    def _get_version_doc_for_root(self, root_doc: Document, version_id) -> Document:
        try:
            version_doc = Document.objects.select_related("owner").get(
                pk=version_id,
            )
        except Document.DoesNotExist:
            raise Http404

        if (
            version_doc.id != root_doc.id
            and version_doc.root_document_id != root_doc.id
        ):
            raise Http404
        return version_doc

    @extend_schema(
        operation_id="documents_run_zone_ocr",
        parameters=[
            OpenApiParameter(
                name="version",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description="File version ID. Defaults to the latest version.",
            ),
        ],
        request=RunZoneOcrSerializer,
        responses={
            (200, "application/json"): RunZoneOcrResponseSerializer,
            (404, "application/json"): OcrErrorSerializer,
        },
    )
    @action(
        methods=["post"],
        detail=True,
        url_path="run-zone-ocr",
        permission_classes=[IsAuthenticated],
    )
    def run_zone_ocr(self, request: Request, pk: str | None = None) -> HttpResponse:
        """
        Queue zone-based OCR extraction on this document, with the given
        template or with every template that matches it. The file version
        given by the version parameter is run when it is not the root
        document. Responds with the task id, or skipped when no template
        applies.
        """
        serializer = RunZoneOcrSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        template = serializer.validated_data.get("template")

        document: Document = get_object_or_404(
            Document.objects.select_related("root_document__owner"),
            pk=pk,
        )
        user = cast("User", request.user)
        if not user.has_perm(
            "documents.change_document",
        ) or not has_perms_owner_aware(user, "change_document", document):
            return HttpResponseForbidden("Insufficient permissions")

        from documents.zone_ocr import ZoneOcrSkipReason
        from documents.zone_ocr import get_templates_for_document
        from documents.zone_ocr import resolve_zone_source

        resolution = resolve_effective_document(document, request)
        if resolution.error == VersionResolutionError.INVALID:
            raise NotFound("Invalid version parameter")
        file_document = resolution.document
        if file_document is None:
            raise Http404

        if template is None and not get_templates_for_document(
            file_document,
            requester=user,
        ):
            return Response(
                {
                    "result": "skipped",
                    "reason": ZoneOcrSkipReason.NO_TEMPLATE,
                },
            )

        if resolve_zone_source(file_document) is None:
            return Response(
                {"error": "Document file not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        parameters: dict[str, Any] = {"resolve_latest": False}
        if template is not None:
            parameters["template"] = template.pk
        try:
            return queue_bulk_operation(
                user,
                bulk_edit.run_zone_ocr,
                [file_document.pk],
                parameters,
                from_webui=serializer.validated_data["from_webui"],
            )
        except Exception as e:
            logger.warning(f"An error occurred performing document zone OCR: {e!s}")
            return HttpResponseBadRequest(
                "Error performing document zone OCR, check logs for more detail.",
            )

    @extend_schema(
        operation_id="documents_delete_version",
        parameters=[
            OpenApiParameter(
                name="version_id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
            ),
        ],
        responses=inline_serializer(
            name="DeleteDocumentVersionResult",
            fields={
                "result": serializers.CharField(),
                "current_version_id": serializers.IntegerField(),
            },
        ),
    )
    @action(
        methods=["delete"],
        detail=True,
        url_path=r"versions/(?P<version_id>\d+)",
    )
    def delete_version(self, request, pk=None, version_id=None):
        root_doc = self._get_root_doc_for_version_action(pk)

        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "delete_document",
            root_doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        version_doc = self._get_version_doc_for_root(root_doc, version_id)

        if version_doc.id == root_doc.id:
            return HttpResponseBadRequest(
                "Cannot delete the root/original version. Delete the document instead.",
            )

        from documents.search import get_backend

        _backend = get_backend()
        _backend.remove(version_doc.pk)
        version_doc_id = version_doc.id
        version_doc.delete()
        root_doc.modified = timezone.now()
        Document.objects.filter(pk=root_doc.pk).update(modified=root_doc.modified)
        _backend.add_or_update(root_doc)
        if settings.AUDIT_LOG_ENABLED:
            actor = (
                request.user if request.user and request.user.is_authenticated else None
            )
            LogEntry.objects.log_create(
                instance=root_doc,
                changes={
                    "Version Deleted": ["None", version_doc_id],
                },
                action=LogEntry.Action.UPDATE,
                actor=actor,
                additional_data={
                    "reason": "Version deleted",
                    "version_id": version_doc_id,
                },
            )

        current = versions_newest_first(
            Document.objects.filter(Q(id=root_doc.id) | Q(root_document=root_doc)),
        ).first()

        document_updated.send(
            sender=self.__class__,
            document=root_doc,
        )
        return Response(
            {
                "result": "OK",
                "current_version_id": current.id if current else root_doc.id,
            },
        )

    @extend_schema(
        operation_id="documents_update_version_label",
        request=DocumentVersionLabelSerializer,
        parameters=[
            OpenApiParameter(
                name="version_id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
            ),
        ],
        responses=inline_serializer(
            name="UpdateDocumentVersionLabelResult",
            fields={
                "id": serializers.IntegerField(),
                "added": serializers.DateTimeField(),
                "version_label": serializers.CharField(
                    required=False,
                    allow_null=True,
                ),
                "checksum": serializers.CharField(
                    required=False,
                    allow_null=True,
                ),
                "version_index": serializers.IntegerField(allow_null=True),
                "is_root": serializers.BooleanField(),
            },
        ),
    )
    @delete_version.mapping.patch
    def update_version_label(self, request, pk=None, version_id=None):
        serializer = DocumentVersionLabelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        root_doc = self._get_root_doc_for_version_action(pk)
        if request.user is not None and not has_perms_owner_aware(
            request.user,
            "change_document",
            root_doc,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        version_doc = self._get_version_doc_for_root(root_doc, version_id)
        old_label = version_doc.version_label
        version_doc.version_label = serializer.validated_data["version_label"]
        version_doc.save(update_fields=["version_label"])
        root_doc.modified = timezone.now()
        Document.objects.filter(pk=root_doc.pk).update(modified=root_doc.modified)

        if settings.AUDIT_LOG_ENABLED and old_label != version_doc.version_label:
            actor = (
                request.user if request.user and request.user.is_authenticated else None
            )
            LogEntry.objects.log_create(
                instance=root_doc,
                changes={
                    "Version Label": [old_label, version_doc.version_label],
                },
                action=LogEntry.Action.UPDATE,
                actor=actor,
                additional_data={
                    "reason": "Version label updated",
                    "version_id": version_doc.id,
                },
            )

        document_updated.send(
            sender=self.__class__,
            document=root_doc,
        )

        return Response(
            {
                "id": version_doc.id,
                "added": version_doc.added,
                "version_index": version_doc.version_index,
                "version_label": version_doc.version_label,
                "checksum": version_doc.checksum,
                "is_root": version_doc.id == root_doc.id,
            },
        )


class ChatStreamingSerializer(serializers.Serializer[dict[str, Any]]):
    q = serializers.CharField(required=True, max_length=4000)
    document_id = serializers.IntegerField(required=False, allow_null=True)


@method_decorator(
    [
        ensure_csrf_cookie,
        cache_control(no_cache=True),
    ],
    name="dispatch",
)
class ChatStreamingView(GenericAPIView[Any]):
    permission_classes = (IsAuthenticated, ViewDocumentsPermissions)
    serializer_class = ChatStreamingSerializer

    def post(self, request, *args, **kwargs):
        ai_config = AIConfig()
        if not ai_config.ai_enabled:
            return HttpResponseBadRequest("AI is required for this feature")

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["q"]

        doc_id = serializer.validated_data.get("document_id")

        if doc_id:
            try:
                document = Document.objects.select_related(
                    "root_document__owner",
                ).get(id=doc_id)
            except Document.DoesNotExist:
                return HttpResponseBadRequest("Document not found")

            if not has_perms_owner_aware(
                request.user,
                "view_document",
                document,
            ):
                return HttpResponseForbidden("Insufficient permissions")

            documents = Document.objects.filter(pk=document.pk)
            unrestricted = False
        else:
            documents = Document.objects.filter(
                id__in=permitted_document_ids(request.user),
            )
            unrestricted = user_is_unrestricted(request.user)

        from paperless_ai.ai_classifier import get_llm_output_language
        from paperless_ai.chat import stream_chat_with_documents

        output_language = get_llm_output_language(
            ai_config=ai_config,
            user=request.user,
        )

        return StreamingHttpResponse(
            stream_chat_with_documents(
                query_str=question,
                documents=documents,
                unrestricted=unrestricted,
                output_language=output_language,
            ),
            content_type="text/event-stream",
        )


@extend_schema_view(
    list=extend_schema(
        description="Document views including search",
        parameters=[
            *(
                OpenApiParameter(
                    name=name,
                    type=OpenApiTypes.INT,
                    many=True,
                    style="form",
                    explode=False,
                )
                for name, field in DocumentFilterSet.base_filters.items()
                if isinstance(field, ObjectFilter)
            ),
            OpenApiParameter(
                name="text",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Simple Tantivy-backed text search query string",
            ),
            OpenApiParameter(
                name="title_search",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Simple Tantivy-backed title-only search query string",
            ),
            OpenApiParameter(
                name="query",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description="Advanced Tantivy search query string",
            ),
            OpenApiParameter(
                name="full_perms",
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="fields",
                type=OpenApiTypes.STR,
                many=True,
                location=OpenApiParameter.QUERY,
            ),
        ],
        responses={
            200: DocumentSerializer(many=True, all_fields=True),
        },
    ),
    next_asn=extend_schema(
        description="Get the next available Archive Serial Number (ASN) for a new document",
        responses={
            200: OpenApiTypes.INT,
        },
    ),
)
class UnifiedSearchViewSet(DocumentViewSet):
    def get_serializer_class(self):
        if self._is_search_request():
            return SearchResultSerializer
        return DocumentSerializer

    def get_serializer_context(self):
        if self._is_search_request():
            # BulkPermissionMixin.get_serializer_context() (inherited via
            # DocumentViewSet) assumes it's batching permissions for a page of
            # real Document instances. Tantivy search results are SearchHit/
            # dict-like objects instead, so skip straight past it here.
            return super(BulkPermissionMixin, self).get_serializer_context()
        return super().get_serializer_context()

    def _get_active_search_params(self, request: Request | None = None) -> list[str]:
        request = request or self.request
        return [
            param
            for param in _TANTIVY_SEARCH_PARAM_NAMES
            if param in request.query_params
        ]

    def _is_search_request(self):
        return bool(self._get_active_search_params())

    def list(self, request, *args, **kwargs):
        if not self._is_search_request():
            return super().list(request)

        from documents.search import SearchHit
        from documents.search import SearchQueryError
        from documents.search import TantivyBackend
        from documents.search import TantivyRelevanceList
        from documents.search import get_backend
        from documents.search import search_query_error_messages

        def parse_search_params() -> SearchParams:
            """Extract query string, search mode, and ordering from request."""
            _validate_tantivy_search_params(
                self._get_active_search_params(request),
            )

            ordering_param = request.query_params.get("ordering", "")
            sort_reverse = ordering_param.startswith("-")
            sort_field_name = ordering_param.lstrip("-") or None
            # "score" means relevance order — Tantivy handles it natively,
            # so treat it as a Tantivy sort to preserve the ranked order through
            # the ORM intersection step.
            use_tantivy_sort = (
                sort_field_name in TantivyBackend.SORTABLE_FIELDS
                or sort_field_name is None
                or sort_field_name == "score"
            )

            try:
                page_num = int(request.query_params.get("page", 1))
            except (TypeError, ValueError):
                page_num = 1
            page_size = (
                self.paginator.get_page_size(request) or self.paginator.page_size
            )

            return SearchParams(
                sort_field_name=sort_field_name,
                sort_reverse=sort_reverse,
                use_tantivy_sort=use_tantivy_sort,
                page_num=page_num,
                page_size=page_size,
            )

        def intersect_and_order(
            all_ids: list[int],
            filtered_qs: QuerySet[Document],
            *,
            use_tantivy_sort: bool,
        ) -> list[int]:
            """Intersect search IDs with ORM-visible IDs, preserving order."""
            if not all_ids:
                return []
            if use_tantivy_sort:
                if len(all_ids) <= _TANTIVY_INTERSECT_THRESHOLD:
                    # Small result set: targeted IN-clause avoids a full-table scan.
                    visible_ids = set(
                        filtered_qs.filter(pk__in=all_ids).values_list("pk", flat=True),
                    )
                else:
                    # Large result set: full-table scan + Python intersection is faster
                    # than a large IN-clause on SQLite.
                    visible_ids = set(
                        filtered_qs.values_list("pk", flat=True),
                    )
                return [doc_id for doc_id in all_ids if doc_id in visible_ids]
            return list(
                filtered_qs.filter(id__in=all_ids).values_list("pk", flat=True),
            )

        def run_text_search(
            backend: TantivyBackend,
            user: User | None,
            filtered_qs: QuerySet[Document],
        ) -> SearchResultPage:
            """Handle text/title/query search: IDs, ORM intersection, page highlights."""
            query_str, search_mode, filter_query = _get_tantivy_query_and_mode(
                request.query_params,
            )

            # "score" is not a real Tantivy sort field — it means relevance order,
            # which is Tantivy's default when no sort field is specified.
            is_score_sort = sort_field_name == "score"
            all_ids = backend.search_ids(
                query_str,
                user=user,
                sort_field=(
                    None if (not use_tantivy_sort or is_score_sort) else sort_field_name
                ),
                sort_reverse=sort_reverse,
                search_mode=search_mode,
                filter_query=filter_query,
            )
            ordered_ids = intersect_and_order(
                all_ids,
                filtered_qs,
                use_tantivy_sort=use_tantivy_sort,
            )
            # Tantivy returns relevance results best-first (descending score).
            # ordering=score (ascending, worst-first) requires a reversal.
            if is_score_sort and not sort_reverse:
                ordered_ids = list(reversed(ordered_ids))

            page_offset = (page_num - 1) * page_size
            page_ids = ordered_ids[page_offset : page_offset + page_size]
            page_hits = backend.highlight_hits(
                query_str,
                page_ids,
                search_mode=search_mode,
                rank_start=page_offset + 1,
            )
            return SearchResultPage(
                ordered_ids=ordered_ids,
                hits=page_hits,
                page_offset=page_offset,
            )

        def run_more_like_this(
            backend: TantivyBackend,
            user: User | None,
            filtered_qs: QuerySet[Document],
        ) -> SearchResultPage:
            """Handle more_like_id search: permission check, IDs, stub hits."""
            more_like_doc_id = _get_more_like_id(request.query_params, user)

            all_ids = backend.more_like_this_ids(more_like_doc_id, user=user)
            ordered_ids = intersect_and_order(
                all_ids,
                filtered_qs,
                use_tantivy_sort=True,
            )

            page_offset = (page_num - 1) * page_size
            page_ids = ordered_ids[page_offset : page_offset + page_size]
            page_hits = [
                SearchHit(id=doc_id, score=0.0, rank=rank, highlights={})
                for rank, doc_id in enumerate(page_ids, start=page_offset + 1)
            ]
            return SearchResultPage(
                ordered_ids=ordered_ids,
                hits=page_hits,
                page_offset=page_offset,
            )

        try:
            sort_field_name, sort_reverse, use_tantivy_sort, page_num, page_size = (
                parse_search_params()
            )

            backend = get_backend()
            filtered_qs = self.filter_queryset(self.get_queryset())
            user = None if request.user.is_superuser else request.user

            if "more_like_id" in request.query_params:
                result = run_more_like_this(backend, user, filtered_qs)
            else:
                result = run_text_search(backend, user, filtered_qs)

            rl = TantivyRelevanceList(
                result.ordered_ids,
                result.hits,
                result.page_offset,
            )
            page = self.paginate_queryset(rl)

            if page is not None:
                serializer = self.get_serializer(page, many=True)
                response = self.get_paginated_response(serializer.data)
                response.data["corrected_query"] = None
                if get_boolean(
                    str(request.query_params.get("include_selection_data", "false")),
                ):
                    response.data["selection_data"] = (
                        self._get_selection_data_for_queryset(
                            filtered_qs,
                            search_ids=result.ordered_ids,
                        )
                    )
                return response

            serializer = self.get_serializer(result.hits, many=True)
            return Response(serializer.data)

        except NotFound:
            raise
        except PermissionDenied as e:
            invalid_more_like_id_message = _("Invalid more_like_id")
            if str(e.detail) == str(invalid_more_like_id_message):
                return HttpResponseForbidden(invalid_more_like_id_message)
            return HttpResponseForbidden(_("Insufficient permissions."))
        except ValidationError:
            raise
        except SearchQueryError as e:
            # User-fixable query error(s) (e.g. unparsable dates/numbers):
            # surface every offending field's message, not just the first,
            # so the user can fix them all in one round-trip.
            raise ValidationError({"query": search_query_error_messages(e)}) from e

    @action(detail=False, methods=["GET"], name="Get Next ASN")
    def next_asn(self, request, *args, **kwargs):
        max_asn = Document.objects.aggregate(
            Max("archive_serial_number", default=0),
        ).get(
            "archive_serial_number__max",
        )
        return Response(max_asn + 1)


LOG_FILES = {
    "paperless": "paperless.log",
    "mail": "mail.log",
    "celery": "celery.log",
}


@extend_schema_view(
    list=extend_schema(
        description="Logs view",
        responses={
            (200, "application/json"): serializers.ListSerializer(
                child=serializers.CharField(),
            ),
        },
    ),
    retrieve=extend_schema(
        description="Single log view",
        operation_id="retrieve_log",
        parameters=[
            OpenApiParameter(
                name="id",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                enum=list(LOG_FILES),
            ),
            OpenApiParameter(
                name="limit",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description="Return only the last N entries from the log file",
                required=False,
            ),
        ],
        responses={
            (200, "application/json"): serializers.ListSerializer(
                child=serializers.CharField(),
            ),
            (404, "application/json"): None,
        },
    ),
)
class LogViewSet(ViewSet):
    permission_classes = (IsAuthenticated, PaperlessAdminPermissions)

    def get_log_file(self, log_key: str) -> Path:
        return Path(settings.LOGGING_DIR) / LOG_FILES[log_key]

    def retrieve(self, request, *args, **kwargs):
        log_key = kwargs.get("pk")
        if log_key not in LOG_FILES:
            raise Http404

        log_file = self.get_log_file(log_key)

        if not log_file.is_file():
            raise Http404

        limit_param = request.query_params.get("limit")
        if limit_param is not None:
            try:
                limit = int(limit_param)
            except (TypeError, ValueError):
                raise ValidationError({"limit": "Must be a positive integer"})
            if limit < 1:
                raise ValidationError({"limit": "Must be a positive integer"})
        else:
            limit = None

        with log_file.open() as f:
            if limit is None:
                lines = [line.rstrip() for line in f.readlines()]
            else:
                lines = [line.rstrip() for line in deque(f, maxlen=limit)]

        return Response(lines)

    def list(self, request, *args, **kwargs):
        existing_logs = [
            log_key for log_key in LOG_FILES if self.get_log_file(log_key).is_file()
        ]
        return Response(existing_logs)


@extend_schema_view(**generate_object_with_permissions_schema(SavedViewSerializer))
class SavedViewViewSet(BulkPermissionMixin, PassUserMixin, ModelViewSet[SavedView]):
    model = SavedView

    queryset = SavedView.objects.select_related("owner").prefetch_related(
        "filter_rules",
    )
    serializer_class = SavedViewSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        OrderingFilter,
        PermittedObjectsFilter,
    )
    ordering_fields = ("name",)


class DocumentSelectionMixin:
    def _get_search_document_ids(
        self,
        *,
        user: User,
        filters: dict[str, Any],
    ) -> list[int] | None:
        search_filters = [
            filter_name
            for filter_name in _TANTIVY_SEARCH_PARAM_NAMES
            if filter_name in filters
        ]
        if not search_filters:
            return None
        _validate_tantivy_search_params(search_filters)

        from documents.search import SearchQueryError
        from documents.search import get_backend
        from documents.search import search_query_error_messages

        filter_name = search_filters[0]
        backend = get_backend()
        search_user = None if user.is_superuser else user

        try:
            if filter_name == "more_like_id":
                more_like_doc_id = _get_more_like_id(filters, user)

                search_ids = backend.more_like_this_ids(
                    more_like_doc_id,
                    user=search_user,
                )
            else:
                query_str, search_mode, filter_query = _get_tantivy_query_and_mode(
                    filters,
                )
                search_ids = backend.search_ids(
                    query_str,
                    user=search_user,
                    search_mode=search_mode,
                    filter_query=filter_query,
                )
        except SearchQueryError as e:
            # Same user-fixable-query mapping as the search list endpoint:
            # a bad date/number in a bulk selection filter is a 400 naming
            # the value, never a 500.
            raise ValidationError({"query": search_query_error_messages(e)}) from e

        return search_ids

    def _resolve_document_ids(
        self,
        *,
        user: User,
        validated_data: dict[str, Any],
    ) -> list[int]:
        if not validated_data.get("all", False):
            # if all is not true, just pass through the provided document ids
            return validated_data["documents"]

        # otherwise, reconstruct the document list based on the provided filters
        filters = validated_data.get("filters") or {}
        orm_filters = {
            key: value
            for key, value in filters.items()
            if key not in _TANTIVY_SEARCH_PARAM_NAMES
        }
        # Operations are addressed to roots, a caller that wants
        # to act on a specific version passes its id explicitly instead
        permitted_documents = Document.objects.filter(
            id__in=permitted_document_ids(user),
            root_document__isnull=True,
        )
        # orm-filtered docs
        filterset = DocumentFilterSet(
            data=orm_filters,
            queryset=permitted_documents,
            user=user,
        )
        # .qs silently drops an invalid filter, which would select every document
        if not filterset.is_valid():
            raise translate_validation(filterset.errors)
        filtered_documents = filterset.qs.distinct()
        # tantivy-filtered docs (if search params provided)
        search_filtered_ids = self._get_search_document_ids(
            user=user,
            filters=filters,
        )
        if search_filtered_ids is not None:
            filtered_documents = filtered_documents.filter(pk__in=search_filtered_ids)
        if validated_data.get("excluded_documents"):
            filtered_documents = filtered_documents.exclude(
                pk__in=validated_data["excluded_documents"],
            )
        return list(filtered_documents.values_list("pk", flat=True))


def queue_bulk_operation(
    user: User,
    method: Callable[..., Any],
    documents: list[int],
    parameters: dict[str, Any],
    *,
    from_webui: bool,
) -> Response:
    """
    Validate the parameters against the bulk edit method, queue it as a tracked
    bulk operation task and return the task id.
    """
    if "update_callback" in parameters:
        raise ValueError("Unsupported bulk operation parameter: update_callback")
    trigger_source = (
        PaperlessTask.TriggerSource.WEB_UI
        if from_webui
        else PaperlessTask.TriggerSource.API_UPLOAD
    )
    final_parameters = parameters.copy()
    if method.__name__ in USER_OPERATIONS:
        final_parameters["user"] = user
    if method.__name__ in TRIGGER_SOURCE_OPERATIONS:
        final_parameters["trigger_source"] = trigger_source
    signature(method).bind(documents, **final_parameters)
    task = execute_bulk_operation.apply_async(
        kwargs={
            "operation": method.__name__,
            "document_ids": documents,
            "parameters": parameters,
            "user_id": user.pk,
            "trigger_source": trigger_source,
        },
        headers={"trigger_source": trigger_source},
    )
    return Response({"result": "OK", "task_id": task.id})


class DocumentOperationPermissionMixin(PassUserMixin, DocumentSelectionMixin):
    permission_classes = (IsAuthenticated,)
    parser_classes = (parsers.JSONParser,)

    def _queue_bulk_operation(self, method, documents, parameters, from_webui):
        return queue_bulk_operation(
            cast("User", self.request.user),
            method,
            documents,
            parameters,
            from_webui=from_webui,
        )

    def _execute_document_action(
        self,
        *,
        method,
        validated_data: dict[str, Any],
        operation_label: str,
    ):
        documents = self._resolve_document_ids(
            user=self.request.user,
            validated_data=validated_data,
        )
        parameters = {
            k: v
            for k, v in validated_data.items()
            if k
            not in {
                "documents",
                "all",
                "filters",
                "excluded_documents",
                "from_webui",
            }
        }
        user = self.request.user
        from_webui = validated_data.get("from_webui", False)

        if not has_document_operation_permissions(
            user=user,
            documents=documents,
            method=method,
            parameters=parameters,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        try:
            return self._queue_bulk_operation(
                method,
                documents,
                parameters,
                from_webui,
            )
        except Exception as e:
            logger.warning(f"An error occurred performing {operation_label}: {e!s}")
            return HttpResponseBadRequest(
                f"Error performing {operation_label}, check logs for more detail.",
            )


@extend_schema_view(
    post=extend_schema(
        operation_id="bulk_edit",
        description="Perform a bulk edit operation on a list of documents",
        external_docs={
            "description": "Further documentation",
            "url": "https://docs.paperless-ngx.com/api/#bulk-editing",
        },
        responses={
            200: inline_serializer(
                name="BulkEditDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class BulkEditView(DocumentOperationPermissionMixin):
    serializer_class = BulkEditSerializer

    def post(self, request, *args, **kwargs):
        request_method = request.data.get("method")
        api_version = int(request.version or settings.REST_FRAMEWORK["DEFAULT_VERSION"])
        # TODO: remove this and related backwards compatibility code when API v9 is dropped
        if request_method in BulkEditSerializer.LEGACY_DOCUMENT_ACTION_METHODS:
            endpoint = BulkEditSerializer.MOVED_DOCUMENT_ACTION_ENDPOINTS[
                request_method
            ]
            logger.warning(
                "Deprecated bulk_edit method '%s' requested on API version %s. "
                "Use '%s' instead.",
                request_method,
                api_version,
                endpoint,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = self.request.user
        method = serializer.validated_data.get("method")
        parameters = serializer.validated_data.get("parameters")
        from_webui = serializer.validated_data.get("from_webui", False)
        documents = self._resolve_document_ids(
            user=user,
            validated_data=serializer.validated_data,
        )
        if not has_document_operation_permissions(
            user=user,
            documents=documents,
            method=method,
            parameters=parameters,
        ):
            return HttpResponseForbidden("Insufficient permissions")

        try:
            return self._queue_bulk_operation(
                method,
                documents,
                parameters,
                from_webui,
            )
        except Exception as e:
            logger.warning(f"An error occurred performing bulk edit: {e!s}")
            return HttpResponseBadRequest(
                "Error performing bulk edit, check logs for more detail.",
            )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_rotate",
        description="Rotate one or more documents",
        responses={
            200: inline_serializer(
                name="RotateDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class RotateDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = RotateDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.rotate,
            validated_data=serializer.validated_data,
            operation_label="document rotate",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_merge",
        description="Merge selected documents into a new document",
        responses={
            200: inline_serializer(
                name="MergeDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class MergeDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = MergeDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.merge,
            validated_data=serializer.validated_data,
            operation_label="document merge",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_merge_as_versions",
        description="Merge selected documents as versions of a chosen root document",
        responses={
            200: inline_serializer(
                name="MergeDocumentsAsVersionsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class MergeDocumentsAsVersionsView(DocumentOperationPermissionMixin):
    serializer_class = MergeDocumentsAsVersionsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.merge_as_versions,
            validated_data=serializer.validated_data,
            operation_label="document merge as versions",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_delete",
        description="Move selected documents to trash",
        responses={
            200: inline_serializer(
                name="DeleteDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class DeleteDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = DeleteDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.delete,
            validated_data=serializer.validated_data,
            operation_label="document delete",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_reprocess",
        description="Reprocess selected documents",
        responses={
            200: inline_serializer(
                name="ReprocessDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class ReprocessDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = ReprocessDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.reprocess,
            validated_data=serializer.validated_data,
            operation_label="document reprocess",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_run_zone_ocr_bulk",
        description="Run OCR template zone extraction on selected documents",
        responses={
            200: inline_serializer(
                name="RunZoneOcrDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class RunZoneOcrDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = RunZoneOcrDocumentsSerializer

    def post(self, request: Request, *args: Any, **kwargs: Any) -> HttpResponse:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        template = serializer.validated_data.get("template")
        if template is not None:
            serializer.validated_data["template"] = template.pk
        return self._execute_document_action(
            method=bulk_edit.run_zone_ocr,
            validated_data=serializer.validated_data,
            operation_label="document zone OCR",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_edit_pdf",
        description="Perform PDF edit operations on a selected document",
        responses={
            200: inline_serializer(
                name="EditPdfDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class EditPdfDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = EditPdfDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.edit_pdf,
            validated_data=serializer.validated_data,
            operation_label="PDF edit",
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="documents_remove_password",
        description="Remove password protection from selected PDFs",
        responses={
            200: inline_serializer(
                name="RemovePasswordDocumentsResult",
                fields={
                    "result": serializers.CharField(),
                    "task_id": serializers.CharField(),
                },
            ),
        },
    ),
)
class RemovePasswordDocumentsView(DocumentOperationPermissionMixin):
    serializer_class = RemovePasswordDocumentsSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._execute_document_action(
            method=bulk_edit.remove_password,
            validated_data=serializer.validated_data,
            operation_label="password removal",
        )


@extend_schema_view(
    post=extend_schema(
        description="Upload a document via the API",
        external_docs={
            "description": "Further documentation",
            "url": "https://docs.paperless-ngx.com/api/#file-uploads",
        },
        responses={
            (200, "application/json"): OpenApiTypes.STR,
        },
    ),
)
class PostDocumentView(GenericAPIView[Any]):
    permission_classes = (IsAuthenticated,)
    serializer_class = PostDocumentSerializer
    parser_classes = (parsers.MultiPartParser,)

    def post(self, request, *args, **kwargs):
        if not request.user.has_perm("documents.add_document"):
            return HttpResponseForbidden("Insufficient permissions")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        doc_name, doc_file = serializer.validated_data.get("document")
        doc_name = normalize("NFC", doc_name)
        correspondent_id = serializer.validated_data.get("correspondent")
        document_type_id = serializer.validated_data.get("document_type")
        storage_path_id = serializer.validated_data.get("storage_path")
        tag_ids = serializer.validated_data.get("tags")
        title = serializer.validated_data.get("title")
        created = serializer.validated_data.get("created")
        archive_serial_number = serializer.validated_data.get("archive_serial_number")
        cf = serializer.validated_data.get("custom_fields")
        from_webui = serializer.validated_data.get("from_webui")

        t = int(mktime(datetime.now().timetuple()))

        settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

        temp_file_path = Path(tempfile.mkdtemp(dir=settings.SCRATCH_DIR)) / Path(
            pathvalidate.sanitize_filename(doc_name),
        )

        with temp_file_path.open("wb") as scratch_file:
            for chunk in doc_file.chunks():
                scratch_file.write(chunk)

        os.utime(temp_file_path, times=(t, t))

        input_doc = ConsumableDocument(
            source=DocumentSource.WebUI if from_webui else DocumentSource.ApiUpload,
            original_file=temp_file_path,
        )
        custom_fields = None
        if isinstance(cf, dict) and cf:
            custom_fields = cf
        elif isinstance(cf, list) and cf:
            custom_fields = dict.fromkeys(cf, None)
        input_doc_overrides = DocumentMetadataOverrides(
            filename=doc_name,
            title=title,
            correspondent_id=correspondent_id,
            document_type_id=document_type_id,
            storage_path_id=storage_path_id,
            tag_ids=tag_ids,
            created=created,
            asn=archive_serial_number,
            owner_id=request.user.id,
            custom_fields=custom_fields,
        )

        async_task = consume_file.apply_async(
            kwargs={"input_doc": input_doc, "overrides": input_doc_overrides},
            headers={
                "trigger_source": (
                    PaperlessTask.TriggerSource.WEB_UI
                    if from_webui
                    else PaperlessTask.TriggerSource.API_UPLOAD
                ),
            },
        )

        return Response(async_task.id)


@extend_schema_view(
    post=extend_schema(
        description="Get selection data for the selected documents",
        responses={
            (200, "application/json"): inline_serializer(
                name="SelectionData",
                fields={
                    "selected_correspondents": serializers.ListSerializer(
                        child=inline_serializer(
                            name="CorrespondentCounts",
                            fields={
                                "id": serializers.IntegerField(),
                                "document_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                    "selected_tags": serializers.ListSerializer(
                        child=inline_serializer(
                            name="TagCounts",
                            fields={
                                "id": serializers.IntegerField(),
                                "document_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                    "selected_document_types": serializers.ListSerializer(
                        child=inline_serializer(
                            name="DocumentTypeCounts",
                            fields={
                                "id": serializers.IntegerField(),
                                "document_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                    "selected_storage_paths": serializers.ListSerializer(
                        child=inline_serializer(
                            name="StoragePathCounts",
                            fields={
                                "id": serializers.IntegerField(),
                                "document_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                    "selected_custom_fields": serializers.ListSerializer(
                        child=inline_serializer(
                            name="CustomFieldCounts",
                            fields={
                                "id": serializers.IntegerField(),
                                "document_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                },
            ),
        },
    ),
)
class SelectionDataView(DocumentSelectionMixin, GenericAPIView[Any]):
    permission_classes = (IsAuthenticated, ViewDocumentsPermissions)
    serializer_class = DocumentSelectionSerializer
    parser_classes = (parsers.MultiPartParser, parsers.JSONParser)

    def post(self, request, format=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ids = self._resolve_document_ids(
            user=request.user,
            validated_data=serializer.validated_data,
        )
        documents = Document.objects.filter(pk__in=ids)
        if (
            documents.count() != len(ids)
            or documents.exclude(id__in=permitted_document_ids(request.user)).exists()
        ):
            return HttpResponseForbidden("Insufficient permissions")

        correspondents = Correspondent.objects.annotate(
            document_count=Count(
                Case(When(documents__id__in=ids, then=1), output_field=IntegerField()),
            ),
        )

        tags = Tag.objects.annotate(
            document_count=Count(
                Case(When(documents__id__in=ids, then=1), output_field=IntegerField()),
            ),
        )

        types = DocumentType.objects.annotate(
            document_count=Count(
                Case(When(documents__id__in=ids, then=1), output_field=IntegerField()),
            ),
        )

        storage_paths = StoragePath.objects.annotate(
            document_count=Count(
                Case(When(documents__id__in=ids, then=1), output_field=IntegerField()),
            ),
        )

        custom_fields = CustomField.objects.annotate(
            document_count=Count(
                Case(
                    When(
                        fields__document__id__in=ids,
                        then=1,
                    ),
                    output_field=IntegerField(),
                ),
            ),
        )

        r = Response(
            {
                "selected_correspondents": [
                    {"id": t.id, "document_count": t.document_count}
                    for t in correspondents
                ],
                "selected_tags": [
                    {"id": t.id, "document_count": t.document_count} for t in tags
                ],
                "selected_document_types": [
                    {"id": t.id, "document_count": t.document_count} for t in types
                ],
                "selected_storage_paths": [
                    {"id": t.id, "document_count": t.document_count}
                    for t in storage_paths
                ],
                "selected_custom_fields": [
                    {"id": t.id, "document_count": t.document_count}
                    for t in custom_fields
                ],
            },
        )

        return r


@extend_schema_view(
    get=extend_schema(
        description="Get a list of all available tags",
        parameters=[
            OpenApiParameter(
                name="term",
                required=False,
                type=str,
                description="Term to search for",
            ),
            OpenApiParameter(
                name="limit",
                required=False,
                type=int,
                description="Number of completions to return",
            ),
        ],
        responses={
            (200, "application/json"): serializers.ListSerializer(
                child=serializers.CharField(),
            ),
        },
    ),
)
class SearchAutoCompleteView(GenericAPIView[Any]):
    permission_classes = (IsAuthenticated, ViewDocumentsPermissions)

    def get(self, request, format=None):
        user = self.request.user if hasattr(self.request, "user") else None

        if "term" in request.query_params:
            term = request.query_params["term"].strip()
        else:
            return HttpResponseBadRequest("Term required")

        if "limit" in request.query_params:
            try:
                limit = int(request.query_params["limit"])
            except ValueError:
                return HttpResponseBadRequest("Invalid limit")
            if limit <= 0:
                return HttpResponseBadRequest("Invalid limit")
        else:
            limit = 10

        from documents.search import get_backend

        return Response(get_backend().autocomplete(term, limit, user))


@extend_schema_view(
    get=extend_schema(
        description="Global search",
        parameters=[
            OpenApiParameter(
                name="query",
                required=True,
                type=str,
                description="Query to search for",
            ),
            OpenApiParameter(
                name="db_only",
                required=False,
                type=bool,
                description="Search only the database",
            ),
        ],
        responses={
            (200, "application/json"): inline_serializer(
                name="SearchResult",
                fields={
                    "total": serializers.IntegerField(),
                    "documents": DocumentSerializer(many=True),
                    "saved_views": SavedViewSerializer(many=True),
                    "tags": TagSerializer(many=True),
                    "correspondents": CorrespondentSerializer(many=True),
                    "document_types": DocumentTypeSerializer(many=True),
                    "storage_paths": StoragePathSerializer(many=True),
                    "users": UserSerializer(many=True),
                    "groups": GroupSerializer(many=True),
                    "mail_rules": MailRuleSerializer(many=True),
                    "mail_accounts": MailAccountSerializer(many=True),
                    "workflows": WorkflowSerializer(many=True),
                    "custom_fields": CustomFieldSerializer(many=True),
                },
            ),
        },
    ),
)
class GlobalSearchView(PassUserMixin):
    permission_classes = (IsAuthenticated,)
    serializer_class = SearchResultSerializer

    def get(self, request, *args, **kwargs):
        from documents.search import SearchMode
        from documents.search import get_backend

        query = request.query_params.get("query", None)
        if query is None:
            return HttpResponseBadRequest("Query required")
        if len(query) < 3:
            return HttpResponseBadRequest("Query must be at least 3 characters")
        if len(query) > _MAX_QUERY_LENGTH:
            return HttpResponseBadRequest(
                f"Query must be at most {_MAX_QUERY_LENGTH} characters",
            )

        db_only = request.query_params.get("db_only", False)

        OBJECT_LIMIT = 3
        docs = []
        if request.user.has_perm("documents.view_document"):
            # Never more than OBJECT_LIMIT rows come back here, so annotating
            # is cheap -- and without it these results show the root
            # document's superseded content.
            all_docs = annotate_effective_content(
                Document.objects.filter(
                    id__in=permitted_document_ids(request.user),
                ),
            )
            if db_only:
                docs = all_docs.filter(title__icontains=query)[:OBJECT_LIMIT]
            else:
                user = None if request.user.is_superuser else request.user
                matching_ids = get_backend().search_ids(
                    query,
                    user=user,
                    search_mode=SearchMode.TEXT,
                    limit=OBJECT_LIMIT * 3,
                )
                docs_by_id = all_docs.in_bulk(matching_ids)
                docs = [
                    docs_by_id[doc_id]
                    for doc_id in matching_ids
                    if doc_id in docs_by_id
                ][:OBJECT_LIMIT]
        saved_views = (
            restrict_queryset_to_visible(
                SavedView.objects.filter(name__icontains=query),
                request.user,
                "view_savedview",
            )
            if request.user.has_perm("documents.view_savedview")
            else []
        )
        saved_views = saved_views[:OBJECT_LIMIT]
        tags = (
            restrict_queryset_to_visible(
                Tag.objects.filter(name__icontains=query),
                request.user,
                "view_tag",
            )
            if request.user.has_perm("documents.view_tag")
            else []
        )
        tags = tags[:OBJECT_LIMIT]
        correspondents = (
            restrict_queryset_to_visible(
                Correspondent.objects.filter(name__icontains=query),
                request.user,
                "view_correspondent",
            )
            if request.user.has_perm("documents.view_correspondent")
            else []
        )
        correspondents = correspondents[:OBJECT_LIMIT]
        document_types = (
            restrict_queryset_to_visible(
                DocumentType.objects.filter(name__icontains=query),
                request.user,
                "view_documenttype",
            )
            if request.user.has_perm("documents.view_documenttype")
            else []
        )
        document_types = document_types[:OBJECT_LIMIT]
        storage_paths = (
            restrict_queryset_to_visible(
                StoragePath.objects.filter(name__icontains=query),
                request.user,
                "view_storagepath",
            )
            if request.user.has_perm("documents.view_storagepath")
            else []
        )
        storage_paths = storage_paths[:OBJECT_LIMIT]
        users = (
            User.objects.filter(username__icontains=query)
            if request.user.has_perm("auth.view_user")
            else []
        )
        users = users[:OBJECT_LIMIT]
        groups = (
            Group.objects.filter(name__icontains=query)
            if request.user.has_perm("auth.view_group")
            else []
        )
        groups = groups[:OBJECT_LIMIT]
        mail_rules = (
            restrict_queryset_to_visible(
                MailRule.objects.filter(name__icontains=query),
                request.user,
                "view_mailrule",
            )
            if request.user.has_perm("paperless_mail.view_mailrule")
            else []
        )
        mail_rules = mail_rules[:OBJECT_LIMIT]
        mail_accounts = (
            restrict_queryset_to_visible(
                MailAccount.objects.filter(name__icontains=query),
                request.user,
                "view_mailaccount",
            )
            if request.user.has_perm("paperless_mail.view_mailaccount")
            else []
        )
        mail_accounts = mail_accounts[:OBJECT_LIMIT]
        workflows = (
            Workflow.objects.filter(name__icontains=query)
            if request.user.has_perm("documents.view_workflow")
            else []
        )
        workflows = workflows[:OBJECT_LIMIT]
        custom_fields = (
            CustomField.objects.filter(name__icontains=query)
            if request.user.has_perm("documents.view_customfield")
            else []
        )
        custom_fields = custom_fields[:OBJECT_LIMIT]

        context = {
            "request": request,
        }

        docs_serializer = DocumentSerializer(
            docs,
            many=True,
            context=context,
            fields=("id", "title", "created"),
        )
        saved_views_serializer = SavedViewSerializer(
            saved_views,
            many=True,
            context=context,
        )
        tags_serializer = TagSerializer(tags, many=True, context=context)
        correspondents_serializer = CorrespondentSerializer(
            correspondents,
            many=True,
            context=context,
        )
        document_types_serializer = DocumentTypeSerializer(
            document_types,
            many=True,
            context=context,
        )
        storage_paths_serializer = StoragePathSerializer(
            storage_paths,
            many=True,
            context=context,
        )
        users_serializer = UserSerializer(users, many=True, context=context)
        groups_serializer = GroupSerializer(groups, many=True, context=context)
        mail_rules_serializer = MailRuleSerializer(
            mail_rules,
            many=True,
            context=context,
        )
        mail_accounts_serializer = MailAccountSerializer(
            mail_accounts,
            many=True,
            context=context,
        )
        workflows_serializer = WorkflowSerializer(workflows, many=True, context=context)
        custom_fields_serializer = CustomFieldSerializer(
            custom_fields,
            many=True,
            context=context,
        )

        return Response(
            {
                "total": len(docs)
                + len(saved_views)
                + len(tags)
                + len(correspondents)
                + len(document_types)
                + len(storage_paths)
                + len(users)
                + len(groups)
                + len(mail_rules)
                + len(mail_accounts)
                + len(workflows)
                + len(custom_fields),
                "documents": docs_serializer.data,
                "saved_views": saved_views_serializer.data,
                "tags": tags_serializer.data,
                "correspondents": correspondents_serializer.data,
                "document_types": document_types_serializer.data,
                "storage_paths": storage_paths_serializer.data,
                "users": users_serializer.data,
                "groups": groups_serializer.data,
                "mail_rules": mail_rules_serializer.data,
                "mail_accounts": mail_accounts_serializer.data,
                "workflows": workflows_serializer.data,
                "custom_fields": custom_fields_serializer.data,
            },
        )


@extend_schema_view(
    get=extend_schema(
        description="Get statistics for the current user",
        responses={
            (200, "application/json"): inline_serializer(
                name="Statistics",
                fields={
                    "documents_total": serializers.IntegerField(),
                    "documents_inbox": serializers.IntegerField(allow_null=True),
                    "inbox_tag": serializers.IntegerField(
                        allow_null=True,
                        help_text="The first inbox tag, kept for backwards compatibility",
                    ),
                    "inbox_tags": serializers.ListField(
                        child=serializers.IntegerField(),
                        allow_null=True,
                    ),
                    "document_file_type_counts": serializers.ListField(
                        child=inline_serializer(
                            name="MimeTypeCount",
                            fields={
                                "mime_type": serializers.CharField(),
                                "mime_type_count": serializers.IntegerField(),
                            },
                        ),
                    ),
                    "character_count": serializers.IntegerField(),
                    "tag_count": serializers.IntegerField(),
                    "correspondent_count": serializers.IntegerField(),
                    "document_type_count": serializers.IntegerField(),
                    "storage_path_count": serializers.IntegerField(),
                    "current_asn": serializers.IntegerField(),
                },
            ),
        },
    ),
)
class StatisticsView(GenericAPIView[Any]):
    permission_classes = (IsAuthenticated,)

    def get(self, request, format=None):
        user = request.user if request.user is not None else None
        can_view_global_stats = has_global_statistics_permission(user) or user is None

        documents = (
            Document.objects.all()
            if can_view_global_stats
            else Document.objects.filter(id__in=permitted_document_ids(user))
        ).filter(root_document__isnull=True)
        tags = (
            Tag.objects.all()
            if can_view_global_stats
            else restrict_queryset_to_visible(Tag.objects.all(), user, "view_tag")
        ).only("id", "is_inbox_tag")
        correspondent_count = (
            Correspondent.objects.count()
            if can_view_global_stats
            else restrict_queryset_to_visible(
                Correspondent.objects.all(),
                user,
                "view_correspondent",
            ).count()
        )
        document_type_count = (
            DocumentType.objects.count()
            if can_view_global_stats
            else restrict_queryset_to_visible(
                DocumentType.objects.all(),
                user,
                "view_documenttype",
            ).count()
        )
        storage_path_count = (
            StoragePath.objects.count()
            if can_view_global_stats
            else restrict_queryset_to_visible(
                StoragePath.objects.all(),
                user,
                "view_storagepath",
            ).count()
        )

        inbox_tag_pks = list(
            tags.filter(is_inbox_tag=True).values_list("pk", flat=True),
        )

        documents_inbox = (
            documents.filter(tags__id__in=inbox_tag_pks).values("id").distinct().count()
            if inbox_tag_pks
            else None
        )

        # Single SQL request for document stats and mime type counts
        mime_type_stats = list(
            documents.values("mime_type")
            .annotate(
                mime_type_count=Count("id"),
                mime_type_chars=Sum("content_length"),
            )
            .order_by("-mime_type_count"),
        )

        # Calculate totals from grouped results
        documents_total = sum(row["mime_type_count"] for row in mime_type_stats)
        character_count = sum(row["mime_type_chars"] or 0 for row in mime_type_stats)
        document_file_type_counts = [
            {"mime_type": row["mime_type"], "mime_type_count": row["mime_type_count"]}
            for row in mime_type_stats
        ]

        current_asn = documents.aggregate(
            Max("archive_serial_number", default=0),
        ).get(
            "archive_serial_number__max",
        )

        return Response(
            {
                "documents_total": documents_total,
                "documents_inbox": documents_inbox,
                "inbox_tag": (
                    inbox_tag_pks[0] if inbox_tag_pks else None
                ),  # backwards compatibility
                "inbox_tags": (inbox_tag_pks or None),
                "document_file_type_counts": document_file_type_counts,
                "character_count": character_count,
                "tag_count": len(tags),
                "correspondent_count": correspondent_count,
                "document_type_count": document_type_count,
                "storage_path_count": storage_path_count,
                "current_asn": current_asn,
            },
        )


@extend_schema_view(
    post=extend_schema(
        operation_id="bulk_download",
        description="Download multiple documents as a ZIP archive.",
        responses={
            (HTTPStatus.OK, "application/zip"): OpenApiTypes.BINARY,
            HTTPStatus.FORBIDDEN: None,
        },
    ),
)
class BulkDownloadView(DocumentSelectionMixin, GenericAPIView[Any]):
    permission_classes = (IsAuthenticated, ViewDocumentsPermissions)
    serializer_class = BulkDownloadSerializer
    parser_classes = (parsers.JSONParser,)

    def post(self, request, format=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ids = self._resolve_document_ids(
            user=request.user,
            validated_data=serializer.validated_data,
        )
        documents = Document.objects.filter(pk__in=ids)
        compression = serializer.validated_data.get("compression")
        content = serializer.validated_data.get("content")
        follow_filename_format = serializer.validated_data.get("follow_formatting")

        if documents.exclude(id__in=permitted_document_ids(request.user)).exists():
            return HttpResponseForbidden("Insufficient permissions")
        versioned_documents = [
            get_latest_version_for_root(get_root_document(document))
            for document in documents
        ]

        if content == "both":
            strategy_class = OriginalAndArchiveStrategy
        elif content == "originals":
            strategy_class = OriginalsOnlyStrategy
        else:
            strategy_class = ArchiveOnlyStrategy

        settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            dir=settings.SCRATCH_DIR,
            suffix="-compressed-archive",
        )
        os.close(fd)
        temp_path = Path(temp_name)

        try:
            with zipfile.ZipFile(temp_path, "w", compression) as zipf:
                strategy = strategy_class(
                    zipf,
                    follow_formatting=follow_filename_format,
                )
                for document in versioned_documents:
                    strategy.add_document(document)

            f = temp_path.open("rb")
            temp_path.unlink()
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

        return FileResponse(
            f,
            as_attachment=True,
            filename="documents.zip",
            content_type="application/zip",
        )


@extend_schema_view(
    **generate_object_with_permissions_schema(StoragePathSerializer),
    test=extend_schema(
        operation_id="storage_paths_test",
        description="Test a storage path template against a document.",
        request=StoragePathTestSerializer,
        responses={
            (HTTPStatus.OK, "application/json"): OpenApiTypes.STR,
        },
    ),
)
class StoragePathViewSet(PermissionsAwareDocumentCountMixin, ModelViewSet[StoragePath]):
    model = StoragePath

    queryset = StoragePath.objects.select_related("owner").order_by(
        Lower("name"),
    )

    serializer_class = StoragePathSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = StoragePathFilterSet
    ordering_fields = ("name", "path", "matching_algorithm", "match", "document_count")

    def get_permissions(self):
        if self.action == "test":
            # Test action does not require object level permissions
            self.permission_classes = (IsAuthenticated, ViewDocumentsPermissions)
        return super().get_permissions()

    def destroy(self, request, *args, **kwargs):
        """
        When a storage path is deleted, see if documents
        using it require a rename/move
        """
        instance = self.get_object()
        doc_ids = [doc.id for doc in instance.documents.all()]

        # perform the deletion so renaming/moving can happen
        response = super().destroy(request, *args, **kwargs)

        if doc_ids:
            bulk_edit.bulk_update_documents.apply_async(
                kwargs={"document_ids": doc_ids},
                headers={"trigger_source": PaperlessTask.TriggerSource.SYSTEM},
            )

        return response

    @action(methods=["post"], detail=False)
    def test(self, request):
        """
        Test storage path against a document
        """
        serializer = StoragePathTestSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        document = serializer.validated_data.get("document")
        path = serializer.validated_data.get("path")

        result = format_filename(document, path)
        if result:
            extension = (
                Path(str(document.filename)).suffix if document.filename else ""
            ) or document.file_type
            result_path = Path(result)
            result = str(result_path.with_name(f"{result_path.name}{extension}"))
        return Response(result)


class UiSettingsView(GenericAPIView[Any]):
    queryset = UiSettings.objects.all()
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    serializer_class = UiSettingsViewSerializer

    def get(self, request, format=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = User.objects.select_related("ui_settings").get(pk=request.user.id)
        ui_settings = {}
        if hasattr(user, "ui_settings"):
            ui_settings = user.ui_settings.settings
        if "update_checking" in ui_settings:
            ui_settings["update_checking"]["backend_setting"] = (
                settings.ENABLE_UPDATE_CHECK
            )
        else:
            ui_settings["update_checking"] = {
                "backend_setting": settings.ENABLE_UPDATE_CHECK,
            }

        ui_settings["trash_delay"] = settings.EMPTY_TRASH_DELAY

        general_config = GeneralConfig()

        ui_settings["version"] = version.__full_version_str__

        ui_settings["app_title"] = settings.APP_TITLE
        if general_config.app_title is not None and len(general_config.app_title) > 0:
            ui_settings["app_title"] = general_config.app_title
        ui_settings["app_logo"] = settings.APP_LOGO
        if general_config.app_logo is not None and len(general_config.app_logo) > 0:
            ui_settings["app_logo"] = general_config.app_logo

        ui_settings["django_admin_enabled"] = settings.ENABLE_DJANGO_ADMIN
        ui_settings["auditlog_enabled"] = settings.AUDIT_LOG_ENABLED

        ui_settings["remote_ocr"] = {
            "configured": RemoteEngineConfig.from_app_config().engine_is_valid(),
            "mode": RemoteOCRConfig().remote_ocr_mode,
        }

        if settings.GMAIL_OAUTH_ENABLED or settings.OUTLOOK_OAUTH_ENABLED:
            manager = PaperlessMailOAuth2Manager()
            if settings.GMAIL_OAUTH_ENABLED:
                ui_settings["gmail_oauth_url"] = manager.get_gmail_authorization_url()
                request.session["oauth_state"] = manager.state
            if settings.OUTLOOK_OAUTH_ENABLED:
                ui_settings["outlook_oauth_url"] = (
                    manager.get_outlook_authorization_url()
                )
                request.session["oauth_state"] = manager.state

        ui_settings["email_enabled"] = settings.EMAIL_ENABLED

        ai_config = AIConfig()

        ui_settings["ai_enabled"] = ai_config.ai_enabled

        user_resp = {
            "id": user.id,
            "username": user.username,
            "is_staff": user.is_staff,
            "is_superuser": user.is_superuser,
            "groups": list(user.groups.values_list("id", flat=True)),
        }

        if len(user.first_name) > 0:
            user_resp["first_name"] = user.first_name
        if len(user.last_name) > 0:
            user_resp["last_name"] = user.last_name

        # strip <app_label>.
        roles = map(lambda perm: re.sub(r"^\w+.", "", perm), user.get_all_permissions())
        return Response(
            {
                "user": user_resp,
                "settings": ui_settings,
                "permissions": roles,
            },
        )

    def post(self, request, format=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        serializer.save(user=self.request.user)

        return Response(
            {
                "success": True,
            },
        )


GITHUB_CACHE_KEY = "github_data:%s"
GITHUB_RELEASES_CACHE_TIMEOUT = 60 * 60 * 12
GITHUB_REQUEST_TIMEOUT = 5


GITHUB_RELEASES_URL = (
    "https://api.github.com/repos/paperless-ngx/paperless-ngx/releases"
)
GITHUB_RELEASES_PER_PAGE = 10
# Caps how far back a range can walk, e.g. for a bad `since`
GITHUB_RELEASES_MAX_PAGES = 3


def _fetch_github_releases_json(url: str, params: dict | None = None) -> Any | None:
    try:
        resp = httpx.get(
            url,
            params=params,
            # GitHub renders release bodies as HTML
            headers={"Accept": "application/vnd.github.html+json"},
            timeout=GITHUB_REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()
    except ValueError as e:
        logger.debug(f"An error occurred parsing GitHub releases json: {e}")
    except httpx.HTTPError as e:
        logger.debug(f"An error occurred fetching GitHub releases: {e}")
    return None


def _parse_github_release(release: dict[str, Any]) -> dict[str, Any] | None:
    if release.get("draft") or release.get("prerelease"):
        return None
    try:
        # Some early tags used ngx-x.y.z
        release_version = packaging_version.parse(
            release["tag_name"].removeprefix("ngx-"),
        )
    except packaging_version.InvalidVersion:
        return None
    return {
        "version": str(release_version),
        "name": release.get("name") or release["tag_name"],
        "body_html": release.get("body_html") or "",
        "html_url": release["html_url"],
        "published_at": release.get("published_at"),
    }


def get_github_release(version_str: str) -> dict[str, Any] | None:
    """
    Fetch a single pngx release from GitHub by version.
    """
    cache_key = GITHUB_CACHE_KEY % f"release:{version_str}"
    release = cache.get(cache_key)
    if release is not None:
        return release
    data = _fetch_github_releases_json(f"{GITHUB_RELEASES_URL}/tags/v{version_str}")
    if data is None:
        return None
    try:
        release = _parse_github_release(data)
    except (KeyError, TypeError, AttributeError) as e:
        logger.debug(f"An error occurred parsing GitHub release json: {e}")
        return None
    if release is not None:
        cache.set(cache_key, release, GITHUB_RELEASES_CACHE_TIMEOUT)
    return release


def get_github_releases(
    since: packaging_version.Version,
    until: packaging_version.Version,
) -> list[dict[str, Any]] | None:
    """
    Fetch pngx releases from GitHub after `since` up to and including `until`,
    newest first.
    """
    # Keyed on the range so an upgrade (pill) or a newly detected release
    # (update available) changes `until` and gets a fresh fetch
    cache_key = GITHUB_CACHE_KEY % f"releases:{since}:{until}"
    releases = cache.get(cache_key)
    if releases is not None:
        return releases
    releases = []
    # Releases are listed newest first, so stop paging once we reach `since`
    for page in range(1, GITHUB_RELEASES_MAX_PAGES + 1):
        data = _fetch_github_releases_json(
            GITHUB_RELEASES_URL,
            params={"per_page": GITHUB_RELEASES_PER_PAGE, "page": page},
        )
        if data is None:
            return None
        try:
            batch = [r for r in map(_parse_github_release, data) if r is not None]
        except (KeyError, TypeError, AttributeError) as e:
            logger.debug(f"An error occurred parsing GitHub releases json: {e}")
            return None
        releases.extend(batch)
        if len(data) < GITHUB_RELEASES_PER_PAGE or any(
            packaging_version.parse(r["version"]) <= since for r in batch
        ):
            break
    releases = [
        r for r in releases if since < packaging_version.parse(r["version"]) <= until
    ]
    cache.set(cache_key, releases, GITHUB_RELEASES_CACHE_TIMEOUT)
    return releases


def get_github_stars() -> int | None:
    """
    Fetch the number of stars for the Paperless-NGX repository from GitHub.
    """
    count = cache.get(GITHUB_CACHE_KEY % "stars")
    if count is not None:
        return count
    try:
        resp = httpx.get(
            "https://api.github.com/repos/paperless-ngx/paperless-ngx",
            headers={"Accept": "application/vnd.github+json"},
            timeout=GITHUB_REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        count = resp.json()["stargazers_count"]
    except Exception as e:
        logger.debug(f"An error occurred fetching GitHub stars: {e}")
        return None
    cache.set(GITHUB_CACHE_KEY % "stars", count, 60 * 60)
    return count


@extend_schema_view(
    get=extend_schema(
        description="Get the current version of the Paperless-NGX server",
        responses={
            (200, "application/json"): inline_serializer(
                name="RemoteVersion",
                fields={
                    "version": serializers.CharField(),
                    "update_available": serializers.BooleanField(),
                },
            ),
        },
    ),
)
class RemoteVersionView(GenericAPIView[Any]):
    cache_key = "remote_version_view_latest_release"

    def get(self, request, format=None):
        current_version = packaging_version.parse(version.__full_version_str__)
        remote_version = cache.get(self.cache_key)
        if remote_version is None:
            try:
                resp = httpx.get(
                    "https://api.github.com/repos/paperless-ngx/paperless-ngx/releases/latest",
                    headers={"Accept": "application/json"},
                )
                resp.raise_for_status()
                data = resp.json()
                remote_version = data["tag_name"]
                # Some early tags used ngx-x.y.z
                remote_version = remote_version.removeprefix("ngx-")
            except ValueError as e:
                logger.debug(f"An error occurred parsing remote version json: {e}")
            except httpx.HTTPError as e:
                logger.debug(f"An error occurred checking for available updates: {e}")

            if remote_version:
                cache.set(self.cache_key, remote_version, 60 * 15)
            else:
                remote_version = "0.0.0"

        is_greater_than_current = (
            packaging_version.parse(remote_version) > current_version
        )

        return Response(
            {
                "version": remote_version,
                "update_available": is_greater_than_current,
            },
        )


@extend_schema_view(
    get=extend_schema(
        description=(
            "Get release notes from GitHub for releases newer than `since`, "
            "up to and including `until` (default: the running version). "
            "Without `since`, only the `until` version's notes are returned."
        ),
        parameters=[
            OpenApiParameter(
                name="since",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
            OpenApiParameter(
                name="until",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={
            (200, "application/json"): inline_serializer(
                name="ReleaseNotes",
                fields={
                    "version": serializers.CharField(),
                    "releases": serializers.ListField(
                        child=serializers.DictField(),
                        help_text="GitHub release objects",
                    ),
                    "stars": serializers.IntegerField(allow_null=True),
                },
            ),
        },
    ),
)
class ReleaseNotesView(GenericAPIView[Any]):
    permission_classes = [IsAuthenticated]

    def get(self, request, format=None):
        current_version = packaging_version.parse(version.__full_version_str__)
        since = until = None
        try:
            if since_param := request.query_params.get("since"):
                since = packaging_version.parse(since_param)
            if until_param := request.query_params.get("until"):
                until = packaging_version.parse(until_param)
        except packaging_version.InvalidVersion:
            return HttpResponseBadRequest("Invalid version")
        # Newer releases can be requested e.g. for "update available"
        until = until or current_version

        if since is None:
            release = get_github_release(str(until))
            releases = [release] if release else []
        else:
            releases = get_github_releases(since, until) or []

        return Response(
            {
                "version": version.__full_version_str__,
                "releases": releases,
                "stars": get_github_stars(),
            },
        )


class _TasksViewSetSchema(AutoSchema):
    _UNPAGINATED_ACTIONS = frozenset({"summary", "active", "status_counts"})

    def _get_paginator(self):
        if getattr(self.view, "action", None) in self._UNPAGINATED_ACTIONS:
            return None
        return super()._get_paginator()


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter(
                name="task_id",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Filter tasks by Celery UUID",
            ),
        ],
    ),
    acknowledge=extend_schema(
        operation_id="acknowledge_tasks",
        description="Acknowledge a list of tasks, or all visible unacknowledged tasks",
        request=AcknowledgeTasksViewSerializer,
        responses={
            (200, "application/json"): inline_serializer(
                name="AcknowledgeTasks",
                fields={
                    "result": serializers.IntegerField(),
                },
            ),
        },
    ),
    run=extend_schema(
        operation_id="run_task",
        description="Manually dispatch a background task. Superuser only.",
        request=RunTaskSerializer,
        responses={
            (200, "application/json"): inline_serializer(
                name="RunTask",
                fields={"task_id": serializers.CharField()},
            ),
            (400, "application/json"): inline_serializer(
                name="RunTaskError",
                fields={"error": serializers.CharField()},
            ),
        },
    ),
    summary=extend_schema(
        responses={200: TaskSummarySerializer(many=True)},
        parameters=[
            OpenApiParameter(
                name="days",
                type={"type": "integer", "minimum": 1, "maximum": 365, "default": 30},
                location=OpenApiParameter.QUERY,
                required=False,
                description="Number of days to include in aggregation (default 30, min 1, max 365)",
            ),
        ],
    ),
    status_counts=extend_schema(
        responses={
            200: inline_serializer(
                name="TaskStatusCounts",
                fields={
                    "all": serializers.IntegerField(),
                    "needs_attention": serializers.IntegerField(),
                    "in_progress": serializers.IntegerField(),
                    "completed": serializers.IntegerField(),
                },
            ),
        },
    ),
    active=extend_schema(
        description="Currently pending and running tasks (capped at 50).",
        responses={200: TaskSerializerV10(many=True)},
    ),
)
class TasksViewSet(ReadOnlyModelViewSet[PaperlessTask]):
    schema = _TasksViewSetSchema()
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    pagination_class = StandardPagination
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
    )
    filterset_class = PaperlessTaskFilterSet
    ordering_fields = [
        "date_created",
        "date_done",
        "status",
        "task_type",
        "duration_seconds",
        "wait_time_seconds",
    ]
    ordering = ["-date_created"]
    # Needed for drf-spectacular schema generation (get_queryset touches request.user)
    queryset = PaperlessTask.objects.none()

    # v9 backwards compat: maps old task_name values to new task_type values
    _V9_TASK_NAME_TO_TYPE = {
        "check_sanity": PaperlessTask.TaskType.SANITY_CHECK,
        "llmindex_update": PaperlessTask.TaskType.LLM_INDEX,
    }

    # v9 backwards compat: maps old "type" query param values to new TriggerSource.
    # Must match the reverse of TaskSerializerV9._TRIGGER_SOURCE_TO_V9_TYPE.
    _V9_TYPE_TO_TRIGGER_SOURCES = {
        "auto_task": [
            PaperlessTask.TriggerSource.SYSTEM,
            PaperlessTask.TriggerSource.EMAIL_CONSUME,
            PaperlessTask.TriggerSource.FOLDER_CONSUME,
        ],
        "scheduled_task": [PaperlessTask.TriggerSource.SCHEDULED],
        "manual_task": [
            PaperlessTask.TriggerSource.MANUAL,
            PaperlessTask.TriggerSource.WEB_UI,
            PaperlessTask.TriggerSource.API_UPLOAD,
        ],
    }

    _RUNNABLE_TASKS = {
        PaperlessTask.TaskType.TRAIN_CLASSIFIER: (train_classifier, {}),
        PaperlessTask.TaskType.SANITY_CHECK: (sanity_check, {"raise_on_error": False}),
        PaperlessTask.TaskType.LLM_INDEX: (llmindex_index, {"rebuild": False}),
    }
    _STATUS_COUNT_EXCLUDED_FILTERS = frozenset({"status", "is_complete"})

    def get_serializer_class(self):
        # v9: use backwards-compatible serializer with old field names
        if self.request.version and int(self.request.version) < 10:
            return TaskSerializerV9
        return TaskSerializerV10

    def paginate_queryset(self, queryset):
        # v9: tasks endpoint was not paginated; preserve plain-list response
        if self.request.version and int(self.request.version) < 10:
            return None
        return super().paginate_queryset(queryset)

    def get_queryset(self):
        is_v9 = self.request.version and int(self.request.version) < 10
        if self.request.user.is_staff:
            queryset = PaperlessTask.objects.all()
        else:
            # Own tasks + unowned (system/scheduled) tasks. Tasks owned by other
            # users are never visible to non-staff regardless of API version.
            queryset = PaperlessTask.objects.filter(
                Q(owner=self.request.user) | Q(owner__isnull=True),
            )
        # v9 backwards compat: map old query params to new field names
        if is_v9:
            task_name = self.request.query_params.get("task_name")
            if task_name is not None:
                mapped = self._V9_TASK_NAME_TO_TYPE.get(task_name, task_name)
                queryset = queryset.filter(task_type=mapped)
            task_type_old = self.request.query_params.get("type")
            if task_type_old is not None:
                sources = self._V9_TYPE_TO_TRIGGER_SOURCES.get(task_type_old)
                if sources:
                    queryset = queryset.filter(trigger_source__in=sources)
        # v10+: direct task_id param for backwards compat
        task_id = self.request.query_params.get("task_id")
        if task_id is not None:
            queryset = queryset.filter(task_id=task_id)
        return queryset

    def get_status_count_queryset(self):
        """Apply task filters except the status dimensions represented by the counts."""
        query_params = self.request.query_params.copy()
        for param in self._STATUS_COUNT_EXCLUDED_FILTERS:
            query_params.pop(param, None)

        filterset = self.filterset_class(
            data=query_params,
            queryset=self.get_queryset(),
            request=self.request,
        )
        if not filterset.is_valid():
            raise ValidationError(filterset.errors)
        return filterset.qs

    @action(
        methods=["post"],
        detail=False,
        permission_classes=[IsAuthenticated, AcknowledgeTasksPermissions],
    )
    def acknowledge(self, request):
        queryset = self.get_queryset()
        serializer = AcknowledgeTasksViewSerializer(
            data=request.data,
            context={"queryset": queryset},
        )
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("all", False):
            tasks = queryset.filter(acknowledged=False)
        else:
            task_ids = serializer.validated_data.get("tasks")
            tasks = queryset.filter(id__in=task_ids)
        count = tasks.update(acknowledged=True)
        return Response({"result": count})

    def get_permissions(self):
        if self.action == "summary" and has_system_status_permission(
            getattr(self.request, "user", None),
        ):
            return [IsAuthenticated()]
        return super().get_permissions()

    @action(methods=["get"], detail=False)
    def summary(self, request):
        """Aggregated task statistics per task_type over the last N days (default 30)."""
        try:
            days = min(365, max(1, int(request.query_params.get("days", 30))))
        except (TypeError, ValueError):
            return Response(
                {"days": "Must be a positive integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cutoff = timezone.now() - timedelta(days=days)
        if has_system_status_permission(request.user):
            queryset = PaperlessTask.objects.filter(date_created__gte=cutoff)
        else:
            queryset = self.get_queryset().filter(date_created__gte=cutoff)

        data = queryset.values("task_type").annotate(
            total_count=Count("id"),
            pending_count=Count("id", filter=Q(status=PaperlessTask.Status.PENDING)),
            success_count=Count("id", filter=Q(status=PaperlessTask.Status.SUCCESS)),
            failure_count=Count("id", filter=Q(status=PaperlessTask.Status.FAILURE)),
            avg_duration_seconds=Avg(
                "duration_seconds",
                filter=Q(duration_seconds__isnull=False),
            ),
            avg_wait_time_seconds=Avg(
                "wait_time_seconds",
                filter=Q(wait_time_seconds__isnull=False),
            ),
            last_run=Max("date_created"),
            last_success=Max(
                "date_done",
                filter=Q(status=PaperlessTask.Status.SUCCESS),
            ),
            last_failure=Max(
                "date_done",
                filter=Q(status=PaperlessTask.Status.FAILURE),
            ),
        )
        serializer = TaskSummarySerializer(data, many=True)
        return Response(serializer.data)

    @action(methods=["get"], detail=False)
    def status_counts(self, request):
        """Aggregated task counts for task UI sections."""
        queryset = self.get_status_count_queryset()
        counts = queryset.aggregate(
            all=Count("id"),
            needs_attention=Count(
                "id",
                filter=Q(
                    status__in=[
                        PaperlessTask.Status.FAILURE,
                        PaperlessTask.Status.REVOKED,
                    ],
                ),
            ),
            in_progress=Count(
                "id",
                filter=Q(
                    status__in=[
                        PaperlessTask.Status.PENDING,
                        PaperlessTask.Status.STARTED,
                    ],
                ),
            ),
            completed=Count("id", filter=Q(status=PaperlessTask.Status.SUCCESS)),
        )
        return Response(counts)

    @action(methods=["get"], detail=False)
    def active(self, request):
        """Currently pending and running tasks (capped at 50)."""
        queryset = (
            self.get_queryset()
            .filter(
                status__in=[PaperlessTask.Status.PENDING, PaperlessTask.Status.STARTED],
            )
            .order_by("-date_created")[:50]
        )
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(methods=["post"], detail=False)
    def run(self, request):
        """Manually dispatch a background task. Superuser only."""
        if not request.user.is_superuser:
            return HttpResponseForbidden("Insufficient permissions")
        serializer = RunTaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task_type = serializer.validated_data.get("task_type")

        if task_type not in self._RUNNABLE_TASKS:
            return Response(
                {"error": f"Task type '{task_type}' cannot be manually triggered"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            task_func, task_kwargs = self._RUNNABLE_TASKS[task_type]
            async_result = task_func.apply_async(
                kwargs=task_kwargs,
                headers={"trigger_source": PaperlessTask.TriggerSource.MANUAL},
            )
            return Response({"task_id": async_result.id})
        except Exception as e:
            logger.warning(f"Error running task: {e!s}")
            return HttpResponseServerError(
                "Error running task, check logs for more detail.",
            )


class ShareLinkViewSet(
    PassUserMixin,
    CreateModelMixin,
    RetrieveModelMixin,
    DestroyModelMixin,
    ListModelMixin,
    GenericViewSet,
):
    model = ShareLink

    queryset = ShareLink.objects.select_related("document")

    serializer_class = ShareLinkSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = ShareLinkFilterSet
    ordering_fields = ("created", "expiration", "document__title")


@extend_schema_view(
    rebuild=extend_schema(
        operation_id="share_link_bundles_rebuild",
        description="Reset and re-queue a share link bundle for processing.",
        responses={
            HTTPStatus.OK: ShareLinkBundleSerializer,
            (HTTPStatus.BAD_REQUEST, "application/json"): inline_serializer(
                name="RebuildBundleError",
                fields={"detail": serializers.CharField()},
            ),
        },
    ),
)
class ShareLinkBundleViewSet(PassUserMixin, ModelViewSet[ShareLinkBundle]):
    model = ShareLinkBundle

    # Bundles are immutable once created; rebuild via the dedicated action
    # rather than PUT/PATCH.
    http_method_names = ["get", "post", "delete", "head", "options"]

    queryset = ShareLinkBundle.objects.all()

    serializer_class = ShareLinkBundleSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
        PermittedObjectsFilter,
    )
    filterset_class = ShareLinkBundleFilterSet
    ordering_fields = ("created", "expiration", "status")

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.action in {"create", "rebuild"}:
            permissions.append(ViewDocumentsPermissions())
        return permissions

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related("documents")
            .annotate(document_total=Count("documents", distinct=True))
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document_ids = serializer.validated_data["document_ids"]
        documents_qs = Document.objects.filter(pk__in=document_ids).select_related(
            "owner",
        )
        found_ids = set(documents_qs.values_list("pk", flat=True))
        missing = sorted(set(document_ids) - found_ids)
        if missing:
            raise ValidationError(
                {
                    "document_ids": _(
                        "Documents not found: %(ids)s",
                    )
                    % {"ids": ", ".join(str(item) for item in missing)},
                },
            )

        denied_id = (
            documents_qs.exclude(id__in=permitted_document_ids(request.user))
            .order_by("pk")
            .values_list("pk", flat=True)
            .first()
        )
        if denied_id is not None:
            raise ValidationError(
                {
                    "document_ids": _(
                        "Insufficient permissions to share document %(id)s.",
                    )
                    % {"id": denied_id},
                },
            )

        documents = list(documents_qs)
        document_map = {document.pk: document for document in documents}
        ordered_documents = [document_map[doc_id] for doc_id in document_ids]

        bundle = serializer.save(
            owner=request.user,
            documents=ordered_documents,
        )
        bundle.remove_file()
        bundle.status = ShareLinkBundle.Status.PENDING
        bundle.last_error = None
        bundle.size_bytes = None
        bundle.built_at = None
        bundle.file_path = ""
        bundle.save(
            update_fields=[
                "status",
                "last_error",
                "size_bytes",
                "built_at",
                "file_path",
            ],
        )
        build_share_link_bundle.apply_async(
            kwargs={"bundle_id": bundle.pk},
            headers={"trigger_source": PaperlessTask.TriggerSource.MANUAL},
        )
        bundle.document_total = len(ordered_documents)
        response_serializer = self.get_serializer(bundle)
        headers = self.get_success_headers(response_serializer.data)
        return Response(
            response_serializer.data,
            status=status.HTTP_201_CREATED,
            headers=headers,
        )

    @action(detail=True, methods=["post"])
    def rebuild(self, request, pk=None):
        bundle = self.get_object()
        if bundle.documents.exclude(
            pk__in=permitted_document_ids(request.user),
        ).exists():
            raise PermissionDenied(
                _("Insufficient permissions to rebuild this bundle."),
            )
        if bundle.status == ShareLinkBundle.Status.PROCESSING:
            return Response(
                {"detail": _("Bundle is already being processed.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bundle.remove_file()
        bundle.status = ShareLinkBundle.Status.PENDING
        bundle.last_error = None
        bundle.size_bytes = None
        bundle.built_at = None
        bundle.file_path = ""
        bundle.save(
            update_fields=[
                "status",
                "last_error",
                "size_bytes",
                "built_at",
                "file_path",
            ],
        )
        build_share_link_bundle.apply_async(
            kwargs={"bundle_id": bundle.pk},
            headers={"trigger_source": PaperlessTask.TriggerSource.MANUAL},
        )
        bundle.document_total = (
            getattr(bundle, "document_total", None) or bundle.documents.count()
        )
        serializer = self.get_serializer(bundle)
        return Response(serializer.data)


class SharedLinkView(View):
    authentication_classes = []
    permission_classes = []

    def get(self, request, slug):
        share_link = ShareLink.objects.filter(slug=slug).first()
        if share_link is not None:
            if (
                share_link.expiration is not None
                and share_link.expiration < timezone.now()
            ):
                return HttpResponseRedirect(f"{settings.LOGIN_URL}?sharelink_expired=1")
            try:
                return serve_file(
                    doc=share_link.document,
                    use_archive=share_link.file_version == ShareLink.FileVersion.ARCHIVE
                    and share_link.document.has_archive_version,
                    disposition="inline",
                )
            except FileNotFoundError:
                return HttpResponseRedirect(
                    f"{settings.LOGIN_URL}?sharelink_notfound=1",
                )

        bundle = ShareLinkBundle.objects.filter(slug=slug).first()
        if bundle is None:
            return HttpResponseRedirect(f"{settings.LOGIN_URL}?sharelink_notfound=1")

        if bundle.expiration is not None and bundle.expiration < timezone.now():
            return HttpResponseRedirect(f"{settings.LOGIN_URL}?sharelink_expired=1")

        if bundle.status in {
            ShareLinkBundle.Status.PENDING,
            ShareLinkBundle.Status.PROCESSING,
        }:
            return HttpResponse(
                _(
                    "The share link bundle is still being prepared. Please try again later.",
                ),
                status=status.HTTP_202_ACCEPTED,
            )

        file_path = bundle.absolute_file_path

        if (
            bundle.status == ShareLinkBundle.Status.FAILED
            or file_path is None
            or not file_path.exists()
        ):
            return HttpResponse(
                _(
                    "The share link bundle is unavailable.",
                ),
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        response = FileResponse(file_path.open("rb"), content_type="application/zip")
        short_slug = bundle.slug[:12]
        download_name = f"paperless-share-{short_slug}.zip"
        filename_normalized = (
            normalize("NFKD", download_name)
            .encode(
                "ascii",
                "ignore",
            )
            .decode("ascii")
        )
        filename_encoded = quote(download_name)
        response["Content-Disposition"] = (
            f"attachment; filename='{filename_normalized}'; "
            f"filename*=utf-8''{filename_encoded}"
        )
        return response


def serve_file(
    *,
    doc: Document,
    use_archive: bool,
    disposition: str,
    follow_formatting: bool = False,
) -> FileResponse:
    if use_archive:
        if TYPE_CHECKING:
            assert doc.archive_filename

        file_handle = doc.archive_file
        filename = (
            doc.archive_filename
            if follow_formatting
            else doc.get_public_filename(archive=True)
        )
        mime_type = "application/pdf"
    else:
        if TYPE_CHECKING:
            assert doc.filename

        file_handle = doc.source_file
        filename = doc.filename if follow_formatting else doc.get_public_filename()
        mime_type = doc.mime_type
        # Support browser previewing csv files by using text mime type
        if mime_type in {"application/csv", "text/csv"} and disposition == "inline":
            mime_type = "text/plain"
        # Tell browsers to use UTF-8 for the text files we parse as UTF-8
        if mime_type in {"text/plain", "text/csv", "application/csv"}:
            mime_type = f"{mime_type}; charset=utf-8"

    response = FileResponse(file_handle, content_type=mime_type)
    # Firefox is not able to handle unicode characters in filename field
    # RFC 5987 addresses this issue
    # see https://datatracker.ietf.org/doc/html/rfc5987#section-4.2
    # Chromium cannot handle commas in the filename
    filename_normalized = (
        normalize("NFKD", filename.replace(",", "_"))
        .encode(
            "ascii",
            "ignore",
        )
        .decode("ascii")
        .replace("\\", "_")
        .replace('"', "_")
    )
    filename_encoded = quote(filename)
    content_disposition = (
        f"{disposition}; "
        f'filename="{filename_normalized}"; '
        f"filename*=utf-8''{filename_encoded}"
    )
    response["Content-Disposition"] = content_disposition
    return response


@extend_schema_view(
    post=extend_schema(
        operation_id="bulk_edit_objects",
        description="Perform a bulk edit operation on a list of objects",
        external_docs={
            "description": "Further documentation",
            "url": "https://docs.paperless-ngx.com/api/#objects",
        },
        responses={
            200: inline_serializer(
                name="BulkEditResult",
                fields={
                    "result": serializers.CharField(),
                },
            ),
        },
    ),
)
class BulkEditObjectsView(PassUserMixin):
    permission_classes = (IsAuthenticated,)
    serializer_class = BulkEditObjectsSerializer
    parser_classes = (parsers.JSONParser,)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = self.request.user
        object_type = serializer.validated_data.get("object_type")
        object_ids = serializer.validated_data.get("objects")
        apply_to_all = serializer.validated_data.get("all")
        object_class = serializer.get_object_class(object_type)
        operation = serializer.validated_data.get("operation")
        model_name = object_class._meta.model_name
        perm_codename = (
            f"change_{model_name}"
            if operation == "set_permissions"
            else f"delete_{model_name}"
        )

        if apply_to_all:
            # Support all to avoid sending large lists of ids for bulk operations, with optional filters
            filters = serializer.validated_data.get("filters") or {}
            filterset_class = {
                "tags": TagFilterSet,
                "correspondents": CorrespondentFilterSet,
                "document_types": DocumentTypeFilterSet,
                "storage_paths": StoragePathFilterSet,
            }[object_type]
            user_permitted_objects = object_class.objects.filter(
                id__in=permitted_object_ids(user, object_class, perm_codename),
            )
            filterset = filterset_class(
                data=filters,
                queryset=user_permitted_objects,
            )
            # .qs silently drops an invalid filter, which would select every object
            if not filterset.is_valid():
                raise translate_validation(filterset.errors)
            objs = filterset.qs
            if object_type == "tags":
                editable_ids = set(user_permitted_objects.values_list("pk", flat=True))
                all_ids = set(objs.values_list("pk", flat=True))
                all_ids.update(Tag.get_hierarchy().descendants(all_ids) & editable_ids)
                objs = object_class.objects.filter(pk__in=all_ids)
            objs = objs.select_related("owner")
            object_ids = list(objs.values_list("pk", flat=True))
        else:
            objs = object_class.objects.select_related("owner").filter(
                pk__in=object_ids,
            )

        if object_type == "tags" and operation == "delete":
            objs = _with_tag_descendants(objs)

        if not user.is_superuser:
            perm = f"documents.{perm_codename}"
            # Limited to the owner (or unowned), same as documents, see BulkEditView
            has_perms = (
                user.has_perm(perm)
                and not objs.exclude(
                    Q(owner=user) | Q(owner__isnull=True),
                ).exists()
            )

            if not has_perms:
                return HttpResponseForbidden("Insufficient permissions")

        if operation == "set_permissions":
            permissions = serializer.validated_data.get("permissions")
            owner = serializer.validated_data.get("owner")
            merge = serializer.validated_data.get("merge")

            try:
                qs = object_class.objects.filter(id__in=object_ids)

                # if merge is true, we dont want to remove the owner
                if "owner" in serializer.validated_data and (
                    not merge or (merge and owner is not None)
                ):
                    # if merge is true, we dont want to overwrite the owner
                    qs_owner_update = qs.filter(owner__isnull=True) if merge else qs
                    qs_owner_update.update(owner=owner)

                if "permissions" in serializer.validated_data:
                    set_permissions_for_objects(
                        permissions=permissions,
                        model=object_class,
                        pks=qs.values_list("pk", flat=True),
                        merge=merge,
                    )

            except Exception as e:
                logger.warning(
                    f"An error occurred performing bulk permissions edit: {e!s}",
                )
                return HttpResponseBadRequest(
                    "Error performing bulk permissions edit, check logs for more detail.",
                )

        elif operation == "delete":
            objs.delete()

        return Response({"result": "OK"})


class WorkflowTriggerViewSet(ModelViewSet[WorkflowTrigger]):
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)

    serializer_class = WorkflowTriggerSerializer
    pagination_class = StandardPagination

    model = WorkflowTrigger

    queryset = WorkflowTrigger.objects.all()

    def partial_update(self, request, *args, **kwargs):
        if "id" in request.data and str(request.data["id"]) != str(kwargs["pk"]):
            return HttpResponseBadRequest(
                "ID in body does not match URL",
            )
        return super().partial_update(request, *args, **kwargs)


class WorkflowActionViewSet(ModelViewSet[WorkflowAction]):
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)

    serializer_class = WorkflowActionSerializer
    pagination_class = StandardPagination

    model = WorkflowAction

    queryset = WorkflowAction.objects.all().prefetch_related(
        "assign_tags",
        "assign_view_users",
        "assign_view_groups",
        "assign_change_users",
        "assign_change_groups",
        "assign_custom_fields",
    )

    def partial_update(self, request, *args, **kwargs):
        if "id" in request.data and str(request.data["id"]) != str(kwargs["pk"]):
            return HttpResponseBadRequest(
                "ID in body does not match URL",
            )
        return super().partial_update(request, *args, **kwargs)


class WorkflowViewSet(ModelViewSet[Workflow]):
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)

    serializer_class = WorkflowSerializer
    pagination_class = StandardPagination
    filter_backends = (DjangoFilterBackend,)
    filterset_class = WorkflowFilterSet

    model = Workflow

    queryset = (
        Workflow.objects.all()
        .order_by("order")
        .prefetch_related(
            Prefetch(
                "triggers",
                queryset=WorkflowTrigger.objects.prefetch_related(
                    "filter_has_tags",
                    "filter_has_all_tags",
                    "filter_has_not_tags",
                    "filter_has_any_correspondents",
                    "filter_has_not_correspondents",
                    "filter_has_any_document_types",
                    "filter_has_not_document_types",
                    "filter_has_any_storage_paths",
                    "filter_has_not_storage_paths",
                ),
            ),
            Prefetch(
                "actions",
                queryset=WorkflowAction.objects.order_by(
                    "order",
                    "pk",
                ).prefetch_related(
                    "assign_tags",
                    "assign_view_users",
                    "assign_view_groups",
                    "assign_change_users",
                    "assign_change_groups",
                    "assign_custom_fields",
                    "remove_tags",
                    "remove_correspondents",
                    "remove_document_types",
                    "remove_storage_paths",
                    "remove_custom_fields",
                    "remove_owners",
                    "remove_view_users",
                    "remove_view_groups",
                    "remove_change_users",
                    "remove_change_groups",
                ),
            ),
        )
    )


class CustomFieldViewSet(PermissionsAwareDocumentCountMixin, ModelViewSet[CustomField]):
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)

    serializer_class = CustomFieldSerializer
    pagination_class = StandardPagination
    filter_backends = (
        DjangoFilterBackend,
        OrderingFilter,
    )
    filterset_class = CustomFieldFilterSet

    model = CustomField
    document_count_through = CustomFieldInstance
    document_count_source_field = "field_id"

    queryset = CustomField.objects.all().order_by("name")


@extend_schema_view(
    get=extend_schema(
        description="Get the current system status of the Paperless-NGX server",
        responses={
            (200, "application/json"): inline_serializer(
                name="SystemStatus",
                fields={
                    "pngx_version": serializers.CharField(),
                    "server_os": serializers.CharField(),
                    "install_type": serializers.CharField(),
                    "storage": inline_serializer(
                        name="Storage",
                        fields={
                            "total": serializers.IntegerField(),
                            "available": serializers.IntegerField(),
                        },
                    ),
                    "database": inline_serializer(
                        name="Database",
                        fields={
                            "type": serializers.CharField(),
                            "url": serializers.CharField(),
                            "status": serializers.CharField(),
                            "error": serializers.CharField(),
                            "migration_status": inline_serializer(
                                name="MigrationStatus",
                                fields={
                                    "latest_migration": serializers.CharField(
                                        allow_null=True,
                                    ),
                                    "unapplied_migrations": serializers.ListSerializer(
                                        child=serializers.CharField(),
                                    ),
                                },
                            ),
                        },
                    ),
                    "tasks": inline_serializer(
                        name="Tasks",
                        fields={
                            "redis_url": serializers.CharField(),
                            "redis_status": serializers.CharField(),
                            "redis_error": serializers.CharField(),
                            "celery_status": serializers.CharField(),
                            "summary": inline_serializer(
                                name="TasksSummaryOverview",
                                fields={
                                    "days": serializers.IntegerField(),
                                    "total_count": serializers.IntegerField(),
                                    "pending_count": serializers.IntegerField(),
                                    "success_count": serializers.IntegerField(),
                                    "failure_count": serializers.IntegerField(),
                                },
                            ),
                        },
                    ),
                    "index": inline_serializer(
                        name="Index",
                        fields={
                            "status": serializers.CharField(),
                            "error": serializers.CharField(),
                            "last_modified": serializers.DateTimeField(),
                        },
                    ),
                    "classifier": inline_serializer(
                        name="Classifier",
                        fields={
                            "status": serializers.CharField(),
                            "error": serializers.CharField(),
                            "last_trained": serializers.DateTimeField(),
                        },
                    ),
                    "sanity_check": inline_serializer(
                        name="SanityCheck",
                        fields={
                            "status": serializers.CharField(),
                            "error": serializers.CharField(),
                            "last_run": serializers.DateTimeField(),
                        },
                    ),
                },
            ),
        },
    ),
)
class SystemStatusView(PassUserMixin):
    permission_classes = (IsAuthenticated,)
    TASK_SUMMARY_DAYS = 30
    # Seconds to wait on the broker before reporting it as unreachable
    BROKER_SOCKET_TIMEOUT = 5

    def get(self, request, format=None):
        if not has_system_status_permission(request.user):
            return HttpResponseForbidden("Insufficient permissions")

        current_version = version.__full_version_str__

        install_type = "bare-metal"
        if os.environ.get("KUBERNETES_SERVICE_HOST") is not None:
            install_type = "kubernetes"
        elif os.environ.get("PNGX_CONTAINERIZED") == "1":
            install_type = "docker"

        db_conn = connections["default"]
        db_url = str(db_conn.settings_dict["NAME"])
        db_error = None
        all_migrations: list[str] = []
        applied_migrations: list[str] = []

        try:
            db_conn.ensure_connection()
            db_status = "OK"
            loader = MigrationLoader(connection=db_conn)
            all_migrations = [f"{app}.{name}" for app, name in loader.graph.nodes]
            applied_migrations = [
                f"{m.app}.{m.name}"
                for m in MigrationRecorder.Migration.objects.all().order_by("id")
            ]
        except Exception as e:
            all_migrations = []
            applied_migrations = []
            db_status = "ERROR"
            logger.exception(
                f"System status detected a possible problem while connecting to the database: {e}",
            )
            db_error = "Error connecting to database, check logs for more detail."

        media_stats = os.statvfs(settings.MEDIA_ROOT)

        redis_url = settings._CHANNELS_REDIS_URL
        redis_url_parsed = urlparse(redis_url)
        redis_constructed_url = f"{redis_url_parsed.scheme}://{redis_url_parsed.path or redis_url_parsed.hostname}"
        if redis_url_parsed.hostname is not None:
            redis_constructed_url += f":{redis_url_parsed.port}"
        redis_error = None
        with Redis.from_url(
            url=redis_url,
            socket_timeout=self.BROKER_SOCKET_TIMEOUT,
            socket_connect_timeout=self.BROKER_SOCKET_TIMEOUT,
        ) as client:
            try:
                client.ping()
                redis_status = "OK"
            except Exception as e:
                redis_status = "ERROR"
                logger.exception(
                    f"System status detected a possible problem while connecting to redis: {e}",
                )
                redis_error = "Error connecting to redis, check logs for more detail."

        celery_error = None
        celery_url = None
        try:
            celery_ping = None
            # Use a dedicated connection with socket timeouts. Without them a
            # stalled broker blocks this request (and its DB connection) forever
            with celery_app.connection_for_read(
                transport_options={
                    "socket_timeout": self.BROKER_SOCKET_TIMEOUT,
                    "socket_connect_timeout": self.BROKER_SOCKET_TIMEOUT,
                },
            ) as celery_connection:
                for ping_attempt in range(3):
                    celery_ping = celery_app.control.inspect(
                        connection=celery_connection,
                    ).ping()
                    if celery_ping:
                        break
                    if ping_attempt < 2:
                        sleep(0.25)

            if not celery_ping:
                celery_active = "WARNING"
                celery_error = (
                    "No celery workers responded to ping. This may be temporary."
                )
            else:
                celery_url, first_worker_ping = next(iter(celery_ping.items()))
                if (
                    isinstance(first_worker_ping, dict)
                    and first_worker_ping.get("ok") == "pong"
                ):
                    celery_active = "OK"
                else:
                    celery_active = "WARNING"
                    celery_error = "Celery worker responded unexpectedly."
        except Exception as e:
            celery_active = "ERROR"
            logger.exception(
                f"System status detected a possible problem while connecting to celery: {e}",
            )
            celery_error = "Error connecting to celery, check logs for more detail."

        index_error = None
        try:
            from documents.search import get_backend
            from documents.search import needs_rebuild

            get_backend()  # triggers open/rebuild; raises on error
            index_status = "OK"
            # Use the most-recently modified file in the index directory as a proxy
            # for last index write time (Tantivy has no single last_modified() call).
            index_dir = settings.INDEX_DIR
            if needs_rebuild(index_dir):
                index_status = "WARNING"
                index_error = (
                    "Index is incomplete or being rebuilt. If no rebuild is "
                    "running, run 'document_index reindex'."
                )
            mtimes = [p.stat().st_mtime for p in index_dir.iterdir() if p.is_file()]
            index_last_modified = (
                make_aware(datetime.fromtimestamp(max(mtimes))) if mtimes else None
            )
        except Exception as e:
            index_status = "ERROR"
            index_error = "Error opening index, check logs for more detail."
            logger.exception(
                f"System status detected a possible problem while opening the index: {e}",
            )
            index_last_modified = None

        last_trained_task = (
            PaperlessTask.objects.filter(
                task_type=PaperlessTask.TaskType.TRAIN_CLASSIFIER,
                status__in=PaperlessTask.COMPLETE_STATUSES,  # ignore running tasks
            )
            .order_by("-date_done")
            .first()
        )
        classifier_status = "OK"
        classifier_error = None
        if last_trained_task is None:
            classifier_status = "WARNING"
            classifier_error = "No classifier training tasks found"
        elif last_trained_task.status != PaperlessTask.Status.SUCCESS:
            classifier_status = "ERROR"
            classifier_error = (
                last_trained_task.result_data.get("error_message")
                if last_trained_task.result_data
                else None
            )
        classifier_last_trained = (
            last_trained_task.date_done if last_trained_task else None
        )

        last_sanity_check = (
            PaperlessTask.objects.filter(
                task_type=PaperlessTask.TaskType.SANITY_CHECK,
                status__in=PaperlessTask.COMPLETE_STATUSES,  # ignore running tasks
            )
            .order_by("-date_done")
            .first()
        )
        sanity_check_status = "OK"
        sanity_check_error = None
        if last_sanity_check is None:
            sanity_check_status = "WARNING"
            sanity_check_error = "No sanity check tasks found"
        elif last_sanity_check.status != PaperlessTask.Status.SUCCESS:
            sanity_check_status = "ERROR"
            sanity_check_error = (
                last_sanity_check.result_data.get("error_message")
                if last_sanity_check.result_data
                else None
            )
        sanity_check_last_run = (
            last_sanity_check.date_done if last_sanity_check else None
        )

        ai_config = AIConfig()
        if not ai_config.llm_index_enabled:
            llmindex_status = "DISABLED"
            llmindex_error = None
            llmindex_last_modified = None
        else:
            last_llmindex_update = (
                PaperlessTask.objects.filter(
                    task_type=PaperlessTask.TaskType.LLM_INDEX,
                )
                .order_by("-date_done")
                .first()
            )
            llmindex_status = "OK"
            llmindex_error = None
            if last_llmindex_update is None:
                llmindex_status = "WARNING"
                llmindex_error = "No LLM index update tasks found"
            elif last_llmindex_update.status == PaperlessTask.Status.FAILURE:
                llmindex_status = "ERROR"
                llmindex_error = (
                    last_llmindex_update.result_data.get("error_message")
                    if last_llmindex_update.result_data
                    else None
                )
            llmindex_last_modified = (
                last_llmindex_update.date_done if last_llmindex_update else None
            )

        summary_cutoff = timezone.now() - timedelta(days=self.TASK_SUMMARY_DAYS)
        task_summary_agg = PaperlessTask.objects.filter(
            date_created__gte=summary_cutoff,
        ).aggregate(
            total_count=Count("id"),
            pending_count=Count(
                "id",
                filter=Q(status=PaperlessTask.Status.PENDING),
            ),
            success_count=Count(
                "id",
                filter=Q(status=PaperlessTask.Status.SUCCESS),
            ),
            failure_count=Count(
                "id",
                filter=Q(status=PaperlessTask.Status.FAILURE),
            ),
        )
        task_summary = {
            "days": self.TASK_SUMMARY_DAYS,
            **task_summary_agg,
        }

        return Response(
            {
                "pngx_version": current_version,
                "server_os": platform.platform(),
                "install_type": install_type,
                "storage": {
                    "total": media_stats.f_frsize * media_stats.f_blocks,
                    "available": media_stats.f_frsize * media_stats.f_bavail,
                },
                "database": {
                    "type": db_conn.vendor,
                    "url": db_url,
                    "status": db_status,
                    "error": db_error,
                    "migration_status": {
                        "latest_migration": (
                            applied_migrations[-1] if applied_migrations else None
                        ),
                        "unapplied_migrations": [
                            m for m in all_migrations if m not in applied_migrations
                        ],
                    },
                },
                "tasks": {
                    "redis_url": redis_constructed_url,
                    "redis_status": redis_status,
                    "redis_error": redis_error,
                    "celery_status": celery_active,
                    "celery_url": celery_url,
                    "celery_error": celery_error,
                    "index_status": index_status,
                    "index_last_modified": index_last_modified,
                    "index_error": index_error,
                    "classifier_status": classifier_status,
                    "classifier_last_trained": classifier_last_trained,
                    "classifier_error": classifier_error,
                    "sanity_check_status": sanity_check_status,
                    "sanity_check_last_run": sanity_check_last_run,
                    "sanity_check_error": sanity_check_error,
                    "llmindex_status": llmindex_status,
                    "llmindex_last_modified": llmindex_last_modified,
                    "llmindex_error": llmindex_error,
                    "summary": task_summary,
                },
            },
        )


@extend_schema_view(
    get=extend_schema(
        description="List the documents in the trash",
        responses={(200, "application/json"): DocumentSerializer(many=True)},
    ),
    post=extend_schema(
        description="Restore documents from the trash, or delete them permanently",
        responses={
            (200, "application/json"): inline_serializer(
                name="TrashActionResult",
                fields={
                    "result": serializers.CharField(),
                    "doc_ids": serializers.ListField(
                        child=serializers.IntegerField(),
                    ),
                },
            ),
        },
    ),
)
class TrashView(ListModelMixin, PassUserMixin):
    permission_classes = (IsAuthenticated, TrashPermissions)
    serializer_class = TrashSerializer

    class _TrashPermittedObjectsFilter(PermittedObjectsFilter):
        include_granted = False
        parent_field = "root_document"

    filter_backends = (_TrashPermittedObjectsFilter,)
    pagination_class = StandardPagination

    model = Document

    # A version is listed separately only when its root is not in the trash.
    queryset = Document.deleted_objects.exclude(
        root_document_id__in=Document.deleted_objects.values("id"),
    )

    def get(self, request: Request, format: str | None = None) -> Response:
        self.serializer_class = DocumentSerializer
        return self.list(request, format)

    def post(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response | HttpResponse:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        doc_ids = serializer.validated_data.get("documents")
        docs = (
            Document.global_objects.filter(id__in=doc_ids)
            if doc_ids is not None
            else self.filter_queryset(self.get_queryset()).all()
        )
        if docs.exclude(
            id__in=permitted_document_ids(
                request.user,
                perm="delete_document",
                include_deleted=True,
            ),
        ).exists():
            return HttpResponseForbidden("Insufficient permissions")
        action = serializer.validated_data.get("action")
        if action == "restore":
            restored = list(self.get_queryset().filter(id__in=doc_ids))
            if len(restored) != len(doc_ids):
                raise ValidationError(
                    {
                        "documents": [
                            "Restore the root document instead of one of its versions.",
                        ],
                    },
                )
            for doc in restored:
                doc.restore(strict=False)
            if restored:
                from documents.search import get_backend

                with get_backend().batch_update() as batch:
                    batch.add_or_update_ids([doc.pk for doc in restored])
        elif action == "empty":
            if doc_ids is None:
                doc_ids = [doc.id for doc in docs]
            empty_trash(doc_ids=doc_ids)
        return Response({"result": "OK", "doc_ids": doc_ids})


def serve_logo(request: HttpRequest, filename: str | None = None) -> FileResponse:
    """
    Serves the configured logo file with Content-Disposition: attachment.
    Prevents inline execution of SVGs. See GHSA-6p53-hqqw-8j62
    """
    config = ApplicationConfiguration.objects.first()
    app_logo = config.app_logo

    if app_logo:
        path = Path(app_logo.path)
        logo_name = app_logo.name
    else:
        if not settings.APP_LOGO:
            raise Http404("No logo configured")

        logo_root = (Path(settings.MEDIA_ROOT) / "logo").resolve()
        path = (Path(settings.MEDIA_ROOT) / settings.APP_LOGO.lstrip("/")).resolve()
        if not path.is_relative_to(logo_root) or not path.is_file():
            raise Http404("Configured logo not found")

        logo_name = path.name

    content_type = magic.from_file(path, mime=True) or "application/octet-stream"
    logo_file = app_logo.open("rb") if app_logo else path.open("rb")

    return FileResponse(
        logo_file,
        content_type=content_type,
        filename=logo_name,
        as_attachment=True,
    )


class OcrTemplateViewSet(BulkPermissionMixin, PassUserMixin, ModelViewSet[OcrTemplate]):
    """CRUD for OCR templates with zone and target definitions."""

    model = OcrTemplate

    queryset = (
        OcrTemplate.objects.select_related("owner")
        .prefetch_related(
            "zones",
            "targets",
            "targets__custom_field",
        )
        .order_by("name")
    )
    serializer_class = OcrTemplateSerializer
    pagination_class = StandardPagination
    permission_classes = (IsAuthenticated, PaperlessObjectPermissions)
    filter_backends = (
        OrderingFilter,
        PermittedObjectsFilter,
    )
    ordering_fields = ("name",)

    @staticmethod
    def _resolve_file_document(document: Document, request: Request) -> Document:
        """The version whose file zone OCR reads for this request."""
        resolution = resolve_effective_document(document, request)
        if resolution.error == VersionResolutionError.INVALID:
            raise NotFound("Invalid version parameter")
        if resolution.document is None:
            raise Http404
        resolved = resolution.document
        if resolved.get_deferred_fields():
            return Document.objects.get(pk=resolved.pk)
        return resolved

    def get_permissions(self) -> Sequence[Any]:
        if self.action in {"document_page_image", "test_zone"}:
            # Read-only previews: viewing templates is enough, even for the POST.
            return [
                IsAuthenticated(),
                ViewOcrTemplatesPermissions(),
                ViewDocumentsPermissions(),
            ]
        if self.action == "test_target":
            return [IsAuthenticated(), EditOcrTemplatesPermissions()]
        return super().get_permissions()

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="doc_id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
            ),
            OpenApiParameter(
                name="page",
                type={"type": "integer", "minimum": 1},
                location=OpenApiParameter.PATH,
                description="1-based page number",
            ),
        ],
        responses={(200, "image/jpeg"): OpenApiTypes.BINARY},
    )
    @action(
        detail=False,
        methods=["get"],
        url_path=r"document-page-image/(?P<doc_id>[0-9]+)/(?P<page>[0-9]+)",
    )
    def document_page_image(
        self,
        request: Request,
        doc_id: str,
        page: str,
    ) -> HttpResponse:
        """
        Render a page for the template editor's zone overlay. The page in the URL is
        1-based, like a zone's page.
        """
        from documents.zone_ocr import resolve_zone_source

        document: Document = get_object_or_404(
            Document.objects.select_related("root_document__owner"),
            pk=doc_id,
        )

        if not has_perms_owner_aware(request.user, "view_document", document):
            return HttpResponseForbidden("Insufficient permissions")

        file_doc = self._resolve_file_document(document, request)

        page_number = int(page)
        if page_number < 1:
            raise Http404("Page numbers start at 1")

        if file_doc.page_count and page_number > file_doc.page_count:
            raise Http404(
                f"Page {page_number} out of range (document has {file_doc.page_count} pages)",
            )

        source = resolve_zone_source(file_doc)
        if source is None:
            raise Http404("Document file not found")
        doc_path = source.path

        if source.is_image:
            return HttpResponse(
                doc_path.read_bytes(),
                content_type=file_doc.mime_type,
            )

        settings.SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=settings.SCRATCH_DIR) as tmp_dir:
            try:
                rendered = rasterize_pdf_page(
                    doc_path,
                    Path(tmp_dir) / "page",
                    dpi=150,
                    image_format=PageImageFormat.JPEG,
                    page=page_number,
                    timeout=30,
                )
            except ParseError as error:
                logger.warning(
                    "Failed to render page %s of document %s: %s",
                    page_number,
                    file_doc.pk,
                    error,
                )
                raise Http404("Failed to render page") from error

            if not rendered.is_file():
                raise Http404("No rendered page found")

            content = rendered.read_bytes()

        return HttpResponse(content, content_type="image/jpeg")

    @extend_schema(
        request=OcrTemplateTestSerializer,
        responses={
            (200, "application/json"): OcrTemplateTestResultSerializer,
            (404, "application/json"): OcrErrorSerializer,
        },
    )
    @action(detail=False, methods=["post"], url_path="test-zone")
    def test_zone(self, request: Request) -> HttpResponse:
        """Extract an ad-hoc zone without changing the document."""
        from documents.zone_ocr import extract_zone_preview
        from documents.zone_ocr import resolve_zone_source
        from documents.zone_ocr import type_zone_value

        serializer = OcrTemplateTestSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        document: Document = serializer.validated_data["document"]

        file_doc = self._resolve_file_document(document, request)

        source = resolve_zone_source(file_doc)
        if source is None:
            return Response(
                {"error": "Document file not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        zone = OcrTemplateZone(**serializer.validated_data["zone"])

        result = extract_zone_preview(
            source.path,
            zone,
            zone.zone_source_width or 0,
            zone.zone_source_height or 0,
            file_doc.page_count,
            is_image=source.is_image,
        )

        typed_value = type_zone_value(result.value, zone) if result.value else None

        regex_match = None
        if zone.validation_regex and result.value is not None:
            regex_match = (
                safe_regex_fullmatch(zone.validation_regex, result.value) is not None
            )

        return Response(
            {
                "raw_text": result.raw_text,
                "value": result.value,
                "typed_value": None if typed_value is None else str(typed_value),
                "regex": zone.validation_regex,
                "regex_match": regex_match,
            },
        )

    @extend_schema(
        request=OcrTemplateTargetTestSerializer,
        responses={(200, "application/json"): OcrTemplateTargetTestResultSerializer},
    )
    @action(detail=False, methods=["post"], url_path="test-target")
    def test_target(self, request: Request) -> HttpResponse:
        """Preview what a target would write for the given zone values."""
        from documents.zone_ocr import ZoneOcrReason
        from documents.zone_ocr import ZoneReading
        from documents.zone_ocr import evaluate_target
        from documents.zone_ocr import read_zone_text

        serializer = OcrTemplateTargetTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        readings = []
        for data in sorted(
            serializer.validated_data["zones"],
            key=lambda zone: zone.get("order", 0),
        ):
            text = data.pop("value")
            failed = data.pop("failed")
            zone = OcrTemplateZone(**data)
            if failed:
                # Any reason but NO_VALUE marks the zone as failed
                reading = ZoneReading(zone=zone, reason=ZoneOcrReason.TRANSFORM_FAILED)
            elif not text:
                reading = ZoneReading(zone=zone, reason=ZoneOcrReason.NO_VALUE)
            else:
                reading = read_zone_text(text, zone)
            readings.append(reading)

        result = evaluate_target(
            OcrTemplateTarget(**serializer.validated_data["target"]),
            readings,
        )

        return Response(
            {
                "rendered": result.rendered,
                "value": None if result.update is None else str(result.update.value),
                "reason": result.reason,
                "error": result.error,
            },
        )
