"""Port for visual analysis of UI mockups (Step 1 of two-step AI pipeline)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class DesignVisionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DesignVisionTimeoutError(DesignVisionError):
    def __init__(self, message: str) -> None:
        super().__init__("AI_TIMEOUT", message)


class DesignVisionInvalidOutputError(DesignVisionError):
    def __init__(self, message: str) -> None:
        super().__init__("AI_OUTPUT_INVALID", message)


@dataclass(frozen=True)
class VisionAnalysisOutput:
    raw_result: dict[str, Any]
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class DesignVisionProvider(Protocol):
    def analyze_images(
        self,
        *,
        images: list[tuple[int, bytes, str]],
        prompt_version: str,
        retry_hint: str | None = None,
    ) -> VisionAnalysisOutput: ...
