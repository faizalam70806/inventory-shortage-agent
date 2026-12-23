"""AI planner: Claude through the Messages API, with the tool loop written out.

The loop is here, and not in an agent framework, so that every step is logged.
"""
import json

from .agent import PlannerError
from .config import EFFORT, MAX_TOKENS, MAX_TOOL_ROUNDS, MODEL, TODAY
from .tools import ToolError

SYSTEM_PROMPT = f"""You help a purchasing team prevent stock shortages. You work on one item in one company at a time. Today is {TODAY}.

An order counts as incoming stock from the day it arrives. Orders that are overdue or have no due date are not counted, because nobody knows when they will arrive. A shortage means that projected stock falls below zero. Exactly zero is fine.

Find out why the item runs short, and whether one open order line can prevent it by arriving on another date. Test a date and quantity with what_if before you propose them. Then submit one proposal:
- submit_expedite, if one open order line can prevent the shortage on its own. Ask for the latest date that still works, so the vendor has the most time.
- submit_escalate, only if no open order line can prevent the shortage on its own. The planner then takes over.

Code checks the proposal and a person reviews it. Nothing is sent to the vendor automatically.

In the reason and the message, never write a figure, code or date yourself, not even in words. Write these placeholders and code fills them in:
{{company}}, {{item}}, {{on_hand}}, {{daily_usage}}, {{shortage_date}} (the first day stock is below zero)
Only for submit_expedite: {{vendor}}, {{po}}, {{line}}, {{quantity}}, {{needed_by}}, and {{current_due}} if the order has a due date. Quantities already include the unit.

The reason is for the reviewer: one or two short sentences on the cause and why this proposal helps. The message is for the vendor: short, polite plain text that uses {{po}}, {{item}}, {{quantity}} and {{needed_by}}, and asks for the earliest possible date if {{needed_by}} cannot be met. State only what the tools show."""

TEXT = {"type": "string"}
DATE = {"type": "string", "format": "date"}
LINE = {"type": "integer", "description": "Line number on the purchase order"}
QUANTITY = {"type": "string", "description": "Quantity without the unit, for example 12.5"}


def define_tool(name, description, **properties):
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {"type": "object", "properties": properties,
                         "required": list(properties), "additionalProperties": False},
    }


TOOL_DEFINITIONS = [
    define_tool("stock_projection",
                "Stock on hand, daily usage, the first day stock falls below zero and the lowest "
                "projected stock, for one item in one company.",
                company=TEXT, item=TEXT),
    define_tool("open_orders",
                "Open order lines for one item in one company. date_status is usable, overdue or "
                "missing. Only usable lines are counted in the stock projection.",
                company=TEXT, item=TEXT),
    define_tool("what_if",
                "Rerun the stock projection with this quantity of an open order line arriving on "
                "another date. The rest of the line keeps its current date. Changes nothing.",
                company=TEXT, po=TEXT, line=LINE, arrival_date=DATE, quantity=QUANTITY),
    define_tool("submit_expedite",
                "Propose to ask the vendor for a faster delivery of one open order line.",
                company=TEXT, po=TEXT, line=LINE, quantity=QUANTITY, needed_by=DATE,
                reason=TEXT, message=TEXT),
    define_tool("submit_escalate",
                "Hand the shortage to the planner, because no open order line can prevent it.",
                reason=TEXT),
]

SUBMIT_TOOLS = {"submit_expedite": "expedite", "submit_escalate": "escalate"}


class AiPlanner:
    mode = "ai"

    def __init__(self, client, model=MODEL):
        self.client = client
        self.model = model

    def propose(self, company, item, tools):
        """Start a new conversation for this item."""
        self.tools = tools
        self.rounds = self.input_tokens = self.output_tokens = 0
        self.messages = [{"role": "user", "content":
                          f"{item} in company {company} is projected to run short. "
                          "Investigate, then submit one proposal."}]
        return self.run_until_proposal()

    def fix(self, errors):
        """Answer the rejected proposal with the errors and let the AI try again."""
        self.add_tool_result(self.submit_call_id, "The checks refused this proposal:\n- "
                             + "\n- ".join(errors) + "\nSubmit a corrected one.", is_error=True)
        return self.run_until_proposal()

    def run_until_proposal(self):
        """The tool loop: ask, run the tool, send the result back, until a submit."""
        while self.rounds < MAX_TOOL_ROUNDS:
            response = self.ask_model()
            if response.stop_reason == "schema_enforcement_failed":
                continue  # the reply is unusable, so drop it and ask again
            if response.stop_reason not in ("tool_use", "end_turn"):
                raise PlannerError(f"The AI stopped early: {response.stop_reason}")

            self.messages.append({"role": "assistant", "content": response.content})
            call = next((block for block in response.content if block.type == "tool_use"), None)
            if call is None:
                self.messages.append({"role": "user", "content":
                                      "Submit your proposal with submit_expedite or "
                                      "submit_escalate."})
            elif call.name in SUBMIT_TOOLS:
                self.submit_call_id = call.id
                return {"action": SUBMIT_TOOLS[call.name], **call.input}
            else:
                self.run_tool(call)
        raise PlannerError(f"No accepted proposal after {MAX_TOOL_ROUNDS} tool rounds")

    def ask_model(self):
        """One request. At most one tool call per reply keeps the log easy to follow."""
        self.rounds += 1
        response = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            thinking={"type": "adaptive"},
            output_config={"effort": EFFORT},
            tools=TOOL_DEFINITIONS,
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=self.messages,
        )
        self.input_tokens += response.usage.input_tokens
        self.output_tokens += response.usage.output_tokens
        self.tools.log("ai_reply", {
            "round": self.rounds,
            "stop_reason": response.stop_reason,
            "text": " ".join(block.text for block in response.content if block.type == "text"),
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        })
        return response

    def run_tool(self, call):
        try:
            result = self.tools.call(call.name, call.input)
        except ToolError as error:
            self.add_tool_result(call.id, str(error), is_error=True)
        else:
            self.add_tool_result(call.id, json.dumps(result))

    def add_tool_result(self, call_id, content, is_error=False):
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": content,
             "is_error": is_error}]})
