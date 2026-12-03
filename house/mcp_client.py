"""Cliente MCP stdio (JSON-RPC 2.0). El protocolo nunca imprime logs en stdout."""
from __future__ import annotations
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class MCPClient:
    def __init__(self):
        env = dict(os.environ)
        env["HOUSE_DB"] = str(__import__("house.store", fromlist=["DB"]).DB)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        self.p = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "mcp_server.py")],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,  # los errores aparecen en PowerShell, no dañan JSON-RPC
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        self.num = 0
        self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "AgentHouse Orchestrator", "version": "2.0.0"},
        })
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()
        tools = self.request("tools/list", {})
        self.tools = [t["name"] for t in tools.get("tools", [])]

    def request(self, method, params):
        self.num += 1
        i = self.num
        if self.p.poll() is not None:
            raise RuntimeError("El servidor MCP terminó inesperadamente")
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method,
                                      "params": params}, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("No hubo respuesta del servidor MCP")
        obj = json.loads(line)
        if obj.get("id") != i:
            raise RuntimeError("Respuesta MCP fuera de orden")
        if "error" in obj:
            raise RuntimeError("MCP: " + str(obj["error"].get("message")))
        return obj.get("result", {})

    def call(self, name, **kwargs):
        res = self.request("tools/call", {"name": name, "arguments": kwargs})
        if res.get("isError"):
            raise RuntimeError(str(res))
        content = res.get("content", [])
        if content:
            return json.loads(content[0]["text"])
        return res.get("structuredContent", {})

    def close(self):
        try:
            if self.p.poll() is None:
                self.p.stdin.close()
                self.p.terminate()
                self.p.wait(timeout=2)
        except Exception:
            if self.p.poll() is None:
                self.p.kill()
                self.p.wait(timeout=2)
        finally:
            try:
                self.p.stdout.close()
            except Exception:
                pass
            try:
                if not self.p.stdin.closed:
                    self.p.stdin.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
