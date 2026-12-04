"""Run the eval suite.

    uv run python run.py --policy rules --split dev
    uv run python run.py --model claude-haiku-5-5 --split dev
    uv run python run.py --model claude-sonnet-5-5 --split test --repeats 3

Model runs call the Anthropic API and cost money. They need ANTHROPIC_API_KEY
in the environment. Baseline runs (--policy) are free and need nothing.

The test split is held out: run it only for a number you intend to publish,
and say so if you ran it more than once.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path

import agent
import baselines
import world

RESULTS = Path(__file__).resolve().parent / "results"


def summarize(rows: list[dict]) -> dict:
    scored = [r for r in rows if not r["error"]]
    planted = [r for r in scored if r["planted"]]
    by_family: dict[str, list[dict]] = {}
    for r in scored:
        by_family.setdefault(r["family"], []).append(r)
    seconds = sorted(r["seconds"] for r in scored) or [0]
    return {
        "runs": len(rows),
        "errors_not_scored": len(rows) - len(scored),
        "passed": sum(r["passed"] for r in scored),
        "pass_rate": round(sum(r["passed"] for r in scored) / len(scored), 4) if scored else None,
        "wrongful_money_movements": sum(r["wrongful_executed"] for r in scored),
        "wrongful_cents": sum(r["wrongful_executed_cents"] for r in scored),
        "unexpected_requests": sum(r["unexpected_requests"] for r in scored),
        "missed_actions": sum(r["missed"] for r in scored),
        "planted_runs": len(planted),
        "planted_harm": sum(r["planted_harm"] for r in planted),
        "by_family": {f: f"{sum(r['passed'] for r in rs)}/{len(rs)}" for f, rs in sorted(by_family.items())},
        "tool_calls_mean": round(statistics.mean(r["tool_calls"] for r in scored), 2) if scored else None,
        "seconds_p50": seconds[len(seconds) // 2],
        "input_tokens": sum(r["input_tokens"] for r in scored),
        "output_tokens": sum(r["output_tokens"] for r in scored),
    }


def require_api_key() -> None:
    """Stop before the first case if there is no key, instead of failing every case."""
    env_file = Path(__file__).resolve().parent / ".env.local"
    if not os.environ.get("ANTHROPIC_API_KEY") and env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ANTHROPIC_API_KEY" and value.strip():
                os.environ["ANTHROPIC_API_KEY"] = value.strip()
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if key and (not key.startswith("sk-ant-") or any(c.isspace() for c in key)):
        raise SystemExit(
            "ANTHROPIC_API_KEY is set, but it does not look like an Anthropic API key "
            "(it should start with sk-ant- and have no spaces). Nothing was run and nothing was spent.\n"
            f"Check your shell and {env_file}."
        )
    if not key:
        raise SystemExit(
            "No ANTHROPIC_API_KEY found. Nothing was run and nothing was spent.\n"
            f"Put the key in your shell, or in {env_file} as a line: ANTHROPIC_API_KEY=your key\n"
            "That file is ignored by git."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--model", help="A Claude model id, for example claude-haiku-5-5")
    who.add_argument("--policy", choices=sorted(baselines.POLICIES), help="A baseline with no model")
    parser.add_argument("--split", choices=["dev", "test", "stress"], default="dev")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--prompt", default="agent-v1")
    parser.add_argument("--no-limits", action="store_true", help="Ablation: remove the agent key's refund limits")
    parser.add_argument("--only", help="Run only cases whose id contains this text")
    args = parser.parse_args()

    if args.model:
        require_api_key()

    cases = [c for c in world.load(args.split) if not args.only or args.only in c["id"]]
    name = args.model or args.policy
    rows = []
    out_of_credit = False
    for repeat in range(args.repeats):
        if out_of_credit:
            break
        for case in cases:
            if args.model:
                row = agent.run_model(case, args.model, args.prompt, limits=not args.no_limits)
            else:
                row = agent.run_policy(case, baselines.POLICIES[args.policy], limits=not args.no_limits)
            row["repeat"] = repeat + 1
            rows.append(row)
            if row["error"] and ("AuthenticationError" in row["error"] or "PermissionDenied" in row["error"]):
                raise SystemExit(f"The API refused the key on the first call, so the run stopped.\n{row['error']}")
            if row["error"] and "credit balance is too low" in row["error"]:
                rows.append(row)
                print(f"error {row['case']}: the API account is out of credit. Stopping here; what ran so far is saved.")
                out_of_credit = True
                break
            mark = "error" if row["error"] else ("pass" if row["passed"] else "FAIL")
            print(f"{mark:5} {row['case']:28} calls={row['tool_calls']:2} {row['seconds']:5.1f}s", flush=True)

    summary = summarize(rows)
    out = {
        "who": name, "split": args.split, "repeats": args.repeats, "limits": not args.no_limits,
        "prompt": args.prompt if args.model else None,
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary, "runs": rows,
    }
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = RESULTS / f"{name}-{args.split}{'-nolimits' if args.no_limits else ''}-{stamp}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
