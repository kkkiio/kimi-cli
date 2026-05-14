from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Literal

from kosong.message import Message
from kosong.tooling import Tool

from kimi_cli.soul.compaction import estimate_text_tokens

type ContextBreakdownCategory = Literal[
    "system",
    "tools",
    "rules",
    "skills",
    "conversation",
]
"""The category of context breakdown."""

_CATEGORIES: tuple[ContextBreakdownCategory, ...] = (
    "system",
    "tools",
    "rules",
    "skills",
    "conversation",
)

_SKILLS_SECTION_RE = re.compile(r"^# Skills\b.*?(?=^# |\Z)", re.DOTALL | re.MULTILINE)
_AGENTS_BLOCK_RE = re.compile(r"^`````````\n.*?^`````````\s*$", re.DOTALL | re.MULTILINE)


def estimate_request_context_breakdown(
    *,
    system_prompt: str,
    tools: Sequence[Tool],
    history: Sequence[Message],
) -> dict[str, float]:
    """Estimate category ratios for one LLM request input."""
    counts: dict[ContextBreakdownCategory, int] = {category: 0 for category in _CATEGORIES}

    _add_system_prompt_counts(counts, system_prompt)
    counts["tools"] += _estimate_tools_tokens(tools)

    read_skill_call_ids: set[str] = set()
    for message in history:
        if message.role == "system":
            _add_system_prompt_counts(counts, message.extract_text())
            continue
        if message.role == "tool":
            if message.tool_call_id in read_skill_call_ids:
                counts["skills"] += estimate_text_tokens([message])
                read_skill_call_ids.remove(message.tool_call_id)
            else:
                counts["tools"] += estimate_text_tokens([message])
            continue

        counts["conversation"] += estimate_text_tokens([message])
        if message.tool_calls:
            counts["tools"] += _estimate_tool_calls_tokens(message)
            for tool_call in message.tool_calls:
                if (
                    tool_call.function.name == "ReadFile"
                    and tool_call.function.arguments
                    and '/SKILL.md"' in tool_call.function.arguments
                ):
                    read_skill_call_ids.add(tool_call.id)

    total = sum(counts.values())
    if total <= 0:
        return {}

    return {category: count / total for category in _CATEGORIES if (count := counts[category]) > 0}


def _add_system_prompt_counts(
    counts: dict[ContextBreakdownCategory, int],
    prompt: str,
) -> None:
    if not prompt:
        return

    categorized_spans: list[tuple[int, int, ContextBreakdownCategory]] = []
    categorized_spans.extend(
        (match.start(), match.end(), "skills") for match in _SKILLS_SECTION_RE.finditer(prompt)
    )
    categorized_spans.extend(
        (match.start(), match.end(), "rules") for match in _AGENTS_BLOCK_RE.finditer(prompt)
    )

    cursor = 0
    for start, end, category in sorted(categorized_spans):
        if end <= cursor:
            continue
        if start < cursor:
            start = cursor
        counts[category] += _estimate_text_tokens(prompt[start:end])
        cursor = end

    counts["system"] += _estimate_text_tokens(_remove_spans(prompt, categorized_spans))


def _estimate_tools_tokens(tools: Sequence[Tool]) -> int:
    total = 0
    for tool in tools:
        total += _estimate_json_tokens(tool.model_dump(mode="json", exclude_none=True))
    return total


def _estimate_tool_calls_tokens(message: Message) -> int:
    if not message.tool_calls:
        return 0
    return _estimate_json_tokens(
        [call.model_dump(mode="json", exclude_none=True) for call in message.tool_calls]
    )


def _estimate_json_tokens(value: object) -> int:
    return _estimate_text_tokens(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _estimate_text_tokens(text: str) -> int:
    return len(text) // 4


def _remove_spans(text: str, spans: Sequence[tuple[int, int, ContextBreakdownCategory]]) -> str:
    if not spans:
        return text

    chunks: list[str] = []
    cursor = 0
    for start, end, _category in sorted(spans):
        if end <= cursor:
            continue
        if start > cursor:
            chunks.append(text[cursor:start])
        cursor = max(cursor, end)
    chunks.append(text[cursor:])
    return "".join(chunks)
