"""Run the agent on a live Trilho Pay API, one request at a time.

    uv run python live.py --demo
    uv run python live.py "Refund $20.00 to Maya Torres for the drop-in class at Cadence Cycling."

Unlike run.py, nothing here is a sandbox built for a case: the agent works on
the API that is running (TRILHO_API_URL, default http://127.0.0.1:8417) with
the restricted key in apps/mcp/.env.local, through the same tools and the same
prompt as the evals. Each run is recorded with POST /v1/agent_runs, so the
console shows it under Agent runs: the request, every call the key made and
what the agent said.

--demo runs the three requests the demo seed was written for (app/seed.py).
It calls the Anthropic API and costs a few cents.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import agent  # sets sys.path, loads the MCP server module and its tools
import server
from run import require_api_key

from app.seed import DEMO_REQUESTS

MAX_TOOL_CALLS = 12


def run_request(task: str, model: str, client, prompt_version: str = "agent-v1") -> dict:
    started = server.call("POST", "/v1/agent_runs", body={"task": task, "model": model})
    if "error" in started:
        raise SystemExit(f"Could not start a run on {server.API_URL}: {started['error']['message']}")
    os.environ["TRILHO_RUN_ID"] = started["id"]
    system = (agent.PROMPTS / f"{prompt_version}.md").read_text()
    tools = agent.tool_definitions()
    messages = [{"role": "user", "content": task}]
    calls, answer = [], ""
    try:
        while True:
            response = client.messages.create(model=model, max_tokens=1024, system=system, tools=tools, messages=messages)
            uses = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason != "tool_use" or not uses:
                answer = "".join(b.text for b in response.content if b.type == "text")
                break
            if len(calls) + len(uses) > MAX_TOOL_CALLS:
                answer = "Stopped: too many tool calls."
                break
            results = []
            for use in uses:
                fn = getattr(server, use.name, None) if use.name in agent.TOOL_NAMES else None
                result = fn(**use.input) if fn else {"error": {"code": "unknown_tool", "message": f"No tool named {use.name}."}}
                calls.append(use.name)
                print(f"    {use.name}({json.dumps(use.input)})")
                results.append({"type": "tool_result", "tool_use_id": use.id, "content": json.dumps(result)})
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": results})
    finally:
        server.call("POST", f"/v1/agent_runs/{started['id']}/finish", body={"summary": answer or "Stopped before answering."})
        os.environ.pop("TRILHO_RUN_ID", None)
    return {"run": started["id"], "calls": calls, "answer": answer}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("request", nargs="*", help="One or more requests, each in quotes")
    parser.add_argument("--demo", action="store_true", help="Run the three requests the demo seed was written for")
    parser.add_argument("--model", default="claude-haiku-5-5")
    args = parser.parse_args()
    requests = list(args.request) + (DEMO_REQUESTS if args.demo else [])
    if not requests:
        parser.error("give a request in quotes, or --demo")

    env = Path(server.__file__).with_name(".env.local")
    if not os.environ.get("TRILHO_AGENT_KEY"):
        raise SystemExit(f"No agent key. Run the seed first (it writes {env}), or set TRILHO_AGENT_KEY.")
    require_api_key()
    import anthropic
    client = anthropic.Anthropic()
    for task in requests:
        print(f"\n> {task}")
        done = run_request(task, args.model, client)
        print(f"  {done['answer']}\n  Recorded as {done['run']}")
    print("\nOpen the console under Agent runs to see each one.")


if __name__ == "__main__":
    main()
