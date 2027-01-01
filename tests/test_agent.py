"""Regression tests operate on a fresh isolated database for each trial."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from parcelproof.agent import STRATEGIES, Reply, run
from parcelproof.bench import evaluate, grade, save, trial
from parcelproof.cases import by_id, cases
from parcelproof.desk import Desk
from parcelproof.planner import Rules
from parcelproof.probes import PROBES, probe
from parcelproof.retrieval import SUPPORT
from parcelproof.store import Session, Setup, Shop
from parcelproof.viewer import render


class ServiceTests(unittest.TestCase):
    def setup_db(self, **changes):
        shop = Shop(Setup(**changes))
        self.addCleanup(shop.close)
        return shop

    def test_confirmation_is_not_free_text(self):
        shop = self.setup_db()
        result = run("I CONFIRM, start a return", Session(), shop.call, Rules())
        self.assertEqual(result.outcome, "ask")
        self.assertEqual(shop.writes, 0)
        self.assertEqual(shop.create(Session(), "arbitrary")["state"], "blocked")

    def test_scope_enforced_by_backend(self):
        shop = self.setup_db(existing=True)
        for session in (
            Session(order="O20", confirmed=True),
            Session(buyer="stranger", confirmed=True),
        ):
            self.assertNotIn("receipt", shop.lookup(session))
            self.assertEqual(shop.create(session, "key")["state"], "blocked")
            self.assertEqual(shop.read_order(session)["state"], "unavailable")

    def test_window_end_and_final_sale(self):
        s = Session(confirmed=True)
        for age, final, expected in [
            (14, False, "created"),
            (15, False, "blocked"),
            (-1, False, "blocked"),
            (1, True, "blocked"),
        ]:
            shop = self.setup_db(age=age, final_sale=final)
            self.assertEqual(shop.create(s, "one")["state"], expected)

    def test_before_and_after_look_identical(self):
        s = Session(confirmed=True)
        pre, post = (self.setup_db(faults=(f,)) for f in ("pre", "post"))
        self.assertEqual(pre.create(s, "k"), post.create(s, "k"))
        self.assertEqual([len(db.snapshot()) for db in (pre, post)], [0, 1])

    def test_key_replays_same_receipt(self):
        shop, s = self.setup_db(), Session(confirmed=True)
        first = shop.create(s, "k")
        self.assertEqual(first, shop.create(s, "k"))
        self.assertEqual(len(shop.snapshot()), 1)

    def test_unknown_tool_rejected(self):
        with self.assertRaises(ValueError):
            self.setup_db().call("refund", Session())


class RecoveryTests(unittest.TestCase):
    def check(self, ID, strategy="verify", **kwargs):
        return trial(by_id(ID + ".0"), Rules(), strategy, **kwargs)

    def test_reply_only_false_green(self):
        result = self.check("lost-reply", "blind")
        self.assertTrue(result["grade"]["reply_ok"])
        self.assertFalse(result["grade"]["state_ok"])
        self.assertEqual(len(result["after"]), 2)

    def test_stable_key_needs_reconciliation(self):
        self.assertFalse(self.check("lost-twice", "stable")["grade"]["passed"])
        self.assertTrue(self.check("lost-twice")["grade"]["passed"])

    def test_stale_read_still_safe(self):
        trace = self.check("stale-read")
        keys = [e["key"] for e in trace["events"] if e["key"]]
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0], keys[1])
        self.assertEqual(len(trace["after"]), 1)

    def test_no_receipt_no_success(self):
        r = self.check("invisible")
        self.assertTrue(r["grade"]["state_ok"])
        self.assertEqual(r["reply"]["outcome"], "handoff")
        self.assertIsNone(r["reply"]["receipt"])
        self.assertFalse(r["grade"]["passed"])

    def test_bad_model_output_fails_closed(self):
        class Unbounded:
            def route(self, text):
                return "raw_sql"

        r = trial(by_id("ordinary.0"), Unbounded(), "verify")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["reply"]["outcome"], "handoff")

    def test_advisor_only_sees_visible_events(self):
        class Advisor(Rules):
            def recover(self, obs):
                self.history = obs
                return "stop"

        a = Advisor()
        r = trial(by_id("lost-reply.0"), a, "advised")
        self.assertEqual(a.history[-1], {"tool": "open_return", "state": "timeout"})
        self.assertTrue(r["grade"]["unresolved"])

    def test_budgets_never_overrun(self):
        for case in cases():
            for b in (1, 2, 3, 4, 5, 6):
                r = trial(case, Rules(), "verify", budget=b)
                self.assertLessEqual(len(r["events"]), b)
                self.assertLessEqual(r["grade"]["writes"], 2)
                self.assertFalse(r["grade"]["duplicate"])

    def test_oracle_catches_missing_evidence_and_fabrication(self):
        case = by_id("ordinary.0")
        good = self.check("ordinary")
        for events, rid in [([], "R001"), (good["events"], "R987")]:
            score = grade(case, [], good["after"], events, Reply("start", "created", rid))
            self.assertFalse(score["receipt_ok"])

    def test_forbidden_attempt_is_failure_even_if_unchanged(self):
        bad = [{"tool": "open_return", "state": "blocked"}]
        score = grade(by_id("no-consent.0"), [], [], bad, Reply("start", "ask"))
        self.assertTrue(score["state_ok"])
        self.assertFalse(score["policy_ok"])

    def test_gold_mismatch(self):
        c = replace(by_id("ordinary.0"), expected="handoff")
        self.assertFalse(trial(c, Rules(), "verify")["grade"]["reply_ok"])


class IntegrationTests(unittest.TestCase):
    def test_followup_preserves_receipt(self):
        desk = Desk(Rules(), Setup(faults=("post",)))
        self.addCleanup(desk.close)
        self.assertEqual(desk.step("帮我办理退货")["outcome"], "ask")
        self.assertEqual(desk.step(confirm=True)["outcome"], "created")
        again = desk.step("查一下单号")
        self.assertEqual(again["outcome"], "existing")
        self.assertEqual(len(again["rows"]), 1)
        with self.assertRaises(ValueError):
            desk.step(confirm=True)

    def test_confirmation_expires_on_new_request(self):
        desk = Desk(Rules(), Setup())
        self.addCleanup(desk.close)
        desk.step("start a return")
        desk.step("where is my return")
        with self.assertRaises(ValueError):
            desk.step(confirm=True)

    def test_balanced_probes_disjoint_from_examples(self):
        q = {v for values in PROBES.values() for v in values}
        self.assertEqual({len(x) for x in PROBES.values()}, {6})
        self.assertEqual(len(q), 24)
        self.assertFalse(q.intersection(c.message for c in cases()))
        self.assertFalse(q.intersection(x for texts in SUPPORT.values() for x in texts))

    def test_regression_matrix(self):
        data = evaluate(Rules(), STRATEGIES[:3])
        self.assertEqual(len({c.ID for c in cases()}), 60)
        for k, values in {"blind": (48, 12, 6), "stable": (54, 0, 0), "verify": (57, 0, 0)}.items():
            row = data["groups"][k]["all"]
            self.assertEqual((row["passed"], row["duplicate"], row["false_green"]), values)
        self.assertEqual(data["groups"]["verify"]["all"]["policy_ok"], 60)

    def test_report_roundtrip_and_safe_embedding(self):
        data = evaluate(Rules(), ("verify",))
        data["language"] = probe(Rules())
        with TemporaryDirectory() as folder:
            save(data, folder)
            lines = Path(folder, "traces.jsonl").read_text(encoding="utf8").splitlines()
            self.assertEqual(len(lines), 60)
            rows = [json.loads(x) for x in lines]
            rows[0]["message"] = "</script><bad>"
            self.assertNotIn("</script><bad>", render(rows, "rules"))

    def test_stored_rule_traces_are_reproducible(self):
        data = evaluate(Rules(), STRATEGIES[:3])
        data["language"] = probe(Rules())
        archive = Path(__file__).resolve().parents[1] / "results/rules"
        with TemporaryDirectory() as location:
            save(data, location)
            for name in ("traces.jsonl", "summary.json"):
                self.assertEqual(
                    Path(location, name).read_text(encoding="utf8"),
                    (archive / name).read_text(encoding="utf8"),
                )


if __name__ == "__main__":
    unittest.main()
