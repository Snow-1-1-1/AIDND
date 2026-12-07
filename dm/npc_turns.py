from engine import attacks as attacks_module
from engine import barbarian_instinct
from engine import checks
from engine import protocols
from engine import rules_charm
from engine import rules_familiar
from engine import rules_feat_support
from engine import rules_help
from engine import rules_primal
from engine import rules_sleep
from engine import rules_thoughts
from engine import rules_web
from adventures import hooks as adventure_hooks
from llm import deepseek
from dm import worldbook
from dm import retrieval


def npc_actions(ctx, state, key, feedback):
    if not feedback and (retaliation:=rules_charm.immediate_attack(state,key)) is not None:return retaliation
    if (orders:=rules_familiar.npc_turn(state,key)) is not None:return orders
    if rules_sleep.sleeping(checks.actor(state,key)):return []


    lost=worldbook.is_lost(state)
    if lost and not feedback and (kennel:=adventure_hooks.for_campaign(state).adventure_kennel.tactics(state,key)) is not None:return kennel

    if lost and not feedback and (bridge:=adventure_hooks.for_campaign(state).adventure_bridge.tactics(state,key)) is not None:return bridge
    if lost and (retreat:=adventure_hooks.for_campaign(state).adventure_road.last_raider_turn(state,key)):return retreat
    if lost and not feedback:

        if (local:=adventure_hooks.for_campaign(state).adventure_lookout.tactics(ctx,state,key)) is not None:return local
        attack=adventure_hooks.for_campaign(state).adventure_road.opening_tactics(state,key,ctx)
        if attack is not None:return attack
    if state["enemies"].get(key,{}).get("allied_mount"):
        animal=state["enemies"][key]
        orders=animal.get("mount_orders") if rules_feat_support.rider_of(state,key) and not feedback else []
        return [{**op,"actor":key} for op in (orders or [{"op":"use","name":"闪避"}])]
    from dm import party_witnesses
    request=party_witnesses.npc_request(ctx,state,key,feedback)
    monster=state["enemies"].get(key,{})
    if monster.get("stat_traits"):
        request["数据块动作"]={"条文":monster["stat_traits"],"已耗充能":monster.get("spent_actions",[]),"可施法术":monster.get("monster_spells",{}),"剩余法术位":monster.get("monster_slots",{}),"入口":"多重攻击及充能动作用monster_action(actor,name,target)，分支用option，选择多名用targets，区域中心用point，传送落点用destination，数据块施法用cast。"}
    if monster.get("bonus_actions"):request["数据块动作"]["附赠动作"]=monster["bonus_actions"]
    if barbarian_instinct.can_open(state,key):
        request["野性直觉"]={"规则":rules_primal.evidence(barbarian_instinct.FERAL),
                         "选择":"接受突袭可提交空行动；若要在本回合行动，先以附赠动作进入狂暴。",
                         "首项":{"op":"feature","actor":key,"name":"狂暴"}}
    positions=state["combat"].get("positions",{})
    if key in positions and any(k!=key and rules_feat_support.friendly(state,k)==rules_feat_support.friendly(state,key) for k in positions):
        request["协助同伴"]={"规则":rules_help.SCHEMA.split("\n")[0],"操作":"help"}
    if remembered:=rules_charm.npc_memory(state,key):request["本单位经历的社交法术"]=remembered
    jobs=[{"task":name,"事项":t["reason"]} for name,t in state["combat"].get("group_checks",{}).items()
          if key in t["members"] and key not in t["indices"]]
    if jobs:request["本人已参加的共同任务"]={"可用一个动作继续":{"op":"group_join","actor":key},"事项":jobs}
    probes=[caster for caster in state["party"] if (s:=rules_thoughts.active(state,caster)) and s.get("aware")==key==s.get("focus")]
    if probes:
        request["实际察觉的精神探查"]={"施法者":probes,"可选行动":"可在自己回合用一个动作进行智力对抗。","操作":{"op":"thought","mode":"contest","actor":key,"caster":probes[0]}}
    if webs:=rules_web.areas(state,key):
        request["当地蛛网"]=[{k:w[k] for k in ("id","point","direction","anchor","burning","burned")} for w in webs]
    if lost and state["combat"].get("kennel") and state["enemies"].get(key,{}).get("species") in ("地精","熊地精"):
        request["本地释放动物动作"]=adventure_hooks.for_campaign(state).adventure_kennel.SCHEMA
    simple_monster=key in state["enemies"] and not feedback and not any(
        checks.actor(state,key).get(field) for field in ("spells","slots","resources","class_levels"))
    protocol=protocols.assemble(state,ctx,ctx.get("资料摘录",[])) if not simple_monster else """
每个操作用 op 指明类型，actor 为当前单位 id，target 使用战局中的目标 id。
例如 {"ops":[{"op":"attack","actor":"当前单位id","target":"目标id","weapon":"攻击名"}]}。
move.feet 是沿战线有正负的移动尺数。attack.weapon 取本单位数据块中的攻击名，交给引擎掷骰。
use.name 可为疾行、撤离或闪避；escape 表示逃离或投降。check 填 ability、dc、reason。
stabilize.target 是急救对象；help 指明协助对象与事项。可根据现场采用已给出的特殊操作。"""
    decision = deepseek.ask(retrieval.PRINCIPLES + """
轮到你扮演一个非主角单位。根据其目标、意识和位置完成本回合。尊重玩家安排，也允许敌人逃跑或投降。
返回 JSON {"ops":[]}。只为当前单位规划移动和动作。缺少合法动作可以观察待机。引擎负责结束回合。
不要包含turn/end_combat/spawn，也不要控制其他人。"""+protocol,request,temperature=.2,stage="非玩家回合",max_tokens=1000)
    ops = decision.get("ops")
    allowed = {"monster_action","hide","move","attack","cast","escape","use","resource","stabilize","check","equip","help"}
    if "野性直觉" in request and isinstance(ops,list) and ops:
        first=ops[0]
        if not (isinstance(first,dict) and first.get("op")=="feature" and first.get("name")=="狂暴"
                and first.get("mode","start")=="start"):
            raise ValueError("受突袭时，先进入狂暴才能继续行动；也可提交空行动结束回合。")
        if not any(isinstance(o,dict) and o.get("op")=="feature" for o in ops[1:]):allowed.add("feature")
    if jobs:allowed.add("group_join")
    if probes:allowed.add("thought")
    if "当地蛛网" in request and isinstance(ops,list) and all(o.get("mode") in {"escape","ignite","light_torch"} for o in ops if isinstance(o,dict) and o.get("op")=="web"):allowed.add("web")
    if "本地释放动物动作" in request and isinstance(ops,list) and all(o.get("mode")=="release" for o in ops if isinstance(o,dict) and o.get("op")=="kennel"):
        allowed.add("kennel")
    if not isinstance(ops,list) or len(ops)>8 or any(
            not isinstance(o,dict) or o.get("actor")!=key or o.get("op") not in allowed for o in ops):
        raise ValueError("只可为当前单位提交本回合的动作")
    if "多重攻击" in monster.get("stat_traits",{}):
        indexes=[i for i,o in enumerate(ops) if o["op"]=="attack" and set(o)<={"op","actor","weapon","target"}]
        if len(indexes)>1 and indexes==list(range(indexes[0],indexes[-1]+1)):
            attacks=ops[indexes[0]:indexes[-1]+1]
            for option in range(1,10):
                try:combo=attacks_module.multiattack_combo(monster,option)
                except ValueError:break
                if [o.get("weapon") for o in attacks]==combo:
                    ops[indexes[0]:indexes[-1]+1]=[{"op":"monster_action","name":"多重攻击","actor":key,
                        "option":option,"targets":[o["target"] for o in attacks]}]
                    break
    return ops
