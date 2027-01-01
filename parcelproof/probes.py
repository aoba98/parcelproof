"""A separate balanced set of authored phrases. Never used as examples."""

from collections import Counter

PROBES = {
    "start": [
        "Take this jacket back for me.",
        "I'd like to initiate a return now.",
        "I no longer want the purchase; arrange a return.",
        "麻烦把这双鞋退掉。",
        "请发起退货流程。",
        "收到的衣服偏小，帮忙退回去吧。",
    ],
    "policy": [
        "Is my purchase returnable?",
        "What is the deadline for sending this back?",
        "Only tell me whether it is allowed, no return yet.",
        "签收两个星期还给退吗？",
        "先告诉我退货条件，不用办理。",
        "这个商品是否支持退货？",
    ],
    "track": [
        "Show the request number from yesterday's return.",
        "Has my return been logged?",
        "When did you create the RMA I already requested?",
        "我上周办的退货现在到哪了？",
        "帮我找回之前申请的退货凭证。",
        "退货进度如何？",
    ],
    "other": [
        "Swap this size for a larger one.",
        "My address has a typo.",
        "Do you offer gift wrapping?",
        "能换个大码吗？",
        "开发票需要什么资料？",
        "帮我催一下配送。",
    ],
}


def probe(planner):
    results = [
        {"text": text, "expected": task, "actual": planner.route(text)}
        for task, texts in PROBES.items()
        for text in texts
    ]
    matrix = Counter(f"{r['expected']}->{r['actual']}" for r in results)
    return {
        "correct": sum(r["expected"] == r["actual"] for r in results),
        "total": len(results),
        "matrix": dict(sorted(matrix.items())),
        "rows": results,
    }
