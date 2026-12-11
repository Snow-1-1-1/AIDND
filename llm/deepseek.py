"""The only outbound network client; credentials never leave this module."""
import http.client
import base64
import threading
from urllib.parse import urlsplit, unquote
import io
import json
import os
import urllib.error
import urllib.request
import time
from contextlib import contextmanager
from contextvars import ContextVar

_observer = ContextVar("aidm_call_observer", default=None)


@contextmanager
def observe(callback):
    marker = _observer.set(callback)
    try:
        yield
    finally:
        _observer.reset(marker)


class ModelError(RuntimeError):
    pass


class AccountError(ModelError):
    """The account or its payment settings must change before retrying."""

    def __init__(self,message,status_code=502):
        super().__init__(message)
        self.status_code=status_code


STABLE=("campaign_id","当前主角视角编号","当前地点","主线与人物","世界档案","权威角色与战局")
TAIL=("资料摘录","近期对话","输入","引擎上次提示","修正要求","刚才的草稿")


def ordered_payload(payload):
    if not isinstance(payload,dict):return payload
    middle=[key for key in payload if key not in STABLE and key not in TAIL]
    return {key:payload[key] for key in (*STABLE,*middle,*TAIL) if key in payload}


_transport=threading.local()


def open_response(req, *, timeout):
    url=urlsplit(req.full_url)
    if url.scheme not in ("http","https"):raise ValueError("模型服务地址须使用 HTTP 或 HTTPS")
    proxy=urllib.request.getproxies().get(url.scheme)
    if proxy and urllib.request.proxy_bypass(url.netloc):proxy=None
    if proxy and "://" not in proxy:proxy="http://"+proxy
    route=urlsplit(proxy) if proxy else None
    if route and route.scheme!="http":
        return urllib.request.urlopen(req,timeout=timeout)
    origin=(url.scheme,url.hostname,url.port,proxy,timeout)
    conn=getattr(_transport,"connection",None)
    headers=dict(req.header_items())
    path=url.path or "/"
    if url.query:path+="?"+url.query
    if route and url.scheme=="http":path=req.full_url
    proxy_headers={}
    if route and route.username:
        credentials=unquote(route.username)+":"+unquote(route.password or "")
        proxy_headers["Proxy-Authorization"]="Basic "+base64.b64encode(credentials.encode()).decode()
    if conn is None or _transport.origin!=origin:
        if conn:conn.close()
        cls=http.client.HTTPSConnection if url.scheme=="https" else http.client.HTTPConnection
        conn=cls(route.hostname if route else url.hostname,(route.port or 80) if route else url.port,timeout=timeout)
        if route and url.scheme=="https":conn.set_tunnel(url.hostname,url.port or 443,headers=proxy_headers)
        _transport.connection=conn
        _transport.origin=origin
    if route and url.scheme=="http":headers.update(proxy_headers)
    try:
        conn.request("POST",path,body=req.data,headers=headers)
        with conn.getresponse() as response:
            if response.status>=300:
                raise urllib.error.HTTPError(req.full_url,response.status,response.reason,response.headers,None)
            # A complete read releases the socket for the next request and detects truncated bodies.
            return io.BytesIO(response.read())
    except (OSError,http.client.HTTPException,urllib.error.HTTPError):
        conn.close()
        _transport.connection=None
        raise


def _disable_thinking(base, model):
    flag = os.environ.get("MODEX_REVIEWER_DISABLE_THINKING")
    if flag is not None and flag.strip() != "":
        return flag.strip().lower() in ("1", "true", "yes", "on")
    return "deepseek" in f"{base} {model}".lower()


def _retry_delay(cause, attempt):
    if isinstance(cause, urllib.error.HTTPError) and cause.headers:
        raw = cause.headers.get("Retry-After")
        if raw is not None:
            try:
                sec = float(str(raw).strip())
                if sec > 0:
                    return min(sec, 15.0)
            except ValueError:
                pass
    return min(8.0, 0.8 * (2 ** attempt))


def ask(system, payload, *, temperature=0.45, stage="主持", max_tokens=6500):
    for attempt in range(4):
        try:
            return _request(system,payload,temperature=temperature,stage=stage,max_tokens=max_tokens)
        except ModelError as exc:
            cause=exc.__cause__
            is_429=isinstance(cause,urllib.error.HTTPError) and cause.code==429
            transient=cause.code in {408,429,500,502,503,504} if isinstance(cause,urllib.error.HTTPError) else isinstance(cause,(OSError,http.client.HTTPException))
            limit=3 if is_429 else 2 if isinstance(cause,json.JSONDecodeError) else 1 if transient else 0
            if attempt>=limit:raise
            time.sleep(_retry_delay(cause,attempt))


def _parse_json_object(raw):
    if not isinstance(raw, str):
        raise ValueError("响应正文非字符串")
    text = raw.strip()
    if text.startswith("```"):
        first_nl = text.find("\n")
        if first_nl != -1:
            text = text[first_nl + 1:]
        if text.endswith("```"):
            text = text[:-3].strip()
    result = json.loads(text)
    if not isinstance(result, dict):
        raise ValueError("响应 JSON 须为对象")
    return result


def _request(system, payload, *, temperature, stage, max_tokens):
    key = os.environ.get("MODEX_REVIEWER_API_KEY")
    if not key:
        raise ModelError("缺少 MODEX_REVIEWER_API_KEY，请配置环境变量并重启服务。")
    base = os.environ.get("MODEX_REVIEWER_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.environ.get("MODEX_REVIEWER_MODEL_ID", "deepseek-flash")
    if "json" not in system.lower():
        system+="\n请返回一个 JSON 对象。"
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {
            "role": "user", "content": json.dumps(ordered_payload(payload), ensure_ascii=False)}],
        "response_format": {"type": "json_object"}, "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if _disable_thinking(base, model):
        body["thinking"] = {"type": "disabled"}
    req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    started = time.perf_counter()
    usage = {}
    ok = False
    try:
        with open_response(req, timeout=60) as response:
            envelope = json.load(response)
            if not isinstance(envelope, dict):
                raise ValueError("响应外层应为对象")
            reported = envelope.get("usage")
            if isinstance(reported, dict):
                usage = {k: v for k, v in reported.items() if type(v) is int and v >= 0}
            reply = envelope["choices"][0]
            if not isinstance(reply, dict):
                raise ValueError("响应缺少有效的候选回复")
        if reply.get("finish_reason") == "length":
            raise ModelError("主持回复超长，请重试本回合。")
        result = _parse_json_object(reply["message"]["content"])
        ok = True
        return result
    except urllib.error.HTTPError as exc:
        if exc.code==402:
            raise AccountError("模型服务返回 HTTP 402，当前 MODEX 配置的账户或网关未接受这次付费调用。请检查余额、套餐或额度。恢复后可继续同一回合。",exc.code) from exc
        if exc.code in (401,403):
            raise AccountError(f"模型服务返回 HTTP {exc.code}，请检查 MODEX 凭证和所选模型的访问权限。配置恢复后可继续同一回合。",exc.code) from exc
        raise ModelError(f"模型服务返回 HTTP {exc.code}。可从本回合继续。") from exc
    except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError) as exc:
        raise ModelError("模型服务连接或响应格式异常，可从本回合继续。") from exc
    finally:
        callback = _observer.get()
        if callback:
            callback({"stage":stage,"ms":round(1000*(time.perf_counter()-started)),
                      "input":usage.get("prompt_tokens"),"output":usage.get("completion_tokens"),
                      "cached":usage.get("prompt_cache_hit_tokens"),"ok":ok})
