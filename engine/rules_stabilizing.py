"""PHB 151, 167, 197–198 and 277. Stability, first aid and Spare the Dying."""
from engine import attacks
from engine import checks
from engine import initiative
from engine import rules_d4
from engine import rules_dmg_options
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_familiar
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_spell_hits
import re

from books import library


NAME = "维生术"
SPELL = "phb:r277-425"
STABLE = "phb:r197-1625"
DEATH = "phb:r197-1167"
MONSTERS = "phb:r198-0"
KIT = "phb:p151"
HEALER = "phb:r167-337"
SCHEMA = ("维生术用cast,target；死亡领域收割者选择两个目标时用targets，两者均须可触及且彼此相距不超过5尺。徒手急救用stabilize,target；使用实际医疗包时加kit:true。"
          "触及必须有现场位置，濒死和稳定都为0 HP，稳定时仍昏迷。"
          "新登场的特殊模组NPC如由DM决定沿用死亡豁免，先查phb:r198-0和该角色的模组条文，再在spawn登记death_rule:'saves'；默认怪物降至0即死亡。")


def death_policy(card, op, sources):
    if "death_rule" not in op:
        return
    checks.require(op["death_rule"] in {"saves","ordinary"}, "须在该角色首次登场时确定死亡规则。")
    if op["death_rule"] == "ordinary":
        return
    module_ref = re.match(r"凡戴尔的失落矿坑.*?第\s*(\d+)\s*行", card.get("source",""))
    refs = {row.get("id") for row in sources if isinstance(row,dict)}
    canonical = library.read("campaign:L"+module_ref[1]) if module_ref else None
    checks.require(canonical and MONSTERS in refs and canonical["id"] in refs,
              "特殊NPC的死亡豁免须在其登场前由DM决定，并核对该角色的模组出处与 PHB 第198页。")
    card["uses_death_saves"] = True


def mark_stable(state, card, action_minutes=0):
    if card.get("status") != "stable" or "wakes_at" not in card:
        card["wakes_at"] = round(state["minutes"] + action_minutes + 60*checks.dice(4), 3)
    card.update(status="stable", death_success=0, death_fail=0)
    card.pop("death_due",None)


def time_until(state, finish, out):
    """Outside initiative, give emergency actions at a round boundary their normal turn."""
    while not state["combat"].get("active"):
        due = {key:card.setdefault("death_due",round(state["minutes"]+.1,2))
               for key,card in rules_effects.all_units(state).items() if card["status"]=="dying"}
        earliest = min(due.values(),default=finish)
        if earliest >= finish:
            break
        if earliest > state["minutes"]:
            initiative._clock_step(state,round(earliest-state["minutes"],2),out)
        for key,when in due.items():
            if when == earliest and checks.actor(state,key)["status"]=="dying":
                initiative.death_roll(state,key,out)
    initiative._clock_step(state,round(finish-state["minutes"],2),out)


def touch(state, origin, target, op):
    unit = checks.actor(state, target)
    checks.require(unit["status"] != "dead", "目标已死亡，稳定伤势无法使死者复活。")
    checks.require(all(rules_dragonborn.present(state, key, checks.actor(state,key)) for key in (origin,target)),
              "施术者与目标须在同一现场。")
    if target != origin:
        positions = (state["combat"].get("positions", {}) if state["combat"].get("active") else
                     state.get("scene_positions", {}).get(state.get("scene_location",""), {}))
        here, there = positions.get(origin), positions.get(target)
        checks.require(here is not None and there is not None and attacks.distance(state, origin, target) <= 5,
                  "需要已确认的位置以实际触及目标，请先靠近。")
        rules_d4.clear_path(state, op, origin, target, here, there)
    return unit


def receipt(card):
    return f"{card['name']}的伤势稳定，生命值仍为0，继续昏迷；暂时无需死亡豁免。"


def cast(state, op, out, origin, action_minutes=0):
    ids = rules_d4.targets(op)
    if len(ids)!=1:
        caster=checks.actor(state,op.get("actor","hero"))
        checks.require(len(ids)==2 and rules_dmg_options.has(caster,"收割者"),"维生术只能触碰一个生物，除非具有收割者。")
        positions=(state["combat"]["positions"] if state["combat"].get("active") else
                   state.get("scene_positions",{}).get(state.get("scene_location",""),{}))
        checks.require(all(t in positions for t in ids) and attacks.distance(state,*ids)<=5,
                  "两个收割目标必须彼此相距5尺以内。")
    for target in ids:
        stabilize_target(state,op,out,origin,target,action_minutes)


def stabilize_target(state,op,out,origin,target,action_minutes):
    patient = touch(state, origin, target, op)
    checks.require(patient["hp"] == 0 and patient["status"] in {"dying", "stable"}, "维生术的目标必须是生命值为0的活体。")
    if rules_forms.active(patient):
        # Both supported transformation families use a registered beast profile.
        creature = "野兽"
    elif target in state["party"]:
        creature = "类人生物"
    else:
        creature = rules_spell_hits.monster_traits(patient.get("source",""))[0]
        if rules_familiar.own(state, target):
            creature = checks.actor(state, target).get("creature_type") or creature
    checks.require(creature, "请先核实该生物的数据块及其生物类型。")
    if re.search(r"亡灵|不死|构装|构造", creature):
        out.append(f"{patient['name']}属于{creature}，维生术对其无效。")
        return
    mark_stable(state, patient,action_minutes)
    out.append(receipt(patient))


def first_aid(state, key, op, out):
    if op.get("kit"):
        return rules_feat_support.medical(state, key, {**op, "mode":"stabilize"}, out)
    patient = touch(state, key, op.get("target"), op)
    checks.require(patient["hp"] == 0 and patient["status"] == "dying", "急救稳定伤势需要一名濒死的昏迷目标。")
    initiative.spend(state, key, "action")
    success = checks.resolve_check(state, {"actor":key, "target":op["target"], "ability":"wis", "skill":"医药",
                                      "dc":10, "reason":"急救"}, out)
    if success:
        mark_stable(state, patient,0 if state["combat"].get("active") else .1)
        out.append(receipt(patient))
    else:
        out.append(f"{patient['name']}仍在濒死，生命值为0。")
    if not state["combat"].get("active"):
        initiative.clock(state,.1,out)


def verify_scene(draft, state, ops):
    """Keep a narrator's descriptions of the patient consistent with the saved outcome."""
    targets = set()
    for op in ops:
        if op.get("op") == "stabilize" or op.get("op") == "cast" and op.get("spell") == NAME:
            targets.update(op.get("targets") or ([op["target"]] if op.get("target") else []))
    if not targets:
        return
    narration = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"', "", draft.get("observations",""))
    for key in targets:
        patient = checks.actor(state,key)
        if patient["status"] not in {"dying","stable","dead"}:
            continue
        aliases = [patient["name"]]
        if key == "companion":aliases.append("同伴")
        if key == "hero":aliases.append("你")
        subject = "(?:"+"|".join(re.escape(n) for n in aliases)+")"
        # Only positive statements of completed changes with an explicit patient.
        verb = r"(?:睁开(?:了)?(?:双眼|眼睛|眼)|苏醒(?:了|过来)|醒(?:了|来|过来)|恢复(?:了)?意识|坐起身|站起身|恢复(?:了)?[一二三四五六七八九十\d]+\s*(?:点生命值|点HP))"
        if re.search(subject+r"(?:也|就|已经|随即|随后|终于|慢慢|缓缓|立刻|重新|顿时|逐渐)*"+verb,narration):
            raise ValueError(f"{patient['name']}当前{patient['hp']} HP。叙述须与实际意识及生命值一致。")


def evidence(sid):
    row = library.read(sid)
    body = row["text"]
    if sid == KIT:
        quote = re.search(r"医疗包\s*Healer[’']s Kit。.*?检定。", body, re.S)[0]
    else:
        quote = "\n".join(body.splitlines()[2:]).strip()
    return row, {"id":sid, "title":row["title"], "quote":quote[:500]}


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
