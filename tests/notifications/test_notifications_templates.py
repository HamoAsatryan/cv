"""Unit tests for notification templates and rendering."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from business import Severity
from notifications.domain import (
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    TemplateFormat,
)
from notifications.errors import TemplateNotFoundError
from notifications.templates import (
    NotificationTemplate,
    TemplateLibrary,
    default_templates,
)

UTC = timezone.utc


def _context() -> NotificationContext:
    return NotificationContext(
        title="Camera offline",
        summary="camera:1 went offline",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        severity=Severity.HIGH,
        camera="camera:1",
    )


class TestRendering:
    def test_plain_substitutes_variables(self) -> None:
        library = TemplateLibrary()
        template = library.resolve(
            NotificationCategory.CAMERA_OFFLINE, TemplateFormat.PLAIN
        )
        rendered = template.render(_context(), channel=NotificationChannel.CONSOLE)
        assert "Camera offline" in rendered.subject
        assert "camera:1" in rendered.body
        assert rendered.body_format is TemplateFormat.PLAIN

    def test_html_format(self) -> None:
        library = TemplateLibrary()
        template = library.resolve(
            NotificationCategory.CAMERA_OFFLINE, TemplateFormat.HTML
        )
        rendered = template.render(_context(), channel=NotificationChannel.EMAIL)
        assert "<h2>" in rendered.body
        assert rendered.body_format is TemplateFormat.HTML

    def test_markdown_format(self) -> None:
        library = TemplateLibrary()
        template = library.resolve(
            NotificationCategory.CAMERA_OFFLINE, TemplateFormat.MARKDOWN
        )
        rendered = template.render(_context(), channel=NotificationChannel.TELEGRAM)
        assert rendered.body_format is TemplateFormat.MARKDOWN

    def test_absent_known_variable_renders_empty(self) -> None:
        # ``rule`` is a documented variable the context leaves unset here.
        template = NotificationTemplate(
            template_id="custom",
            name="Custom",
            body_format=TemplateFormat.PLAIN,
            subject_template="$title",
            body_template="rule=$rule",
        )
        rendered = template.render(_context(), channel=NotificationChannel.CONSOLE)
        assert rendered.body == "rule="

    def test_unknown_variable_never_raises(self) -> None:
        template = NotificationTemplate(
            template_id="custom2",
            name="Custom2",
            body_format=TemplateFormat.PLAIN,
            subject_template="$title",
            body_template="$totally_unknown",
        )
        # safe_substitute leaves an unknown placeholder literal, never raising.
        rendered = template.render(_context(), channel=NotificationChannel.CONSOLE)
        assert rendered.body == "$totally_unknown"


class TestTemplateLibrary:
    def test_seeded_with_defaults(self) -> None:
        library = TemplateLibrary()
        ids = {t.template_id for t in library.all()}
        assert {"default.plain", "default.html", "default.markdown"} <= ids

    def test_default_templates_one_per_format(self) -> None:
        formats = {t.body_format for t in default_templates()}
        assert formats == {
            TemplateFormat.PLAIN,
            TemplateFormat.HTML,
            TemplateFormat.MARKDOWN,
        }

    def test_category_specific_override_wins(self) -> None:
        specific = NotificationTemplate(
            template_id="camera.plain",
            name="Camera plain",
            body_format=TemplateFormat.PLAIN,
            subject_template="CAMERA $title",
            body_template="specific",
            category=NotificationCategory.CAMERA_OFFLINE,
        )
        library = TemplateLibrary((specific,))
        resolved = library.resolve(
            NotificationCategory.CAMERA_OFFLINE, TemplateFormat.PLAIN
        )
        assert resolved.template_id == "camera.plain"

    def test_falls_back_to_generic(self) -> None:
        library = TemplateLibrary()
        resolved = library.resolve(
            NotificationCategory.RECOMMENDATION, TemplateFormat.PLAIN
        )
        assert resolved.template_id == "default.plain"

    def test_unknown_id_raises(self) -> None:
        with pytest.raises(TemplateNotFoundError):
            TemplateLibrary().get("nope")
