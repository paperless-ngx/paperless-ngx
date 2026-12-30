"""
Templates which feed document fields from OCR template zone values: text naming
zones as {Zone name}, or Jinja.

This module must not import models or zone_ocr, as zone_ocr imports it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.utils.text import slugify as django_slugify
from jinja2 import StrictUndefined
from jinja2 import TemplateSyntaxError
from jinja2 import Undefined
from jinja2 import nodes
from jinja2.meta import find_undeclared_variables

from documents.templating.environment import JinjaEnvironment
from documents.templating.filters import format_datetime
from documents.templating.filters import localize_date

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Mapping

# A {Zone name} token. Zone names cannot contain braces.
TOKEN_RE = re.compile(r"\{([^{}]+)\}")

# Literal text made only of whitespace and separator punctuation.
SEPARATOR_ONLY_RE = re.compile(r"[\s\-/.,;:|]*")


# The context value of an empty zone. The plain Undefined, not StrictUndefined,
# so it renders and filters as an empty string but cannot be used as a value.
EMPTY_ZONE = Undefined(name="zone value")


class TargetTemplateError(Exception):
    pass


def combine_field_value(
    fmt: str,
    field_zones: list[tuple[str, str | None]],
) -> str:
    """Put the OCR values of zones into a text naming them.

    `{Zone Name}` tokens are replaced by that zone's value and literal text is
    kept. Values are inserted verbatim (only surrounding whitespace is removed),
    so punctuation inside an OCR value is never altered. Unknown token names
    count as empty. Tidying only touches the text's own literal parts: a
    separator-only literal following an empty token is dropped (for a trailing
    empty token, the nearest preceding kept separator is dropped instead), as is
    a leading separator-only literal in front of an empty first token. Other
    literal text, such as brackets around an empty token ("{A}, {B} ({C})" gives
    "a, b ()"), is kept as long as at least one token has a value; when every
    token is empty the result is an empty string. Text without any token is
    returned as it is.
    """
    if not TOKEN_RE.search(fmt):
        return fmt.strip()

    values = {name.strip(): (value or "").strip() for name, value in field_zones}

    # Pairs of (is_token, text); tokens carry their value.
    parts: list[tuple[bool, str]] = []
    for index, piece in enumerate(TOKEN_RE.split(fmt)):
        if not piece:
            continue
        if index % 2:
            parts.append((True, values.get(piece.strip(), "")))
        else:
            parts.append((False, piece))

    if not any(is_token and text for is_token, text in parts):
        return ""

    def _is_separator(part: tuple[bool, str]) -> bool:
        return not part[0] and SEPARATOR_ONLY_RE.fullmatch(part[1]) is not None

    kept: list[tuple[bool, str]] = []
    drop_next_separator = False
    for position, part in enumerate(parts):
        if drop_next_separator:
            drop_next_separator = False
            continue
        is_token, text = part
        if not is_token or text:
            kept.append(part)
            continue
        following = parts[position + 1] if position + 1 < len(parts) else None
        if following is not None:
            drop_next_separator = _is_separator(following)
        elif kept and _is_separator(kept[-1]):
            kept.pop()
        # A leading separator left in front of an empty first token.
        if len(kept) == 1 and _is_separator(kept[0]):
            kept.pop()
    return "".join(text for _, text in kept).strip()


_target_environment = JinjaEnvironment(
    undefined=StrictUndefined,
    finalize=lambda value: "" if value is None else value,
    trim_blocks=True,
    lstrip_blocks=True,
    autoescape=False,
    extensions=["jinja2.ext.loopcontrols"],
)
_target_environment.filters["datetime"] = format_datetime
_target_environment.filters["localize_date"] = localize_date
_target_environment.filters["slugify"] = django_slugify


@dataclass(frozen=True, kw_only=True, slots=True)
class TargetTemplate:
    references: tuple[str, ...]
    render: Callable[[Mapping[str, str | Undefined]], str]


def _is_zone_lookup(node: nodes.Node) -> bool:
    return (
        isinstance(node, nodes.Getitem)
        and isinstance(node.node, nodes.Name)
        and node.node.name == "zones"
    )


def _const_str(node: nodes.Node) -> str:
    if isinstance(node, nodes.Const) and isinstance(node.value, str):
        return node.value
    raise TargetTemplateError("Zone names must be literal strings")


def _find_references(node: nodes.Node) -> list[str]:
    """
    Return the zone names a template reads, in order of use.

    Every use of `zones` must name its zone literally, so the references are
    known without rendering.
    """
    if _is_zone_lookup(node):
        return [_const_str(node.arg)]
    # NSRef is the target of `{% set zones.a = 1 %}`
    if (
        isinstance(node, (nodes.Name, nodes.NSRef, nodes.Macro))
        and node.name == "zones"
    ):
        raise TargetTemplateError('Zones can only be used as zones["name"]')
    return [
        name for child in node.iter_child_nodes() for name in _find_references(child)
    ]


def _check_filters_and_tests(ast: nodes.Template) -> None:
    """
    Jinja defers unknown filters and tests inside conditionals to render time,
    so look for them here.
    """
    for node in ast.find_all((nodes.Filter, nodes.Test)):
        if isinstance(node, nodes.Filter):
            kind, known = "filter", _target_environment.filters
        else:
            kind, known = "test", _target_environment.tests
        if node.name not in known:
            raise TargetTemplateError(f"No {kind} named {node.name!r}")


def _check_no_loading(ast: nodes.Template) -> None:
    """
    There is no loader, so a template which loads another can never render.
    """
    loading = (nodes.Include, nodes.Import, nodes.FromImport, nodes.Extends)
    if next(ast.find_all(loading), None) is not None:
        raise TargetTemplateError("Templates cannot include or import other templates")


def compile_basic_template(source: str) -> TargetTemplate:
    """Compile a text which names zones as {Zone name}."""
    references = tuple(dict.fromkeys(name.strip() for name in TOKEN_RE.findall(source)))

    def render(zones: Mapping[str, str | Undefined]) -> str:
        return combine_field_value(
            source,
            [(name, str(value)) for name, value in zones.items()],
        )

    return TargetTemplate(references=references, render=render)


def compile_target(source: str, *, advanced: bool) -> TargetTemplate:
    """Compile a target's template text, as Jinja when it is advanced."""
    if advanced:
        return compile_target_template(source)
    return compile_basic_template(source)


def compile_target_template(source: str) -> TargetTemplate:
    """
    Compile a Jinja target template, rejecting anything which is invalid before
    it can be rendered against a document.
    """
    try:
        ast = _target_environment.parse(source)
        # Not from the parsed AST: compiling folds its lists into constants, and
        # _find_references needs them
        template = _target_environment.from_string(source)
        _check_no_loading(ast)
        _check_filters_and_tests(ast)
        references = _find_references(ast)
        unknown = (
            find_undeclared_variables(ast)
            - {"zones"}
            - set(_target_environment.globals)
        )
    except TemplateSyntaxError as e:
        raise TargetTemplateError(f"line {e.lineno}: {e.message}") from e
    # Jinja also leaks Python's own errors, such as for a stray {% break %}. The
    # line of a SyntaxError is one of the Python code Jinja generated.
    except SyntaxError as e:
        raise TargetTemplateError(e.msg) from e
    # A ValueError is an integer literal with too many digits
    except (ValueError, RecursionError) as e:
        raise TargetTemplateError(str(e)) from e

    if unknown:
        raise TargetTemplateError(f"Unknown variables: {', '.join(sorted(unknown))}")

    return TargetTemplate(
        references=tuple(dict.fromkeys(references)),
        render=lambda zones: template.render(zones=zones),
    )
