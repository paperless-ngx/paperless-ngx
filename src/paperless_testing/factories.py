"""
Factory-boy factories for documents app models.
"""

from __future__ import annotations

import factory
from django.contrib.auth.models import User

from documents.models import Correspondent
from documents.models import CustomField
from documents.models import CustomFieldInstance
from documents.models import Document
from documents.models import DocumentBarcode
from documents.models import DocumentType
from documents.models import MatchingModel
from documents.models import OcrTemplate
from documents.models import OcrTemplateTarget
from documents.models import OcrTemplateZone
from documents.models import PaperlessTask
from documents.models import SavedView
from documents.models import StoragePath
from documents.models import Tag
from paperless_testing.typed_factory import TypedModelFactory


class CorrespondentFactory(TypedModelFactory[Correspondent]):
    class Meta:
        model = Correspondent

    name = factory.Sequence(lambda n: f"{factory.Faker('company')} {n}")
    match = ""
    matching_algorithm = MatchingModel.MATCH_NONE


class DocumentTypeFactory(TypedModelFactory[DocumentType]):
    class Meta:
        model = DocumentType

    name = factory.Sequence(lambda n: f"{factory.Faker('bs')} {n}")
    match = ""
    matching_algorithm = MatchingModel.MATCH_NONE


class TagFactory(TypedModelFactory[Tag]):
    class Meta:
        model = Tag

    name = factory.Sequence(lambda n: f"{factory.Faker('word')} {n}")
    match = ""
    matching_algorithm = MatchingModel.MATCH_NONE
    is_inbox_tag = False


class CustomFieldFactory(TypedModelFactory[CustomField]):
    class Meta:
        model = CustomField

    name = factory.Sequence(lambda n: f"Custom field {n}")
    data_type = CustomField.FieldDataType.STRING


class StoragePathFactory(TypedModelFactory[StoragePath]):
    class Meta:
        model = StoragePath

    name = factory.Sequence(
        lambda n: f"{factory.Faker('file_path', depth=2, extension='')} {n}",
    )
    path = factory.LazyAttribute(lambda o: f"{o.name}/{{title}}")
    match = ""
    matching_algorithm = MatchingModel.MATCH_NONE


class DocumentFactory(TypedModelFactory[Document]):
    class Meta:
        model = Document

    title = factory.Faker("sentence", nb_words=4)
    checksum = factory.Faker("sha256")
    content = factory.Faker("paragraph")
    correspondent = None
    document_type = None
    storage_path = None


class CustomFieldInstanceFactory(TypedModelFactory[CustomFieldInstance]):
    class Meta:
        model = CustomFieldInstance

    field = factory.SubFactory(CustomFieldFactory)
    document = factory.SubFactory(DocumentFactory)


class DocumentBarcodeFactory(TypedModelFactory[DocumentBarcode]):
    class Meta:
        model = DocumentBarcode

    document = factory.SubFactory(DocumentFactory)
    page = 1
    value = factory.Faker("uri")
    format = DocumentBarcode.Format.QR_CODE


class UserFactory(TypedModelFactory[User]):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    is_staff = False
    is_superuser = False
    # Hashing a real password costs about half a second per user, and no test
    # authenticates with its password. None gives the unusable password
    # create_user() gives.
    password = factory.django.Password(None)

    class Params:
        superuser = factory.Trait(is_staff=True, is_superuser=True)
        staff = factory.Trait(is_staff=True)


class PaperlessTaskFactory(TypedModelFactory[PaperlessTask]):
    class Meta:
        model = PaperlessTask

    task_id = factory.Faker("uuid4")
    task_type = PaperlessTask.TaskType.CONSUME_FILE
    trigger_source = PaperlessTask.TriggerSource.WEB_UI
    status = PaperlessTask.Status.PENDING
    input_data = factory.LazyFunction(dict)
    result_data = None
    acknowledged = False


class OcrTemplateFactory(TypedModelFactory[OcrTemplate]):
    class Meta:
        model = OcrTemplate

    name = factory.Sequence(lambda n: f"OCR template {n}")
    match = ""
    matching_algorithm = MatchingModel.MATCH_ANY
    source_width = 1000
    source_height = 1000


class OcrTemplateZoneFactory(TypedModelFactory[OcrTemplateZone]):
    class Meta:
        model = OcrTemplateZone

    template = factory.SubFactory(OcrTemplateFactory)
    name = factory.Sequence(lambda n: f"Zone {n}")
    x = 0
    y = 0
    width = 100
    height = 50


class OcrTemplateTargetFactory(TypedModelFactory[OcrTemplateTarget]):
    class Meta:
        model = OcrTemplateTarget

    template = factory.SubFactory(OcrTemplateFactory)
    target = OcrTemplateTarget.TargetType.TITLE
    template_text = "Static"


class SavedViewFactory(TypedModelFactory[SavedView]):
    class Meta:
        model = SavedView

    name = factory.Sequence(lambda n: f"Saved view {n}")
    sort_field = "created"
