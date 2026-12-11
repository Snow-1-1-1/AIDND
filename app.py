"""Local browser interface. Run with start.ps1."""
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dm import table_service as table_store
from view import reference_service
from dm import campaign
from llm import deepseek
from books import adventure_maps, library

ROOT = Path(__file__).resolve().parent
RUNTIME_PACKAGES = ("books", "llm", "engine", "adventures", "storage", "view", "builder", "dm")
RUNNING_CODE_MTIME = max(path.stat().st_mtime_ns // 1_000_000 for path in (
    Path(__file__), *(p for package in RUNTIME_PACKAGES for p in (ROOT/package).rglob("*.py"))
))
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


@app.get("/api/maps/{book_id}/{map_id}")
def player_map(book_id: str, map_id: str):
    path = adventure_maps.player_file(book_id, map_id)
    if path is None:
        raise HTTPException(404, "没有这张玩家地图。")
    media_type = "image/jpeg" if path.suffix.lower() in {".jpg",".jpeg"} else "image/" + path.suffix.lower()[1:]
    return FileResponse(path, media_type=media_type)


@app.get("/api/game")
def get_game():
    return campaign.snapshot()


@app.get("/api/version")
def get_version():
    return {"app":"aidm","code_mtime_ms":RUNNING_CODE_MTIME}


@app.get("/api/catalog")
def get_catalog():
    return reference_service.get_catalog()


@app.get("/api/reference")
def get_reference(id: str):
    try:return reference_service.get_reference(id)
    except LookupError as exc:raise HTTPException(404,str(exc)) from exc


@app.get("/api/references")
def find_references(q: str=Query(min_length=1,max_length=300)):
    return reference_service.find_references(q)


@app.get("/api/turn/{action_id}/progress")
def turn_progress(action_id: UUID):
    progress=campaign.public_progress(str(action_id))
    if progress is None:raise HTTPException(404,"找不到这次行动。")
    return progress


_INTERNAL_ERROR_RE = re.compile(
    r"(?:phb|dmg|campaign|monster|xge|tce|ftd|bgg|mpmm|scag|sac):[A-Za-z0-9_:-]+|"
    r"引文必须逐字|引用未逐字匹配|witness|资料\s*id|人物来源须为现场|"
    r"ops\s*需要|Traceback|NoneType|\{'op':|cast\.targets|object\.holder|"
    r"没有此豁免动作|位移需要有效战场位置|角色编号不存在|-10000|positions\[|coords"
)


def _safe_model_error(exc):
    raw = re.sub(r"\s+", " ", str(exc or "")).strip()
    if not raw:
        return "主持人刚才处理这一轮时卡住了，存档未受影响。请重试本回合或换种说法再试一次。"
    if "连接或响应格式异常" in raw or "超时" in raw:
        return "主持人连线暂时超时，存档未受影响。请点击「继续此回合」重试，若反复超时可强制放弃本回合后重新输入。"
    if _INTERNAL_ERROR_RE.search(raw):
        return "主持人刚才核对本轮细节时没能对齐，没有改动你的存档。请重试或换一种说法再试一次。"
    return raw[:180]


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
        raise HTTPException(502,_safe_model_error(exc)) from exc
    finally:
        turn_lock.release()


@app.delete("/api/pending/{action_id}")
def discard(action_id: UUID, force: bool = False):
    if not turn_lock.acquire(blocking=False):
        raise HTTPException(409,"DM 正在结算，请稍候。")
    try:
        campaign.cancel(str(action_id), force=force)
        return campaign.snapshot()
    except campaign.Conflict as exc:
        raise HTTPException(409,str(exc)) from exc
    finally:
        turn_lock.release()


@app.post("/api/rewind")
def legacy_rewind():
    if not turn_lock.acquire(blocking=False):
        raise HTTPException(409,"DM 正在结算，请稍候。")
    try:
        return table_call("legacy","rewind")
    finally:
        turn_lock.release()


class NewTable(BaseModel):
    campaign_id: str = "lost_mine"
    title: str | None = None


class Seat(BaseModel):
    hero_id: str


def table_call(save,operation,*args):
    try:return table_store.call(save,operation,*args)
    except LookupError as exc:raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except campaign.Conflict as exc:raise HTTPException(409,str(exc)) from exc
    except deepseek.AccountError as exc:raise HTTPException(exc.status_code,str(exc)) from exc
    except deepseek.ModelError as exc:raise HTTPException(502,_safe_model_error(exc)) from exc


class DifficultySetting(BaseModel):
    combat_difficulty: str


@app.post("/api/settings")
def legacy_settings(body:DifficultySetting):
    return table_call("legacy","settings",body.combat_difficulty)


@app.post("/api/tables/{save}/settings")
def table_settings(save:str,body:DifficultySetting):
    return table_call(save,"settings",body.combat_difficulty)


@app.get("/api/lobby")
def lobby():
    return table_store.lobby()


@app.post("/api/tables")
@app.post("/api/lobby/tables")
def new_table(body:NewTable):
    try:return table_store.create(body.campaign_id, body.title)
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
def table_cancel(save:str,action_id:UUID,force:bool=False):
    return table_call(save,"cancel",str(action_id),force)


@app.post("/api/tables/{save}/rewind")
def table_rewind(save:str):
    return table_call(save,"rewind")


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

