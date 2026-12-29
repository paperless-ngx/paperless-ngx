from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from typing import TYPE_CHECKING
from typing import Any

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
    source_zones: tuple[str, ...] = ("N",)
    combine_format: str = ""


EXACT_CASES = [
    *(
        ExactCase(
            label=f"{data_type} custom field",
            target="custom_field",
            data_type=data_type,
        )
        for data_type in (
            "date",
            "integer",
            "float",
            "monetary",
            "boolean",
            "string",
            "url",
            "longtext",
        )
    ),
    *(ExactCase(label=target, target=target) for target in ("title", "asn", "created")),
    ExactCase(
        label="lone zone with a format",
        target="created",
        zones=(OldZone(name="D"),),
        combine_formats={"created": "{D}.2026"},
        source_zones=("D",),
        combine_format="{D}.2026",
    ),
    ExactCase(
        label="several zones without a format",
        target="custom_field",
        zones=(OldZone(name="B", order=1), OldZone(name="A", order=0)),
        data_type="integer",
        source_zones=("A", "B"),
    ),
    ExactCase(
        label="duplicate order and an empty format",
        target="title",
        zones=(OldZone(name="First", order=2), OldZone(name="Second", order=2)),
        combine_formats={"title": ""},
        source_zones=("First", "Second"),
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
            - Each written field has a target naming the same zones, without Jinja
            - The zones stay text, so their values are read as before
        """
        for case, template_id, custom_field_id in self.exact:
            with self.subTest(case.label):
                [target] = self.targets(template_id)
                self.assertEqual(target.source_zones, list(case.source_zones))
                self.assertEqual(target.combine_format, case.combine_format)
                self.assertEqual(target.template_text, "")
                self.assertEqual(target.target, case.target)
                self.assertEqual(target.custom_field_id, custom_field_id)
                self.assertEqual(self.value_types(template_id), {"text"})

        with self.subTest("format for a custom field"):
            [target] = self.targets(self.custom_field_format_id)
            self.assertEqual(target.source_zones, ["N"])
            self.assertEqual(target.combine_format, "1{N}")

        with self.subTest("built-in target with a stale custom field"):
            self.assertEqual(
                [
                    (t.target, t.custom_field_id, t.source_zones)
                    for t in self.targets(self.stale_template_id)
                ],
                [
                    ("title", None, ["Name"]),
                    ("custom_field", self.stale_field.pk, ["Ref"]),
                ],
            )

        with self.subTest("custom field zone without a field"):
            self.assertEqual(self.targets(self.unassigned_id), [])

        with self.subTest("name with special characters"):
            [target] = self.targets(self.quoted_name_id)
            self.assertEqual(target.source_zones, [QUOTED_NAME])

        with self.subTest("format with special characters"):
            [target] = self.targets(self.quoted_format_id)
            self.assertEqual(target.combine_format, 'a\r\n"{N}"')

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
