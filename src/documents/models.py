import datetime
import uuid
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any
from typing import Final

import pathvalidate
from django.conf import settings
from django.contrib.auth.models import Group
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from multiselectfield import MultiSelectField

if settings.AUDIT_LOG_ENABLED:
    from auditlog.registry import auditlog

from django.db.models import Case
from django.db.models import PositiveIntegerField
from django.db.models.functions import Cast
from django.db.models.functions import Length
from django.db.models.functions import Substr
from django_softdelete.models import SoftDeleteModel

from documents.data_models import DocumentSource
from documents.parsers import get_default_file_extension

if TYPE_CHECKING:
    from documents.tag_hierarchy import TagHierarchy


class ModelWithOwner(models.Model):
    owner = models.ForeignKey(
        User,
        blank=True,
        null=True,
        default=None,
        on_delete=models.SET_NULL,
        verbose_name=_("owner"),
    )

    class Meta:
        abstract = True


class MatchingModel(ModelWithOwner):
    MATCH_NONE = 0
    MATCH_ANY = 1
    MATCH_ALL = 2
    MATCH_LITERAL = 3
    MATCH_REGEX = 4
    MATCH_FUZZY = 5
    MATCH_AUTO = 6

    MATCHING_ALGORITHMS = (
        (MATCH_NONE, _("None")),
        (MATCH_ANY, _("Any word")),
        (MATCH_ALL, _("All words")),
        (MATCH_LITERAL, _("Exact match")),
        (MATCH_REGEX, _("Regular expression")),
        (MATCH_FUZZY, _("Fuzzy word")),
        (MATCH_AUTO, _("Automatic")),
    )

    name = models.CharField(_("name"), max_length=128)

    match = models.CharField(_("match"), max_length=256, blank=True)

    matching_algorithm = models.PositiveSmallIntegerField(
        _("matching algorithm"),
        choices=MATCHING_ALGORITHMS,
        default=MATCH_ANY,
    )

    is_insensitive = models.BooleanField(_("is insensitive"), default=True)

    class Meta(ModelWithOwner.Meta):
        abstract = True
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["name", "owner"],
                name="%(app_label)s_%(class)s_unique_name_owner",
            ),
            models.UniqueConstraint(
                name="%(app_label)s_%(class)s_name_uniq",
                fields=["name"],
                condition=models.Q(owner__isnull=True),
            ),
        ]

    def __str__(self):
        return self.name


class Correspondent(MatchingModel):
    class Meta(MatchingModel.Meta):
        verbose_name = _("correspondent")
        verbose_name_plural = _("correspondents")


class Tag(MatchingModel):
    # Keep the existing column and reverse relation during the transition.
    tn_parent = models.ForeignKey(
        "self",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
        related_name="tn_children",
        verbose_name=_("Parent"),
    )

    color = models.CharField(_("color"), max_length=7, default="#a6cee3")
    # Maximum allowed nesting depth for tags (root = 1, max depth = 5)
    MAX_NESTING_DEPTH: Final[int] = 5

    is_inbox_tag = models.BooleanField(
        _("is inbox tag"),
        default=False,
        help_text=_(
            "Marks this tag as an inbox tag: All newly consumed "
            "documents will be tagged with inbox tags.",
        ),
    )

    class Meta(MatchingModel.Meta):
        verbose_name = _("tag")
        verbose_name_plural = _("tags")

    @classmethod
    def get_hierarchy(cls) -> "TagHierarchy":
        """Read the tag hierarchy in one query, ready to use across multiple tags."""
        from documents.tag_hierarchy import TagHierarchy

        return TagHierarchy(cls.objects.values_list("pk", "tn_parent_id"))

    def get_parent(self) -> "Tag | None":
        return self.tn_parent

    def get_ancestors_pks(self) -> list[int]:
        """Return ancestor IDs ordered from root to parent.

        Each call reads the full hierarchy. Use Tag.get_hierarchy() once and
        reuse it when working with several tags.
        """
        return self.get_hierarchy().ancestors(self.tn_parent_id)

    def get_ancestors(self) -> list["Tag"]:
        """Return ancestors ordered from root to parent.

        Each call reads the full hierarchy. Use Tag.get_hierarchy() once and
        reuse it when working with several tags.
        """
        ids = self.get_ancestors_pks()
        tags = self.__class__.objects.in_bulk(ids)
        return [tags[pk] for pk in ids]

    def get_descendants_pks(self) -> set[int]:
        """Return all descendant IDs.

        Each call reads the full hierarchy. Use Tag.get_hierarchy() once and
        reuse it when working with several tags.
        """
        return self.get_hierarchy().descendants([self.pk])

    def get_descendants(self) -> "models.QuerySet[Tag]":
        """Return a queryset of all descendants.

        Each call reads the full hierarchy. Use Tag.get_hierarchy() once and
        reuse it when working with several tags.
        """
        return self.__class__.objects.filter(pk__in=self.get_descendants_pks())

    def get_children_queryset(self) -> "models.QuerySet[Tag]":
        return self.__class__.objects.filter(tn_parent_id=self.pk)

    def clean(self) -> None:
        hierarchy = self.get_hierarchy()
        if self.pk is not None and self.tn_parent_id == self.pk:
            raise ValidationError({"tn_parent": _("Cannot set itself as parent.")})
        ancestors = hierarchy.ancestors(self.tn_parent_id)
        if self.pk is not None and self.pk in ancestors:
            raise ValidationError(
                {"tn_parent": _("Cannot set parent to a descendant.")},
            )
        if len(ancestors) + 1 + hierarchy.height(self.pk) > self.MAX_NESTING_DEPTH:
            raise ValidationError({"tn_parent": _("Maximum nesting depth exceeded.")})

        return super().clean()


class DocumentType(MatchingModel):
    class Meta(MatchingModel.Meta):
        verbose_name = _("document type")
        verbose_name_plural = _("document types")


class StoragePath(MatchingModel):
    path = models.TextField(
        _("path"),
    )

    class Meta(MatchingModel.Meta):
        verbose_name = _("storage path")
        verbose_name_plural = _("storage paths")


class Document(SoftDeleteModel, ModelWithOwner):  # type: ignore[django-manager-missing]
    MAX_STORED_FILENAME_LENGTH: Final[int] = 1024
    # Written only by the file mover, the consumer's file placement and the
    # archiver. A full save() of a stale instance must never write them, or
    # the DB can point at a path the file has already been moved away from.
    FILE_PATH_FIELDS: Final[frozenset[str]] = frozenset(
        {"filename", "archive_filename"},
    )
    # Per-component limit of common filesystems (ext4, XFS, btrfs, ZFS, APFS)
    MAX_PUBLIC_FILENAME_BYTES: Final[int] = 255

    correspondent = models.ForeignKey(
        Correspondent,
        blank=True,
        null=True,
        related_name="documents",
        on_delete=models.SET_NULL,
        verbose_name=_("correspondent"),
    )

    storage_path = models.ForeignKey(
        StoragePath,
        blank=True,
        null=True,
        related_name="documents",
        on_delete=models.SET_NULL,
        verbose_name=_("storage path"),
    )

    title = models.CharField(_("title"), max_length=128, blank=True, db_index=True)

    document_type = models.ForeignKey(
        DocumentType,
        blank=True,
        null=True,
        related_name="documents",
        on_delete=models.SET_NULL,
        verbose_name=_("document type"),
    )

    content = models.TextField(
        _("content"),
        blank=True,
        help_text=_(
            "The raw, text-only data of the document. This field is "
            "primarily used for searching.",
        ),
    )

    content_length = models.GeneratedField(
        expression=Length("content"),
        output_field=PositiveIntegerField(default=0),
        db_persist=True,
        null=False,
        serialize=False,
        help_text="Length of the content field in characters. Automatically maintained by the database for faster statistics computation.",
    )

    mime_type = models.CharField(_("mime type"), max_length=256, editable=False)

    tags = models.ManyToManyField(
        Tag,
        related_name="documents",
        blank=True,
        verbose_name=_("tags"),
    )

    checksum = models.CharField(
        _("checksum"),
        max_length=64,
        editable=False,
        db_index=True,
        help_text=_("The checksum of the original document."),
    )

    archive_checksum = models.CharField(
        _("archive checksum"),
        max_length=64,
        editable=False,
        blank=True,
        null=True,
        db_index=True,
        help_text=_("The checksum of the archived document."),
    )

    page_count = models.PositiveIntegerField(
        _("page count"),
        blank=False,
        null=True,
        unique=False,
        db_index=True,
        validators=[MinValueValidator(1)],
        help_text=_(
            "The number of pages of the document.",
        ),
    )

    created = models.DateField(
        _("created"),
        default=datetime.date.today,
        db_index=True,
    )

    modified = models.DateTimeField(
        _("modified"),
        auto_now=True,
        editable=False,
        db_index=True,
    )

    added = models.DateTimeField(
        _("added"),
        default=timezone.now,
        editable=False,
        db_index=True,
    )

    filename = models.FilePathField(
        _("filename"),
        max_length=MAX_STORED_FILENAME_LENGTH,
        editable=False,
        default=None,
        unique=True,
        null=True,
        help_text=_("Current filename in storage"),
    )

    archive_filename = models.FilePathField(
        _("archive filename"),
        max_length=MAX_STORED_FILENAME_LENGTH,
        editable=False,
        default=None,
        unique=True,
        null=True,
        help_text=_("Current archive filename in storage"),
    )

    original_filename = models.CharField(
        _("original filename"),
        max_length=MAX_STORED_FILENAME_LENGTH,
        editable=False,
        default=None,
        unique=False,
        null=True,
        help_text=_("The original name of the file when it was uploaded"),
    )

    ARCHIVE_SERIAL_NUMBER_MIN: Final[int] = 0
    ARCHIVE_SERIAL_NUMBER_MAX: Final[int] = 0xFF_FF_FF_FF

    archive_serial_number = models.PositiveIntegerField(
        _("archive serial number"),
        blank=True,
        null=True,
        unique=True,
        db_index=True,
        validators=[
            MaxValueValidator(ARCHIVE_SERIAL_NUMBER_MAX),
            MinValueValidator(ARCHIVE_SERIAL_NUMBER_MIN),
        ],
        help_text=_(
            "The position of this document in your physical document archive.",
        ),
    )

    root_document = models.ForeignKey(
        "self",
        blank=True,
        null=True,
        related_name="versions",
        on_delete=models.CASCADE,
        verbose_name=_("root document for this version"),
    )

    version_index = models.PositiveIntegerField(
        _("version index"),
        blank=True,
        null=True,
        db_index=True,
        help_text=_("Index of this version within the root document."),
    )

    version_label = models.CharField(
        _("version label"),
        max_length=64,
        blank=True,
        null=True,
        help_text=_("Optional short label for a document version."),
    )

    class Meta:
        ordering = ("-created",)
        verbose_name = _("document")
        verbose_name_plural = _("documents")
        indexes = [
            models.Index(fields=["owner", "created"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["root_document", "version_index"],
                condition=models.Q(
                    root_document__isnull=False,
                    version_index__isnull=False,
                ),
                name="documents_document_root_version_index_uniq",
            ),
        ]

    def __str__(self) -> str:
        created = self.created.isoformat()

        res = f"{created}"

        if self.correspondent:
            res += f" {self.correspondent}"
        if self.title:
            res += f" {self.title}"
        return res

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

    def get_effective_barcodes(self) -> list["DocumentBarcode"]:
        """
        Returns the stored barcodes for the document, like
        get_effective_content(): for root documents those of the latest
        version when there is one, as that is the file users see.
        """
        from documents.versioning import latest_version

        return list(latest_version(self).barcodes.all())

    def get_effective_content(self) -> str | None:
        """
        Returns the effective content for the document.

        For root documents, this is the latest version's content when available.
        For version documents, this is always the document's own content.
        If the queryset already annotated ``effective_content``, that value is used.
        """
        # Here to avoid circular import
        from documents.versioning import LATEST_VERSION_CONTENT_PREFETCH_ATTR
        from documents.versioning import sort_versions_newest_first
        from documents.versioning import versions_newest_first

        if hasattr(self, "effective_content"):
            return getattr(self, "effective_content")

        if self.root_document_id is not None or self.pk is None:
            return self.content

        latest_version_prefetch = getattr(
            self,
            LATEST_VERSION_CONTENT_PREFETCH_ATTR,
            None,
        )
        if latest_version_prefetch is not None:
            # Empty list means prefetch ran and found no versions — use own content.
            return (
                latest_version_prefetch[0].content
                if latest_version_prefetch
                else self.content
            )

        prefetched_cache = getattr(self, "_prefetched_objects_cache", None)
        prefetched_versions = (
            prefetched_cache.get("versions")
            if isinstance(prefetched_cache, dict)
            else None
        )
        if prefetched_versions is not None:
            # Empty list means prefetch ran and found no versions — use own content.
            if not prefetched_versions:
                return self.content
            return sort_versions_newest_first(prefetched_versions)[0].content

        latest_version_content = (
            versions_newest_first(Document.objects.filter(root_document=self))
            .values_list("content", flat=True)
            .first()
        )
        return (
            latest_version_content
            if latest_version_content is not None
            else self.content
        )

    @property
    def suggestion_content(self):
        """
        Returns the document text used to generate suggestions.

        If the document content length exceeds a specified limit,
        the text is cropped to include the start and end segments.
        Otherwise, the full content is returned.

        This improves processing speed for large documents while keeping
        enough context for accurate suggestions.
        """
        effective_content = self.get_effective_content()
        if not effective_content or len(effective_content) <= 1200000:
            return effective_content
        else:
            # Use 80% from the start and 20% from the end
            # to preserve both opening and closing context.
            head_len = 800000
            tail_len = 200000

            return " ".join(
                (
                    effective_content[:head_len],
                    effective_content[-tail_len:],
                ),
            )

    @property
    def source_path(self) -> Path:
        fname = str(self.filename) if self.filename else f"{self.pk:07}{self.file_type}"

        return (settings.ORIGINALS_DIR / Path(fname)).resolve()

    @property
    def source_file(self):
        return Path(self.source_path).open("rb")

    @property
    def has_archive_version(self) -> bool:
        return self.archive_filename is not None

    @property
    def archive_path(self) -> Path | None:
        if self.has_archive_version:
            return (settings.ARCHIVE_DIR / Path(str(self.archive_filename))).resolve()
        else:
            return None

    @property
    def archive_file(self):
        return Path(self.archive_path).open("rb")

    def get_public_filename(
        self,
        *,
        archive: bool = False,
        counter: int = 0,
        max_bytes: int = MAX_PUBLIC_FILENAME_BYTES,
    ) -> str:
        """
        Returns a sanitized filename for the document, not including any paths.

        The name fits in max_bytes (UTF-8). A long title is shortened before
        the counter and extension are appended, because sanitize_filename
        truncates from the end. The tail is cut only when max_bytes is
        smaller than the tail itself.
        """
        # Root owns metadata for all versions
        context_document = (
            self.root_document if self.root_document_id is not None else self
        )

        extension = ".pdf" if archive else self.file_type
        tail = f"_{counter:02}{extension}" if counter else extension

        head_bytes = max(0, max_bytes - len(tail.encode()))
        head = str(context_document).encode()[:head_bytes].decode(errors="ignore")

        return pathvalidate.sanitize_filename(
            head + tail,
            replacement_text="-",
            max_len=max_bytes,
        )

    @property
    def file_type(self):
        return get_default_file_extension(self.mime_type)

    @property
    def thumbnail_path(self) -> Path:
        webp_file_name = f"{self.pk:07}.webp"

        webp_file_path = settings.THUMBNAIL_DIR / Path(webp_file_name)

        return webp_file_path.resolve()

    @property
    def thumbnail_file(self):
        return Path(self.thumbnail_path).open("rb")

    @property
    def created_date(self):
        return self.created

    def add_nested_tags(self, tags) -> None:
        tag_ids = Tag.get_hierarchy().with_ancestors(tag.pk for tag in tags)

        tags_to_add = self.tags.model.objects.filter(id__in=tag_ids)
        self.tags.add(*tags_to_add)

    def delete(
        self,
        *args,
        transaction_id=None,
        **kwargs,
    ):
        # Versions must share the root's transaction ID so they are restored
        # together by django-softdelete.
        if transaction_id is None:
            transaction_id = uuid.uuid4()
        if self.root_document_id is None:
            Document.objects.filter(root_document=self).delete(
                transaction_id=transaction_id,
            )
        return super().delete(
            *args,
            transaction_id=transaction_id,
            **kwargs,
        )


class SavedView(ModelWithOwner):
    class Icon(models.TextChoices):
        ARCHIVE = ("archive", _("Archive"))
        BANK = ("bank", _("Bank"))
        BASKET = ("basket", _("Basket"))
        BELL = ("bell", _("Bell"))
        BOOKMARK = ("bookmark", _("Bookmark"))
        BOXES = ("boxes", _("Boxes"))
        BRIEFCASE = ("briefcase", _("Briefcase"))
        BUILDING = ("building", _("Building"))
        CALCULATOR = ("calculator", _("Calculator"))
        CALENDAR = ("calendar", _("Calendar"))
        CAMERA = ("camera", _("Camera"))
        CARD_CHECKLIST = ("card-checklist", _("Checklist"))
        CASH = ("cash", _("Cash"))
        CHAT_LEFT_TEXT = ("chat-left-text", _("Chat"))
        CHECK_CIRCLE = ("check-circle", _("Check"))
        CLIPBOARD = ("clipboard", _("Clipboard"))
        CLOCK_HISTORY = ("clock-history", _("Clock"))
        CREDIT_CARD = ("credit-card", _("Credit card"))
        DOWNLOAD = ("download", _("Download"))
        ENVELOPE = ("envelope", _("Envelope"))
        EXCLAMATION_TRIANGLE = ("exclamation-triangle", _("Warning"))
        FILE_EARMARK = ("file-earmark", _("File"))
        FILE_EARMARK_CHECK = ("file-earmark-check", _("Checked file"))
        FILE_EARMARK_LOCK = ("file-earmark-lock", _("Locked file"))
        FILE_EARMARK_MEDICAL = ("file-earmark-medical", _("Medical file"))
        FILE_EARMARK_PERSON = ("file-earmark-person", _("Person file"))
        FILE_EARMARK_SPREADSHEET = (
            "file-earmark-spreadsheet",
            _("Spreadsheet"),
        )
        FILE_TEXT = ("file-text", _("Text file"))
        FILES = ("files", _("Files"))
        FOLDER = ("folder", _("Folder"))
        FUNNEL = ("funnel", _("Filter"))
        GEAR = ("gear", _("Gear"))
        GLOBE = ("globe2", _("Globe"))
        HASH = ("hash", _("Hash"))
        HEART = ("heart", _("Heart"))
        HOUSE = ("house", _("House"))
        INBOX = ("inbox", _("Inbox"))
        JOURNALS = ("journals", _("Journals"))
        LIST_TASK = ("list-task", _("Task list"))
        NEWSPAPER = ("newspaper", _("Newspaper"))
        PAPERCLIP = ("paperclip", _("Attachment"))
        PEOPLE = ("people", _("People"))
        PERSON = ("person", _("Person"))
        PRINTER = ("printer", _("Printer"))
        RECEIPT = ("receipt", _("Receipt"))
        SAFE = ("safe", _("Safe"))
        SEARCH = ("search", _("Search"))
        SEND = ("send", _("Send"))
        SHOP = ("shop", _("Shop"))
        STACK = ("stack", _("Stack"))
        STARS = ("stars", _("Stars"))
        TAG = ("tag", _("Tag"))
        TAGS = ("tags", _("Tags"))
        TELEPHONE = ("telephone", _("Telephone"))
        TRUCK = ("truck", _("Truck"))
        UPC_SCAN = ("upc-scan", _("Barcode"))
        WALLET = ("wallet2", _("Wallet"))

    class DisplayMode(models.TextChoices):
        TABLE = ("table", _("Table"))
        SMALL_CARDS = ("smallCards", _("Small Cards"))
        LARGE_CARDS = ("largeCards", _("Large Cards"))

    class DisplayFields(models.TextChoices):
        TITLE = ("title", _("Title"))
        CREATED = ("created", _("Created"))
        ADDED = ("added", _("Added"))
        TAGS = ("tag"), _("Tags")
        CORRESPONDENT = ("correspondent", _("Correspondent"))
        DOCUMENT_TYPE = ("documenttype", _("Document Type"))
        STORAGE_PATH = ("storagepath", _("Storage Path"))
        NOTES = ("note", _("Note"))
        OWNER = ("owner", _("Owner"))
        SHARED = ("shared", _("Shared"))
        ASN = ("asn", _("ASN"))
        PAGE_COUNT = ("pagecount", _("Pages"))
        CUSTOM_FIELD = ("custom_field_%d", ("Custom Field"))

    name = models.CharField(_("name"), max_length=128)

    icon = models.CharField(
        _("icon"),
        max_length=64,
        choices=Icon.choices,
        default=Icon.FUNNEL,
    )

    sort_field = models.CharField(
        _("sort field"),
        max_length=128,
        null=True,
        blank=True,
    )
    sort_reverse = models.BooleanField(_("sort reverse"), default=False)

    page_size = models.PositiveIntegerField(
        _("View page size"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )

    display_mode = models.CharField(
        max_length=128,
        verbose_name=_("View display mode"),
        choices=DisplayMode.choices,
        null=True,
        blank=True,
    )

    display_fields = models.JSONField(
        verbose_name=_("Document display fields"),
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("name",)
        verbose_name = _("saved view")
        verbose_name_plural = _("saved views")

    def __str__(self):
        return f"SavedView {self.name}"


class SavedViewFilterRule(models.Model):
    RULE_TYPES = [
        (0, _("title contains")),
        (1, _("content contains")),
        (2, _("ASN is")),
        (3, _("correspondent is")),
        (4, _("document type is")),
        (5, _("is in inbox")),
        (6, _("has tag")),
        (7, _("has any tag")),
        (8, _("created before")),
        (9, _("created after")),
        (10, _("created year is")),
        (11, _("created month is")),
        (12, _("created day is")),
        (13, _("added before")),
        (14, _("added after")),
        (15, _("modified before")),
        (16, _("modified after")),
        (17, _("does not have tag")),
        (18, _("does not have ASN")),
        (19, _("title or content contains")),
        (20, _("fulltext query")),
        (21, _("more like this")),
        (22, _("has tags in")),
        (23, _("ASN greater than")),
        (24, _("ASN less than")),
        (25, _("storage path is")),
        (26, _("has correspondent in")),
        (27, _("does not have correspondent in")),
        (28, _("has document type in")),
        (29, _("does not have document type in")),
        (30, _("has storage path in")),
        (31, _("does not have storage path in")),
        (32, _("owner is")),
        (33, _("has owner in")),
        (34, _("does not have owner")),
        (35, _("does not have owner in")),
        (36, _("has custom field value")),
        (37, _("is shared by me")),
        (38, _("has custom fields")),
        (39, _("has custom field in")),
        (40, _("does not have custom field in")),
        (41, _("does not have custom field")),
        (42, _("custom fields query")),
        (43, _("created to")),
        (44, _("created from")),
        (45, _("added to")),
        (46, _("added from")),
        (47, _("mime type is")),
        (48, _("simple title search")),
        (49, _("simple text search")),
        (50, _("has duplicates")),
    ]

    saved_view = models.ForeignKey(
        SavedView,
        on_delete=models.CASCADE,
        related_name="filter_rules",
        verbose_name=_("saved view"),
    )

    rule_type = models.PositiveSmallIntegerField(_("rule type"), choices=RULE_TYPES)

    value = models.CharField(_("value"), max_length=255, blank=True, null=True)

    class Meta:
        verbose_name = _("filter rule")
        verbose_name_plural = _("filter rules")

    def __str__(self) -> str:
        return f"SavedViewFilterRule: {self.rule_type} : {self.value}"


# Extending User Model Using a One-To-One Link
class UiSettings(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="ui_settings",
    )
    settings = models.JSONField(null=True)

    def __str__(self):
        return self.user.username


class PaperlessTask(ModelWithOwner):
    """
    Tracks background task execution for user visibility and debugging.

    State transitions:
        PENDING -> STARTED -> SUCCESS
        PENDING -> STARTED -> FAILURE
        PENDING -> REVOKED (if cancelled before starting)
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        STARTED = "started", _("Started")
        SUCCESS = "success", _("Success")
        FAILURE = "failure", _("Failure")
        REVOKED = "revoked", _("Revoked")

    class TaskType(models.TextChoices):
        CONSUME_FILE = "consume_file", _("Consume File")
        TRAIN_CLASSIFIER = "train_classifier", _("Train Classifier")
        SANITY_CHECK = "sanity_check", _("Sanity Check")
        INDEX_OPTIMIZE = "index_optimize", _("Index Optimize")
        MAIL_FETCH = "mail_fetch", _("Mail Fetch")
        LLM_INDEX = "llm_index", _("LLM Index")
        EMPTY_TRASH = "empty_trash", _("Empty Trash")
        CHECK_WORKFLOWS = "check_workflows", _("Check Workflows")
        BULK_UPDATE = "bulk_update", _("Bulk Update")
        REPROCESS_DOCUMENT = "reprocess_document", _("Reprocess Document")
        BUILD_SHARE_LINK = "build_share_link", _("Build Share Link")
        BULK_DELETE = "bulk_delete", _("Bulk Delete")
        APPLY_AI_SUGGESTIONS = "apply_ai_suggestions", _("Apply AI Suggestions")

    COMPLETE_STATUSES = (
        Status.SUCCESS,
        Status.FAILURE,
        Status.REVOKED,
    )

    class TriggerSource(models.TextChoices):
        SCHEDULED = "scheduled", _("Scheduled")  # Celery beat
        WEB_UI = "web_ui", _("Web UI")  # Document uploaded via web
        API_UPLOAD = "api_upload", _("API Upload")  # Document uploaded via API
        FOLDER_CONSUME = "folder_consume", _("Folder Consume")  # Consume folder
        EMAIL_CONSUME = "email_consume", _("Email Consume")  # Email attachment
        SYSTEM = "system", _("System")  # Auto-triggered (self-heal, config side-effect)
        MANUAL = "manual", _("Manual")  # User explicitly ran via /api/tasks/run/

    # Identification
    task_id = models.CharField(
        max_length=72,
        unique=True,
        verbose_name=_("Task ID"),
        help_text=_("Celery task ID"),
    )

    task_type = models.CharField(
        max_length=50,
        choices=TaskType.choices,
        verbose_name=_("Task Type"),
        help_text=_("The kind of work being performed"),
        db_index=True,
    )

    trigger_source = models.CharField(
        max_length=50,
        choices=TriggerSource.choices,
        verbose_name=_("Trigger Source"),
        help_text=_("What initiated this task"),
        db_index=True,
    )

    # State tracking
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name=_("Status"),
        db_index=True,
    )

    # Timestamps
    date_created = models.DateTimeField(
        default=timezone.now,
        verbose_name=_("Created"),
        db_index=True,
    )

    date_started = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Started"),
    )

    date_done = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Completed"),
        db_index=True,
    )

    # Duration fields -- populated by task_postrun signal handler
    duration_seconds = models.FloatField(
        null=True,
        blank=True,
        verbose_name=_("Duration (seconds)"),
        help_text=_("Elapsed time from start to completion"),
    )

    wait_time_seconds = models.FloatField(
        null=True,
        blank=True,
        verbose_name=_("Wait Time (seconds)"),
        help_text=_("Time from task creation to worker pickup"),
    )

    # Input/Output data
    input_data = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("Input Data"),
        help_text=_("Structured input parameters for the task"),
    )

    result_data = models.JSONField(
        null=True,
        blank=True,
        verbose_name=_("Result Data"),
        help_text=_("Structured result data from task execution"),
    )

    # Acknowledgment
    acknowledged = models.BooleanField(
        default=False,
        verbose_name=_("Acknowledged"),
        db_index=True,
    )

    class Meta:
        verbose_name = _("Task")
        verbose_name_plural = _("Tasks")
        ordering = ["-date_created"]
        indexes = [
            models.Index(fields=["status", "date_created"]),
            models.Index(fields=["task_type", "status"]),
            models.Index(fields=["owner", "acknowledged", "date_created"]),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return f"{self.get_task_type_display()} [{self.task_id[:8]}]"

    @property
    def is_complete(self) -> bool:  # pragma: no cover
        return self.status in self.COMPLETE_STATUSES

    @property
    def related_document_ids(self) -> list[int]:  # pragma: no cover
        if not self.result_data:
            return []
        if doc_id := self.result_data.get("document_id"):
            return [doc_id]
        if dup_id := self.result_data.get("duplicate_of"):
            return [dup_id]
        return []


class Note(SoftDeleteModel):
    class Format(models.TextChoices):
        PLAIN = ("plain", _("Plain"))
        MARKDOWN = ("markdown", _("Markdown"))

    note = models.TextField(
        _("content"),
        blank=True,
        help_text=_("Note for the document"),
    )

    format = models.CharField(
        max_length=16,
        choices=Format,
        default=Format.PLAIN,
        verbose_name=_("format"),
    )

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
    )

    document = models.ForeignKey(
        Document,
        blank=True,
        null=True,
        related_name="notes",
        on_delete=models.CASCADE,
        verbose_name=_("document"),
    )

    user = models.ForeignKey(
        User,
        blank=True,
        null=True,
        related_name="notes",
        on_delete=models.SET_NULL,
        verbose_name=_("user"),
    )

    class Meta:
        ordering = ("created",)
        verbose_name = _("note")
        verbose_name_plural = _("notes")

    def __str__(self):
        return self.note


class DocumentBarcode(models.Model):
    """
    A barcode found in a document during consumption, kept so its content
    can be shown and copied
    """

    document = models.ForeignKey(
        Document,
        related_name="barcodes",
        on_delete=models.CASCADE,
        verbose_name=_("document"),
    )

    page = models.PositiveIntegerField(
        _("page"),
        help_text=_("Page of the original file, starting at 1"),
    )

    value = models.TextField(_("value"))

    class Format(models.TextChoices):
        """
        The concrete barcode formats of zxing-cpp, keyed on the enum name.
        The labels are symbology names and aren't translated.
        """

        CODABAR = "Codabar", "Codabar"
        CODE39 = "Code39", "Code 39"
        CODE39_STD = "Code39Std", "Code 39 Standard"
        CODE39_EXT = "Code39Ext", "Code 39 Extended"
        CODE32 = "Code32", "Code 32"
        PZN = "PZN", "Pharmazentralnummer"
        CODE93 = "Code93", "Code 93"
        CODE128 = "Code128", "Code 128"
        ITF = "ITF", "ITF"
        ITF14 = "ITF14", "ITF-14"
        DATA_BAR = "DataBar", "DataBar"
        DATA_BAR_OMNI = "DataBarOmni", "DataBar Omni"
        DATA_BAR_STK = "DataBarStk", "DataBar Stacked"
        DATA_BAR_STK_OMNI = "DataBarStkOmni", "DataBar Stacked Omni"
        DATA_BAR_LTD = "DataBarLtd", "DataBar Limited"
        DATA_BAR_EXP = "DataBarExp", "DataBar Expanded"
        DATA_BAR_EXP_STK = "DataBarExpStk", "DataBar Expanded Stacked"
        EANUPC = "EANUPC", "EAN/UPC"
        EAN13 = "EAN13", "EAN-13"
        EAN8 = "EAN8", "EAN-8"
        EAN5 = "EAN5", "EAN-5"
        EAN2 = "EAN2", "EAN-2"
        ISBN = "ISBN", "ISBN"
        UPCA = "UPCA", "UPC-A"
        UPCE = "UPCE", "UPC-E"
        TELEPEN = "Telepen", "Telepen"
        TELEPEN_ALPHA = "TelepenAlpha", "Telepen Alpha"
        TELEPEN_NUMERIC = "TelepenNumeric", "Telepen Numeric"
        OTHER_BARCODE = "OtherBarcode", "Other barcode"
        DX_FILM_EDGE = "DXFilmEdge", "DX Film Edge"
        PDF417 = "PDF417", "PDF417"
        COMPACT_PDF417 = "CompactPDF417", "Compact PDF417"
        MICRO_PDF417 = "MicroPDF417", "MicroPDF417"
        AZTEC = "Aztec", "Aztec"
        AZTEC_CODE = "AztecCode", "Aztec Code"
        AZTEC_RUNE = "AztecRune", "Aztec Rune"
        QR_CODE = "QRCode", "QR Code"
        QR_CODE_MODEL1 = "QRCodeModel1", "QR Code Model 1"
        QR_CODE_MODEL2 = "QRCodeModel2", "QR Code Model 2"
        MICRO_QR_CODE = "MicroQRCode", "Micro QR Code"
        RMQR_CODE = "RMQRCode", "rMQR Code"
        DATA_MATRIX = "DataMatrix", "Data Matrix"
        MAXI_CODE = "MaxiCode", "MaxiCode"

    format = models.CharField(_("format"), max_length=32, choices=Format.choices)

    class Meta:
        ordering = ("page", "id")
        verbose_name = _("document barcode")
        verbose_name_plural = _("document barcodes")

    def __str__(self) -> str:  # pragma: no cover
        return self.value


class ShareLink(SoftDeleteModel):
    class FileVersion(models.TextChoices):
        ARCHIVE = ("archive", _("Archive"))
        ORIGINAL = ("original", _("Original"))

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
        blank=True,
        editable=False,
    )

    expiration = models.DateTimeField(
        _("expiration"),
        blank=True,
        null=True,
        db_index=True,
    )

    slug = models.SlugField(
        _("slug"),
        db_index=True,
        unique=True,
        blank=True,
        editable=False,
    )

    document = models.ForeignKey(
        Document,
        blank=True,
        related_name="share_links",
        on_delete=models.CASCADE,
        verbose_name=_("document"),
    )

    file_version = models.CharField(
        max_length=50,
        choices=FileVersion.choices,
        default=FileVersion.ARCHIVE,
    )

    owner = models.ForeignKey(
        User,
        blank=True,
        null=True,
        related_name="share_links",
        on_delete=models.SET_NULL,
        verbose_name=_("owner"),
    )

    class Meta:
        ordering = ("created",)
        verbose_name = _("share link")
        verbose_name_plural = _("share links")

    def __str__(self):
        return f"Share Link for {self.document.title}"


class ShareLinkBundle(models.Model):
    class Status(models.TextChoices):
        PENDING = ("pending", _("Pending"))
        PROCESSING = ("processing", _("Processing"))
        READY = ("ready", _("Ready"))
        FAILED = ("failed", _("Failed"))

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
        blank=True,
        editable=False,
    )

    expiration = models.DateTimeField(
        _("expiration"),
        blank=True,
        null=True,
        db_index=True,
    )

    slug = models.SlugField(
        _("slug"),
        db_index=True,
        unique=True,
        blank=True,
        editable=False,
    )

    owner = models.ForeignKey(
        User,
        blank=True,
        null=True,
        related_name="share_link_bundles",
        on_delete=models.SET_NULL,
        verbose_name=_("owner"),
    )

    file_version = models.CharField(
        max_length=50,
        choices=ShareLink.FileVersion.choices,
        default=ShareLink.FileVersion.ARCHIVE,
    )

    status = models.CharField(
        max_length=50,
        choices=Status.choices,
        default=Status.PENDING,
    )

    size_bytes = models.PositiveIntegerField(
        _("size (bytes)"),
        blank=True,
        null=True,
    )

    last_error = models.JSONField(
        _("last error"),
        blank=True,
        null=True,
        default=None,
    )

    file_path = models.CharField(
        _("file path"),
        max_length=512,
        blank=True,
    )

    built_at = models.DateTimeField(
        _("built at"),
        null=True,
        blank=True,
    )

    documents = models.ManyToManyField(
        "documents.Document",
        related_name="share_link_bundles",
        verbose_name=_("documents"),
    )

    class Meta:
        ordering = ("-created",)
        verbose_name = _("share link bundle")
        verbose_name_plural = _("share link bundles")

    def __str__(self):
        return _("Share link bundle %(slug)s") % {"slug": self.slug}

    @property
    def absolute_file_path(self) -> Path | None:
        if not self.file_path:
            return None
        relative_path = Path(self.file_path)
        if relative_path.is_absolute():
            return None

        bundle_dir = settings.SHARE_LINK_BUNDLE_DIR.resolve()
        absolute_path = (bundle_dir / relative_path).resolve()
        try:
            absolute_path.relative_to(bundle_dir)
        except ValueError:
            return None
        return absolute_path

    def remove_file(self) -> None:
        if self.absolute_file_path is not None and self.absolute_file_path.exists():
            try:
                self.absolute_file_path.unlink()
            except OSError:
                pass

    def delete(self, using=None, *, keep_parents=False):
        self.remove_file()
        return super().delete(using=using, keep_parents=keep_parents)


class CustomField(models.Model):
    """
    Defines the name and type of a custom field
    """

    class FieldDataType(models.TextChoices):
        STRING = ("string", _("String"))
        URL = ("url", _("URL"))
        DATE = ("date", _("Date"))
        BOOL = ("boolean"), _("Boolean")
        INT = ("integer", _("Integer"))
        FLOAT = ("float", _("Float"))
        MONETARY = ("monetary", _("Monetary"))
        DOCUMENTLINK = ("documentlink", _("Document Link"))
        SELECT = ("select", _("Select"))
        LONG_TEXT = ("longtext", _("Long Text"))

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
        editable=False,
    )

    name = models.CharField(max_length=128)

    data_type = models.CharField(
        _("data type"),
        max_length=50,
        choices=FieldDataType.choices,
        editable=False,
    )

    extra_data = models.JSONField(
        _("extra data"),
        null=True,
        blank=True,
        help_text=_(
            "Extra data for the custom field, such as select options",
        ),
    )

    class Meta:
        ordering = ("created",)
        verbose_name = _("custom field")
        verbose_name_plural = _("custom fields")
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                name="%(app_label)s_%(class)s_unique_name",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} : {self.data_type}"


class CustomFieldInstance(SoftDeleteModel):
    """
    A single instance of a field, attached to a CustomField for the name and type
    and attached to a single Document to be metadata for it
    """

    TYPE_TO_DATA_STORE_NAME_MAP = {
        CustomField.FieldDataType.STRING: "value_text",
        CustomField.FieldDataType.URL: "value_url",
        CustomField.FieldDataType.DATE: "value_date",
        CustomField.FieldDataType.BOOL: "value_bool",
        CustomField.FieldDataType.INT: "value_int",
        CustomField.FieldDataType.FLOAT: "value_float",
        CustomField.FieldDataType.MONETARY: "value_monetary",
        CustomField.FieldDataType.DOCUMENTLINK: "value_document_ids",
        CustomField.FieldDataType.SELECT: "value_select",
        CustomField.FieldDataType.LONG_TEXT: "value_long_text",
    }

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
        editable=False,
    )

    document = models.ForeignKey(
        Document,
        blank=False,
        null=False,
        on_delete=models.CASCADE,
        related_name="custom_fields",
        editable=False,
    )

    field = models.ForeignKey(
        CustomField,
        blank=False,
        null=False,
        on_delete=models.CASCADE,
        related_name="fields",
        editable=False,
    )

    # Actual data storage
    value_text = models.CharField(max_length=128, null=True)

    value_bool = models.BooleanField(null=True)

    value_url = models.URLField(null=True)

    value_date = models.DateField(null=True)

    value_int = models.IntegerField(null=True)

    value_float = models.FloatField(null=True)

    value_monetary = models.CharField(null=True, max_length=128)

    value_monetary_amount = models.GeneratedField(
        expression=Case(
            # If the value starts with a number and no currency symbol, use the whole string
            models.When(
                value_monetary__regex=r"^\d+",
                then=Cast(
                    Substr("value_monetary", 1),
                    output_field=models.DecimalField(decimal_places=2, max_digits=65),
                ),
            ),
            # If the value starts with a 3-char currency symbol, use the rest of the string
            default=Cast(
                Substr("value_monetary", 4),
                output_field=models.DecimalField(decimal_places=2, max_digits=65),
            ),
            output_field=models.DecimalField(decimal_places=2, max_digits=65),
        ),
        output_field=models.DecimalField(decimal_places=2, max_digits=65),
        db_persist=True,
    )

    value_document_ids = models.JSONField(null=True)

    value_select = models.CharField(null=True, max_length=16)

    value_long_text = models.TextField(null=True)

    class Meta:
        ordering = ("created",)
        verbose_name = _("custom field instance")
        verbose_name_plural = _("custom field instances")
        indexes = [
            models.Index(fields=["field", "value_date"]),
            models.Index(fields=["field", "value_int"]),
            models.Index(fields=["field", "value_float"]),
            models.Index(fields=["field", "value_monetary_amount"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "field"],
                name="%(app_label)s_%(class)s_unique_document_field",
            ),
        ]

    def __str__(self) -> str:
        return str(self.field.name) + f" : {self.value_for_search}"

    @classmethod
    def get_value_field_name(cls, data_type: CustomField.FieldDataType):
        try:
            return cls.TYPE_TO_DATA_STORE_NAME_MAP[data_type]
        except KeyError:  # pragma: no cover
            raise NotImplementedError(data_type)

    @property
    def value(self):
        """
        Based on the data type, access the actual value the instance stores
        A little shorthand/quick way to get what is actually here
        """
        value_field_name = self.get_value_field_name(self.field.data_type)
        return getattr(self, value_field_name)

    @property
    def value_for_search(self) -> str | None:
        """
        Return the value suitable for full-text indexing and display, or None
        if the value is unset.

        For SELECT fields, resolves the human-readable label rather than the
        opaque option ID stored in value_select.
        """
        if self.value is None:
            return None
        if self.field.data_type == CustomField.FieldDataType.SELECT:
            options = (self.field.extra_data or {}).get("select_options", [])
            return next(
                (o["label"] for o in options if o.get("id") == self.value),
                None,
            )
        return str(self.value)


if settings.AUDIT_LOG_ENABLED:
    auditlog.register(
        Document,
        m2m_fields={"tags"},
        exclude_fields=["content_length", "modified"],
    )
    auditlog.register(Correspondent)
    auditlog.register(Tag)
    auditlog.register(DocumentType)
    auditlog.register(Note)
    auditlog.register(CustomField)
    auditlog.register(CustomFieldInstance)


class WorkflowTrigger(models.Model):
    class WorkflowTriggerMatching(models.IntegerChoices):
        # No auto matching
        NONE = MatchingModel.MATCH_NONE, _("None")
        ANY = MatchingModel.MATCH_ANY, _("Any word")
        ALL = MatchingModel.MATCH_ALL, _("All words")
        LITERAL = MatchingModel.MATCH_LITERAL, _("Exact match")
        REGEX = MatchingModel.MATCH_REGEX, _("Regular expression")
        FUZZY = MatchingModel.MATCH_FUZZY, _("Fuzzy word")

    class WorkflowTriggerType(models.IntegerChoices):
        CONSUMPTION = 1, _("Consumption Started")
        DOCUMENT_ADDED = 2, _("Document Added")
        DOCUMENT_UPDATED = 3, _("Document Updated")
        SCHEDULED = 4, _("Scheduled")
        MANUAL = 5, _("Manual")

    class DocumentSourceChoices(models.IntegerChoices):
        CONSUME_FOLDER = DocumentSource.ConsumeFolder.value, _("Consume Folder")
        API_UPLOAD = DocumentSource.ApiUpload.value, _("Api Upload")
        MAIL_FETCH = DocumentSource.MailFetch.value, _("Mail Fetch")
        WEB_UI = DocumentSource.WebUI.value, _("Web UI")

    class ScheduleDateField(models.TextChoices):
        ADDED = "added", _("Added")
        CREATED = "created", _("Created")
        MODIFIED = "modified", _("Modified")
        CUSTOM_FIELD = "custom_field", _("Custom Field")

    type = models.PositiveSmallIntegerField(
        _("Workflow Trigger Type"),
        choices=WorkflowTriggerType.choices,
        default=WorkflowTriggerType.CONSUMPTION,
    )

    sources = MultiSelectField(
        max_length=7,
        choices=DocumentSourceChoices.choices,
        default=f"{DocumentSource.ConsumeFolder},{DocumentSource.ApiUpload},{DocumentSource.MailFetch},{DocumentSource.WebUI}",
    )

    filter_path = models.CharField(
        _("filter path"),
        max_length=256,
        null=True,
        blank=True,
        help_text=_(
            "Only consume documents with a path that matches "
            "this if specified. Wildcards specified as * are "
            "allowed. Case insensitive.",
        ),
    )

    filter_filename = models.CharField(
        _("filter filename"),
        max_length=256,
        null=True,
        blank=True,
        help_text=_(
            "Only consume documents which entirely match this "
            "filename if specified. Wildcards such as *.pdf or "
            "*invoice* are allowed. Case insensitive.",
        ),
    )

    filter_mailrule = models.ForeignKey(
        "paperless_mail.MailRule",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name=_("filter documents from this mail rule"),
    )

    match = models.CharField(_("match"), max_length=256, blank=True)

    matching_algorithm = models.PositiveSmallIntegerField(
        _("matching algorithm"),
        choices=WorkflowTriggerMatching.choices,
        default=WorkflowTriggerMatching.NONE,
    )

    is_insensitive = models.BooleanField(_("is insensitive"), default=True)

    filter_has_tags = models.ManyToManyField(
        Tag,
        blank=True,
        verbose_name=_("has these tag(s)"),
    )

    filter_has_all_tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="workflowtriggers_has_all",
        verbose_name=_("has all of these tag(s)"),
    )

    filter_has_not_tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="workflowtriggers_has_not",
        verbose_name=_("does not have these tag(s)"),
    )

    filter_has_document_type = models.ForeignKey(
        DocumentType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name=_("has this document type"),
    )

    filter_has_any_document_types = models.ManyToManyField(
        DocumentType,
        blank=True,
        related_name="workflowtriggers_has_any_document_type",
        verbose_name=_("has one of these document types"),
    )

    filter_has_not_document_types = models.ManyToManyField(
        DocumentType,
        blank=True,
        related_name="workflowtriggers_has_not_document_type",
        verbose_name=_("does not have these document type(s)"),
    )

    filter_has_correspondent = models.ForeignKey(
        Correspondent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name=_("has this correspondent"),
    )

    filter_has_not_correspondents = models.ManyToManyField(
        Correspondent,
        blank=True,
        related_name="workflowtriggers_has_not_correspondent",
        verbose_name=_("does not have these correspondent(s)"),
    )

    filter_has_any_correspondents = models.ManyToManyField(
        Correspondent,
        blank=True,
        related_name="workflowtriggers_has_any_correspondent",
        verbose_name=_("has one of these correspondents"),
    )

    filter_has_storage_path = models.ForeignKey(
        StoragePath,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name=_("has this storage path"),
    )

    filter_has_any_storage_paths = models.ManyToManyField(
        StoragePath,
        blank=True,
        related_name="workflowtriggers_has_any_storage_path",
        verbose_name=_("has one of these storage paths"),
    )

    filter_has_not_storage_paths = models.ManyToManyField(
        StoragePath,
        blank=True,
        related_name="workflowtriggers_has_not_storage_path",
        verbose_name=_("does not have these storage path(s)"),
    )

    filter_custom_field_query = models.TextField(
        _("filter custom field query"),
        null=True,
        blank=True,
        help_text=_("JSON-encoded custom field query expression."),
    )

    schedule_offset_days = models.IntegerField(
        _("schedule offset days"),
        default=0,
        help_text=_(
            "The number of days to offset the schedule trigger by.",
        ),
    )

    schedule_is_recurring = models.BooleanField(
        _("schedule is recurring"),
        default=False,
        help_text=_(
            "If the schedule should be recurring.",
        ),
    )

    schedule_recurring_interval_days = models.PositiveIntegerField(
        _("schedule recurring delay in days"),
        default=1,
        validators=[MinValueValidator(1)],
        help_text=_(
            "The number of days between recurring schedule triggers.",
        ),
    )

    schedule_date_field = models.CharField(
        _("schedule date field"),
        max_length=20,
        choices=ScheduleDateField.choices,
        default=ScheduleDateField.ADDED,
        help_text=_(
            "The field to check for a schedule trigger.",
        ),
    )

    schedule_date_custom_field = models.ForeignKey(
        CustomField,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name=_("schedule date custom field"),
    )

    class Meta:
        verbose_name = _("workflow trigger")
        verbose_name_plural = _("workflow triggers")

    def __str__(self):
        return f"WorkflowTrigger {self.pk}"


class WorkflowActionEmail(models.Model):
    subject = models.CharField(
        _("email subject"),
        max_length=256,
        null=False,
        help_text=_(
            "The subject of the email, can include some placeholders, "
            "see documentation.",
        ),
    )

    body = models.TextField(
        _("email body"),
        null=False,
        help_text=_(
            "The body (message) of the email, can include some placeholders, "
            "see documentation.",
        ),
    )

    to = models.TextField(
        _("emails to"),
        null=False,
        help_text=_(
            "The destination email addresses, comma separated.",
        ),
    )

    include_document = models.BooleanField(
        default=False,
        verbose_name=_("include document in email"),
    )

    def __str__(self):
        return f"Workflow Email Action {self.pk}"


class WorkflowActionWebhook(models.Model):
    # We dont use the built-in URLField because it is not flexible enough
    # validation is handled in the serializer
    url = models.CharField(
        _("webhook url"),
        null=False,
        max_length=256,
        help_text=_("The destination URL for the notification."),
    )

    use_params = models.BooleanField(
        default=True,
        verbose_name=_("use parameters"),
    )

    as_json = models.BooleanField(
        default=False,
        verbose_name=_("send as JSON"),
    )

    params = models.JSONField(
        _("webhook parameters"),
        null=True,
        blank=True,
        help_text=_("The parameters to send with the webhook URL if body not used."),
    )

    body = models.TextField(
        _("webhook body"),
        null=True,
        blank=True,
        help_text=_("The body to send with the webhook URL if parameters not used."),
    )

    headers = models.JSONField(
        _("webhook headers"),
        null=True,
        blank=True,
        help_text=_("The headers to send with the webhook URL."),
    )

    include_document = models.BooleanField(
        default=False,
        verbose_name=_("include document in webhook"),
    )

    def __str__(self):
        return f"Workflow Webhook Action {self.pk}"


class WorkflowAction(models.Model):
    class WorkflowActionType(models.IntegerChoices):
        ASSIGNMENT = (
            1,
            _("Assignment"),
        )
        REMOVAL = (
            2,
            _("Removal"),
        )
        EMAIL = (
            3,
            _("Email"),
        )
        WEBHOOK = (
            4,
            _("Webhook"),
        )
        PASSWORD_REMOVAL = (
            5,
            _("Password removal"),
        )
        MOVE_TO_TRASH = (
            6,
            _("Move to trash"),
        )
        REMOTE_OCR = (
            7,
            _("Remote OCR"),
        )
        APPLY_AI_SUGGESTIONS = (
            8,
            _("Apply AI suggestions"),
        )

    class AISuggestionField(models.TextChoices):
        TITLE = ("title", _("Title"))
        TAGS = ("tags", _("Tags"))
        CORRESPONDENT = ("correspondent", _("Correspondent"))
        DOCUMENT_TYPE = ("document_type", _("Document type"))
        STORAGE_PATH = ("storage_path", _("Storage path"))
        CREATED = ("created", _("Created date"))

    type = models.PositiveSmallIntegerField(
        _("Workflow Action Type"),
        choices=WorkflowActionType.choices,
        default=WorkflowActionType.ASSIGNMENT,
    )

    order = models.PositiveIntegerField(_("order"), default=0)

    assign_title = models.TextField(
        _("assign title"),
        null=True,
        blank=True,
        help_text=_(
            "Assign a document title, must  be a Jinja2 template, see documentation.",
        ),
    )

    assign_tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="+",
        verbose_name=_("assign this tag"),
    )

    assign_document_type = models.ForeignKey(
        DocumentType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("assign this document type"),
    )

    assign_correspondent = models.ForeignKey(
        Correspondent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("assign this correspondent"),
    )

    assign_storage_path = models.ForeignKey(
        StoragePath,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("assign this storage path"),
    )

    assign_owner = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("assign this owner"),
    )

    assign_view_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name=_("grant view permissions to these users"),
    )

    assign_view_groups = models.ManyToManyField(
        Group,
        blank=True,
        related_name="+",
        verbose_name=_("grant view permissions to these groups"),
    )

    assign_change_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name=_("grant change permissions to these users"),
    )

    assign_change_groups = models.ManyToManyField(
        Group,
        blank=True,
        related_name="+",
        verbose_name=_("grant change permissions to these groups"),
    )

    assign_custom_fields = models.ManyToManyField(
        CustomField,
        blank=True,
        related_name="+",
        verbose_name=_("assign these custom fields"),
    )

    assign_custom_fields_values = models.JSONField(
        _("custom field values"),
        null=True,
        blank=True,
        help_text=_(
            "Optional values to assign to the custom fields.",
        ),
        default=dict,
    )

    remove_tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="+",
        verbose_name=_("remove these tag(s)"),
    )

    remove_all_tags = models.BooleanField(
        default=False,
        verbose_name=_("remove all tags"),
    )

    remove_document_types = models.ManyToManyField(
        DocumentType,
        blank=True,
        related_name="+",
        verbose_name=_("remove these document type(s)"),
    )

    remove_all_document_types = models.BooleanField(
        default=False,
        verbose_name=_("remove all document types"),
    )

    remove_correspondents = models.ManyToManyField(
        Correspondent,
        blank=True,
        related_name="+",
        verbose_name=_("remove these correspondent(s)"),
    )

    remove_all_correspondents = models.BooleanField(
        default=False,
        verbose_name=_("remove all correspondents"),
    )

    remove_storage_paths = models.ManyToManyField(
        StoragePath,
        blank=True,
        related_name="+",
        verbose_name=_("remove these storage path(s)"),
    )

    remove_all_storage_paths = models.BooleanField(
        default=False,
        verbose_name=_("remove all storage paths"),
    )

    remove_owners = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name=_("remove these owner(s)"),
    )

    remove_all_owners = models.BooleanField(
        default=False,
        verbose_name=_("remove all owners"),
    )

    remove_view_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name=_("remove view permissions for these users"),
    )

    remove_view_groups = models.ManyToManyField(
        Group,
        blank=True,
        related_name="+",
        verbose_name=_("remove view permissions for these groups"),
    )

    remove_change_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name=_("remove change permissions for these users"),
    )

    remove_change_groups = models.ManyToManyField(
        Group,
        blank=True,
        related_name="+",
        verbose_name=_("remove change permissions for these groups"),
    )

    remove_all_permissions = models.BooleanField(
        default=False,
        verbose_name=_("remove all permissions"),
    )

    remove_custom_fields = models.ManyToManyField(
        CustomField,
        blank=True,
        related_name="+",
        verbose_name=_("remove these custom fields"),
    )

    remove_all_custom_fields = models.BooleanField(
        default=False,
        verbose_name=_("remove all custom fields"),
    )

    email = models.ForeignKey(
        WorkflowActionEmail,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="action",
        verbose_name=_("email"),
    )

    webhook = models.ForeignKey(
        WorkflowActionWebhook,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="action",
        verbose_name=_("webhook"),
    )

    passwords = models.JSONField(
        _("passwords"),
        null=True,
        blank=True,
        help_text=_(
            "Passwords to try when removing PDF protection. Separate with commas or new lines.",
        ),
    )

    ai_suggestion_fields = models.JSONField(
        _("AI suggestion fields"),
        null=True,
        blank=True,
        help_text=_(
            "Which of the AI-suggested fields to apply to the document.",
        ),
    )

    ai_create_missing = models.BooleanField(
        _("create missing objects"),
        default=False,
        help_text=_(
            "Create suggested tags, correspondents, document types and storage "
            "paths that do not already exist instead of skipping them.",
        ),
    )

    ai_overwrite_existing = models.BooleanField(
        _("overwrite existing values"),
        default=False,
        help_text=_(
            "Apply suggestions even if the document already has a value for that "
            "field. Tags are always added to, never replaced.",
        ),
    )

    class Meta:
        verbose_name = _("workflow action")
        verbose_name_plural = _("workflow actions")

    def __str__(self):
        return f"WorkflowAction {self.pk}"


class Workflow(models.Model):
    name = models.CharField(_("name"), max_length=256, unique=True)

    order = models.IntegerField(_("order"), default=0)

    triggers = models.ManyToManyField(
        WorkflowTrigger,
        related_name="workflows",
        blank=False,
        verbose_name=_("triggers"),
    )

    actions = models.ManyToManyField(
        WorkflowAction,
        related_name="workflows",
        blank=False,
        verbose_name=_("actions"),
    )

    enabled = models.BooleanField(_("enabled"), default=True)

    def __str__(self):
        return f"Workflow: {self.name}"


class WorkflowRun(SoftDeleteModel):
    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.CASCADE,
        related_name="runs",
        verbose_name=_("workflow"),
    )

    type = models.PositiveSmallIntegerField(
        _("workflow trigger type"),
        choices=WorkflowTrigger.WorkflowTriggerType.choices,
        null=True,
    )

    document = models.ForeignKey(
        Document,
        null=True,
        on_delete=models.CASCADE,
        related_name="workflow_runs",
        verbose_name=_("document"),
    )

    run_at = models.DateTimeField(
        _("date run"),
        default=timezone.now,
        db_index=True,
    )

    class Meta:
        verbose_name = _("workflow run")
        verbose_name_plural = _("workflow runs")

    def __str__(self) -> str:
        return f"WorkflowRun of {self.workflow} at {self.run_at} on {self.document}"


class OcrTemplate(ModelWithOwner):
    """Matching rules and extraction zones for documents with a common layout."""

    name = models.CharField(_("name"), max_length=128)

    match = models.CharField(_("match"), max_length=256, blank=True)

    # Templates are never assigned by the classifier, so there is no auto matching.
    matching_algorithm = models.PositiveSmallIntegerField(
        _("matching algorithm"),
        choices=WorkflowTrigger.WorkflowTriggerMatching.choices,
        default=MatchingModel.MATCH_ANY,
    )

    is_insensitive = models.BooleanField(_("is insensitive"), default=True)

    source_width = models.PositiveIntegerField(
        _("source width"),
        validators=[MinValueValidator(1)],
        help_text=_("Width of the image the zones were drawn on (px)"),
    )

    source_height = models.PositiveIntegerField(
        _("source height"),
        validators=[MinValueValidator(1)],
        help_text=_("Height of the image the zones were drawn on (px)"),
    )

    sample_document = models.ForeignKey(
        "documents.Document",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("sample document"),
        help_text=_("Document used for previewing zones in the editor"),
    )

    enabled = models.BooleanField(_("enabled"), default=True)

    created = models.DateTimeField(
        _("created"),
        default=timezone.now,
        db_index=True,
        editable=False,
    )

    updated = models.DateTimeField(
        _("updated"),
        auto_now=True,
    )

    class Meta(ModelWithOwner.Meta):
        abstract = False
        verbose_name = _("OCR template")
        verbose_name_plural = _("OCR templates")
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["name", "owner"],
                name="%(app_label)s_%(class)s_unique_name_owner",
            ),
            models.UniqueConstraint(
                name="%(app_label)s_%(class)s_name_uniq",
                fields=["name"],
                condition=models.Q(owner__isnull=True),
            ),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return self.name


class OcrTemplateZone(models.Model):
    """A page region whose extracted value target templates can use."""

    template = models.ForeignKey(
        OcrTemplate,
        on_delete=models.CASCADE,
        related_name="zones",
        verbose_name=_("template"),
    )

    name = models.CharField(
        _("zone name"),
        max_length=128,
        help_text=_("Descriptive name for this zone (e.g. 'Invoice Number')"),
    )

    page = models.IntegerField(
        _("page"),
        null=True,
        blank=True,
        help_text=_("Page (1 = first, -1 = last; blank = first page)"),
    )

    x = models.PositiveIntegerField(_("x"), help_text=_("Left edge (px)"))
    y = models.PositiveIntegerField(_("y"), help_text=_("Top edge (px)"))
    width = models.PositiveIntegerField(
        _("width"),
        validators=[MinValueValidator(1)],
        help_text=_("Zone width (px)"),
    )
    height = models.PositiveIntegerField(
        _("height"),
        validators=[MinValueValidator(1)],
        help_text=_("Zone height (px)"),
    )

    # Mixed-size PDFs need each zone's original page dimensions for scaling.
    zone_source_width = models.PositiveIntegerField(
        _("zone source width"),
        null=True,
        blank=True,
        help_text=_(
            "Width of the page image this zone was drawn on (px). "
            "Falls back to template source_width if unset.",
        ),
    )
    zone_source_height = models.PositiveIntegerField(
        _("zone source height"),
        null=True,
        blank=True,
        help_text=_(
            "Height of the page image this zone was drawn on (px). "
            "Falls back to template source_height if unset.",
        ),
    )

    ocr_language = models.CharField(
        _("OCR language"),
        max_length=32,
        default="eng",
        help_text=_("Tesseract language code(s), e.g. 'deu+eng'"),
    )

    class TransformType(models.TextChoices):
        NONE = ("none", _("None"))
        STRIP = ("strip", _("Strip whitespace"))
        UPPERCASE = ("uppercase", _("Uppercase"))
        LOWERCASE = ("lowercase", _("Lowercase"))
        NUMERIC = ("numeric", _("Numeric only"))
        STRIP_PUNCTUATION = (
            "strip_punctuation",
            _("Remove leading/trailing punctuation"),
        )
        DATE = ("date", _("Parse date"))
        QR_CODE = ("qr_code", _("Read QR/barcode"))

    transform = models.CharField(
        _("transform"),
        max_length=20,
        choices=TransformType.choices,
        default=TransformType.STRIP,
    )

    date_format = models.CharField(
        _("date format"),
        max_length=64,
        blank=True,
        default="",
        help_text=_(
            "Python strptime format for the 'Parse date' transform "
            "(e.g. %d.%m.%Y). Blank = auto-detect.",
        ),
    )

    validation_regex = models.CharField(
        _("validation regex"),
        max_length=256,
        blank=True,
        default="",
        help_text=_(
            "Optional regex pattern. Extracted text is only accepted if it fully matches.",
        ),
    )

    class ValueType(models.TextChoices):
        TEXT = ("text", _("Text"))
        DATE = ("date", _("Date"))
        NUMBER = ("number", _("Number"))
        MONEY = ("money", _("Money"))
        BOOLEAN = ("boolean", _("Boolean"))

    value_type = models.CharField(
        _("value type"),
        max_length=20,
        choices=ValueType.choices,
        default=ValueType.TEXT,
        help_text=_("How the extracted text is read before targets use it"),
    )

    order = models.PositiveIntegerField(_("order"), default=0)

    class Meta:
        ordering = ("template", "order", "pk")
        verbose_name = _("OCR template zone")
        verbose_name_plural = _("OCR template zones")

    def __str__(self) -> str:  # pragma: no cover
        return f"{self.template.name} -> {self.name}"


class OcrTemplateTarget(models.Model):
    """
    A document field and where its value comes from: either the named zones or a
    Jinja template.
    """

    template = models.ForeignKey(
        OcrTemplate,
        on_delete=models.CASCADE,
        related_name="targets",
        verbose_name=_("template"),
    )

    class TargetType(models.TextChoices):
        CUSTOM_FIELD = ("custom_field", _("Custom field"))
        TITLE = ("title", _("Title"))
        ASN = ("asn", _("Archive serial number"))
        CREATED = ("created", _("Date created"))

    target = models.CharField(
        _("target"),
        max_length=20,
        choices=TargetType.choices,
        default=TargetType.CUSTOM_FIELD,
        help_text=_(
            "Where the rendered value is written: a custom field, or a "
            "built-in document field (title, ASN, created date)",
        ),
    )

    custom_field = models.ForeignKey(
        "documents.CustomField",
        on_delete=models.CASCADE,
        related_name="ocr_targets",
        verbose_name=_("custom field"),
        null=True,
        blank=True,
        help_text=_("Target custom field (only used when target is 'custom_field')"),
    )

    source_zones = models.JSONField(
        _("source zones"),
        default=list,
        blank=True,
        help_text=_("Names of the zones whose values are written"),
    )

    combine_format = models.TextField(
        _("combine format"),
        blank=True,
        default="",
        help_text=_("How the source zones are combined, e.g. '{Start} - {End}'"),
    )

    template_text = models.TextField(
        _("template text"),
        blank=True,
        default="",
        help_text=_("Jinja template which renders the value from the zones"),
    )

    order = models.PositiveIntegerField(_("order"), default=0)

    class Meta:
        ordering = ("template", "order", "pk")
        verbose_name = _("OCR template target")
        verbose_name_plural = _("OCR template targets")
        constraints = [
            models.UniqueConstraint(
                fields=["template", "custom_field"],
                name="%(app_label)s_%(class)s_unique_custom_field",
            ),
            models.UniqueConstraint(
                fields=["template", "target"],
                condition=~models.Q(target="custom_field"),
                name="%(app_label)s_%(class)s_unique_builtin",
            ),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return f"{self.template.name} -> {self.target}"
