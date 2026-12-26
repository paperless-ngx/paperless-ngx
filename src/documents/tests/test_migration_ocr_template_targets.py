from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from typing import TYPE_CHECKING
from typing import Any

from documents.templating.ocr_targets import compile_target_template
from paperless_testing.migrations import TestMigrations

if TYPE_CHECKING:
    from django.apps.registry import Apps


@dataclass(frozen=True, kw_only=True)
class OldZone:
    name: str
    order: int = 0


@dataclass(frozen=True, kw_only=True)
class ExactCase:
    """A 3.6.x template whose zones all write to one field."""

    label: str
    target: str
    zones: tuple[OldZone, ...] = (OldZone(name="N"),)
    # The data type of the custom field, for custom field targets
    data_type: str | None = None
    combine_formats: dict[str, str] = field(default_factory=dict)
    template_text: str
    value_type: str


PLAIN = '{{ zones["N"] }}'

EXACT_CASES = [
    *(
        ExactCase(
            label=f"{data_type} custom field",
            target="custom_field",
            data_type=data_type,
            template_text=PLAIN,
            value_type=value_type,
        )
        for data_type, value_type in (
            ("date", "date"),
            ("integer", "number"),
            ("float", "number"),
            ("monetary", "money"),
            ("boolean", "boolean"),
            ("string", "text"),
            ("url", "text"),
            ("longtext", "text"),
        )
    ),
    *(
        ExactCase(
            label=target,
            target=target,
            template_text=PLAIN,
            value_type=value_type,
        )
        for target, value_type in (
            ("title", "text"),
            ("asn", "text"),
            ("created", "date"),
        )
    ),
    ExactCase(
        label="lone zone with a format",
        target="created",
        zones=(OldZone(name="D"),),
        combine_formats={"created": "{D}.2026"},
        template_text='{{ combine("{D}.2026", ["D"]) }}',
        value_type="text",
    ),
    ExactCase(
        label="several zones without a format",
        target="custom_field",
        zones=(OldZone(name="B", order=1), OldZone(name="A", order=0)),
        data_type="integer",
        template_text='{{ combine("", ["A", "B"]) }}',
        value_type="text",
    ),
    ExactCase(
        label="duplicate order and an empty format",
        target="title",
        zones=(OldZone(name="First", order=2), OldZone(name="Second", order=2)),
        combine_formats={"title": ""},
        template_text='{{ combine("", ["First", "Second"]) }}',
        value_type="text",
    ),
]

QUOTED_NAME = 'Q"}}\\😀'


def create_template(
    apps: Apps,
    name: str,
    zones: list[dict[str, Any]],
    combine_formats: dict[str, str] | None = None,
) -> int:
    template = apps.get_model("documents", "OcrTemplate").objects.create(
        name=name,
        source_width=1000,
        source_height=1000,
        combine_formats=combine_formats or {},
    )
    for zone in zones:
        template.zones.create(x=0, y=0, width=100, height=50, **zone)
    return template.pk


class TestMigrateOcrTemplateTargets(TestMigrations):
    migrate_from = "0031_ocrtemplate_ocrtemplatezone"
    migrate_to = "0032_ocrtemplatetarget"

    def setUpBeforeMigration(self, apps: Apps) -> None:
        CustomField = apps.get_model("documents", "CustomField")
        self.exact: list[tuple[ExactCase, int, int | None]] = []
        for case in EXACT_CASES:
            custom_field_id = None
            if case.data_type is not None:
                custom_field_id = CustomField.objects.create(
                    name=case.label,
                    data_type=case.data_type,
                ).pk
            template_id = create_template(
                apps,
                case.label,
                [
                    {
                        "name": zone.name,
                        "order": zone.order,
                        "target": case.target,
                        "custom_field_id": custom_field_id,
                    }
                    for zone in case.zones
                ],
                case.combine_formats,
            )
            self.exact.append((case, template_id, custom_field_id))

        formatted_field = CustomField.objects.create(name="Ref", data_type="integer")
        self.custom_field_format_id = create_template(
            apps,
            "format for a custom field",
            [
                {
                    "name": "N",
                    "target": "custom_field",
                    "custom_field_id": formatted_field.pk,
                },
            ],
            {str(formatted_field.pk): "1{N}"},
        )
        self.stale_field = CustomField.objects.create(name="Stale", data_type="string")
        self.stale_template_id = create_template(
            apps,
            "stale custom field",
            [
                {
                    "name": "Name",
                    "target": "title",
                    "custom_field_id": self.stale_field.pk,
                    "order": 0,
                },
                {
                    "name": "Ref",
                    "target": "custom_field",
                    "custom_field_id": self.stale_field.pk,
                    "order": 1,
                },
            ],
        )
        self.unassigned_id = create_template(
            apps,
            "unassigned",
            [{"name": "N", "target": "custom_field"}],
        )
        self.quoted_name_id = create_template(
            apps,
            "quoted name",
            [{"name": QUOTED_NAME, "target": "title"}],
        )
        self.quoted_format_id = create_template(
            apps,
            "quoted format",
            [{"name": "N", "target": "title"}],
            {"title": 'a\r\n"{N}"'},
        )
        self.two_targets_id = create_template(
            apps,
            "two targets",
            [
                {"name": "Number", "target": "asn", "order": 1},
                {"name": "Name", "target": "title", "order": 0},
            ],
        )

    def targets(self, template_id: int) -> list[Any]:
        return list(
            self.apps.get_model("documents", "OcrTemplateTarget")
            .objects.filter(template_id=template_id)
            .order_by("order"),
        )

    def value_types(self, template_id: int) -> set[str]:
        return set(
            self.apps.get_model("documents", "OcrTemplateZone")
            .objects.filter(template_id=template_id)
            .values_list("value_type", flat=True),
        )

    def test_zones_become_targets(self) -> None:
        """
        GIVEN:
            - 3.6.x OCR templates whose zones name the field they write to
        WHEN:
            - The templates are migrated
        THEN:
            - Each written field has a target reading the same zones
            - Only zones which fill a field on their own are typed
        """
        for case, template_id, custom_field_id in self.exact:
            with self.subTest(case.label):
                [target] = self.targets(template_id)
                self.assertEqual(target.template_text, case.template_text)
                self.assertEqual(target.target, case.target)
                self.assertEqual(target.custom_field_id, custom_field_id)
                self.assertEqual(self.value_types(template_id), {case.value_type})

        with self.subTest("format for a custom field"):
            [target] = self.targets(self.custom_field_format_id)
            self.assertEqual(target.template_text, '{{ combine("1{N}", ["N"]) }}')
            self.assertEqual(self.value_types(self.custom_field_format_id), {"text"})

        with self.subTest("built-in target with a stale custom field"):
            self.assertEqual(
                [
                    (t.target, t.custom_field_id, t.template_text)
                    for t in self.targets(self.stale_template_id)
                ],
                [
                    ("title", None, '{{ zones["Name"] }}'),
                    ("custom_field", self.stale_field.pk, '{{ zones["Ref"] }}'),
                ],
            )

        with self.subTest("custom field zone without a field"):
            self.assertEqual(self.targets(self.unassigned_id), [])
            self.assertEqual(self.value_types(self.unassigned_id), {"text"})

        with self.subTest("name with special characters"):
            [target] = self.targets(self.quoted_name_id)
            compiled = compile_target_template(target.template_text)
            self.assertEqual(compiled.references, (QUOTED_NAME,))
            self.assertEqual(self.value_types(self.quoted_name_id), {"text"})

        with self.subTest("format with special characters"):
            [target] = self.targets(self.quoted_format_id)
            compiled = compile_target_template(target.template_text)
            self.assertEqual(compiled.render({"N": "x"}), 'a\r\n"x"')
            self.assertEqual(self.value_types(self.quoted_format_id), {"text"})

    def test_target_order_follows_first_zone(self) -> None:
        """
        GIVEN:
            - An OCR template with a title zone ordered before an ASN zone
        WHEN:
            - The template is migrated
        THEN:
            - The targets are in the order of their zones
        """
        self.assertEqual(
            [(t.target, t.order) for t in self.targets(self.two_targets_id)],
            [("title", 0), ("asn", 1)],
        )
