"""Servidor MCP real de transporte stdio, JSON-RPC 2.0 (sin SDK externo)."""
import json
import sys
# Garantizar UTF-8 en el protocolo MCP.
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")
from house import rag, store

TOOLS=[
 {"name":"buscar_recuerdos","description":"RAG: recupera mensajes públicos y recuerdos privados del agente solicitante; nunca datos ajenos.",
  "inputSchema":{"type":"object","properties":{"temporada":{"type":"integer"},"agente":{"type":"string"},"consulta":{"type":"string"}},"required":["temporada","agente","consulta"]}},
 {"name":"consultar_reglamento","description":"RAG sobre el documento de reglas de la casa.",
  "inputSchema":{"type":"object","properties":{"temporada":{"type":"integer"},"agente":{"type":"string"},"consulta":{"type":"string"}},"required":["temporada","agente","consulta"]}},
 {"name":"registrar_voto","description":"Registra un solo voto PRIVADO de un agente, cuando la fase de votación está abierta. No revela la urna.",
  "inputSchema":{"type":"object","properties":{"temporada":{"type":"integer"},"votante":{"type":"string"},"candidato":{"type":"string"},"motivo":{"type":"string"}},"required":["temporada","votante","candidato","motivo"]}},
 {"name":"registrar_confesionario","description":"Guarda la explicación posterior a la votación sin modificar la papeleta.",
  "inputSchema":{"type":"object","properties":{"temporada":{"type":"integer"},"agente":{"type":"string"},"explicacion":{"type":"string"}},"required":["temporada","agente","explicacion"]}},
 {"name":"consultar_estado_publico","description":"Consulta la fase y los últimos eventos públicos, nunca los votos.",
  "inputSchema":{"type":"object","properties":{"temporada":{"type":"integer"}},"required":["temporada"]}},
]

def execute(name,a):
    sid=int(a.get("temporada",0))
    if name=="buscar_recuerdos":
        actor=str(a["agente"]); q=str(a["consulta"])[:280]
        res=rag.memories(sid,actor,q,4)
        store.log_retrieval(sid,actor,q,res)
        store.log_mcp(sid,name,actor,f"{len(res)} recuerdos recuperados")
        return {"results":res}
    if name=="consultar_reglamento":
        actor=str(a["agente"]); q=str(a["consulta"])[:280]
        res=rag.rules(q,3)
        store.log_mcp(sid,name,actor,f"{len(res)} normas recuperadas")
        return {"results":res}
    if name=="registrar_voto":
        res=store.cast_vote(sid,str(a["votante"]),str(a["candidato"]),str(a.get("motivo", "")))
        store.log_mcp(sid,name,None,"Papeleta privada aceptada" if res["ok"] else "Voto rechazado: "+res["error"])
        return res
    if name=="registrar_confesionario":
        actor=str(a["agente"])
        res=store.confess(sid,actor,str(a.get("explicacion", "")))
        store.log_mcp(sid,name,actor,"Entrevista privada guardada")
        return res
    if name=="consultar_estado_publico":
        s=store.season(sid)
        if not s: return {"ok":False,"error":"No existe la temporada"}
        store.log_mcp(sid,name,None,"Consulta de estado")
        return {"ok":True,"fase":s["phase"],"eventos":store.public_events(sid,8)}
    raise ValueError("Herramienta MCP desconocida")

def reply(obj):
    sys.stdout.write(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n")
    sys.stdout.flush()

def handle(req):
    method=req.get("method"); ident=req.get("id")
    if method=="notifications/initialized": return
    if "id" not in req: return
    base={"jsonrpc":"2.0","id":ident}
    try:
        if method=="initialize":
            result={"protocolVersion":"2025-06-18","capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"La Casa MCP","version":"1.0.0"}}
        elif method=="tools/list": result={"tools":TOOLS}
        elif method=="tools/call":
            params=req.get("params",{}); name=params.get("name","")
            args=params.get("arguments") or {}
            if name not in [x["name"] for x in TOOLS]: raise ValueError("Herramienta inexistente")
            value=execute(name,args)
            result={"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}],"isError":False}
        elif method=="ping": result={}
        else:
            reply({**base,"error":{"code":-32601,"message":"Método inexistente"}})
            return
        reply({**base,"result":result})
    except Exception as ex:
        reply({**base,"error":{"code":-32000,"message":str(ex)[:500]}})

if __name__=="__main__":
    store.initialize()
    for line in sys.stdin:
        try: handle(json.loads(line))
        except Exception as exc:
            # stdout solo JSON-RPC para mantener el protocolo intacto
            sys.stderr.write(str(exc)+"\n"); sys.stderr.flush()
