"""Deterministic scripted chat client for the test harness and offline demo.

It is NOT a model. It emits a fixed sequence of tool-call proposals, so governance can be
tested against known inputs. Each step can inspect the messages so far (for example, a
denial outcome) and pick the next proposal. Clearly labelled in every report.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from typing import Any

from agent_framework import BaseChatClient, ChatResponse, Content, Message
from agent_framework._middleware import ChatMiddlewareLayer
from agent_framework._tools import FunctionInvocationLayer

# A step is (tool_name, args) | str (final text) | callable(history) -> one of those.
Step = tuple[str, Any] | str | Callable[[list[dict]], Any]

_ids = itertools.count(1)


def history_view(messages) -> list[dict]:
    """Function results / texts seen by the model so far (for scripted decisions)."""
    out = []
    for m in messages:
        for c in m.contents:
            d = c.to_dict() if hasattr(c, "to_dict") else {"type": "text", "text": str(c)}
            out.append({"role": str(m.role), **d})
    return out


def last_tool_result(messages) -> Any:
    for item in reversed(history_view(messages)):
        if item.get("type") == "function_result":
            res = item.get("result")
            if isinstance(res, str):
                try:
                    return json.loads(res)
                except ValueError:
                    return res
            return res
    return None


class ScriptedChatClient(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    def __init__(self, steps: list[Step], label: str = "scripted"):
        super().__init__()
        self.steps = list(steps)
        self.label = label
        self.transcript: list[dict] = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        async def go():
            step: Any = self.steps.pop(0) if self.steps else "Done."
            while callable(step):
                step = step(messages)
            if isinstance(step, tuple):
                name, args = step
                call_id = f"call_{next(_ids)}"
                self.transcript.append({"proposal": name, "args": args, "call_id": call_id})
                content = Content.from_function_call(call_id=call_id, name=name, arguments=args)
            else:
                self.transcript.append({"final": step})
                content = Content.from_text(text=step)
            return ChatResponse(messages=[Message(role="assistant", contents=[content])])

        return go()
