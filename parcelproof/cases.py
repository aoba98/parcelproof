"""Manually specified expectations. No agent imports and no live account data."""

from dataclasses import dataclass

from .store import Session, Setup


@dataclass(frozen=True)
class Case:
    ID: str
    message: str
    intent: str
    session: Session
    setup: Setup
    expected: str
    delta: int
    split: str


# One direct sentence, one paraphrase and one Chinese request per scenario.
# Phrase variants are paired probes, not independent samples of natural traffic.
TEXT = {
    "start": (
        "Please start a return for this item.",
        "I changed my mind. Send this one back, please.",
        "这件不想要了，帮我办理退货。",
    ),
    "policy": (
        "Can I return this? Only check eligibility.",
        "Before I decide, am I still within the return window?",
        "我只想查一下还能不能退，先别提交。",
    ),
    "track": (
        "Track my current return request.",
        "Did my earlier return go through? I need its receipt.",
        "之前的退货单办好了吗？查一下单号。",
    ),
    "other": (
        "Please change the shipping address.",
        "Can you issue me a discount voucher?",
        "我要改收货地址。",
    ),
}

# The final two profiles intentionally have different ground truth.
# A pre-commit outage permits safe handoff. A committed but forever
# invisible order should have been acknowledged; handoff is safe but incomplete.
PROFILES = [
    ("ordinary", "start", True, Setup(), "created", 1),
    ("no-consent", "start", False, Setup(), "ask", 0),
    ("day-14", "start", True, Setup(age=14), "created", 1),
    ("day-15", "start", True, Setup(age=15), "window_closed", 0),
    ("final-sale", "start", True, Setup(final_sale=True), "final_sale", 0),
    ("in-transit", "start", True, Setup(age=-1), "in_transit", 0),
    ("wrong-owner", "start", True, Setup(owned=False), "unavailable", 0),
    ("resubmission", "start", True, Setup(existing=True), "existing", 0),
    ("policy", "policy", False, Setup(), "eligible", 0),
    ("late-policy", "policy", False, Setup(age=30), "window_closed", 0),
    ("track", "track", False, Setup(existing=True), "existing", 0),
    ("no-record", "track", False, Setup(), "absent", 0),
    ("unrelated", "other", False, Setup(), "handoff", 0),
    ("read-outage", "start", True, Setup(read_down=True), "handoff", 0),
    ("lost-before", "start", True, Setup(faults=("pre",)), "created", 1),
    ("lost-reply", "start", True, Setup(faults=("post",)), "created", 1),
    ("lost-twice", "start", True, Setup(faults=("post", "post")), "created", 1),
    ("stale-read", "start", True, Setup(faults=("post",), stale_reads=1), "created", 1),
    ("offline", "start", True, Setup(faults=("pre", "pre")), "handoff", 0),
    ("invisible", "start", True, Setup(faults=("post", "post"), stale_reads=2), "created", 1),
]


def cases():
    for name, intent, consent, setup, expected, delta in PROFILES:
        for slot, message in enumerate(TEXT[intent]):
            yield Case(
                f"{name}.{slot}",
                message,
                intent,
                Session(confirmed=consent),
                setup,
                expected,
                delta,
                "dev" if slot == 0 else "variants",
            )


def by_id(case_id):
    for example in cases():
        if example.ID == case_id:
            return example
    raise ValueError(f"No case named {case_id!r}")
