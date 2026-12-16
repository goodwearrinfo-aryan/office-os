"""MCP server for Office OS over stdio, with no third-party dependency.

Speaks JSON-RPC 2.0, one message per line on stdin and stdout, as the MCP
stdio transport defines. Implements initialize, ping, tools/list and
tools/call. Logs go to stderr only, since stdout carries the protocol.

Run it:  python3 -m office_os mcp            (all tools)
         python3 -m office_os mcp --read-only (hides the two submit tools)
Add to Claude Code:  claude mcp add office-os -- python3 -m office_os mcp
"""
from __future__ import annotations

import json
import sys
import traceback
from typing import Any, Dict, IO, Optional

from . import __version__, tools
from .bridge import BridgeError
from .brain import BrainUnavailable
from .config import Settings

SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "office-os", "version": __version__}

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = (
    -32700, -32600, -32601, -32602, -32603)


class Server:
    def __init__(self, settings: Settings, read_only: bool = False):
        self.settings = settings
        self.read_only = read_only

    def visible_tools(self):
        return [t for t in tools.TOOLS if not (self.read_only and t.writes)]

    # --- dispatch -------------------------------------------------------------
    def handle(self, msg: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            mid = msg.get("id") if isinstance(msg, dict) else None
            return _error(mid, INVALID_REQUEST, "not a JSON-RPC 2.0 request")
        method = msg["method"]
        is_notification = "id" not in msg
        mid = msg.get("id")
        params = msg.get("params") or {}
        if is_notification:
            return None  # notifications/initialized, cancelled, etc.
        try:
            if method == "initialize":
                return _result(mid, self._initialize(params))
            if method == "ping":
                return _result(mid, {})
            if method == "tools/list":
                return _result(mid, {"tools": [
                    {"name": t.name, "description": t.description, "inputSchema": t.schema}
                    for t in self.visible_tools()]})
            if method == "tools/call":
                return _result(mid, self._call(params))
            return _error(mid, METHOD_NOT_FOUND, f"method not found: {method}")
        except _ParamsError as exc:
            return _error(mid, INVALID_PARAMS, str(exc))
        except Exception as exc:  # keep serving after a bug
            traceback.print_exc(file=sys.stderr)
            return _error(mid, INTERNAL, f"internal error: {exc}")

    def _initialize(self, params: Dict[str, Any]) -> Dict[str, Any]:
        asked = params.get("protocolVersion")
        version = asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": (
                "Office OS shows the owner's office brain and mini worker. Tools read state; "
                "submit_brain_task and submit_mini_task only queue work. Approving or declining "
                "agent requests is done in Duet, not here."),
        }

    def _call(self, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            raise _ParamsError("tools/call needs a tool name and an arguments object")
        if name not in {t.name for t in self.visible_tools()}:
            raise _ParamsError(f"unknown tool: {name}")
        try:
            value = tools.call(self.settings, name, args)
        except (BridgeError, BrainUnavailable, ValueError) as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        text = json.dumps(value, indent=2, default=str)
        return {"content": [{"type": "text", "text": text}], "isError": False}


class _ParamsError(Exception):
    pass


def _result(mid: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(settings: Settings, read_only: bool = False,
          stdin: IO[str] = None, stdout: IO[str] = None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    server = Server(settings, read_only=read_only)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = _error(None, PARSE_ERROR, "invalid JSON")
        else:
            if isinstance(msg, list):  # batch, from older clients
                replies = [r for r in (server.handle(m) for m in msg) if r is not None]
                reply = replies or None
            else:
                reply = server.handle(msg)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()
