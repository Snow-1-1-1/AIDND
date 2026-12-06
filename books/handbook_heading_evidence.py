"""Check a named heading against printed PDF columns before counting it."""
import re
import unicodedata
from os.path import commonprefix

from books import handbook_titles
from books import library


def _spelling(text):
    # Keep quotation marks: the same words in a sentence can name a table.
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


_COUNT = re.compile(r"同名|(?:几个|多少|几处).{0,12}标题|标题.{0,15}(?:几个|多少|几处)")


def requested(question):
    return bool(_COUNT.search(question))


def evidence(question, books):
    if not requested(question):
        return []
    # A later subquestion may intentionally identify just one of the titles
    # being counted, for example a named table and a roll on that table.
    relevant = next((s for s in re.split(r"[。？！；!?;]", question)
                     if requested(s) and handbook_titles.groups(s, books)), question)
    results = []
    for rows in handbook_titles.groups(relevant, books).values():
        locations = []
        for sid, kind, name, parent, page, _, _ in rows:
            source = library.read(sid)
            lines = [s.strip() for s in source["text"].splitlines() if s.strip() and not s.startswith("〔PDF p")]
            if not lines:
                continue
            label = _spelling(lines[0])
            layout = library.read(f"{kind}:p{page}:layout")
            # Poppler's physical view retains a wide space between the columns.
            cells = [cell.strip() for line in layout["text"].splitlines()
                     for cell in re.split(r"\s{3,}", line.strip()) if cell.strip()]
            exact = next((cell for cell in cells if _spelling(cell) == label), "")
            continuation = _spelling("".join(lines[1:3]))
            matches = [cell for cell in cells if label in _spelling(cell) and _spelling(cell) != label]
            embedded = max(matches,key=lambda cell:len(commonprefix((_spelling(cell).partition(label)[2],continuation))),default="")
            if exact and _spelling(name) == label:
                status, witness = "独立印刷行", exact
            elif embedded and (re.fullmatch(r'[“‘「《"].+[”’」》"]', lines[0]) or
                               re.search(r"[，。！？；：]", embedded) and not _spelling(embedded).startswith(label)):
                status, witness = "正文提及", embedded
            else:
                status, witness = "版式未能确认", exact or embedded
            locations.append({"原名": name, "上层": parent, "条目ID": sid, "物理页": page,
                              "版式来源": layout["id"], "版式判定": status, "连续原行": witness})
        if locations:
            ruled = all(x["版式判定"] != "版式未能确认" for x in locations)
            results.append({"检索条目": locations,
                            "可确认的独立行数": sum(x["版式判定"] == "独立印刷行" for x in locations) if ruled else None})
    return results


def check(answer, groups):
    if len(groups) != 1 or groups[0]["可确认的独立行数"] is None:
        return
    printed = groups[0]["可确认的独立行数"]
    digits = "零一二三四五六七八九十"
    numerals = r"(\d+|[一二两三四五六七八九十])"
    for pattern in (numerals + r"(?:个|处|种)(?:不同的?)?(?:同名)?(?:写法|标题)",
                    r"(?:同名)?标题[^，。？！；、,.;!?]{0,8}(?:有|共|出现)\s*" + numerals + r"(?:个|处|种)"):
        for match in re.finditer(pattern, answer):
            raw = match[1].replace("两", "二")
            value = int(raw) if raw.isdigit() else digits.index(raw)
            if value != printed:
                raise ValueError(f"请按书页版式核对。本次所指位置有 {printed} 个独立印刷标题，正文中引用的表名不另计。")
