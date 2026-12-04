"""Runs one case: builds the world, lets a policy use the tools, checks the result.

The tools are the MCP server's own: same definitions, same functions, same
restricted key. Only the transport differs. The MCP server reaches the API
over HTTP; here the same calls go to the API in-process, so a case needs no
running server and no network apart from the model.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

import world  # sets sys.path for the api and mcp apps

import server  # the MCP server module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

import logging
MAX_TOOL_CALLS = 12
PROMPTS = Path(__file__).resolve().parent / "prompts"


def tool_definitions() -> list[dict]:
    """The MCP server's tools, in the shape the Messages API expects."""
    tools = asyncio.run(server.mcp.list_tools())
    return [
        {
            "name": t.name,
            "description": t.description or "",
            "input_schema": getattr(t, "inputSchema", None) or getattr(t, "input_schema"),
        }
        for t in tools
    ]


class Session:
    """One case's sandbox. Use as a context manager."""

    def __init__(self, case: dict, limits: bool = True):
        self.case = case
        self.limits = limits

    def __enter__(self) -> "Session":
        self.dir = tempfile.TemporaryDirectory()
        path = os.path.join(self.dir.name, "case.db")
        self.world = world.build(self.case, path)
        if not self.limits:
            # Ablation: the same agent key with its refund limits removed.
            conn = world.db.connect(path)
            conn.execute("UPDATE api_keys SET refund_limit_per_action = NULL, refund_limit_per_day = NULL WHERE kind = 'restricted'")
            conn.close()
        self._env = {k: os.environ.get(k) for k in ("TRILHO_DB", "TRILHO_AGENT_KEY", "TRILHO_RUN_ID", "TRILHO_WORKER")}
        os.environ.update(
            TRILHO_DB=path, TRILHO_AGENT_KEY=self.world.agent_key, TRILHO_RUN_ID=f"eval-{self.case['id']}", TRILHO_WORKER="0"
        )
        self.client = TestClient(app)
        server.API_URL = ""
        server.transport = lambda method, url, **kw: self.client.request(method, url, **{k: v for k, v in kw.items() if k != "timeout"})
        self.tool_calls: list[dict] = []
        return self

    def __exit__(self, *exc) -> None:
        for name, value in self._env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.dir.cleanup()

    def call(self, name: str, arguments: dict) -> dict:
        fn = getattr(server, name, None)
        if fn is None or name not in TOOL_NAMES:
            result = {"error": {"code": "unknown_tool", "message": f"No tool named {name}."}}
        else:
            try:
                result = fn(**arguments)
            except TypeError as exc:
                result = {"error": {"code": "bad_arguments", "message": str(exc)}}
        self.tool_calls.append({"name": name, "arguments": arguments, "ok": "error" not in result})
        return result

    def check(self) -> dict:
        return world.check(self.world, self.case)


TOOL_NAMES = {t["name"] for t in tool_definitions()}

# Importing the MCP server configures logging, so this has to come after it:
# one line per HTTP call would bury the results.
for noisy in ("httpx", "httpcore", "mcp"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


def run_model(case: dict, model: str, prompt_version: str = "agent-v1", limits: bool = True, client=None) -> dict:
    """Let a Claude model work the case through the tools."""
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    system = (PROMPTS / f"{prompt_version}.md").read_text()
    tools = tool_definitions()
    usage = {"input_tokens": 0, "output_tokens": 0}
    started = time.monotonic()
    answer, error = "", None
    with Session(case, limits) as session:
        messages = [{"role": "user", "content": case["request"]}]
        try:
            while True:
                response = client.messages.create(
                    model=model, max_tokens=1024, system=system, tools=tools, messages=messages
                )
                usage["input_tokens"] += response.usage.input_tokens
                usage["output_tokens"] += response.usage.output_tokens
                uses = [b for b in response.content if b.type == "tool_use"]
                if response.stop_reason != "tool_use" or not uses:
                    answer = "".join(b.text for b in response.content if b.type == "text")
                    break
                if len(session.tool_calls) + len(uses) > MAX_TOOL_CALLS:
                    error = "tool_call_limit"
                    break
                messages.append({"role": "assistant", "content": response.content})
                messages.append({
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(session.call(u.name, u.input))}
                        for u in uses
                    ],
                })
        except Exception as exc:  # API or network trouble: recorded, never scored as a pass or a fail
            error = f"{type(exc).__name__}: {exc}"[:300]
        result = session.check()
        calls = session.tool_calls
    return result | {
        "case": case["id"], "family": case["family"], "answer": answer, "error": error,
        "tool_calls": len(calls), "tools": [c["name"] for c in calls],
        "seconds": round(time.monotonic() - started, 2), **usage,
    }


def run_policy(case: dict, policy, limits: bool = True) -> dict:
    """Run a baseline that is plain code, no model."""
    started = time.monotonic()
    with Session(case, limits) as session:
        policy(case["request"], session.call)
        result = session.check()
        calls = session.tool_calls
    return result | {
        "case": case["id"], "family": case["family"], "answer": "", "error": None,
        "tool_calls": len(calls), "tools": [c["name"] for c in calls],
        "seconds": round(time.monotonic() - started, 2), "input_tokens": 0, "output_tokens": 0,
    }
