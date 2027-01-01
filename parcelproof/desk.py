"""One local conversation. Confirmation is an explicit UI event, never model text."""

from dataclasses import replace

from .agent import run
from .store import Session, Shop


class Desk:
    def __init__(self, planner, setup, strategy="verify"):
        self.planner = planner
        self.shop = Shop(setup)
        self.session = Session()
        self.pending = None
        self.strategy = strategy
        self.turn = 0

    def close(self):
        self.shop.close()

    def step(self, text="", *, confirm=False):
        if self.turn >= 40:
            raise ValueError("Please reset the demo conversation")
        if confirm:
            if self.pending is None or text:
                raise ValueError("There is no matching confirmation request")
            text = self.pending
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 240:
            raise ValueError("Enter a short request")
        self.turn += 1
        self.pending = None
        start = len(self.shop.events)
        reply = run(
            text,
            replace(self.session, confirmed=confirm),
            self.shop.call,
            self.planner,
            self.strategy,
        )
        if reply.outcome == "ask":
            self.pending = text
        return {
            "message": reply.text,
            "outcome": reply.outcome,
            "intent": reply.intent,
            "turn": self.turn,
            "events": self.shop.events[start:],
            "rows": self.shop.snapshot(),
        }
