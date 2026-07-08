"""
video_analysis/gateway.py
-------------------------
The adapter binding the Video Analysis :class:`~video_analysis.ports.AnalysisGateway`
port to the composed :class:`~composition.RetailIntelligencePlatform`.

It exposes exactly two operations — flush and analyze — and delegates both to the
composition root's public surface. It reuses the platform's pure-orchestration
``analyze`` pass verbatim; it computes nothing itself.
"""

from __future__ import annotations

from analytics import AnalyticsWindow
from composition import PlatformAnalysis, PlatformLifecycleError
from composition.platform import RetailIntelligencePlatform

from video_analysis.ports import AnalysisGateway


class PlatformAnalysisGateway(AnalysisGateway):
    """An :class:`AnalysisGateway` backed by a running platform."""

    def __init__(self, platform: RetailIntelligencePlatform) -> None:
        self._platform = platform

    def flush(self) -> None:
        try:
            self._platform.storage.bridge.flush()
        except PlatformLifecycleError:
            # Storage is disabled or the platform is not running; there is
            # nothing to drain and reports simply read whatever is queryable.
            return

    def analyze(self, window: AnalyticsWindow) -> PlatformAnalysis:
        return self._platform.analyze(window)


__all__ = ["PlatformAnalysisGateway"]
