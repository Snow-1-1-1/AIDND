from books import library

def get_catalog():
    from dm import player_catalog
    return player_catalog.catalog()


def get_reference(id: str):
    if id.partition(":")[0] not in library.LABELS:
        raise LookupError("未找到可查阅的规则。")
    if "#c" in id:
        from books.spell_clauses import read
        clause=read(id)
        if not clause:raise LookupError("未找到该法术条款。")
        if ":L" in clause["source"]:
            return {"id":id,"kind":id.partition(":")[0],"title":clause["spell"]+" · "+clause["kind"],
                    "text":"\n".join(p["quote"] for p in clause["parts"]),"full_id":clause["source"]}
        pages="、".join(str(p["page"]) for p in clause["parts"])
        parts=[f"〔PDF 第 {p['page']} 页〕\n{p['quote']}" for p in clause["parts"]]
        if clause["context"]:parts.insert(0,clause["context"])
        return {"id":clause["id"],"kind":"phb","title":f"{clause['spell']} · 玩家手册第 {pages} 页","text":"\n\n".join(parts),"full_id":clause["source"]}
    hit = getattr(library,"read",library.entry)(id)
    if not hit or (hit.get("kind") not in {"phb","dmg","monster",*library.OPTIONAL} and not library.adventure_item_entry(hit)):
        raise LookupError("未找到该条目。")
    return {k:hit[k] for k in ("id","title","text","kind")}

def find_references(q: str):
    from dm import handbook_service as handbook
    hits=handbook.query_hits(q)
    return [{"id":h["id"],"title":h["title"]} for h in hits if h["kind"] in handbook.PUBLIC_BOOKS][:5]
