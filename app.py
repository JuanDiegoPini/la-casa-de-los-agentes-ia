"""Agent House V2: servidor web local Python estándar, sin pip."""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from house.config import load_env

load_env()
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | "
                    "%(threadName)s | %(name)s | %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("casa.web")

from house import store
from house.engine import Engine

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
store.initialize()
engine = Engine()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        if not self.path.startswith("/api/state"):
            logger.info("HTTP | %s", format % args)

    def respond(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        n = int(self.headers.get("Content-Length", "0"))
        if n > 4000:
            raise ValueError("Solicitud demasiado grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        url = urlparse(self.path).path
        if url == "/api/meta":
            return self.respond({
                "configured": engine.llm.ready(),
                "models": {"Gemini": engine.llm.gemini_model,
                           "DeepSeek": engine.llm.deepseek_model},
                "mcp_transport": "stdio JSON-RPC 2.0", "version": "4.1-cinematic-rl",
                "durations": [120, 360],
                "expected_calls": {"120": 12, "360": 20},
            })
        if url == "/api/rl":
            result = engine.rl.state()
            result["recent_decisions"] = store.rl_trace(engine.sid)
            return self.respond(result)
        if url == "/api/state":
            state = store.state(engine.sid)
            if engine.sid:
                state["production"] = engine.metrics(engine.sid)
            return self.respond(state)
        if url == "/api/trace":
            return self.respond(store.traces(engine.sid) if engine.sid else {"mcp": [], "rag": []})
        if url == "/api/export":
            if not engine.sid:
                return self.respond({"error": "Sin temporada"}, 400)
            state = store.state(engine.sid)
            if state["phase"] != "finished":
                return self.respond({"error": "El informe se puede exportar al terminar"}, 409)
            return self.respond({
                "exported_at": __import__("datetime").datetime.now().isoformat(),
                **state, "production": engine.metrics(engine.sid),
                "trace": store.traces(engine.sid),
                "reinforcement_learning": {"config": engine.rl.state(), "steps": store.rl_trace(engine.sid, 300)},
            })
        if url == "/":
            url = "/index.html"
        candidate = (WEB / url.lstrip("/")).resolve()
        if (not candidate.is_relative_to(WEB.resolve()) or
                not candidate.exists() or not candidate.is_file()):
            self.send_error(404)
            return
        data = candidate.read_bytes()
        typ = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        if typ.startswith("text/"):
            typ += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        url = urlparse(self.path).path
        logger.info("POST recibido | %s", url)
        try:
            body = self.read_body()
            if url == "/api/start":
                duration = int(body.get("duration", 120))
                if duration not in (120, 360):
                    raise ValueError("Solo se admiten temporadas de 2 o 6 minutos")
                sid = engine.start(duration)
                return self.respond({"ok": True, "season": sid})
            if url == "/api/stop":
                engine.stop()
                return self.respond({"ok": True})
            if url == "/api/event":
                if (not engine.sid or store.season(engine.sid)["phase"] != "live"):
                    raise ValueError("Solo puedes introducir eventos durante la convivencia")
                txt = str(body.get("text", "")).strip()
                if not 5 <= len(txt) <= 250:
                    raise ValueError("El evento debe tener entre 5 y 250 caracteres")
                store.event(engine.sid, "host", txt)
                logger.info("EVENTO MANUAL | %s", txt[:130])
                return self.respond({"ok": True})
            if url == "/api/rl/train":
                # No entrenar mientras se está usando la política en una emisión.
                if engine._thread is not None and engine._thread.is_alive():
                    raise ValueError("Detén la temporada para entrenar otra política")
                from house.rl_service import validate_params
                params = validate_params(body)
                return self.respond({"ok": True, **engine.rl.train(params)})
            if url == "/api/rl/enabled":
                if engine._thread is not None and engine._thread.is_alive():
                    raise ValueError("No cambies la política durante una temporada")
                return self.respond({"ok": True, **engine.rl.set_enabled(body.get('enabled'))})
            if url == "/api/test":
                provider = body.get("provider")
                if provider not in ("Gemini", "DeepSeek"):
                    raise ValueError("Proveedor inválido")
                return self.respond(engine.llm.test(provider))
            return self.respond({"error": "Ruta inexistente"}, 404)
        except Exception as ex:
            logger.exception("Error procesando %s", url)
            return self.respond({"ok": False, "error": str(ex)[:600]}, 400)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8765"))
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print("\n" + "=" * 60)
    print("  LA CASA DE LOS AGENTES · CINEMATIC EDITION V4.1 - Q-LEARNING")
    print("  Abre: " + url)
    print("  No guardamos las claves en logs. Ctrl+C para cerrar.")
    print("=" * 60 + "\n", flush=True)
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        http.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        http.server_close()
