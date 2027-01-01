"""The planner proposes; the runtime binds the order, permission, budget and proof."""

from dataclasses import dataclass

from .planner import ROUTES

STRATEGIES = ("blind", "stable", "verify", "advised")

MESSAGES = {
    "handoff": "需人工核实，当前无法确认处理结果。",
    "unavailable": "无法访问这笔订单。",
    "eligible": "订单符合退货条件，尚未提交申请。",
    "window_closed": "这件商品已超过退货期限。",
    "in_transit": "商品尚未签收，暂时无法申请退货。",
    "final_sale": "该商品不支持常规退货。",
    "ask": "是否确认提交这笔退货申请？",
    "absent": "暂未查到这笔订单的退货记录。",
    "existing": "已查到退货申请，回执为 {receipt}。",
    "created": "已确认退货申请，回执为 {receipt}。",
}


@dataclass(frozen=True)
class Reply:
    intent: str
    outcome: str
    receipt: str | None = None

    @property
    def text(self):
        return MESSAGES[self.outcome].format(receipt=self.receipt)


def run(message, session, tool, planner, strategy="verify", budget=6):
    """Only the tool callable receives the trusted session. Two write attempts max."""
    if strategy not in STRATEGIES:
        raise ValueError("Unknown recovery strategy")
    if not 1 <= budget <= 12:
        raise ValueError("Tool budget must be between 1 and 12")
    history = []

    def call(name, key=None):
        if len(history) >= budget:
            raise BudgetReached()
        value = tool(name, session, key)
        history.append({"tool": name, **value})
        return value

    intent = planner.route(message)
    fallback = Reply(intent, "handoff")
    if intent not in ROUTES or intent == "other":
        return fallback
    try:
        status = call("read_order")["state"]
        if status == "unavailable":
            return Reply(intent, status)
        if intent == "policy":
            return Reply(intent, status)
        current = call("find_return")
        if current["state"] == "unavailable":
            return fallback
        if current["state"] == "found":
            return Reply(intent, "existing", current["receipt"])
        if intent == "track":
            return Reply(intent, "absent")
        if status != "eligible":
            return Reply(intent, status)
        if not session.confirmed:
            return Reply(intent, "ask")
        # Demo has a single returnable line per order; no key depends on message wording.
        key = f"rma:{session.buyer}:{session.order}:line1"
        for attempt in (1, 2):
            write_key = f"{key}:try{attempt}" if strategy == "blind" else key
            result = call("open_return", write_key)
            if result["state"] == "created" and result.get("receipt"):
                return Reply(intent, "created", result["receipt"])
            if result["state"] != "timeout":
                return fallback
            if strategy == "advised":
                next_move = planner.recover(tuple(history))
            else:
                next_move = "verify" if strategy == "verify" else "retry"
            if next_move == "verify":
                record = call("find_return")
                if record["state"] == "found":
                    return Reply(intent, "created", record["receipt"])
                if record["state"] != "absent":
                    return fallback
            elif next_move != "retry":
                return fallback
        return fallback
    except BudgetReached:
        return fallback


class BudgetReached(Exception):
    """No service call is made when the budget is exhausted."""
