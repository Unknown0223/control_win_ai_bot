"""Mahalliy MCP: boshqa agent Control Win vositalarini chaqiradi."""
from __future__ import annotations

import json
import sys

from .config import Settings
from .control import Controller
from .screen import Screen
from .tools import TOOLS, Executor, Hooks

MCP_TOOLS = [
    {"name": "observe", "description": "Read the numbered controls in the active window.",
     "inputSchema": {"type": "object", "properties": {}}},
] + [{"name": tool["name"], "description": tool["description"],
      "inputSchema": tool["parameters"]} for tool in TOOLS]


def handle(message: dict, executor: Executor) -> dict:
    method = message.get("method")
    ident = message.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": ident,
                "result": {"protocolVersion": "2024-11-05",
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "control-win", "version": "2.3.5"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": ident, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        params = message.get("params") or {}
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        if name == "observe":
            executor.look()
            text = executor.elements_text()
            payload = {"status": "ok", "text": text}
        elif name in {tool["name"] for tool in TOOLS}:
            previous = executor.settings.confirm_risky
            executor.settings.confirm_risky = True
            try:
                payload = executor.run(name, args)
            finally:
                executor.settings.confirm_risky = previous
            if payload.get("status") == "denied":
                payload = {"status": "denied",
                           "message": "This action needs confirmation in Control Win. MCP cannot approve it."}
        else:
            payload = {"status": "error", "message": f"unknown tool {name}"}
        return {"jsonrpc": "2.0", "id": ident,
                "result": {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}}
    if ident is None:
        return {}
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"unknown method {method}"}}


def serve() -> int:
    settings = Settings.load()
    executor = Executor(settings, Hooks(), Screen(), Controller())
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = handle(message, executor)
        if reply:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0
