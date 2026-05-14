from __future__ import annotations

import pytest
from kosong.message import Message, TextPart, ThinkPart, ToolCall
from kosong.tooling import Tool

from kimi_cli.agentspec import DEFAULT_AGENT_FILE, load_agent_spec
from kimi_cli.soul.context_breakdown import estimate_request_context_breakdown
from kimi_cli.tools.file import ReadFile
from kimi_cli.tools.shell import Shell


def _system_prompt() -> str:
    return load_agent_spec(DEFAULT_AGENT_FILE).system_prompt_path.read_text(encoding="utf-8")


def _tools() -> list[Tool]:
    return [
        Tool(
            name=ReadFile.name,
            description="Read a file for context.",
            parameters=ReadFile.params.model_json_schema(),
        ),
        Tool(
            name=Shell.name,
            description="Run a shell command.",
            parameters=Shell.params.model_json_schema(),
        ),
    ]


def _tool_call(id_: str, name: str, arguments: str) -> ToolCall:
    return ToolCall(id=id_, function=ToolCall.FunctionBody(name=name, arguments=arguments))


def test_request_breakdown_matches_realistic_session_shape() -> None:
    history = [
        Message(role="user", content="Review the current context toolbar implementation."),
        Message(
            role="assistant",
            content=[TextPart(text="I will inspect the relevant files before proposing a fix.")],
            tool_calls=[
                _tool_call(
                    "call_00_read",
                    "ReadFile",
                    '{"path":"/workspace/src/kimi_cli/soul/context.py"}',
                ),
                _tool_call(
                    "call_01_shell",
                    "Shell",
                    '{"cmd":"rg -n context_breakdown src web","workdir":"/workspace"}',
                ),
            ],
        ),
        Message(
            role="tool",
            content="context.py contains request history persistence and token accounting.",
            tool_call_id="call_00_read",
        ),
        Message(
            role="tool",
            content=[
                TextPart(text="web/src/hooks/useSessionStream.ts: context_breakdown handler"),
                TextPart(text="web/src/features/chat/components/...: toolbar renderer"),
            ],
            tool_call_id="call_01_shell",
        ),
        Message(role="assistant", content="The existing breakdown is tied to persisted history."),
    ]

    breakdown = estimate_request_context_breakdown(
        system_prompt=_system_prompt(),
        tools=_tools(),
        history=history,
    )

    assert {"system", "rules", "skills", "tools", "conversation"} <= set(breakdown)
    assert sum(breakdown.values()) == pytest.approx(1.0)


def test_tool_only_input_is_not_counted_as_conversation() -> None:
    history = [
        Message(
            role="assistant",
            content=[],
            tool_calls=[
                _tool_call(
                    "call_00_shell",
                    "Shell",
                    '{"cmd":"uv run pytest tests/core/test_context.py","workdir":"/workspace"}',
                )
            ],
        ),
        Message(
            role="tool", content="36 tests passed in 0.17 seconds.", tool_call_id="call_00_shell"
        ),
        Message(
            role="tool",
            content=[
                TextPart(text="stdout: collected 36 items"),
                TextPart(text="stderr: one deprecation warning from a dependency"),
            ],
            tool_call_id="call_01_shell",
        ),
    ]

    breakdown = estimate_request_context_breakdown(
        system_prompt="",
        tools=_tools(),
        history=history,
    )

    assert set(breakdown) == {"tools"}
    assert breakdown["tools"] == pytest.approx(1.0)


def test_system_prompt_sections_are_counted_without_system_history() -> None:
    breakdown = estimate_request_context_breakdown(
        system_prompt=_system_prompt(),
        tools=[],
        history=[],
    )

    assert {"system", "rules", "skills"} <= set(breakdown)
    assert "conversation" not in breakdown
    assert "tools" not in breakdown
    assert sum(breakdown.values()) == pytest.approx(1.0)


def test_readfile_skill_md_is_categorized_as_skills() -> None:
    """Tool results from ReadFile on SKILL.md should be counted under 'skills' category."""
    skill_content = (
        "---\n"
        "name: skill-creator\n"
        "description: Guide for creating effective skills.\n"
        "---\n"
        "\n"
        "# Skill Creator\n"
        "\n"
        "This skill provides guidance for creating effective skills.\n"
    )

    history = [
        Message(role="user", content="How do I create a new skill?"),
        Message(
            role="assistant",
            content=[
                ThinkPart(
                    think="The user wants to create a skill. Let me load the skill-creator guide."
                ),
                TextPart(text="Let me read the skill-creator guide first:"),
            ],
            tool_calls=[
                _tool_call(
                    "call_00_skill",
                    "ReadFile",
                    '{"path":"/workspace/src/kimi_cli/skills/skill-creator/SKILL.md"}',
                ),
            ],
        ),
        Message(
            role="tool",
            content=skill_content,
            tool_call_id="call_00_skill",
        ),
    ]

    breakdown = estimate_request_context_breakdown(
        system_prompt="",
        tools=_tools(),
        history=history,
    )

    assert "skills" in breakdown
    assert breakdown["skills"] > 0
    assert sum(breakdown.values()) == pytest.approx(1.0)


def test_empty_request_breakdown_returns_empty_dict() -> None:
    assert estimate_request_context_breakdown(system_prompt="", tools=[], history=[]) == {}
