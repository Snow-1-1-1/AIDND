"""Local browser interface. Run with start.ps1."""
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import table_store
import campaign
import deepseek
import library

ROOT = Path(__file__).resolve().parent
RUNNING_CODE_MTIME=max(p.stat().st_mtime_ns//1_000_000 for p in ROOT.glob("*.py") if
                       not p.name.startswith(("test_","bench_","audit_","report_","book_audit")))
turn_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    library.prepare()
    table_store.initialize()
    try:yield
    finally:table_store.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost","[::1]"])


@app.middleware("http")
async def check_browser(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in ("GET","HEAD") and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail":"请从同一地址打开本地跑团页面。"},status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Turn(BaseModel):
    id: UUID
    text: str = Field(min_length=1,max_length=6000)


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/game")
def get_game():
    return campaign.snapshot()


@app.get("/api/version")
def get_version():
    return {"app":"aidm","code_mtime_ms":RUNNING_CODE_MTIME}


@app.get("/api/catalog")
def get_catalog():
    import player_catalog
    return player_catalog.catalog()


@app.get("/api/reference")
def get_reference(id: str):
    if id.partition(":")[0] not in {"phb","dmg","monster","campaign"}:
        raise HTTPException(404,"未找到可查阅的规则。")
    if "#c" in id:
        from spell_clauses import read
        clause=read(id)
        if not clause:raise HTTPException(404,"未找到该法术条款。")
        pages="、".join(str(p["page"]) for p in clause["parts"])
        parts=[f"〔PDF 第 {p['page']} 页〕\n{p['quote']}" for p in clause["parts"]]
        if clause["context"]:parts.insert(0,clause["context"])
        return {"id":clause["id"],"kind":"phb","title":f"{clause['spell']} · 玩家手册第 {pages} 页","text":"\n\n".join(parts),"full_id":clause["source"]}
    hit = getattr(library,"read",library.entry)(id)
    if not hit or (hit.get("kind") not in {"phb","dmg","monster"} and not library.adventure_item_entry(hit)):
        raise HTTPException(404,"未找到该条目。")
    return {k:hit[k] for k in ("id","title","text","kind")}

@app.get("/api/references")
def find_references(q: str=Query(min_length=1,max_length=300)):
    import handbook
    hits=handbook.query_hits(q)
    return [{"id":h["id"],"title":h["title"]} for h in hits if h["kind"] in handbook.PUBLIC_BOOKS][:5]


@app.get("/api/turn/{action_id}/progress")
def turn_progress(action_id: UUID):
    progress=campaign.public_progress(str(action_id))
    if progress is None:raise HTTPException(404,"找不到这次行动。")
    return progress


@app.post("/api/turn")
def turn(turn: Turn):
    text = turn.text.strip()
    if not text:
        raise HTTPException(422,"请描述你的行动。")
    if not turn_lock.acquire(blocking=False):
        raise HTTPException(409,"DM 正在处理一项行动，请稍候再刷新。")
    try:
        with table_store.scope(table_store.lookup("legacy")):
            return campaign.run(str(turn.id),text)
    except campaign.Conflict as exc:
        raise HTTPException(409,str(exc)) from exc
    except deepseek.AccountError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc
    except (deepseek.ModelError, ValueError) as exc:
        raise HTTPException(502,str(exc)) from exc
    finally:
        turn_lock.release()


@app.delete("/api/pending/{action_id}")
def discard(action_id: UUID):
    if not turn_lock.acquire(blocking=False):
        raise HTTPException(409,"DM 正在结算，请稍候。")
    try:
        campaign.cancel(str(action_id))
        return campaign.snapshot()
    except campaign.Conflict as exc:
        raise HTTPException(409,str(exc)) from exc
    finally:
        turn_lock.release()


class NewTable(BaseModel):
    campaign_id: str


class Seat(BaseModel):
    hero_id: str


def table_call(save,operation,*args):
    try:return table_store.call(save,operation,*args)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except campaign.Conflict as exc:raise HTTPException(409,str(exc)) from exc
    except deepseek.AccountError as exc:raise HTTPException(exc.status_code,str(exc)) from exc
    except deepseek.ModelError as exc:raise HTTPException(502,str(exc)) from exc


@app.get("/api/lobby")
def lobby():
    return table_store.lobby()


@app.post("/api/tables")
def new_table(body:NewTable):
    try:return table_store.create(body.campaign_id)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc


@app.get("/api/tables/{save}/game")
def table_game(save:str):
    return table_call(save,"snapshot")


@app.post("/api/tables/{save}/seat")
def table_seat(save:str,body:Seat):
    return table_call(save,"seat",body.hero_id)


@app.post("/api/tables/{save}/turn")
def table_turn(save:str,body:Turn):
    return table_call(save,"turn",str(body.id),body.text.strip())


@app.get("/api/tables/{save}/turn/{action_id}/progress")
def table_progress(save:str,action_id:UUID):
    try:table=table_store.lookup(save)
    except ValueError as exc:raise HTTPException(404,str(exc)) from exc
    with table_store.scope(table):return turn_progress(action_id)


@app.delete("/api/tables/{save}/pending/{action_id}")
def table_cancel(save:str,action_id:UUID):
    return table_call(save,"cancel",str(action_id))


@app.get("/api/tables/{save}/reference")
def table_reference(save:str,id:str):
    return table_call(save,"reference",id)


@app.get("/api/tables/{save}/references")
def table_references(save:str,q:str):
    return table_call(save,"references",q)


@app.get("/api/tables/{save}/catalog")
def table_catalog(save:str):
    return table_call(save,"catalog")


app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")

