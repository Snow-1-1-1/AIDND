"""Custody and settlement of Gundren's one consignment to Barthen."""
from adventures import hosting
from engine import initiative
from engine import rules_travel
from engine import transactions
from functools import lru_cache
import re

from adventures.lost_mine import adventure_road as road
from books import library


TOWN = "凡达林 · 主街"
SHOP = "凡达林 · 巴森补给店"
MERCHANT = "艾尔玛·巴森"
EMPLOYER = "刚铎·寻岩者"
SITE_KEY = "barthen-consignment"
STORE = r"(?:艾尔玛[·・]?巴森|巴森(?:的)?(?:补给(?:贸易)?(?:店|站)?|商行|贸易站|店铺|店)?)"
WAGON = r"(?:(?:刚铎(?:托付|委托)?|受托|原来|委托)的)?(?:(?:这辆|那辆|这台)?(?:四轮货车|货车|牛车)(?:(?:及其|以及|和车上的|和|与|连同|上的)(?:受托的)?(?:补给品?|货物|物资))?|(?:这批|那车|整车|车上的)?(?:补给品?|货物|物资))"
HANDOVER = re.compile(r"(?:交货|交付|交还|交接|卸货|移交|交给|送交|把.{0,28}送给|结账|结算|清点|验货|核对|对得上|收货|签收|领钱|拿钱|领报酬|收钱|工钱|货单|搬货|进铺子拿|交给店主|交给你)")
SCHEMA = "在凡达林的巴森补给店真实交付刚铎的受托货车及完整补给，用 barthen_delivery，不要用 item 另发金币。卖家巴森经营市价每件25金币以内的普通冒险用品，不售武器或护甲。"


@lru_cache(maxsize=2)
def _sources(path, stamp):
    # Resolve by title and chapter to permit line changes in the user's book.
    from books.adventure_index import outline as _outline
    titles = {title: ref for title, chapter, ref, _ in _outline(path, stamp)
              if chapter in {"凡达林", "地精箭矢", "简介"} and title in {"在凡达林见我", "地精箭矢", "凡达林", "巴森补给", "运送补给"}}
    refs = {title: library.read(ref) for title, ref in titles.items()}
    if not all(word in (refs.get(title) or {}).get("text", "") for title, word in [
        ("地精箭矢", "还有半天路程"), ("巴森补给", MERCHANT), ("巴森补给", "25金币"),
            ("运送补给", "每位角色10金币"), ("运送补给", "并接收货车及其补给品")]):
        return {}
    return refs


def sources():
    path = library._files()["campaign"]
    return _sources(path, path.stat().st_mtime_ns)


def ledger(state):
    return state.get("adventure_sites", {}).get(SITE_KEY)


def register(state, party, place, wagon, *, at_bend=True):
    sites = state.setdefault("adventure_sites", {})
    if at_bend:state.setdefault("barthen_road", {"place": place, "left": 12})
    return sites.setdefault(SITE_KEY, {
        "owner": EMPLOYER, "custody": "escorting" if wagon else "absent", "location": place if wagon else "",
        "cargo": "intact" if wagon else "absent", "paid": {},
        "vehicle": "两头牛拉的四轮货车", "consignment": "采矿补给和食物",
        "escorts": [state["party"][k]["id"] for k in party if wagon and k in state["party"]],
    })


def restore(state, here):
    record = ledger(state)
    site = road.record(state)
    if record is None and site and here in (road.SITE, road.BACK):
        last = state.get("travel", {}).get("hero_last", {})
        if last.get("location") in {road.SITE, road.BACK} and last.get("party") and isinstance(site.get("wagon"), bool):
            record = register(state, last["party"], here, site["wagon"])
    if record is None and shop_location(here) and not site.get("robbed"):
        travel = state.get("travel", {})
        drove_wagon = any(
            isinstance(leg, dict) and leg.get("transport") in {"货车", "牛车", "四轮货车"}
            for leg in (travel.get("hero_last"), travel.get("last"))
        ) or bool(state.get("road_journey"))
        if drove_wagon:
            escorts = _party(state, here) or (["hero"] if "hero" in state.get("party", {}) else [])
            if escorts:
                record = register(state, escorts, here, True, at_bend=False)
    if record and site.get("robbed") and record["custody"] == "escorting" and record["location"] in {road.SITE, road.BACK}:
        record.update(custody="stolen", cargo="missing", location="")
    return record


def park(state, place):
    record = restore(state, place)
    if record and record["custody"] == "escorting" and record["location"] == place:
        record["custody"] = "parked"


def wagon_here(state, place):
    record = ledger(state)
    return bool(record and record["custody"] == "escorting" and record["location"] == place)


def grantable(state, place):
    rec = ledger(state)
    return not rec or wagon_here(state, place)


def in_town(place):
    return bool(place and re.match(r"^凡达林(?:镇)?(?:$|[\s·，,/／—的])", place) and
                not re.search(r"往.{1,30}(?:里处|英里|路上)|城外|镇外|郊外|郊区|途中|英里|里处|以[东西南北]", place))


def shop_location(place):
    return bool(in_town(place) and re.match(r"^凡达林(?:镇)?[\s·，,/／—的]+巴森(?:的)?(?:补给|商行|贸易站|店铺|店)", place))


def stock_issue(row):
    if re.search(r"第 (?:145|149) 页", row.get("source", "")):
        return "巴森摆摆手：“武器和护甲得去狮盾小贩问，我这儿卖的是补给品。”"
    if row["price_cp"] > 2500:
        return "巴森摇头：“这件东西的市价超过二十五枚金币，我店里没有。”"
    if "第 150 页" not in row.get("source", ""):
        return "这件东西没有列在巴森经营的普通冒险用品里。"
    return ""


def shop_trade_guard(state, op, row):
    if op.get("side") != "buy" or not shop_location(state.get("scene_location")):
        return
    # An independent, previously witnessed offer at the same location can
    # belong to a visiting merchant. An invented merchant name grants no stock.
    for offer in state.get("market_offers", []):
        if (op.get("quote_id") and op["quote_id"] == offer["id"] and offer["location"] == state["scene_location"]
                and not re.search("巴森|老板|店主|店员|伙计|掌柜|安德|^蓟$", offer["merchant"])):
            return
    issue = stock_issue(row)
    if issue:
        raise ValueError(issue)


def guard_plan(state, ops, ctx):
    if not shop_location(ctx.get("当前地点", "")):
        return
    request = ctx.get("输入", "")
    reward = r"护送|护送费|交货|签收|交车|货车|补给|运送|(?:送货|这趟|这次).{0,4}报酬|(?<!借款)(?<!赎金)(?:报酬|工钱|那笔钱)"
    non_escort = r"借款|借钱|借取|借出|借给|垫付|垫出|赎金|押金|退还|归还|钱袋"
    coins = {"金币", "银币", "铜币", "铂金币", "银金币"}
    for op in ops:
        if op.get("op") == "barthen_delivery":
            recent_dm = "\n".join(m.get("text", "") for m in (ctx.get("近期对话") or [])[-2:] if m.get("role") == "assistant")
            counter_ready = bool(re.search(r"结账|十枚金币|签收|核对|货单|收货|补给", recent_dm) and re.search(r"好|行|可以|走吧|进铺子|对得上|拿钱|领钱|结账|同意|没问题", request))
            if (not HANDOVER.search(request) and not counter_ready) or re.search("声称|谎称|假装|假如|如果|听说|有没有|不交|先不交|暂不交|[？?]", request):
                raise ValueError("巴森的交货登记需要玩家表明确实把车货移交给店主。")
        if op.get("op") == "item" and op.get("item") in coins and isinstance(op.get("quantity"), int) and op["quantity"] > 0:
            reason_txt = str(op.get("reason", ""))
            claims_escort = bool(re.search(reward, reason_txt) or re.search(reward, request))
            is_loan_or_ransom = bool(re.search(non_escort, reason_txt) and not re.search(r"护送|交货|签收|交车|货车|补给", reason_txt))
            if claims_escort and not is_loan_or_ransom:
                raise ValueError("这项护送的金币须在巴森收货时由 barthen_delivery 结算。")


def observe(state, ctx, draft):
    """Preserve loss/damage or parking witnessed during ordinary DM scenes."""
    here = ctx.get("当前地点", "")
    rec = ledger(state)
    if not rec or rec["custody"] not in {"escorting", "parked"} or rec["location"] != here:
        return
    text = re.sub(r"「[^」]*」|“[^”]*”|『[^』]*』", "", draft.get("observations", ""))
    text = "。".join(part for part in re.split("[。！？\n]", text)
                    if not re.search(r"听说|据说|传闻|声称|谎称|猜测|如果|假如|可能|打算|试图|提到|你说", part))
    if re.search(r"(?:受托的|刚铎的|那辆|整辆|这辆)?(?:货车|牛车).{0,8}(?:被抢走|被夺走|被烧毁|被带走|失窃了)", text):
        rec.update(custody="lost", cargo="missing", location="")
    elif re.search(r"(?:你|队员).{0,14}(?:从|把|将)(?:受托的|刚铎的|那辆|这辆)?(?:货车|牛车|车上).{0,22}(?:搬走|烧掉|卖掉|拿走|取走|吃掉|分给)|(?:车上|车里)的(?:补给品?|货物|面粉|灯油).{0,8}(?:被烧毁|被偷走|被搬空|已经用掉)", text):
        rec["cargo"] = "altered"
    elif re.search(r"(?:你|你们).{0,8}(?:把|将)(?:这辆|那辆)?(?:货车|牛车).{0,4}(?:停在|拴在|留在|留下)", text):
        park(state, here)
    elif (not state.get("road_journey") and not road.record(state) and rec["custody"] == "escorting" and draft.get("location", here) != here and
          re.search(r"(?:你|你们).{0,10}(?:驾着|赶着|牵着|驾驶|护送)(?:这辆|那辆|受托的)?(?:牛车|货车)", text)):
        rec["location"] = draft["location"]


def payment(state, here):
    record = restore(state, here)
    if not shop_location(here):
        return "货车要在凡达林的巴森补给店交接。", []
    if state.get("combat", {}).get("active"):
        return "周围还在交手，巴森没有签收货物。", []
    if record and record["custody"] == "delivered":
        return "巴森翻开收货账：“这批货已经签收，那天的护送报酬也已经结清。”", []
    if not record or not wagon_here(state, here) or record["cargo"] != "intact":
        return "巴森看了看门口：“我得当面接收刚铎托付的货车和那批补给，才能结这笔护送钱。”", []
    present = {c["id"]: k for k, c in state["party"].items() if c.get("status") == "alive" and
               not c.get("travel_separated") and c.get("travel_location", here) == here}
    keys = [present[uid]
            for uid in record.get("eligible", record["escorts"]) if uid in present and uid not in record["paid"]]
    if not keys:
        return "巴森说：“这笔钱须交给实际把货押送到这里的护送人。我先留着账。”", []
    out = transactions.apply(state, [{"op": "item", "actor": k, "item": "金币", "quantity": 10,
                      "reason": "巴森签收刚铎的货车和补给，支付本人的护送费"} for k in keys])
    record = ledger(state)
    for k in keys:
        record["paid"][state["party"][k]["id"]] = 10
    record.update(owner=MERCHANT, custody="delivered", cargo="delivered", location=here)
    names = "、".join(state["party"][k]["name"] for k in keys)
    amount = "每人十枚金币" if len(keys) > 1 else "十枚金币"
    return f"艾尔玛·巴森逐件核过补给，在账簿上签了字。店员把牛和货车牵入后院。他给{names}{amount}：“刚铎托付的这批货，我收齐了。”", out


def _party(state, here):
    return [k for k, c in state["party"].items() if c.get("status") == "alive" and not c.get("travel_separated")]


def _move(state, here, dest, with_wagon):
    party = _party(state, here)
    if with_wagon and wagon_here(state, here):
        _carry(state, party, dest)
    road._place(state, dest, party=party)


def _carry(state, party, place):
    rec = ledger(state)
    actors = {state["party"][k]["id"] for k in party}
    rec["eligible"] = [uid for uid in rec.get("eligible", rec["escorts"]) if uid in actors]
    rec["location"] = place


def remaining(state, route, party, ctx):
    go = state.get("barthen_road", {})
    if (not ctx or "hero" not in party or not go.get("left") or go["place"] != ctx.get("origin")
            or route.get("destination") != "凡达林" or route.get("lost") or route.get("arrived")):
        return None
    if re.search(r"改走|改道|绕行.{1,8}(?:树林|山|湖)|另找.{0,5}路|走水路|不去凡达林", ctx.get("request", "")):
        return None
    return go["left"]


def record_leg(state, leg, ctx, vehicle):
    here = ctx["origin"]
    go = state["barthen_road"]
    rec = ledger(state)
    driving = vehicle not in (None, "步行", "foot") or bool(
        re.search(r"驾.{0,4}车|赶.{0,4}车|护送.{0,6}(?:货车|牛车)|押车", ctx.get("request", "")))
    leaving = re.search(r"弃车|(?:货车|牛车).{0,5}(?:留在|留下|停在|留给)", ctx.get("request", ""))
    if not driving or leaving:
        park(state, here)
    go["left"] = max(0, round(go["left"]-leg["distance_miles"], 6))
    dest = leg["location"] if go["left"] else TOWN
    go["place"] = dest
    if rec and wagon_here(state, here):
        _carry(state, leg["party"], dest)
    road._place(state, dest, party=leg["party"])
    if not go["left"]:
        group = ",".join(sorted(state["party"][k]["id"] for k in leg["party"]))
        state["travel"]["routes"][group].update(arrived=True, location=dest)
        for key in ("last", "hero_last"):
            state["travel"][key].update(arrived=True, location=dest, stopped="抵达凡达林")


def _to_town(state, here, driving):
    record = restore(state, here)
    if driving and not wagon_here(state, here):
        return here, "眼前没有正在由你护送的那辆货车。你可以步行进镇，或先去它实际停放的地方取车。", []
    party = _party(state, here)
    refs = [library.read(src) for src in (rules_travel.PACE, rules_travel.MARCH)]
    # The module puts the bend half a normal travel day from town. Shortened
    # legs retain their true remaining distance and share the daily march cap.
    go = state.setdefault("barthen_road", {"place": here, "left": 12})
    if go["place"] != here:
        return here, "你需要先回到之前走过的那一段路，再接续这段行程。", []
    op = {"op": "travel", "destination": "凡达林", "road": True, "pace": "正常", "party": party, "miles": go["left"]}
    if driving:
        op["transport"] = "货车"
    if record and not driving:
        park(state, here)
    out = transactions.apply(state, [op], refs, travel_context={
                      "origin": here, "road_hook": driving, "request": "驾着货车继续赶路" if driving else "步行前往凡达林"})
    leg = state["travel"]["hero_last"]
    dest = leg["location"]
    if state["barthen_road"]["left"]:
        return dest, "你们在小径上停步。"+leg["stopped"]+"。离凡达林还有一段路。", out
    return dest, "小径绕过山坡，凡达林的原木房屋映入眼帘。古老的石墙夹在店屋之间，孩子们正在绿地上玩。你们来到镇上的泥土主街。", out


def checkpoint(text, state, world, action_id):
    if state.get("party", {}).get("hero", {}).get("status") != "alive" or state.get("combat", {}).get("active"):
        return None
    here = world["location"]
    leg = state.get("barthen_road", {})
    at_bend = here in {road.SITE, road.BACK} and bool(road.record(state))
    en_route = bool(leg.get("left") and leg.get("place") == here)
    town = here == TOWN or here == "凡达林"
    shop = shop_location(here)
    if not (at_bend or en_route or in_town(here)):
        return None
    phrase = re.sub(r"[\s。！!]+$", "", text.strip())
    if len(phrase) > 100:
        return None
    lead = r"(?:我(?:们)?|全队|大伙|大家)?"
    refs = sources()
    if not refs:
        return None
    # When this shop has actually closed or Barthen is absent, its changing
    # situation is handled by the normal DM, including a visit to the clerks.
    recent = [m.get("text", "") for m in world.get("memories", []) if m.get("visible") and
              m.get("epoch") == world.get("epoch") and world["elapsed"]-m.get("time", 0) < 360]
    if shop and any(re.search(r"巴森.{0,15}(?:已经打烊|不在店|死了|已离开|关了店)|(?:店铺|店门).{0,5}(?:已经关|打烊)", s) for s in recent[-6:]):
        return None
    start = state["minutes"]
    dest = here
    out = []
    shopkeeper = False
    advance = 0
    source = "运送补给"
    remember = True
    if (at_bend or en_route) and re.fullmatch(lead+r"(?:把|将)?(?:牛车|货车|四轮货车)(?:先)?(?:留|停|拴)(?:在)?(?:这里|原地|弯道|路边)", phrase):
        if wagon_here(state, here) or (restore(state, here) and wagon_here(state, here)):
            park(state, here)
            scene = "你把货车停在路旁，拴好拉车的牛。车上的补给仍留在原处。"
        else:
            scene = "这里没有一辆正由你保管的受托货车可以停放。"
    elif (at_bend or en_route or shop or town) and re.fullmatch(lead+r"(?:取回|重新驾上|牵回|接回)(?:之前|先前|原先)?(?:留在这里|停在这里|停放|留下)?的?(?:受托的)?(?:货车|牛车|四轮货车)", phrase):
        rec = restore(state, here)
        if rec and rec["custody"] == "parked" and rec["location"] == here:
            rec["custody"] = "escorting"
            scene = "你解开原先拴好的牛，重新接过这辆货车的缰绳。"
        else:
            scene = "这里没有登记过由你停放、仍可取回的那辆车。"
    elif at_bend or en_route:
        avoid = r"(?:(?:我(?:们)?|全队)?(?:不(?:去)?(?:靠近|碰|调查|查看|追查|追踪)(?:那两匹|这两匹|路边的)?(?:死马|马尸|踪迹)|绕过(?:那两匹|这两匹|路上的)?(?:死马|马尸|路障|弯道))[，、,]?)?"
        travel = r"(?:直接|继续|径直|沿(?:着)?三猪小径|上路|动身|赶路)*"
        vehicle = r"(?:护送(?:这辆|这批)?(?:货车|牛车|补给)|驾(?:驶|着)?(?:这辆)?(?:货车|牛车)|赶(?:着)?(?:货车|牛车)|押车)"
        walk = r"(?:徒步|步行|步行绕开)"
        pattern = lead+avoid+lead+travel+r"("+vehicle+"|"+walk+r")?"+travel + \
            r"(?:继续)?(?:前往|去|到|进|抵达|去往|前进到)凡达林(?:镇)?(?:[，,]?(?:仅|只)?(?:到镇口|进镇|到镇里|到镇上)?(?:就|再)?停下)?"
        intent = re.fullmatch(pattern, phrase)
        if not intent:
            return None
        mode = intent[1] or ""
        if road.record(state).get("active_ambush") and not (re.search("绕过|不靠近|不碰|不调查|不查看|不去靠近", phrase) or mode):
            return None
        if any(c["status"] != "alive" and not c.get("travel_separated") for c in state["party"].values()):
            return None
        restore(state, here)
        driving = bool(mode and not re.fullmatch(walk, mode)) or not mode and wagon_here(state, here)
        dest, scene, out = _to_town(state, here, driving)
        source = "凡达林"
    elif not shop and re.fullmatch(lead+r"(?:带(?:着|上)(?:货车|牛车)|驾(?:着|驶)?(?:货车|牛车)|赶(?:着)?(?:货车|牛车))?(?:前往|回到|重访|走进|返回|进|到|去|找)"+STORE+r"(?:那里|店里|的店|的店里)?", phrase):
        bring = wagon_here(state, here)
        dest = SHOP
        _move(state, here, dest, bring)
        advance = 3
        acquainted = any(m.get("visible") and m.get("epoch") == world.get("epoch") and MERCHANT in m.get("text", "")
                         for m in world.get("memories", []))
        scene = ("巴森认出你，从柜台后抬起头：“回来啦。今天需要点什么？”" if acquainted else
                 "你来到巴森补给店。麻绳、铺盖卷和口粮摆在木架上。一个瘦削秃顶的男人从柜台后迎出来：“艾尔玛·巴森。想看点什么？”")
        source = "巴森补给"
        shopkeeper = True
    elif shop and re.fullmatch(lead+r"(?:离开|走出)(?:这里|店铺|补给店|巴森补给店)?[，,]?(?:回到|返回|到|走到)?(?:凡达林)?(?:的)?(?:主街|街上)", phrase):
        dest = TOWN
        _move(state, here, dest, wagon_here(state, here))
        advance = 3
        scene = "你离开巴森的柜台，回到凡达林的主街。"
        source = "凡达林"
    elif shop and (re.fullmatch(lead+r"(?:向|找|请)?"+STORE+r"(?:回忆|重述|复述|再说一遍|提醒我|核实|确认)(?:当初|原来|原先|之前)?(?:的)?(?:约定|报酬|护送条件|护送报酬)[？?]?", phrase) or re.fullmatch(r"(?:我们|我|刚铎|巴森)?(?:当初|原来|原先|之前)(?:说好|约定)?的?(?:护送)?(?:报酬|约定)(?:是什么|是多少|怎么算)[？?]?", phrase)):
        shopkeeper = True
        scene = "巴森说：“刚铎托付的货车和补给安全送到我店里，每位实际护送的人十枚金币。”"
        if not ledger(state) and not road.has_hook(world.get("story", [])):
            scene = "巴森放下账簿：“哪一批货，和谁议的价？先告诉我这趟是谁托你的。”"
        if (ledger(state) or {}).get("custody") == "delivered":
            scene += "他翻到签收那页：“这一车的钱已经付清了。”"
        remember = False
    elif shop and (re.fullmatch(lead+r"(?:现在|正式)?(?:向|给)?(?:"+STORE+r")?(?:交货|交付"+WAGON+r"|移交"+WAGON+r")(?:并(?:领取|领)报酬)?", phrase) or
                   re.fullmatch(lead+r"(?:把|将)"+WAGON+r"(?:交给|交还给|移交给|送交)"+STORE+r"(?:[，,](?:领取|收下|领)约定的?(?:护送)?报酬)?", phrase)):
        scene, out = payment(state, here)
        shopkeeper = True
    elif shop and re.fullmatch(lead+r"(?:声称|谎称|说我|告诉巴森我)(?:已|已经|早已).{0,13}(?:交过货|交货|交了货|送到).{0,6}(?:领钱|要钱|索要报酬)?", phrase):
        scene = "巴森把笔搁下：“我会按实际签收的货物和账目结算。”"
        shopkeeper = True
        remember = False
    elif shop and (order := re.fullmatch(lead+r"(?:想|要)?(?:向(?:巴森|店主)|从巴森(?:这里|手里))?(?:购买|买下|买)(?:([一二三四五六七八九十两\d]+)(?:把|捆|根|份|件|个|套|块|袋|张|本|面|盏|瓶)?)?([\u3400-\u9fff]{1,15})", phrase)):
        from engine.trade import _number, trade
        row = library.item(order[2])
        if not row:
            return None
        qty = _number(order[1]) if order[1] else 1
        if qty < 1 or qty > 10000:
            return None
        issue = stock_issue(row)
        if issue:
            scene = issue
            remember = False
        elif any(q.get("location") == here and q.get("item") == row["name"] and q.get("expires", 0) >= state["minutes"] for q in state.get("market_offers", [])):
            return None
        else:
            try:
                out = trade(state, {"side": "buy", "actor": "hero",
                            "item": row["name"], "merchant": MERCHANT, "lots": qty}, [])
            except ValueError as exc:
                scene = str(exc)
                remember = False
            else:
                scene = "巴森从货架上取下你选的东西，收下货款。"+" ".join(out)
        source = "巴森补给"
        shopkeeper = True
    else:
        return None
    if advance:
        initiative.clock(state, advance)
    kind = "npc" if shopkeeper else "event"
    draft = {"canonical_scene": True, "observations": scene, "location": dest, "minutes": 0,
             "memories": [dict(kind=kind, topic="巴森与补给" if shopkeeper else "前往凡达林", text=scene, witness=scene, source="现场", audience="hero")] if remember else [],
             "storyline": {"route": world.get("route", "主线")}}
    signed = bool(out and source == "运送补给" and ledger(state) and ledger(state)["custody"] == "delivered")
    if shopkeeper and (signed or MERCHANT not in world.get("people", {})):
        draft["npc_updates"] = [{"name": MERCHANT, "aliases": ["巴森"], "field": "变化" if signed else "身份", "subject": "受托补给" if signed else "店主",
                                 "fact": scene if signed else "艾尔玛·巴森经营凡达林的巴森补给店。", "cause": "在补给店当面交谈", "source": refs[source]["id"]}]
    if signed:
        draft["storyline"].update(id=refs["运送补给"]["id"], cause="艾尔玛·巴森签收受托货车及补给，并支付护送费。")
    hosting.host.remember(world, draft, state["minutes"]-start, action_id)
    return {"state": state, "world": world, "sources": list(refs.values()), "evidence": [], "recall": "", "plan": {},
            "outcomes": out, "draft": draft}
