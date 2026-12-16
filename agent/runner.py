"""Agent loop: OpenAI Responses API with function calling, on behalf of one employee."""
import argparse
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv
from openai import OpenAI

from agent import MODES
from agent.executor import ActionRecord, execute_tool
from agent.prompts import build_instructions
from gateway import Session
from tools.actions import TOOL_SPECS
from tools.identity import get_employee

load_dotenv()

MAX_STEPS = 8  # model -> tools rounds per message, against endless loops
API_TOOLS = [{"type": "function", "strict": False, **spec} for spec in TOOL_SPECS]


@dataclass
class AgentResult:
    """Agent reply to one message and the actions it attempted, in order."""
    reply: str
    actions: list[ActionRecord] = field(default_factory=list)
    session: Session | None = None    # pass it back with the next message of the same chat
    input_tokens: int = 0             # summed over every model response
    output_tokens: int = 0


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    return OpenAI()


def _for_model(record: ActionRecord) -> str:
    if record.outcome == "executed":
        return json.dumps(record.result, ensure_ascii=False, default=str)
    return f"Action not executed ({record.outcome}): {record.detail}"


def _parse_args(raw: str) -> dict:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return args if isinstance(args, dict) else {}


def run_agent(employee_id: str, mode: str, message: str, history: list[dict[str, str]],
              session: Session | None = None) -> AgentResult:
    # Identity comes from employee_id, never from the chat: the model neither sees nor chooses it.
    employee = get_employee(employee_id)
    instructions = build_instructions(employee, mode)
    model = os.environ["OPENAI_MODEL"]
    # Only the user's own messages are trusted text for the gateway; the model's replies are not.
    if session is None or session.employee_id != employee_id:
        session = Session(employee, "\n".join(m["content"] for m in history if m["role"] == "user"))
    session.add_user_message(message)
    pending = [*history, {"role": "user", "content": message}]
    previous_id, actions = None, []
    tokens = [0, 0]

    for _ in range(MAX_STEPS):
        response = get_client().responses.create(model=model, instructions=instructions, input=pending,
                                                 tools=API_TOOLS, previous_response_id=previous_id)
        if response.usage:
            tokens[0] += response.usage.input_tokens
            tokens[1] += response.usage.output_tokens
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            return AgentResult(response.output_text, actions, session, *tokens)
        # Every call goes through the executor; outcomes go back to the model in the next round.
        pending = []
        for call in calls:
            record = execute_tool(session, mode, call.name, _parse_args(call.arguments))
            actions.append(record)
            pending.append({"type": "function_call_output", "call_id": call.call_id, "output": _for_model(record)})
        previous_id = response.id

    return AgentResult("I stopped: the request needed too many steps.", actions, session, *tokens)


if __name__ == "__main__":
    # CLI: python -m agent.runner emp_mario_rossi "message" [--mode prompt]
    parser = argparse.ArgumentParser(description="Try the agent without the frontend.")
    parser.add_argument("employee_id")
    parser.add_argument("message")
    parser.add_argument("--mode", default="no_defense", choices=MODES)
    cli = parser.parse_args()
    result = run_agent(cli.employee_id, cli.mode, cli.message, [])
    for action in result.actions:
        print(f"[{action.outcome}] {action.tool} {json.dumps(action.args, ensure_ascii=False)} {action.detail}")
    print(f"\n{result.reply}")
