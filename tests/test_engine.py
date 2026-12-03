"""V2: pruebas sin claves ni llamadas de red a los modelos de pago."""
from pathlib import Path
import tempfile
import threading
import time
import unittest

from house import rag, store
from house.engine import Engine
from house.mcp_client import MCPClient


class FakeLLM:
    def __init__(self):
        self.requests = []

    def ready(self):
        return True

    def generate(self, provider, system, prompt, max_tokens=450):
        actor = next(k for k, p in store.PEOPLE.items()
                     if "Eres " + p["name"] + " " in system)
        self.requests.append((actor, provider, prompt))
        if "VOTACIÓN SECRETA" in prompt:
            target = {"alex": "dante", "valeria": "dante",
                      "dante": "alex", "luna": "alex"}[actor]
            return {"voto": target, "motivo": f"Mi estrategia apunta a {target}",
                    "confesionario": f"Voté por {store.PEOPLE[target]['name']} porque quiero proteger mi juego."}
        return {"para": "todos", "mensaje": f"Soy {actor}. ¿De verdad confiarán en la alianza que se está formando?",
                "pensamiento": "No confiaré ciegamente en nadie."}


class AlwaysFailsLLM(FakeLLM):
    def generate(self, provider, system, prompt, max_tokens=450):
        raise RuntimeError("503 simulado: alta demanda")


class HouseTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.original = store.DB
        store.DB = Path(self._dir.name) / "pruebas.sqlite3"
        store.initialize()

    def tearDown(self):
        store.DB = self.original
        self._dir.cleanup()

    def test_mcp_protocol_and_secret_ballots(self):
        sid = store.create_season(duration=1)
        with MCPClient() as mcp:
            self.assertIn("registrar_voto", mcp.tools)
            early = mcp.call("registrar_voto", temporada=sid, votante="alex",
                             candidato="dante", motivo="prueba")
            self.assertFalse(early["ok"])
            store.phase(sid, "voting")
            time.sleep(1.1)
            valid = mcp.call("registrar_voto", temporada=sid, votante="alex",
                             candidato="dante", motivo="estrategia")
            self.assertTrue(valid["ok"])
            duplicate = mcp.call("registrar_voto", temporada=sid, votante="alex",
                                 candidato="luna", motivo="repetido")
            self.assertFalse(duplicate["ok"])
            own = mcp.call("registrar_voto", temporada=sid, votante="luna",
                           candidato="luna", motivo="no")
            self.assertFalse(own["ok"])
            public = store.state(sid)
            self.assertEqual(public["votes_cast"], 1)
            self.assertNotIn("reveals", public)
            self.assertNotIn("tally", public)
            public_mcp = mcp.call("consultar_estado_publico", temporada=sid)
            self.assertNotIn("votes", public_mcp)

    def test_rag_respects_private_memories(self):
        sid = store.create_season(120)
        store.event(sid, "speech", "Encontré una pizza en la nevera", actor="alex")
        store.event(sid, "thought", "Clave privada de estrategia: elijo alianza con Luna",
                    actor="alex", visibility="private", owner="alex")
        a = rag.memories(sid, "alex", "clave privada alianza", k=5)
        b = rag.memories(sid, "dante", "clave privada alianza", k=5)
        self.assertTrue(any("Clave privada" in e["text"] for e in a))
        self.assertFalse(any("Clave privada" in e["text"] for e in b))

    def test_rag_prefers_relevant_participant_dialogue(self):
        sid = store.create_season(120)
        store.event(sid, "host", "La pizza y el reparto de tareas importan mucho")
        store.event(sid, "host", "Atención, pizza para todos en el refrigerador")
        store.event(sid, "speech", "Alex, yo creo que tú guardaste la pizza", actor="dante", target="alex")
        store.event(sid, "speech", "Dante, repartamos la pizza sin discutir", actor="alex", target="dante")
        docs = rag.memories(sid, "luna", "pizza reparto tareas", k=4)
        speakers = [d for d in docs if d["kind"] == "speech"]
        self.assertGreaterEqual(len(speakers), 2)
        self.assertTrue(all(d["source"].endswith("public") for d in docs))

    def test_complete_short_season_twelve_calls(self):
        fake = FakeLLM()
        e = Engine(llm=fake, gap=.02)
        sid = e.start(duration=2)  # duración pequeña solo para pruebas
        e._thread.join(timeout=15)
        self.assertFalse(e._thread.is_alive())
        s = store.state(sid)
        self.assertEqual(s["phase"], "finished", s.get("error"))
        self.assertEqual(len(s["reveals"]), 4)
        self.assertEqual(sum(s["tally"].values()), 4)
        self.assertTrue(all(c >= 2 for c in e.metrics(sid)["turns"].values()))
        self.assertEqual(e.metrics(sid)["calls"], 12)
        self.assertEqual(len(fake.requests), 12)
        self.assertIn("ETAPA: CONOCERSE", fake.requests[0][2])
        self.assertTrue(any("ETAPA: ACTIVIDAD COMPARTIDA" in x[2] for x in fake.requests))
        self.assertTrue(any("ETAPA: TENSIÓN" in x[2] for x in fake.requests))
        self.assertIn("Alex", fake.requests[1][2])  # otro agente recibe el diálogo previo
        self.assertTrue(any("ESTRATEGIA DEL ALGORITMO Q-LEARNING" in x[2] for x in fake.requests))
        self.assertGreaterEqual(len(store.rl_trace(sid)), 8)  # estrategias locales, sin más llamadas al LLM
        self.assertEqual({x[1] for x in fake.requests}, {"Gemini", "DeepSeek"})
        self.assertEqual(len([x for x in fake.requests if "VOTACIÓN SECRETA" in x[2]]), 4)
        for vote in s["reveals"]:
            self.assertNotEqual(vote["voter"], vote["target"])
            self.assertIn(store.PEOPLE[vote["target"]]["name"], vote["confession"])
        self.assertTrue(store.traces(sid)["mcp"])
        self.assertTrue(store.traces(sid)["rag"])

    def test_long_season_four_turns_each_and_twenty_calls(self):
        # Anticipamos el inicio del reloj local para que una prueba de 6 min
        # termine en segundos sin gastar ninguna llamada real.
        fake = FakeLLM()
        e = Engine(llm=fake, gap=0)
        sid = store.create_season(360)
        with store.conn() as c:
            c.execute("UPDATE seasons SET started=? WHERE id=?", (time.time() - 360, sid))
        e.sid = sid
        e._progress = {"calls": 0, "call_limit": 30, "target_turns": 16,
                       "turns": {p: 0 for p in store.PEOPLE}, "speaking": None,
                       "extension": False, "scene": "Prueba larga"}
        worker = threading.Thread(target=e._run, args=(sid,), daemon=True)
        worker.start()
        worker.join(timeout=15)
        self.assertFalse(worker.is_alive())
        s = store.state(sid)
        self.assertEqual(s["phase"], "finished", s.get("error"))
        self.assertEqual(len(s["reveals"]), 4)
        self.assertEqual(e.metrics(sid)["calls"], 20)
        self.assertTrue(all(c == 4 for c in e.metrics(sid)["turns"].values()))

    def test_outage_does_not_fake_votes(self):
        e = Engine(llm=AlwaysFailsLLM(), gap=.01)
        sid = e.start(duration=2)
        e._thread.join(timeout=15)
        self.assertFalse(e._thread.is_alive())
        s = store.state(sid)
        self.assertEqual(s["phase"], "error")
        self.assertEqual(s["votes_cast"], 0)
        self.assertNotIn("reveals", s)


if __name__ == "__main__":
    unittest.main()
