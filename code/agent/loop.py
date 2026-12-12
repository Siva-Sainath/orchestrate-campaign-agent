"""One tool loop shared by the designs: call tools until the model submits."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from llm import Session

Run = Callable[[str, dict[str, Any]], str]


@dataclass(frozen=True)
class Kit:
    """The tools a model is offered and the code that answers them."""

    tools: list[dict[str, Any]]
    run: Run


def tool(name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": parameters,
        "strict": True,
    }


def until_submitted(session: Session, opening: str, kit: Kit) -> dict[str, Any]:
    """The arguments of the `submit` call. Every other call goes to run and is traced."""
    items: list[Any] = [{"role": "user", "content": opening}]
    for step in range(MAX_STEPS):
        forced: dict[str, Any] = {}
        if step == MAX_STEPS - 1:
            forced["tool_choice"] = {"type": "function", "name": "submit"}
        response = session.call(f"step{step}", items, tools=kit.tools, **forced)
        items += response.output
        calls = [o for o in response.output if o.type == "function_call"]
        if not calls:
            items.append({"role": "user", "content": "Call submit."})
        for call in calls:
            arguments: dict[str, Any] = json.loads(call.arguments)
            if call.name == "submit":
                return arguments
            output = kit.run(call.name, arguments)
            session.used_tool(call.name, call.arguments, output)
            items.append(
                {"type": "function_call_output", "call_id": call.call_id, "output": output}
            )
    raise RuntimeError("no submission within the step limit")


MAX_STEPS = 10
