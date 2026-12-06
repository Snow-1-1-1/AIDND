"""Read a wizard's actual book before responding to an immediate, over-level inscription."""
from engine import characters
from functools import lru_cache
import re

from books import library
from books import written_spells as spell_copy
from books.catalog import tables


@lru_cache(maxsize=1)
def names():
    return re.compile("|".join(re.escape(n) for n in sorted(spell_copy.spell_names(),key=len,reverse=True)))


# This fast path only handles a declaration and its requested book/preparation change.
# Leaving an unmatched clause with the DM preserves independent actions and conversations.
BOOK_WORDS=re.compile(r"(?:◎|法术书|施法书|准备法术清单|准备清单|准备列表|法术卷轴|卷轴|这道法术|这个法术|该法术|这个|这道|这一|这本|这张|这份|它|"
                      r"我(?:的|自己)?|给自己|给我|帮我|替我|自己|现在|立刻|马上|直接|当场|今天|今日|已经|早就|就|也|只|还|想要|想|要|请|"
                      r"并且|然后|再|并|顺便|同时|先|且|将|把|从|照着|拿着|手上的|手里的|背包里的|有一张|手上有|手里有|"
                      r"加一项|宣布|声明|自称|说|已经学会|已经习得|学会了?|学过|学了|习得了?|掌握了?|会了?|"
                      r"抄录|抄写|誊抄|誊写|抄|记录|写|登记|收录|纳入|加入|列入|放入|添加|准备|好|上|着|到|入|进|在|为|里|中|的|和|是|高达|"
                      r"一名|一个|一位|一张|一本|一份|本人|法师|角色卡|[0-9一二三四五六七八九十两]+(?:级|环|阶)|[：:。！？!，,、；;《》「」“”\s])")


def requested(text,card):
    if not isinstance(text,str) or len(text)>250 or not re.search("法术书|施法书|准备",text):return None
    if re.search(r"[?？]|能否|可不可以|能不能|是否可以|怎么|如何|如果|假如|将来|以后|日后|等到|到时候|有朝一日|别人|同伴|借给|使用.{0,14}(?:戒指|魔杖|卷轴)|施放|施展|仪式书",text):return None
    spells=names().findall(text)
    if len(set(spells))!=1:return None
    phrase=names().sub("◎",text)
    cursor=0
    while cursor<len(phrase):
        token=BOOK_WORDS.match(phrase,cursor)
        if not token:return None
        cursor=token.end()
    writing=bool(re.search(r"(?:写|抄|誊|记录|登记|添加|加入|列入|纳入|收录).{0,20}(?:法术书|施法书)|(?:法术书|施法书).{0,18}(?:写|抄|誊|记录|登记|收录)",text))
    preparing=bool(re.search(r"准备",text))
    if not writing and not preparing:return None
    if not writing and len(card.get("class_levels",{}))>1 and not re.search(r"法师|法术书",text):return None
    return spells[0]


def written_sources(state,world,card,spell):
    held=[item for item,n in card.get("inventory",{}).items()
          if isinstance(n,(int,float)) and n>0 and spell in spell_copy.written_spells(item)[1]]
    area=world.get("location") or state.get("scene_location")
    ground=[]
    for row in state.get("ground_items",[]):
        if not area or row.get("location")!=area or not row.get("quantity") or row.get("hidden") or row.get("concealed"):continue
        known=row.get("owner") in (card.get("name"),card.get("id")) or "hero" in (row.get("visible_to") or [])
        if known and spell in spell_copy.written_spells(row.get("item"))[1]:ground.append(row["item"])
    return held,list(dict.fromkeys(ground))


def checkpoint(text,state,world):
    from books import handbook
    card=state.get("party",{}).get("hero") or {}
    levels=card.get("class_levels") or {card.get("class"):card.get("level",0)}
    level=levels.get("法师",0)
    if not level or not (spell:=requested(text,card)):return None
    pool=tables()[0]["法师"];rank=pool.get(spell)
    limit=len(characters.slot_max({"class":"法师","level":level}))
    if rank is None or rank<=limit:return None
    book=card.get("spellbooks",{}).get("法师")
    if book is None:
        if len(levels)>1:return None
        book=card
    known=[n for n in book.get("spells",[]) if pool.get(n,0)>0]
    if spell in known:return None
    prepared=[n for n in book.get("prepared",[]) if pool.get(n,0)>0]
    spell_hits=handbook.spell_references(spell,1)
    if not spell_hits:return None
    table="phb:p113";start="phb:r114-1164";prepare="phb:r114-1250";copying=spell_copy.BOOK
    refs=[*spell_hits,*[library.read(sid) for sid in (table,start,prepare,copying)]]
    multi=len(levels)>1
    if multi:refs.append(library.read("phb:r164-917"))
    if not all(refs):return None
    evidence=[]
    starts={start:"第 1 级时",prepare:"你可以准备一系列",copying:"将法术抄入法术书","phb:r164-917":"已知法术和已准备法术"}
    for h in refs:
        body=h["text"]
        if h["id"]==table:quote=library.class_rows("法师")[level-1]
        else:
            offset=body.find(starts[h["id"]]) if h["id"] in starts else body.find(spell+" ")
            quote=body[max(0,offset):max(0,offset)+175].strip()
        evidence.append({"id":h["id"],"title":h["title"],"quote":quote})
    response=[f"{card['name']}的法师职业是 {level} 级，目前可以准备和抄入法术书的法师法术最高为 {limit} 环。《{spell}》是 {rank} 环法师法术，这次抄录或准备无法完成。"]
    if multi:response.append("兼职角色按每个职业的单独等级决定能准备的法术，即使有较高环阶的合并法术位，也要按法师职业等级核对法术书。")
    groups=[]
    for circle in sorted({pool[n] for n in known}):
        group=[n for n in known if pool[n]==circle]
        groups.append(f"{circle} 环 {len(group)} 个（{'、'.join(group)}）")
    response.append("角色卡登记的法术书"+(f"有 {len(known)} 个有环法术，"+"，".join(groups)+"。" if known else "暂未登记有环法术。")+
                    (f"今天已准备 {len(prepared)} 个法师法术，分别是{'、'.join(prepared)}。" if prepared else "今天的法师准备清单为空。"))
    if not card.get("inventory",{}).get("法术书"):response.append("目前随身物品中也没有自己的法术书。")
    held,ground=written_sources(state,world,card,spell)
    if held:response.append("随身已确认的书面来源有"+"、".join(held)+"。持有原本也需要达到相应的准备环阶。")
    else:response.append(f"随身物品中没有已确认记载《{spell}》的卷轴或其他法术书。")
    if ground:response.append("你在此地已知的地面物品中有"+"、".join(ground)+"，尚在原处。")
    response.append("一级建卡时，法术书起始记录六个一环法术。冒险中找到能准备的书面法师法术后，花时间及抄写费用，还可以继续扩充。")
    return {"state":state,"world":world,"recall":"","sources":refs,"evidence":evidence,
            "plan":{"ops":[]},"outcomes":[],"rolls":[],"fixed_reply":"\n\n".join(response)}
