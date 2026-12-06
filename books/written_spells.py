
"""Identify the spell names recorded on an actual scroll or spellbook."""
import re
from functools import lru_cache
from books.catalog import spell_details


@lru_cache(maxsize=1)
def spell_names():
    return set(spell_details())


def written_spells(item):
    """Accept identified scrolls and enumerated spellbooks, never arbitrary labels containing a spell."""
    if not isinstance(item,str):return "",()
    cleaned=item.strip()
    names=spell_names()
    for suffix in ("法术卷轴","卷轴","法术书"):
        if cleaned.endswith(suffix):
            name=cleaned[:-len(suffix)].strip("《》「」 ")
            if name in names:return ("book" if suffix=="法术书" else "scroll"),(name,)
    match=re.fullmatch(r"(?P<label>法术卷轴|卷轴|[\w·]{0,36}法术书)(?:（(?P<cn>[^（）()]+)）|\((?P<en>[^（）()]+)\)|[：:](?P<bare>[^（）()]+))",cleaned)
    if not match:return "",()
    titles=tuple(n.strip(" 《》「」") for n in re.split(r"[、，,；;]",match["cn"] or match["en"] or match["bare"]))
    if not titles or not all(n in names for n in titles):return "",()
    if match["label"].endswith("法术书"):return "book",titles
    return ("scroll",titles) if len(titles)==1 else ("",())


BOOK = "phb:r114-301"
