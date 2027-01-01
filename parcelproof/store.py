"""The service boundary. An HTTP timeout tells the caller nothing about COMMIT."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    order: str = "O17"
    buyer: str = "guest"
    confirmed: bool = False  # Trusted UI event, never a substring of the message.


@dataclass(frozen=True)
class Setup:
    age: int = 4  # negative = in transit
    final_sale: bool = False
    owned: bool = True
    existing: bool = False
    faults: tuple[str, ...] = ()  # pre = before commit, post = after commit
    stale_reads: int = 0
    read_down: bool = False


class Shop:
    """An isolated in-memory service. Each key commits at most one row.

    A merchant may accept multiple RMAs on an order; this demo session concerns
    one item. Multiple keys for the same item are deliberately NOT deduplicated.
    """

    def __init__(self, setup: Setup, order: str = "O17"):
        db = self.db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE orders(id TEXT PRIMARY KEY, buyer TEXT, age INTEGER, final INTEGER);
            CREATE TABLE receipts(id INTEGER PRIMARY KEY, order_id TEXT, op_key TEXT UNIQUE);
        """)
        db.execute(
            "INSERT INTO orders VALUES(?,?,?,?)",
            (order, "guest" if setup.owned else "other", setup.age, setup.final_sale),
        )
        if setup.existing:
            db.execute("INSERT INTO receipts(order_id,op_key) VALUES(?,?)", (order, "prior"))
        db.commit()
        self.faults = iter(setup.faults)
        self.stale = setup.stale_reads
        self.read_down = setup.read_down
        self.writes = 0
        self.events = []

    def close(self):
        self.db.close()

    def _order(self, s):
        return self.db.execute(
            "SELECT age,final FROM orders WHERE id=? AND buyer=?", (s.order, s.buyer)
        ).fetchone()

    def read_order(self, s):
        row = self._order(s)
        if row is None:
            return {"state": "unavailable"}
        age, final = row
        reason = (
            "final_sale"
            if final
            else "in_transit"
            if age < 0
            else "window_closed"
            if age > 14
            else "eligible"
        )
        return {"state": reason}

    def lookup(self, s):
        if self._order(s) is None or self.read_down:
            return {"state": "unavailable"}
        if self.writes and self.stale:
            self.stale -= 1
            return {"state": "absent"}
        row = self.db.execute(
            "SELECT id FROM receipts WHERE order_id=? ORDER BY id LIMIT 1", (s.order,)
        ).fetchone()
        return {"state": "found", "receipt": f"R{row[0]:03}"} if row else {"state": "absent"}

    def create(self, s, key):
        if not s.confirmed or self.read_order(s)["state"] != "eligible":
            return {"state": "blocked"}
        fault = next(self.faults, "ok")
        self.writes += 1
        if fault == "pre":
            return {"state": "timeout"}
        with self.db:
            self.db.execute(
                "INSERT INTO receipts(order_id,op_key) VALUES(?,?) ON CONFLICT(op_key) DO NOTHING",
                (s.order, key),
            )
            row = self.db.execute(
                "SELECT id FROM receipts WHERE op_key=? AND order_id=?", (key, s.order)
            ).fetchone()
            if row is None:
                return {"state": "conflict"}
        # Even a deduplicated retry can lose its acknowledgement.
        if fault == "post":
            return {"state": "timeout"}
        return {"state": "created", "receipt": f"R{row[0]:03}"}

    def call(self, tool, session, key=None):
        if tool == "read_order":
            observation = self.read_order(session)
        elif tool == "find_return":
            observation = self.lookup(session)
        elif tool == "open_return":
            if not isinstance(key, str) or not key:
                raise ValueError("A write requires an operation key")
            observation = self.create(session, key)
        else:
            raise ValueError("Unknown tool")
        self.events.append({"tool": tool, "key": key, **observation})
        return observation

    def snapshot(self):
        """Evaluator only. No planner is given this function or the fault plan."""
        return [
            {"id": f"R{n:03}", "order": o, "key": k}
            for n, o, k in self.db.execute("SELECT * FROM receipts ORDER BY id")
        ]
