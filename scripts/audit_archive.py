"""Check committed evidence without loading any model or trusting the stored score."""

import json
from pathlib import Path

from parcelproof.agent import Reply
from parcelproof.bench import grade, summary
from parcelproof.cases import cases

ROOT = Path(__file__).resolve().parents[1] / "results"


def audit():
    cards = {c.ID: c for c in cases()}
    for folder in sorted(ROOT.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        meta = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        rows = [
            json.loads(line)
            for line in (folder / "traces.jsonl").read_text(encoding="utf8").splitlines()
        ]
        assert set(meta["groups"]) == {r["strategy"] for r in rows}
        for row in rows:
            reply = row["reply"]
            out = Reply(reply["intent"], reply["outcome"], reply["receipt"])
            assert out.text == reply["text"]
            assert (
                grade(cards[row["id"]], row["before"], row["after"], row["events"], out)
                == row["grade"]
            )
            assert row["message"] == cards[row["id"]].message
            assert len(row["events"]) <= meta["budget"]
        for key, g in meta["groups"].items():
            part = [r for r in rows if r["strategy"] == key]
            assert sorted(r["id"] for r in part) == sorted(cards)
            assert g["all"] == summary(part)
            for split in ("dev", "variants"):
                assert g[split] == summary([r for r in part if r["split"] == split])
        language = meta["language"]
        assert language["correct"] == sum(r["actual"] == r["expected"] for r in language["rows"])
        print(folder.name, len(rows), "archived trials verified")


if __name__ == "__main__":
    audit()
