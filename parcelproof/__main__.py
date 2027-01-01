"""CLI and replay entry points. Defaults require no network or external packages."""

import json
from argparse import ArgumentParser
from pathlib import Path

from .agent import STRATEGIES
from .bench import evaluate, save, trial
from .cases import by_id
from .dense import Dense
from .planner import LocalMLX, Rules
from .probes import probe
from .retrieval import Retrieval


def main():
    parser = ArgumentParser(prog="parcelproof")
    commands = parser.add_subparsers(dest="cmd", required=True)
    demo = commands.add_parser("demo", help="Inspect one synthetic trace")
    demo.add_argument("case", nargs="?", default="lost-reply.0")
    demo.add_argument("--strategy", choices=STRATEGIES, default="verify")
    bench = commands.add_parser("bench", help="Compare strategies on fresh databases")
    bench.add_argument("--out", type=Path, default=Path("var/run"))
    serve = commands.add_parser("serve", help="Run a loopback-only interactive tool sandbox")
    serve.add_argument("--port", type=int, default=8073)
    replay = commands.add_parser("replay", help="Open a standalone comparison from saved traces")
    replay.add_argument("path", type=Path, nargs="?", default=Path("results/rules"))
    replay.add_argument("--out", type=Path, default=Path("var/replay.html"))
    for child in (demo, bench, serve):
        child.add_argument(
            "--planner", choices=("rules", "mlx", "retrieval", "bge"), default="rules"
        )
        child.add_argument(
            "--model", type=Path, help="Trusted local MLX directory or BGE GGUF file"
        )
    for child in (demo, bench):
        child.add_argument("--budget", type=int, default=6, choices=range(1, 13))

    args = parser.parse_args()
    if args.cmd == "replay":
        from .viewer import render

        rows = [
            json.loads(line)
            for line in (args.path / "traces.jsonl").read_text(encoding="utf8").splitlines()
        ]
        title = json.loads((args.path / "summary.json").read_text(encoding="utf8"))["router"]
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(render(rows, title), encoding="utf8")
        print(args.out.resolve().as_uri())
        return
    if args.planner != "rules" and not args.model:
        parser.error("Use --model with a trusted local model directory")
    classes = {"mlx": LocalMLX, "retrieval": Retrieval, "bge": Dense}
    planner = Rules() if args.planner == "rules" else classes[args.planner](args.model)
    if args.cmd == "demo":
        print(
            json.dumps(
                trial(by_id(args.case), planner, args.strategy, args.budget),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.cmd == "serve":
        from .viewer import serve

        serve(planner, args.port)
    else:
        data = evaluate(
            planner,
            STRATEGIES if args.planner in ("mlx", "retrieval") else STRATEGIES[:3],
            args.budget,
        )
        data["language"] = probe(planner)
        if args.planner == "bge":
            from importlib.metadata import version

            data["model_info"] = {
                "runtime": version("llama-cpp-python"),
                "type": "embedding",
                "hidden_size": len(planner.bank[0][2]),
            }
        elif args.planner != "rules":
            from importlib.metadata import version

            data["model_info"] = {
                "runtime": version("mlx-lm"),
                "type": planner.model.args.model_type,
                "hidden_size": planner.model.args.hidden_size,
            }
        save(data, args.out)
        print("planner", planner.name, "correct/24 probes:", data["language"]["correct"])
        for name, group in data["groups"].items():
            row = group["all"]
            print(
                name,
                {
                    k: row[k]
                    for k in (
                        "passed",
                        "duplicate",
                        "false_green",
                        "mean_tools",
                        "unique_routes",
                        "utterances",
                    )
                },
            )


if __name__ == "__main__":
    main()
