import re

_OPEN_SIMPLE = re.compile(
    r"^(?:(?:那(?:就)?|好(?:的|嘞|啊|吧)?|行(?:啊|吧)?|嗯)[，,\s]*)?"
    r"(?:(?:我(?:们)?|咱们|大家)?(?:已经|现在|这就|可以|想|要|打算|赶紧|快点)?)?"
    r"(?:准备好了|可以出发了?|开始(?:冒险|战役)?|出发|启程|动身|上路|走)"
    r"(?:吧|了|啦)?"
    r"(?:[，,\s]*(?:天刚亮|趁早|早点|正好|赶紧|快点)*(?:赶路|出发|启程|动身|上路|走|开始(?:冒险|战役)?)(?:吧|了|啦)?)?$"
)


def opening_request(text):
    clean = text.strip().rstrip("。！!").strip()
    if not clean or "?" in clean or "？" in clean:
        return False
    return bool(_OPEN_SIMPLE.fullmatch(clean))
