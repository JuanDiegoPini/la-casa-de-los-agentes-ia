"""Persistencia SQLite; los votos privados nunca entran en los eventos públicos."""
from __future__ import annotations
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB = Path(os.environ.get("HOUSE_DB", Path(__file__).resolve().parents[1] / "data" / "casa.sqlite3"))
PEOPLE = {
    "alex": {"name": "Alex", "provider": "Gemini", "friend": "valeria", "color": "blue", "role": "El observador", "traits": "sereno, perspicaz, algo desconfiado, irónico", "goal": "llegar a la final ganando confianza"},
    "valeria": {"name": "Valeria", "provider": "Gemini", "friend": "alex", "color": "violet", "role": "La líder", "traits": "extrovertida, directa, protectora, competitiva", "goal": "liderar la casa y proteger a sus aliados"},
    "dante": {"name": "Dante", "provider": "DeepSeek", "friend": "luna", "color": "orange", "role": "El provocador", "traits": "bromista, impulsivo, carismático, provocador", "goal": "controlar el juego social sin quedar nominado"},
    "luna": {"name": "Luna", "provider": "DeepSeek", "friend": "dante", "color": "teal", "role": "La estratega", "traits": "inteligente, sarcástica, orgullosa, reservada", "goal": "descubrir alianzas y tomar decisiones estratégicas"},
}

@contextmanager
def conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=20)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=12000")
        yield c
        c.commit()
    finally:
        c.close()

def initialize():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS seasons (
          id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL NOT NULL, duration INTEGER NOT NULL,
          phase TEXT NOT NULL, eliminated TEXT DEFAULT NULL, error TEXT DEFAULT NULL);
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, season INTEGER NOT NULL, time REAL NOT NULL,
          kind TEXT NOT NULL, actor TEXT, target TEXT, body TEXT NOT NULL,
          visibility TEXT NOT NULL DEFAULT 'public', owner TEXT DEFAULT NULL);
        CREATE INDEX IF NOT EXISTS idx_events_season ON events(season,id);
        CREATE TABLE IF NOT EXISTS votes (
          season INTEGER NOT NULL, voter TEXT NOT NULL, target TEXT NOT NULL,
          reason TEXT NOT NULL, time REAL NOT NULL, PRIMARY KEY(season,voter));
        CREATE TABLE IF NOT EXISTS confessions (
          season INTEGER NOT NULL, actor TEXT NOT NULL, statement TEXT NOT NULL,
          time REAL NOT NULL, PRIMARY KEY(season,actor));
        CREATE TABLE IF NOT EXISTS mcp_calls (
          id INTEGER PRIMARY KEY AUTOINCREMENT, season INTEGER, time REAL NOT NULL,
          tool TEXT NOT NULL, actor TEXT, summary TEXT);
        CREATE TABLE IF NOT EXISTS rl_steps (
          id INTEGER PRIMARY KEY AUTOINCREMENT, season INTEGER NOT NULL,
          time REAL NOT NULL, actor TEXT NOT NULL, state TEXT NOT NULL,
          action TEXT NOT NULL, q_value REAL NOT NULL, reward REAL,
          note TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_rl_season ON rl_steps(season,id);
        CREATE TABLE IF NOT EXISTS retrievals (
          id INTEGER PRIMARY KEY AUTOINCREMENT, season INTEGER, time REAL NOT NULL,
          actor TEXT NOT NULL, query TEXT, count INTEGER NOT NULL, sources TEXT);
        """)

def create_season(duration=360):
    if not 1 <= duration <= 1800:
        raise ValueError("Duración fuera de rango")
    with conn() as c:
        cur = c.execute("INSERT INTO seasons(started,duration,phase) VALUES(?,?,'live')",(time.time(),duration))
        return cur.lastrowid

def season(season_id):
    with conn() as c:
        r=c.execute("SELECT * FROM seasons WHERE id=?",(season_id,)).fetchone()
        return dict(r) if r else None

def phase(season_id, new_phase, error=None):
    with conn() as c:
        c.execute("UPDATE seasons SET phase=?,error=? WHERE id=?",(new_phase,error,season_id))

def event(season_id, kind, body, actor=None, target=None, visibility="public", owner=None):
    if visibility not in ("public","private"):
        raise ValueError("Visibilidad inválida")
    if visibility=="private" and owner not in PEOPLE:
        raise ValueError("Los eventos privados necesitan dueño")
    with conn() as c:
        c.execute("INSERT INTO events(season,time,kind,actor,target,body,visibility,owner) VALUES(?,?,?,?,?,?,?,?)",(season_id,time.time(),kind,actor,target,body,visibility,owner))

def public_events(season_id, limit=80):
    with conn() as c:
        rows=c.execute("SELECT id,time,kind,actor,target,body FROM events WHERE season=? AND visibility='public' ORDER BY id DESC LIMIT ?",(season_id,limit)).fetchall()
    return list(reversed([dict(x) for x in rows]))

def memories(season_id, actor, limit=150):
    if actor not in PEOPLE: raise ValueError("Participante desconocido")
    with conn() as c:
        rows=c.execute("""SELECT id,time,kind,actor,target,body,visibility FROM events
         WHERE season=? AND (visibility='public' OR (visibility='private' AND owner=?))
         ORDER BY id DESC LIMIT ?""",(season_id,actor,limit)).fetchall()
    return [dict(x) for x in rows]

def cast_vote(season_id, voter, target, reason):
    if voter not in PEOPLE or target not in PEOPLE or voter==target:
        return {"ok":False,"error":"Votante o candidato inválido; no se permite votarse a sí mismo"}
    with conn() as c:
        s=c.execute("SELECT * FROM seasons WHERE id=?",(season_id,)).fetchone()
        if not s: return {"ok":False,"error":"Temporada inexistente"}
        if s["phase"]!="voting" or time.time() < s["started"]+s["duration"]:
            return {"ok":False,"error":"Votación aún no autorizada"}
        try:
            c.execute("INSERT INTO votes VALUES(?,?,?,?,?)",(season_id,voter,target,str(reason)[:600],time.time()))
        except sqlite3.IntegrityError:
            return {"ok":False,"error":"Este participante ya votó"}
    return {"ok":True,"message":"Voto depositado en secreto"}

def votes(season_id):
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM votes WHERE season=? ORDER BY time",(season_id,))]

def confess(season_id, actor, statement):
    with conn() as c:
        own=c.execute("SELECT target FROM votes WHERE season=? AND voter=?",(season_id,actor)).fetchone()
        if not own: return {"ok":False,"error":"Primero debe votar"}
        c.execute("INSERT OR REPLACE INTO confessions VALUES(?,?,?,?)",(season_id,actor,str(statement)[:1200],time.time()))
    return {"ok":True}

def confessions(season_id):
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM confessions WHERE season=?",(season_id,))]

def eliminate(season_id, actor):
    if actor not in PEOPLE: raise ValueError("Eliminado inválido")
    with conn() as c:
        c.execute("UPDATE seasons SET phase='finished', eliminated=? WHERE id=?",(actor,season_id))

def log_mcp(season_id, tool, actor=None, summary=""):
    with conn() as c:
        c.execute("INSERT INTO mcp_calls(season,time,tool,actor,summary) VALUES(?,?,?,?,?)",(season_id,time.time(),tool,actor,str(summary)[:300]))

def log_retrieval(season_id, actor, query, results):
    with conn() as c:
        c.execute("INSERT INTO retrievals(season,time,actor,query,count,sources) VALUES(?,?,?,?,?,?)",(season_id,time.time(),actor,str(query)[:180],len(results),json.dumps([r.get("source") for r in results],ensure_ascii=False)))

def traces(season_id):
    with conn() as c:
        return {
          "mcp": [dict(r) for r in c.execute("SELECT time,tool,actor,summary FROM mcp_calls WHERE season=? ORDER BY id DESC LIMIT 35",(season_id,))],
          "rag": [dict(r) for r in c.execute("SELECT time,actor,query,count,sources FROM retrievals WHERE season=? ORDER BY id DESC LIMIT 35",(season_id,))]
        }

def state(season_id):
    s=season(season_id)
    if not s: return {"phase":"idle", "participants":PEOPLE,"events":[]}
    data={"id":season_id,"phase":s["phase"],"started":s["started"],"duration":s["duration"],
          "remaining":max(0,int(s["started"]+s["duration"]-time.time()+0.999)),
          "events":public_events(season_id),"participants":PEOPLE,"error":s["error"],
          "votes_cast":len(votes(season_id)), "confessions_count":len(confessions(season_id))}
    # Los resultados nunca salen antes del cierre oficial.
    if s["phase"]=="finished":
        tally={p:0 for p in PEOPLE}
        for v in votes(season_id): tally[v["target"]]+=1
        data["tally"]=tally
        data["eliminated"]=s["eliminated"]
        cv={x["actor"]:x["statement"] for x in confessions(season_id)}
        data["reveals"]=[{"voter":v["voter"],"target":v["target"],"initial_reason":v["reason"],"confession":cv.get(v["voter"],"")} for v in votes(season_id)]
    return data


def log_rl(season_id, actor, state, action, q_value, reward=None, note=""):
    """Traza de aprendizaje sin pensamientos ni votos privados."""
    if actor not in PEOPLE:
        raise ValueError("Agente RL inválido")
    with conn() as c:
        c.execute("""INSERT INTO rl_steps(season,time,actor,state,action,q_value,reward,note)
                     VALUES(?,?,?,?,?,?,?,?)""",
                  (season_id,time.time(),actor,str(state)[:100],str(action)[:40],
                   float(q_value),reward,str(note)[:150]))


def rl_trace(season_id, limit=30):
    if not season_id:
        return []
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT time,actor,state,action,q_value,reward,note FROM rl_steps "
            "WHERE season=? ORDER BY id DESC LIMIT ?",(season_id,limit))]
