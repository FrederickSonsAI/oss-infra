"""Self-improvement reflection layer for AI agents.

Provides the Reflector class which converts action→outcome records into durable
lesson memories using an injected LLM. This is the core self-improvement loop.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from amem.base import Memory, cosine, l2_normalize
from amem.store import MemoryStore


@runtime_checkable
class LLM(Protocol):
    """Protocol for LLM completion. Injected by the host application."""

    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str: ...


@dataclass(slots=True)
class ReflectionResult:
    """Container for a single extracted lesson."""

    lesson: str
    confidence: float
    tags: list[str]


class Reflector:
    """Extracts durable lessons from action→outcome trajectories.

    The reflector prompts an LLM to synthesize patterns, failures, and successes
    into concise, high-salience lesson memories that persist across sessions.
    """

    SYSTEM_PROMPT = (
        "You are an AI self-improvement module. Your task is to extract durable, "
        "actionable lessons from a sequence of action→outcome records. "
        "Each lesson should be:\n"
        "- Concise (1-2 sentences)\n"
        "- Generalizable beyond the specific instance\n"
        "- Actionable (implies a behavioral change)\n"
        "- Scored for confidence (0.0-1.0)\n"
        "- Tagged with relevant categories\n\n"
        "Respond with a JSON array of objects: "
        '[{"lesson": "...", "confidence": 0.0-1.0, "tags": ["tag1", "tag2"]}, ...]'
    )

    USER_PROMPT_TEMPLATE = (
        "Analyze the following action→outcome records and extract durable lessons:\n\n"
        "{records}\n\n"
        "Return only the JSON array."
    )

    def __init__(self, store: MemoryStore, llm: LLM) -> None:
        """Initialize the reflector.

        Args:
            store: Persistent memory store for writing lesson memories.
            llm: LLM implementation conforming to the LLM protocol.
        """
        self._store = store
        self._llm = llm

    def reflect(self, outcomes: list[dict]) -> list[Memory]:
        """Process action→outcome records into lesson memories.

        Args:
            outcomes: List of dicts with keys like 'action', 'outcome', 'context',
                      'success', 'timestamp', etc. Structure is flexible; the LLM
                      will interpret whatever fields are present.

        Returns:
            List of newly created Memory objects (kind='lesson', high salience).
        """
        if not outcomes:
            return []

        records_json = json.dumps(outcomes, ensure_ascii=False, indent=2)
        user_prompt = self.USER_PROMPT_TEMPLATE.format(records=records_json)

        try:
            response = self._llm.complete(
                user_prompt,
                system=self.SYSTEM_PROMPT,
                max_tokens=2000,
            )
        except Exception:
            # If LLM fails, return empty list — no lessons extracted
            return []

        lessons = self._parse_response(response)
        if not lessons:
            return []

        memories: list[Memory] = []
        for lesson_data in lessons:
            memory = self._create_lesson_memory(lesson_data)
            self._store.add(memory)
            memories.append(memory)

        return memories

    def _parse_response(self, response: str) -> list[ReflectionResult]:
        """Parse LLM response into structured lesson data."""
        response = response.strip()
        # Handle potential code fences
        if response.startswith("```"):
            lines = response.splitlines()
            # Find first non-fence line
            start = next((i for i, line in enumerate(lines) if not line.startswith("```")), 0)
            end = next((i for i in range(len(lines) - 1, -1, -1) if not lines[i].startswith("```")), len(lines) - 1)
            response = "\n".join(lines[start:end + 1])

        try:
            data = json.loads(response)
        except json.JSONDecodeError:
            return []

        if not isinstance(data, list):
            return []

        results: list[ReflectionResult] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            lesson = item.get("lesson", "").strip()
            if not lesson:
                continue
            confidence = float(item.get("confidence", 0.5))
            confidence = max(0.0, min(1.0, confidence))
            tags = item.get("tags", [])
            if not isinstance(tags, list):
                tags = []
            tags = [str(t).strip() for t in tags if str(t).strip()]
            results.append(ReflectionResult(lesson=lesson, confidence=confidence, tags=tags))

        return results

    def _create_lesson_memory(self, lesson_data: ReflectionResult) -> Memory:
        """Create a high-salience lesson memory from parsed lesson data."""
        # Salience based on confidence, boosted for lessons
        salience = 0.7 + (lesson_data.confidence * 0.25)  # Range: 0.7-0.95

        metadata = {
            "source": "reflection",
            "confidence": lesson_data.confidence,
            "tags": lesson_data.tags,
        }

        return Memory(
            id=str(uuid.uuid4()),
            kind="lesson",
            text=lesson_data.lesson,
            metadata=metadata,
            ts=__import__("time").time(),
            salience=salience,
            vector=None,  # Will be embedded on first recall if needed
        )
