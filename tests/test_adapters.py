"""Adapter conversions and parsing, with fake SDK objects (no network)."""

import json
from types import SimpleNamespace as NS

from approver.adapters.anthropic_adapter import AnthropicProvider
from approver.adapters.openai_adapter import OpenAIProvider
from approver.tools import TOOL_SPECS

HISTORY = [
    {"role": "user", "content": "hi"},
    {"role": "assistant", "text": "checking", "raw": None,
     "tool_calls": [{"id": "t1", "name": "get_employee", "arguments": {"employee_id": "E1"}},
                    {"id": "t2", "name": "get_fx_rate", "arguments": {"currency": "EUR"}}]},
    {"role": "tool", "tool_call_id": "t1", "name": "get_employee", "content": "{}", "is_error": False},
    {"role": "tool", "tool_call_id": "t2", "name": "get_fx_rate", "content": "{}", "is_error": True},
]


class _Block(NS):
    def model_dump(self, **_):
        return {k: v for k, v in vars(self).items()}


def test_anthropic_groups_tool_results_in_one_user_message():
    msgs = AnthropicProvider.convert_messages(HISTORY)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    results = msgs[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"] and results[1]["is_error"] is True


def test_anthropic_replays_raw_content_unchanged():
    raw = [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": "x"}]
    msgs = AnthropicProvider.convert_messages([{"role": "user", "content": "q"},
                                               {"role": "assistant", "text": "x", "tool_calls": [], "raw": raw}])
    assert msgs[1]["content"] is raw


def test_anthropic_parse_and_request_shape():
    resp = NS(content=[_Block(type="thinking", thinking="", signature="s"), _Block(type="text", text="ok"),
                       _Block(type="tool_use", id="tu1", name="get_employee", input={"employee_id": "E1"})],
              usage=NS(input_tokens=11, output_tokens=7), stop_reason="tool_use", model="claude-opus-5-5")
    seen = {}

    def create(**kw):
        seen.update(kw)
        return resp

    p = AnthropicProvider(client=NS(beta=NS(messages=NS(create=create))))
    turn = p.complete("sys", HISTORY[:1], TOOL_SPECS)
    assert turn.tool_calls[0].arguments == {"employee_id": "E1"} and turn.usage.input_tokens == 11
    assert turn.raw[0]["type"] == "thinking"  # preserved for the next request
    assert seen["model"] == "claude-opus-5-5" and seen["tool_choice"] == {"type": "auto"}
    assert all(t["strict"] for t in seen["tools"]) and seen["fallbacks"] == "default"
    assert seen["output_config"] == {"effort": "medium"}


def test_openai_conversion_and_parse():
    msgs = OpenAIProvider.convert_messages("sys", HISTORY)
    assert msgs[0] == {"role": "system", "content": "sys"}
    assert json.loads(msgs[2]["tool_calls"][0]["function"]["arguments"]) == {"employee_id": "E1"}
    assert [m["role"] for m in msgs[3:]] == ["tool", "tool"]
    tools = OpenAIProvider.convert_tools(TOOL_SPECS)
    assert tools[0]["function"]["strict"] is True

    call = NS(id="c1", function=NS(name="get_employee", arguments='{"employee_id": "E1"}'))
    bad = NS(id="c2", function=NS(name="get_employee", arguments="{not json"))
    resp = NS(choices=[NS(message=NS(content=None, tool_calls=[call, bad]), finish_reason="tool_calls")],
              usage=NS(prompt_tokens=5, completion_tokens=3), model="gpt-x")
    turn = OpenAIProvider.parse(resp, 1.0, "gpt-x")
    assert turn.tool_calls[0].arguments == {"employee_id": "E1"}
    assert "_unparseable" in turn.tool_calls[1].arguments  # rejected later by tool validation
