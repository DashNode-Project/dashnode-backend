"""Port for textual story draft generation (Step 2 of two-step AI pipeline)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class DraftGenerationOutput:
    raw_drafts: list[dict[str, Any]]
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class DraftTextProvider(Protocol):
    def generate_drafts(
        self,
        *,
        validated_analysis: dict[str, Any],
        existing_epics: list[str],
        existing_sprints: list[str],
        existing_story_titles: list[str],
        max_drafts: int,
        prompt_version: str,
    ) -> DraftGenerationOutput: ...
