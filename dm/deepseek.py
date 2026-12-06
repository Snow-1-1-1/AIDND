"""The only outbound network client; credentials never leave this module."""
import http.client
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


def ask(system, payload, *, temperature=0.45, stage="主持", max_tokens=6500):
    for attempt in range(2):
        try:
            return _request(system,payload,temperature=temperature,stage=stage,max_tokens=max_tokens)
        except ModelError as exc:
            cause=exc.__cause__
            transient=cause.code in {408,429,500,502,503,504} if isinstance(cause,urllib.error.HTTPError) else isinstance(cause,(OSError,http.client.HTTPException))
            if attempt or not transient:raise
            time.sleep(.6)


def _request(system, payload, *, temperature, stage, max_tokens):
    key = os.environ.get("MODEX_REVIEWER_API_KEY")
    if not key:
        raise ModelError("缺少 MODEX_REVIEWER_API_KEY，请配置环境变量并重启服务。")
    base = os.environ.get("MODEX_REVIEWER_BASE_URL", "https://api.deepseek.com").rstrip("/")
    if "json" not in system.lower():
        system+="\n请返回一个 JSON 对象。"
    body = {
        "model": os.environ.get("MODEX_REVIEWER_MODEL_ID", "deepseek-flash"),
        "messages": [{"role": "system", "content": system}, {
            "role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        "response_format": {"type": "json_object"}, "max_tokens": max_tokens,
        "temperature": temperature, "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    started = time.perf_counter()
    usage = {}
    ok = False
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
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
        result = json.loads(reply["message"]["content"])
        if not isinstance(result, dict):
            raise ValueError()
        ok = True
        return result
    except urllib.error.HTTPError as exc:
        if exc.code==402:
            raise AccountError("DeepSeek 返回 HTTP 402，当前 MODEX 配置的账户或网关未接受这次付费调用。请检查余额、套餐或额度。恢复后可继续同一回合。",exc.code) from exc
        if exc.code in (401,403):
            raise AccountError(f"DeepSeek 返回 HTTP {exc.code}，请检查 MODEX 凭证和所选模型的访问权限。配置恢复后可继续同一回合。",exc.code) from exc
        raise ModelError(f"DeepSeek 返回 HTTP {exc.code}。可从本回合继续。") from exc
    except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError) as exc:
        raise ModelError("DeepSeek 连接或响应格式异常，可从本回合继续。") from exc
    finally:
        callback = _observer.get()
        if callback:
            callback({"stage":stage,"ms":round(1000*(time.perf_counter()-started)),
                      "input":usage.get("prompt_tokens"),"output":usage.get("completion_tokens"),
                      "cached":usage.get("prompt_cache_hit_tokens"),"ok":ok})

