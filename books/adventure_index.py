"""Local, read-only context lookup for the DM's adventure manuscript."""
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
import re


NUMBERED = re.compile(r"^([A-Za-z]*\d{1,2})(?:[.．、:：]\s*|\s+)(.+)")
INTRO = {"通用特征", "角色等级", "经验值奖励", "游荡怪物"}
NUMBER = r"(\d{1,2}|[一二两三四五六七八九十]{1,3})"
ROOM_REQUEST = re.compile(r"(?:区域|房间|房号|房間|area\s*|#)\s*"+NUMBER+r"(?!\d)|(?<!\d)(?:第\s*)?" +
                          NUMBER+r"\s*(?:号(?:房间?|区域|房门|厅室)|号(?=$|[，。；！？,;!?]|看看)|房间|间房|区(?!域))", re.I)
TRAVEL = re.compile(r"(?<!不)(?<!别)(?:前往|回到|重返|走进|进入|转去|赶往|返回|去往|动身去|改去|去|到)(?!过)")
NEGATED = re.compile(r"(?:不|别|莫|还没|暂缓|假如|如果|听说|据说|传闻|问起)[^，。；！、,;]{0,8}$")
NEARBY = re.compile("相邻|邻近|隔壁|附近.{0,4}(?:房|门|岔路|通道)|通往哪|通向哪|连通|岔路通向")
SPATIAL = re.compile("连通|相通|连接|通道|通向|通往|门|入口|出口|走廊|溪流|毗邻|延伸|望向|竖井|开口|阶梯|楼梯|桥梁|抵达|通行|上方|下方")


def room_number(text):
    if code:=re.search(r"(?<![A-Za-z0-9])([A-Za-z]+\d{1,2})(?![A-Za-z0-9])",text):return code[1].upper()
    if re.fullmatch(r"\s*\d{1,2}\s*", text):
        return int(text)
    hit = ROOM_REQUEST.search(text)
    if not hit:
        return None
    n = next(v for v in hit.groups() if v is not None)
    if n.isdigit():
        return int(n)
    digits = "零一二三四五六七八九"
    n = n.replace("两", "二")
    if "十" in n:
        if n.count("十") != 1:
            return None
        tens, _, ones = n.partition("十")
        if len(tens) > 1 or len(ones) > 1:
            return None
        return (digits.index(tens) if tens else 1)*10+(digits.index(ones) if ones else 0)
    return digits.index(n) if len(n) == 1 else None


@dataclass(frozen=True)
class Section:
    title: str
    line: int
    chapter: str
    site: str
    scene: str
    room: int
    depth: int
    related: tuple

    @property
    def ref(self):
        return f"campaign:L{self.line}"


@lru_cache(maxsize=3)
def catalog(path, stamp):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    headings = []
    for i, line in enumerate(lines):
        hit = re.fullmatch(r"(#{1,6})\s+(.+)", line)
        if not hit:
            continue
        title = hit[2].strip()
        if len(hit[1]) == 1 and title.startswith("附录"):
            break
        headings.append((i, len(hit[1]), title))
    else:
        i = len(lines)
    # Five independently numbered maps are printed with differing heading
    # depths. The first room follows the map introduction in each case.
    maps = set()
    for ix, (_, _, title) in enumerate(headings):
        numbered = NUMBERED.match(title)
        if numbered and int(re.search(r"\d+",numbered[1])[0]) == 1:
            maps.add(next((t for _, d, t in reversed(headings[:ix]) if d <= 3 and t not in INTRO),""))
    result = []
    site = chapter = scene = ""
    room = 0
    for ix, (start, depth, title) in enumerate(headings):
        if depth == 1:
            chapter = title
            site = title
            scene = title
            room = 0
        numbered = NUMBERED.match(title)
        if title in maps:
            site = title
            scene = title
            room = 0
        elif numbered:
            room = int(numbered[1]) if numbered[1].isdigit() else numbered[1].upper()
            scene = numbered[2].strip()
        elif depth <= 3 and title not in INTRO:
            if room:
                site = chapter
            room = 0
            scene = title
        end = headings[ix+1][0] if ix+1 < len(headings) else i
        sentences = re.split(r"[。！？\n]", "\n".join(lines[start+1:end]))
        related = tuple(dict.fromkeys(int(n) for sentence in sentences if SPATIAL.search(sentence)
                                      for n in re.findall(r"(?:area\s*|区域\s*)(\d{1,2})(?!\d)", sentence, re.I)))
        result.append(Section(title, start+1, chapter, site, scene, room, depth, related))
    return result


def sections_for(query, location, trail, people, rows, follow_module):
    starts = [r.line for r in rows]

    def by_ref(ref):
        hit = re.fullmatch(r"campaign:L(\d+)(?::\d+)?", ref or "")
        if not hit:
            return None
        pos = bisect_right(starts, int(hit[1]))-1
        return rows[pos] if pos >= 0 and int(hit[1]) <= starts[-1] else None

    sites = {r.site for r in rows if r.room}

    def named_site(text):
        matches = []
        for site in sites:
            aliases = [site]
            if site.endswith("废墟"):
                aliases.append(site.removesuffix("废墟"))
            for name in aliases:
                if name in text:
                    matches.append((text.rfind(name), site))
        return max(matches)[1] if matches else ""

    def named_scene(text, site):
        matches = [r for r in rows if r.depth <= 3 and r.scene == NUMBERED.sub(r"\2", r.title).strip() and
                   len(r.scene) >= 2 and r.scene in text and (not site or r.site == site)]
        if not matches:
            return None
        ranked = sorted(matches, key=lambda r: (r.scene != r.site, r.depth >
                        1, len(r.scene), bool(r.room)), reverse=True)
        best = ranked[0]
        if any(r.scene == best.scene and (r.site, r.room) != (best.site, best.room) for r in ranked[1:]):
            return None
        return best

    recent = by_ref(trail[-1].get("id")) if trail and follow_module else None
    here = named_site(location)
    local = named_scene(location, here)
    loc_number = room_number(location)
    if here and loc_number is not None:
        local = next((r for r in rows if r.site == here and r.room ==
                     loc_number and NUMBERED.match(r.title)), local)
    if local and local.depth == 1 and local.title not in sites and location != local.title:
        # A homebrew shop situated in a printed town stays its own scene.
        local = None
    if not here and local and local.room:
        here = local.site
    current = local
    previous_place = trail[-1].get("location", "") if trail else ""
    custom_place = not here and not local and re.search(r"[·，,/／]|[城镇村].*(?:街|馆|店|铺)", location)
    if recent and (not custom_place or previous_place == location) and (not here or here == recent.site) and (not local or local.scene == local.site):
        current = recent
    if not here and current:
        here = current.site
    spoken = query.strip()
    navigation_text = re.sub(
        r"(?:不(?:想|再|打算|准备)?|暂不|别|不要|假如|如果|听说过?|问起)(?:去|前往|进入|了解|到|回到)?[^，。；！？,;]{1,35}", " ", spoken)
    # In a journey mentioning both origin and destination, resolve the latter.
    moves = [m for m in TRAVEL.finditer(navigation_text) if not NEGATED.search(navigation_text[:m.start()])]
    target_text = re.split(r"[，。；！？,;]", navigation_text[moves[-1].end():], 1)[0] if moves else ""
    destination = named_site(target_text)
    if not destination:
        stated = named_site(navigation_text)
        if stated and (stated == here or not current and not here or
                       re.search(re.escape(stated)+r"(?:里|内|的)?\s*(?:第|区域|房间|\d|[一二三四五六七八九十]+号)", spoken)):
            destination = stated
    scope = destination or here
    number = room_number(target_text)
    if number is None:
        number = room_number(navigation_text)
    if number is not None and scope not in sites:
        return []
    room_row = next((r for r in rows if number is not None and r.site ==
                    scope and r.room == number and NUMBERED.match(r.title)), None)
    mentioned = named_scene(target_text, scope) if target_text else None
    if not mentioned:
        mentioned = named_scene(navigation_text, scope)
    if not mentioned and target_text and not destination:
        mentioned = named_scene(target_text, "")
    base = room_row or mentioned or (
        current if not destination or current and current.site == destination else None)
    site_row = next((r for r in rows if r.title == scope), None)
    if base and base.title == scope and local and local.room and not moves:
        base = local
    found = []

    def add(row):
        if row and row not in found:
            found.append(row)
    if number is not None and not room_row:
        add(site_row)
        return found
    if base:
        details = [r for r in rows if r.depth > 3 and r.site ==
                   base.site and r.scene == base.scene and r.room == base.room]
        for row in sorted(details, key=lambda r: -len(r.title)):
            if row.title in spoken or (row.title == "宝藏" and re.search("财宝|藏宝|战利品", spoken)):
                add(row)
    if room_row or mentioned:
        add(base)
    candidates = []
    for name, person in people.items():
        if not any(n and n in spoken for n in [name, *person.get("aliases", [])]):
            continue
        history = person.get("history", [])
        if history:
            candidates.append((name, person.get("aliases", []), history))
    if len(candidates) == 1:
        name, aliases, history = candidates[0]
        travel_to_person = bool(target_text and not destination and any(
            n and n in target_text for n in [name, *aliases]))
        for item in reversed(history):
            evidence = by_ref(item.get("source")) or named_scene(
                item.get("place", ""), "" if travel_to_person else scope)
            if evidence and (not scope or evidence.site == scope or travel_to_person):
                add(evidence)
                break
        if scope:
            for row in rows:
                if row.site == scope and row.title == "扮演"+name:
                    add(row)
    if follow_module or local or destination:
        add(base or site_row)
    if base and base.room and number is None and NEARBY.search(spoken):
        for row in rows:
            if row.site == base.site and row.room == base.room:
                for n in row.related:
                    if n != base.room:
                        add(next((r for r in rows if r.site == base.site and r.room == n and NUMBERED.match(r.title)), None))
    return found[:4]


@lru_cache(maxsize=3)
def outline(path, stamp):
    result=[]
    chapter=""
    appendix=False
    for n,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
        match=re.match(r"^(#{1,4})\s+(.{1,100})$",line)
        if not match: continue
        depth=len(match[1]); title=match[2].strip()
        if depth==1:
            chapter=title
            appendix=appendix or title.startswith("附录")
        if not appendix:
            result.append((title,chapter,f"campaign:L{n}:1",depth))
    return result
