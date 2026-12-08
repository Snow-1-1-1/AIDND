"""Project the current player's recorded places onto their campaign atlas."""
import re
from books import adventure_maps

# Pixel landmarks on the 694 x 950 reference rendering of the player sheet.
# Unlabelled dungeon sites are registered against the matching coast and town symbols.
POINTS = {
    "无冬城": (151, 459), "高路南段": (245, 590), "三猪小径岔口": (272, 705),
    "三猪小径弯道": (322, 698), "克拉摩窝点": (299, 681), "凡达林": (397, 740),
    "雷树废墟": (285, 443), "克拉摩堡": (386, 578), "回声洞": (474, 735),
}
ROUTE = [(0,151,459),(8,172,498),(16,208,535),(24,245,590),
         (36,265,651),(48,272,705),(54,296,700),(60,322,698)]
ALIASES = {
    "凡达林": ("潘达林","Phandalin","巴森补给","石丘旅馆","狮盾商行","沉睡巨人"),
    "克拉摩窝点": ("克拉格爪藏身之地","克拉格莫洞穴","克拉摩洞穴"),
    "红标帮窝点": ("红标帮地窖","红标帮藏身地","崔森德庄园地窖"),
    "克拉摩堡": ("克拉摩城堡","克拉格爪城堡"), "回声洞": ("波纹洞","回音洞"),
    "雷树废墟": ("雷霆树","桑德树废墟"), "三猪小径弯道": ("三猪小径 · 弯道","地精伏击"),
}


def site(place, names):
    # The most specific actual location wins over its enclosing town.
    for part in [*reversed(place.split(" · ")), place]:
        for name in names:
            if any(part.startswith(alias) for alias in (name, *ALIASES.get(name, ()))):
                return name
    return None


def route_point(miles):
    miles = min(60, max(0, miles))
    for (a,x,y),(b,u,v) in zip(ROUTE, ROUTE[1:]):
        if miles <= b:
            t = (miles-a)/(b-a)
            return x+(u-x)*t, y+(v-y)*t


def point(pixel, label, detail=""):
    return {"x":pixel[0]/694, "y":pixel[1]/950, "label":label, "detail":detail}


def atlas(state, world, messages=(), notes=()):
    book = world.get("campaign_id") or state.get("campaign_id","lost_mine")
    maps = adventure_maps.catalog(book)
    region = next((m for m in maps if m.kind=="world"), None)
    locals_ = [m for m in maps if m.kind=="local"]
    current = world.get("location") or state.get("scene_location") or state.get("travel",{}).get("hero_last",{}).get("location","")
    history = {m["scene_place"] for m in messages if m.get("role")=="assistant" and
               m.get("scene_place") and not m.get("withheld") and not m.get("scene_relay")}
    history.update(n["place"] for n in notes if n.get("place"))
    route = state.get("road_journey",{})
    travelling = bool(current and current == route.get("at") and isinstance(route.get("miles"),(int,float)))
    missing = set()

    def entry(m):
        url = f"/api/maps/{book}/{m.id}" if m.exists else None
        if not url:
            missing.add("/".join(m.asset.parts[:3])+"/")
        return {"id":m.id,"title":m.title,"url":url}

    def local_name(m):
        # Printed maps commonly prefix their location with a chapter/figure number.
        return re.sub(r"^地图\s*[\d.]+\s*[:：]\s*", "", m.title)

    aliases = []
    for m in locals_:
        name = local_name(m)
        canonical = next((k for k,v in ALIASES.items() if name in v), name)
        aliases.extend((alias.casefold(),m) for alias in (canonical,*ALIASES.get(canonical,())) if alias)
    aliases.sort(key=lambda pair:len(pair[0]), reverse=True)

    def local_at(place):
        for part in [*reversed(place.casefold().split(" · ")), place.casefold()]:
            for alias,m in aliases:
                if part.startswith(alias):
                    return m
        return None

    here = local_at(current)
    visited = {local_at(p) for p in history | {current}}
    local_rows = [entry(m) for m in locals_ if m in visited]
    local = next((r for r in local_rows if here and r["id"]==here.id),None)
    region_row = None
    if region:
        region_row = dict(entry(region),pin=None,markers=[])
        if book=="lost_mine":
            known = {"无冬城","凡达林"}
            for place in history | {current}:
                if place and (name:=site(place,POINTS)):
                    known.add(name)
            miles = route.get("miles",0)
            if isinstance(miles,(int,float)):
                known.update(k for threshold,k in [(24,"高路南段"),(48,"三猪小径岔口"),(60,"三猪小径弯道")] if miles>=threshold)
            if travelling:
                region_row["pin"] = point(route_point(miles),current,f"护送已行 {miles:g} 里")
            elif name:=site(current,POINTS):
                region_row["pin"] = point(POINTS[name],current)
            elif here and here.title=="红标帮窝点":
                region_row["pin"] = point(POINTS["凡达林"],current)
            elif current and not here and isinstance(route.get("miles"),(int,float)):
                region_row["pin"] = point(route_point(miles),current,f"护送已行 {miles:g} 里")
            elif current and "三猪小径" in current:
                region_row["pin"] = point(POINTS["三猪小径弯道"],current)
            elif current and ("高路" in current or "大公路" in current):
                region_row["pin"] = point(POINTS["高路南段"],current)
            region_row["markers"] = [point(xy,name) for name,xy in POINTS.items() if name in known]
    if maps and not region and not local_rows and not any(m.exists for m in maps):
        missing.update("/".join(m.asset.parts[:3])+"/" for m in maps)
    return {"world_map":region_row,"local_map":local,"unlocked_locals":local_rows,
            "default_tab":"local" if local else "world",
            "missing_hint":"请将玩家版地图放入 "+"、".join(sorted(missing)) if missing else ""}
