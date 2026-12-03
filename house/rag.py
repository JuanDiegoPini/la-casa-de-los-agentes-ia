"""RAG local BM25 sobre reglas y recuerdos filtrados por participante."""
from __future__ import annotations
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from . import store

STOP={"de","la","el","a","en","que","y","o","un","una","lo","por","es","los","las","se","su","con","para","del","al","yo","tu","mi","me","nos","no","si","como","pero","le","les"}
RULES=Path(__file__).resolve().parents[1]/"knowledge"/"REGLAS_CASA.md"

def words(text):
    text=unicodedata.normalize("NFKD",str(text).lower())
    text="".join(c for c in text if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z0-9]+",text) if len(w)>2 and w not in STOP]

def bm25(query, docs, k=4):
    if not docs: return []
    q=words(query)
    if not q: return docs[:k]
    tokenized=[words(d["text"]) for d in docs]
    avgdl=sum(map(len,tokenized))/max(1,len(tokenized))
    df=Counter(w for doc in tokenized for w in set(doc))
    ranked=[]
    for d,ts in zip(docs,tokenized):
        tf=Counter(ts); score=0.0
        for word in q:
            n=df.get(word,0)
            if not n: continue
            idf=math.log(1+(len(docs)-n+0.5)/(n+0.5))
            f=tf.get(word,0)
            if f: score+=idf*f*2.2/(f+1.2*(0.25+0.75*len(ts)/max(1,avgdl)))
        if score>0:ranked.append({**d,"score":round(score,3)})
    ranked.sort(key=lambda d:d["score"],reverse=True)
    return ranked[:k]

def rules(query,k=3):
    content=RULES.read_text(encoding="utf-8")
    pieces=[x.strip() for x in content.split("\n\n") if x.strip()]
    docs=[{"source":f"REGLAS_CASA.md · bloque {i+1}","text":p[:1000]} for i,p in enumerate(pieces)]
    return bm25(query,docs,k)

def memories(season_id, actor, query, k=4):
    rows=store.memories(season_id,actor)
    docs=[]
    for r in rows:
        author = store.PEOPLE.get(r["actor"], {}).get("name", "Presentador")
        docs.append({
            "source": f"Memoria #{r['id']} · {author} · {r['visibility']}",
            "text": r["body"],
            "time": r["time"],
            "kind": r["kind"],
        })
    # Un presentador menciona muchas palabras genéricas y puede desplazar
    # las conversaciones. Preservamos BM25 y damos diversidad a la evidencia:
    # hasta dos turnos de concursantes relevantes, más los mejores recuerdos.
    ranked = bm25(query, docs, max(k * 3, 12))
    if not ranked:
        return []
    dialogue = [r for r in ranked if r["kind"] == "speech"]
    first = dialogue[:min(2, k)]
    chosen = first + [r for r in ranked if r not in first][:max(0, k - len(first))]
    return chosen[:k]
