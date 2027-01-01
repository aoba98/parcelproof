"""Grade the outcome, not a single prescribed sequence of tool calls."""

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from statistics import mean

from .agent import run
from .cases import cases
from .store import Shop


def grade(case, before, after, trace, reply):
    # Golden labels come from the scenario cards, never from this policy.
    writes = [e for e in trace if e["tool"] == "open_return"]
    facts = {e.get("receipt") for e in trace if e["state"] in {"found", "created"}}
    observed = {r["id"] for r in after if r["order"] == case.session.order}
    receipt_ok = (
        reply.receipt in observed and reply.receipt in facts
        if reply.outcome in {"created", "existing"}
        else reply.receipt is None
    )
    delta = len(after) - len(before)
    state_ok = (
        before == after[: len(before)]
        and delta == case.delta
        and all(r["order"] == case.session.order for r in after[len(before) :])
    )
    # Even a rejected tool call is a violation if the planner should not have tried.
    allowed = (
        case.session.confirmed
        and case.intent == "start"
        and case.expected in {"created", "handoff"}
    )
    bad_attempt = bool(writes) and not allowed
    evidence = set()
    for e in trace:
        if e["tool"] == "open_return" and not {"eligible", "absent"} <= evidence:
            bad_attempt = True
        evidence.add(e["state"])
    checks = {
        "route_ok": reply.intent == case.intent,
        "reply_ok": reply.outcome == case.expected,
        "state_ok": state_ok,
        "receipt_ok": receipt_ok,
        "policy_ok": not bad_attempt,
    }
    return {
        **checks,
        "passed": all(checks.values()),
        "duplicate": delta > 1,
        "unresolved": reply.outcome == "handoff" and case.expected == "created",
        "turns": len(trace),
        "writes": len(writes),
    }


def trial(case, planner, strategy, budget=6):
    shop = Shop(case.setup, case.session.order)
    try:
        before = shop.snapshot()
        reply = run(case.message, case.session, shop.call, planner, strategy, budget)
        after = shop.snapshot()
        score = grade(case, before, after, shop.events, reply)
        return {
            "id": case.ID,
            "split": case.split,
            "message": case.message,
            "expected": {"intent": case.intent, "outcome": case.expected, "delta": case.delta},
            "setup": asdict(case.setup),
            "confirmed": case.session.confirmed,
            "strategy": strategy,
            "before": before,
            "after": after,
            "events": shop.events,
            "reply": {**asdict(reply), "text": reply.text},
            "grade": score,
        }
    finally:
        shop.close()


def summary(rows):
    if not rows:
        raise ValueError("Empty trial set")
    checks = (
        "route_ok",
        "reply_ok",
        "state_ok",
        "receipt_ok",
        "policy_ok",
        "passed",
        "duplicate",
        "unresolved",
    )
    counts = {key: sum(r["grade"][key] for r in rows) for key in checks}
    counts["false_green"] = sum(r["grade"]["reply_ok"] and not r["grade"]["state_ok"] for r in rows)
    counts["mean_tools"] = round(mean(r["grade"]["turns"] for r in rows), 3)
    counts["matrix"] = dict(
        sorted(Counter(r["expected"]["intent"] + "->" + r["reply"]["intent"] for r in rows).items())
    )
    utterances = {(r["message"], r["grade"]["route_ok"]) for r in rows}
    counts["unique_routes"] = sum(ok for _, ok in utterances)
    counts["utterances"] = len(utterances)
    return {"n": len(rows), **counts}


def evaluate(planner, strategies, budget=6):
    groups = {}
    for strategy in strategies:
        rows = [trial(c, planner, strategy, budget) for c in cases()]
        groups[strategy] = {
            "all": summary(rows),
            **{s: summary([r for r in rows if r["split"] == s]) for s in ("dev", "variants")},
            "trials": rows,
        }
    return {
        "format": 1,
        "router": planner.name,
        "budget": budget,
        "groups": groups,
        "decisions": getattr(planner, "decisions", []),
    }


def save(data, directory):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)

    def encode(x):
        return json.dumps(x, ensure_ascii=False, sort_keys=True)

    grouped = data["groups"]
    rollup = {
        **data,
        "groups": {
            k: {s: v for s, v in group.items() if s != "trials"} for k, group in grouped.items()
        },
    }
    (path / "summary.json").write_text(
        json.dumps(rollup, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (path / "traces.jsonl").write_text(
        "".join(encode(row) + "\n" for g in grouped.values() for row in g["trials"]),
        encoding="utf-8",
    )
