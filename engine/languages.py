from books import library
from functools import lru_cache
import re




DIALECTS=("气族语","水族语","火族语","土族语")


def family(name):return "原初语" if name in DIALECTS else name


def approved_linguist_languages(state,role,identity):
    ruling=state.get("linguist_ruling",{})
    return ruling.get("languages",[]) if role=="hero" and ruling.get("identity")==identity else []


STANDARD_LANGUAGES={"通用语","矮人语","精灵语","巨人语","侏儒语","地精语","半身人语","兽人语"}


STANDARD="phb:r123-324"


EXOTIC="phb:r123-578"


SECRET={"盗贼黑话":"phb:r96-497","德鲁伊语":"phb:r66-111"}


TABLES=((STANDARD,"标准语言"),(EXOTIC,"特种语言"))


SCRIPTS=("通用语","矮人语","精灵语","天界语","龙语","炼狱语")


@lru_cache(maxsize=2)
def _rows(stamp):
    """Read both tables from the validated PHB section, including the wrapped Deep Speech row."""
    from engine import rules_build as build
    names="|".join(map(re.escape,build.LANGUAGES))
    rows={}
    for ref,group in TABLES:
        body=library.read(ref)["text"].split("〔",1)[-1].split("*深渊语",1)[0]
        matches=list(re.finditer(r"^("+names+r")\s+(?!Languages)",body,re.M))
        for idx,match in enumerate(matches):
            name=match[1];line=body[match.end():matches[idx+1].start() if idx+1<len(matches) else None]
            # The last Chinese language name is the script. Standard rows also print English names.
            script=re.search(r"("+"|".join(SCRIPTS)+r"|—)\s*(?:[A-Z][A-Za-z ]*)?\s*$",line)
            if not script:continue
            speakers=line[:script.start()].strip()
            speakers=re.sub(r"^[A-Z][a-z]+\s*","",speakers)
            speakers=re.sub(r"\s*[A-Za-z][A-Za-z ]*","",speakers).replace("\n","").strip()
            rows[name]={"name":name,"category":group,"speakers":speakers,"script":script[1],"ref":ref}
    return rows


def table():
    library.prepare()
    return _rows(library._ready)


def voice_line(card):
    """Use the actual indexed block; an open-ended NPC language list stays unspecified."""
    from engine.rules_thoughts import printed
    raw=printed(card.get("source",""))
    match=re.search(r"\*\*语言\*\*[：:]?\s*([^\r\n]+)",raw)
    if not match:return None
    line=match[1].strip()
    # Do not appropriate a small beast's separate racial or spell-mediated channels.
    if "野兽" in "\n".join(raw.splitlines()[:7]):return None
    vocab=set(table())|set(DIALECTS)|set(SECRET)
    vocabulary=sorted(vocab,key=len,reverse=True)
    cannot_speak=bool(re.search(r"不能说话|无法说话|不能讲话|不会说话|无法开口",line))
    understood={n for n in vocabulary if n in line}
    simple=not re.sub("|".join(map(re.escape,vocabulary))+r"|[\s,，、。.;；—–－-]","",line)
    return {"known":understood,"complete":simple,"no_voice":cannot_speak,
            "unknown_language":not simple and not understood,"telepathy":"心灵感应" in line}
