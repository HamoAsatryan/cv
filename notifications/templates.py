"""
notifications/templates.py
--------------------------
Notification templates and their rendering.

A :class:`NotificationTemplate` is an immutable, persistable value object that
turns a :class:`~notifications.domain.NotificationContext` into a rendered
subject + body in one of three formats (:class:`plain <TemplateFormat>`, HTML,
or Markdown). Substitution uses the standard library's ``string.Template`` in
*safe* mode, so an absent variable renders as an empty string rather than
raising — a template can never break delivery of an event it did not anticipate.

Templates are resolved by ``(category, format)`` with a graceful fallback to a
built-in generic template for the requested format, so every channel always has
something to render even before an operator customises anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from string import Template
from typing import Optional

from notifications.domain import (
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    RenderedMessage,
    TemplateFormat,
)
from notifications.errors import TemplateNotFoundError, TemplateRenderError

#: The body format each channel renders in by default.
DEFAULT_CHANNEL_FORMATS: dict[NotificationChannel, TemplateFormat] = {
    NotificationChannel.CONSOLE: TemplateFormat.PLAIN,
    NotificationChannel.WEBHOOK: TemplateFormat.PLAIN,
    NotificationChannel.EMAIL: TemplateFormat.HTML,
    NotificationChannel.TELEGRAM: TemplateFormat.MARKDOWN,
}


def _render(raw: str, variables: dict[str, str]) -> str:
    """Safely substitute ``variables`` into ``raw`` (``$var`` / ``${var}``)."""
    try:
        return Template(raw).safe_substitute(variables)
    except (ValueError, KeyError) as exc:  # pragma: no cover - defensive
        raise TemplateRenderError(f"failed to render template: {exc}") from exc


@dataclass(frozen=True, slots=True)
class NotificationTemplate:
    """
    An immutable, renderable notification template.

    Attributes:
        template_id: Stable, unique identifier.
        name: Human-readable name.
        body_format: The :class:`TemplateFormat` the rendered body is in.
        subject_template: The subject line template (``$variable`` syntax).
        body_template: The body template (``$variable`` syntax).
        category: The :class:`NotificationCategory` this template is specific to,
            or ``None`` for a generic fallback that applies to any category.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last edit.
    """

    template_id: str
    name: str
    body_format: TemplateFormat
    subject_template: str
    body_template: str
    category: Optional[NotificationCategory] = None
    created_at: datetime = datetime.min
    updated_at: datetime = datetime.min

    def __post_init__(self) -> None:
        if not self.template_id:
            raise ValueError("template_id must be a non-empty string")
        if not self.name:
            raise ValueError("name must be a non-empty string")
        if not self.subject_template:
            raise ValueError("subject_template must be a non-empty string")

    def render(
        self, context: NotificationContext, *, channel: NotificationChannel
    ) -> RenderedMessage:
        """
        Render this template against ``context`` for ``channel``.

        Args:
            context: The variables to substitute.
            channel: The channel the rendered message will target.

        Returns:
            The immutable :class:`RenderedMessage`.

        Raises:
            TemplateRenderError: Substitution failed.
        """
        variables = context.variables()
        return RenderedMessage(
            channel=channel,
            subject=_render(self.subject_template, variables),
            body=_render(self.body_template, variables),
            body_format=self.body_format,
        )


# ── Built-in default templates ────────────────────────────────────────────
_GENERIC_PLAIN = NotificationTemplate(
    template_id="default.plain",
    name="Default (plain text)",
    body_format=TemplateFormat.PLAIN,
    subject_template="[$severity] $title",
    body_template=(
        "$summary\n\n"
        "Time: $time\n"
        "Severity: $severity\n"
        "Project: $project\n"
        "Camera: $camera\n"
        "Rule: $rule\n"
        "Recommendation: $recommendation\n"
        "Metrics: $metrics"
    ),
)

_GENERIC_HTML = NotificationTemplate(
    template_id="default.html",
    name="Default (HTML)",
    body_format=TemplateFormat.HTML,
    subject_template="[$severity] $title",
    body_template=(
        "<h2>$title</h2>"
        "<p>$summary</p>"
        "<ul>"
        "<li><strong>Time:</strong> $time</li>"
        "<li><strong>Severity:</strong> $severity</li>"
        "<li><strong>Project:</strong> $project</li>"
        "<li><strong>Camera:</strong> $camera</li>"
        "<li><strong>Rule:</strong> $rule</li>"
        "<li><strong>Recommendation:</strong> $recommendation</li>"
        "<li><strong>Metrics:</strong> $metrics</li>"
        "</ul>"
    ),
)

_GENERIC_MARKDOWN = NotificationTemplate(
    template_id="default.markdown",
    name="Default (Markdown)",
    body_format=TemplateFormat.MARKDOWN,
    subject_template="*[$severity]* $title",
    body_template=(
        "*$title*\n"
        "$summary\n\n"
        "*Time:* $time\n"
        "*Severity:* $severity\n"
        "*Project:* $project\n"
        "*Camera:* $camera\n"
        "*Rule:* $rule\n"
        "*Recommendation:* $recommendation\n"
        "*Metrics:* $metrics"
    ),
)

_DEFAULT_TEMPLATES: tuple[NotificationTemplate, ...] = (
    _GENERIC_PLAIN,
    _GENERIC_HTML,
    _GENERIC_MARKDOWN,
)


def default_templates() -> tuple[NotificationTemplate, ...]:
    """Return the built-in generic templates (one per format)."""
    return _DEFAULT_TEMPLATES


class TemplateLibrary:
    """
    An in-memory, resolvable collection of :class:`NotificationTemplate`.

    Resolution prefers a template whose ``category`` matches the request, then
    falls back to a generic template for the requested format. The library is
    seeded with the built-in defaults and can be augmented (e.g. from persisted
    operator overrides) via :meth:`with_templates`.
    """

    def __init__(self, templates: tuple[NotificationTemplate, ...] = ()) -> None:
        seeded = (*default_templates(), *templates)
        # Later entries win, so operator overrides replace defaults by id.
        self._by_id: dict[str, NotificationTemplate] = {
            template.template_id: template for template in seeded
        }

    def with_templates(
        self, templates: tuple[NotificationTemplate, ...]
    ) -> "TemplateLibrary":
        """Return a new library with ``templates`` layered over this one."""
        return TemplateLibrary((*self._by_id.values(), *templates))

    def all(self) -> tuple[NotificationTemplate, ...]:
        """Return every template, ordered by id for determinism."""
        return tuple(self._by_id[key] for key in sorted(self._by_id))

    def get(self, template_id: str) -> NotificationTemplate:
        """Return the template with ``template_id`` or raise."""
        template = self._by_id.get(template_id)
        if template is None:
            raise TemplateNotFoundError(f"no template with id {template_id!r}")
        return template

    def resolve(
        self, category: NotificationCategory, body_format: TemplateFormat
    ) -> NotificationTemplate:
        """
        Resolve the best template for ``(category, body_format)``.

        Prefers a category-specific template, then a generic template for the
        format. Raises :class:`TemplateNotFoundError` if neither exists.
        """
        specific: Optional[NotificationTemplate] = None
        generic: Optional[NotificationTemplate] = None
        for template in self._by_id.values():
            if template.body_format is not body_format:
                continue
            if template.category is category:
                specific = template
            elif template.category is None:
                generic = template
        resolved = specific or generic
        if resolved is None:
            raise TemplateNotFoundError(
                f"no template for format {body_format.value!r}"
            )
        return resolved


__all__ = [
    "DEFAULT_CHANNEL_FORMATS",
    "NotificationTemplate",
    "TemplateLibrary",
    "default_templates",
]
