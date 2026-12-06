"""Aid raises current and maximum HP for eight hours (local PHB 211, 205)."""
from engine import checks
from engine import rules_beasts
from engine import rules_conditions
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_familiar
from engine import rules_forms
from engine import rules_hex

NAME = "援助术"
REF = "phb:r211-1998"
STACKING = "phb:p205-s5:1"
SCHEMA = "援助术用 cast.target 或 cast.targets 指定30尺内一至三个实际生物，可包括自己及濒死者。角色卡和时钟自动处理上下限、升环和重叠；不能另加治疗、临时生命、effect 或 book_binding。"


def winner(card):
    effects = [fx for fx in card.get("effects", ()) if "aid_amount" in fx]
    # Insertion order breaks ties for two casts in the same six-second round.
    return max(reversed(effects), key=lambda fx: fx["aid_amount"], default={})


def sync_pool(card, amount, exhausted):
    """Preserve wounds by applying the change in the strongest active bonus once."""
    previous = card.get("aid_bonus", 0)
    delta = amount - previous
    if not delta:
        return
    if amount:
        card["aid_bonus"] = amount
    else:
        card.pop("aid_bonus", None)
    if "unexhausted_max_hp" in card:
        card["unexhausted_max_hp"] += delta
        underlying = card["unexhausted_max_hp"]
        card["max_hp"] = underlying // 2 if exhausted else underlying
    else:
        card["max_hp"] += delta
    if card.get("status") != "dead":
        card["hp"] = max(0, min(card["max_hp"], card["hp"] + delta))


def enter_form(card, values):
    # The form has its own HP pool. Its snapshot remembers the bonus already
    # applied to the old pool so returning can reconcile any casts or expiries.
    amount = winner(card).get("aid_amount", 0)
    values["aid_bonus"] = 0
    sync_pool(values, amount, rules_conditions.fatigue(card) >= 4)


def update(state, key, out):
    card = checks.actor(state, key)
    before = card["hp"]
    sync_pool(card, winner(card).get("aid_amount", 0), rules_conditions.fatigue(card) >= 4)
    if card["hp"] and card["status"] in {"stable", "dying"}:
        card.update(status="alive", death_success=0, death_fail=0)
        card.pop("wakes_at", None)
        card.pop("death_due", None)
        out.append(f"{card['name']}重获正生命值，结束因零生命造成的昏迷。")
    if not before or card["hp"] or card["status"] != "alive":
        return
    if rules_forms.active(card):
        rules_forms.lose_layer(state, key, out)
        if card["hp"] or card["status"] != "alive":
            return
    # Losing the duration bonus is not damage. No temp HP, concentration save,
    # damage riders, death-save failure, excess damage or kill XP is produced.
    if rules_familiar.vanish(state, key, out):
        return
    rules_hex.reached_zero(state, key)
    if (key in state["enemies"] or rules_beasts.owner_of(state, key)) and not card.get("uses_death_saves"):
        card.update(status="dead", died_at=state["minutes"])
    else:
        card.update(status="dying", death_success=0, death_fail=0)
        card["death_due"] = round(state["minutes"]+.1, 2)
    rules_effects.stop_concentration(state, key, out)
    rules_conditions.drop_held(state, key, out)


def cast(state, op, out, key, rank, share):
    ids = rules_d4.targets(op)
    if share and op.get("share") is True:
        ids = [*ids, share]
        op = {**op, "target":None, "targets":ids}
    checks.require(len(ids) <= 3, "援助术至多选择三个不同的生物，升环也不增加目标数")
    checks.require(not op.get("via_familiar"), "援助术为30尺法术，不是魔宠可以传递的触及法术")
    checks.require(all(rules_dragonborn.present(state, t, checks.actor(state,t)) for t in [key, *ids]), "目标与施法者必须身在同一现场")
    rules_d4.eligible(state,op,key,NAME,rank)
    for target in ids:
        card = checks.actor(state, target)
        if rules_forms.active(card):
            # Forms saved before Aid support never snapshotted this field.
            rules_forms._migrate(card)
            for layer in card["form_state"]["layers"]:
                if "aid_bonus" not in layer["before"] and "aid_bonus" not in layer["added"]:
                    layer["added"].append("aid_bonus")
        previous = card.get("aid_bonus", 0)
        amount = 5 * (rank - 1)
        row = {"name":NAME, "source":NAME, "ref":REF, "caster_id":key,
               "aid_amount":amount, "rank":rank, "until":round(state["minutes"] + 480, 2)}
        card.setdefault("effects", []).append(row)
        update(state, target, out)
        active = winner(card)
        gain = card.get("aid_bonus", 0) - previous
        status = ("本次生效" if active is row else
                  "较强的已有援助术继续生效；本次施法保留自己的8小时期限，较强者若先结束便可接替")
        out.append(f"{card['name']}的{NAME}持续8小时，{status}。本次生命增量 {gain:+d}，"
                   f"现在 {card['hp']}/{card['max_hp']} HP（当前/上限）。")


def guard(ops):
    for op in ops:
        if op.get("op") == "cast" and op.get("spell") == NAME:
            checks.require(not set(op) & {"amount","hp","max_hp","temp_hp","duration","until","rounds","dice"},
                      "援助术的增量与时效由实际施法位结算")
        if op.get("op") in {"ruling","effect","book_binding","book_progress"}:
            checks.require(op.get("name") != NAME and op.get("source") not in {NAME, REF, "phb:p211-s3:1"},
                      "援助术通过实际施法、目标和时钟结算")


def bind_rule_extensions(
    *, rules_d4_provider,
):
    """Install domain providers during engine initialization."""
    global rules_d4
    rules_d4 = rules_d4_provider
