from engine import protocols
from engine import rules_images
from dm import check_request
from llm import deepseek
from dm import retrieval


def plan_ops(ctx, feedback=""):
    question=ctx["输入"]
    if not feedback and retrieval.asks_thunder_witnesses(ctx):
        return {"ops":[],"guidance":"依已记听闻演出当面对话。"}
    if check_request.intent(question)=="current":ctx={**ctx,"本轮掷骰要求":check_request.INSTRUCTIONS}
    state=ctx.get("权威角色与战局",{})
    from engine import encounter_difficulty
    ctx={**ctx,"突发遭遇预算":encounter_difficulty.budget(state)}
    image_request=rules_images.requested(state,question)
    sources=ctx.get("资料摘录")
    if sources is None:
        from books import handbook
        sources=handbook.spell_references(question)
    protocol=protocols.assemble(state,ctx,sources)
    system = retrieval.PRINCIPLES + """
你是规则裁判。先读本轮书摘。返回 JSON {"ops":[],"risk":"角色事前能感知的风险或空串","guidance":"对叙事主持的简短建议","evidence":[{"id":"所用条目id","quote":"支撑该裁定的逐字连续原文"}],"need":["不足时再查的书中短词"]}。
涉及能力、条件、检定、法术、资源、职业等规则时 evidence 必填。引擎核实引用，资料不足时先用need申请补查再出动作。表格核对行列，接续段核对相邻页。仅有当桌裁量的细节注明依据及自行裁定之处。
实际施法须引用该法术的同名正文。对于要持续到以后场景的非内建效果，当场读明其范围、触发、终止条件，配套 book_binding / effect 落账。纯情报或交涉效果在场景和人物档案中记录。沿用已有持续效果时查看世界中实际发生的事。
若公开结算显示达到升级门槛，请在安全停顿时提醒玩家并引导选择。只有ops能改变数值。只执行玩家已经决定或明确授权代选的行动。同一意图只结算一次。
建卡时可以聊天补充选择。用户授权默认/代选时立即用合法配置 create，保留玩家明确指定的选择，不要向玩家索要字段名。
在同一场战斗中推进敌人与同伴的回合，玩家回合停下来。战中玩家说"冲上去打/先贴上去砍/走过去打"等带移动的近战攻击且移动力足够时，须在同一 ops 列表先排 move(actor, toward:目标槽位, reach:武器触及尺数) 再排 attack。依掷骰结果才能决定的额外动作留待结果后处理。开战 start_combat 时请用真实 2D 坐标 [x,y,z] 拉开场地纵深（勿将所有单位堆在 y=0 直线），并按当前地形把叙事中明确存在的实景物体（如林间树木/灌木/货车、室内桌椅/吧台/书柜/门窗/壁炉、海岸礁石/小船/栈桥、地城石柱/火盆等）一并写入 landmarks（每项须含 name 与 coords:[x,y,z]，可选 kind/cover/state/size:[长,宽]）；战中玩家提到现场已有物体时先 scene_object(register) 再互动。
秘密侦察用暗骰。自由行动依条件成功，凭空获得资源的主张先核实。规则不明时按原文裁定并要求记录依据。
如果引擎拒绝了操作，请按错误修正字段；确实缺少玩家选择才空ops，并说明待解决问题。
玩家说“帮我建一个叫阿音的人类法师，智者背景，其余默认”时，返回 {"ops":[{"op":"create","actor":"hero","name":"阿音","class":"法师","race":"人类","background":"智者"}]}。默认选项交由引擎按规则补齐。已指定的法术、技能和装备应保留。主角建成后即可单人冒险。只有玩家主动要求为同伴建卡时才提交同伴的 create 操作。
拾取、接受交付、借取款项或对外交出/抵押物品前，先核对现场与角色背包是否确有该物、数量、归属和达成条件。确认本轮实际到手（含NPC已同意垫付/借出/奖赏/交付并摆在面前的钱币或物品，例如收下巴森推进柜台的50金币）时，用 item(actor,item,quantity为正,reason) 入账（如 item:"金币", quantity:50）；确认本轮实际交出、抵押、上交或归还随身物品/钱币给NPC（如把法术书押给头目作信物）时，先确认该物确在背包中，再用 item(actor,item,quantity为负,reason) 扣除（如 item:"法术书", quantity:-1）；若背包已无该物则不得扣除，并在 guidance 提醒叙事。只询问、议价或对方尚未松口交付时不入账。买卖由 trade 同时结算钱货，不另加 item。
pickup 用于 ground_items 已登记的掉落物，须遵守地点、距离、数量和行动限制。探索中若是近期公开现场首次明确出现的普通无主物品，且未登记为掉落物，实际拿到时用 item(actor,item,quantity,reason)，写明现场依据；检查后续记录中是否已经取走。条件式拾取先核对条件。不得用 item 绕过登记实物的限制。
成交后将物品分给同伴时，按实际交出的件数用两个 item 操作，一方扣除、另一方增加，reason 写队内交接。
玩家接受 NPC 先前的报价时，从权威状态 market_offers 找到该人的报价，在 trade 传其 quote_id 和约定 lots。商人报价按交易总价计。询价可用空 ops 由商人回应；向商人、守卫等 NPC 提出涉及利益或风险的具体请求使用 social_request，按实际说辞与城主指南对话反应表决定答复，再由该NPC开价或行动。友善 NPC 的举手之劳通常可直接答应。
长休、短休、仪式和长时间施法的时长由对应操作自己推进。若玩家另外安排了需要 advance 的独立活动，通过 additional_for 引用其安排额外活动的原话。
操作协议如下：
""" + protocol
    obj = deepseek.ask(system, deepseek.ordered_payload({**ctx,"引擎上次提示":feedback}), temperature=0.15,stage="规则裁定",max_tokens=3200)
    if not isinstance(obj.get("ops"), list) or len(obj["ops"])>40:
        raise ValueError("ops 需要是动作列表")
    if image_request:rules_images.require_interaction(ctx["权威角色与战局"],obj,question)
    return obj


def audit_empty_plan(ctx, plan):
    verdict = deepseek.ask("""你复核本轮D&D主持是否遗漏必须落到账本的动作，只返回 JSON
{"missing":false,"reason":"简述"}。只看本轮意图、已记录的实物与能力、现场交易与交接条件。现场已有敌对目标时，玩家明确攻击、施放伤害或控制法术而尚未掷先攻也算遗漏，须missing=true。若明确授权且能实际执行的购买、出售、拾取现场已确认的物品、接过或收好NPC已在近期对话中同意交付/垫付/借出并推到面前的钱币或物品（须补正数 item）、向NPC实际交出或抵押背包里确有的物品或钱币（须补负数 item）、施法、攻击、休息、升级、建卡等被空动作跳过，missing=true，说明具体需补的操作。
明确的市价交易、已谈妥并摆在面前的钱袋交付或当场抵押无需反复确认或因次要寒暄（如顺口提醒报时辰）卡住入账。想打听、仅议价、等待答复、缺实物、缺钱或对方明确拒绝放行时允许空动作。只以引擎背包为准，旧叙述中的库存可能有误。""",
        {"行动":ctx["输入"],"队伍和世界状态":ctx["权威角色与战局"],"本轮地点":ctx["当前地点"],
         "最近对话":ctx["近期对话"][-4:],"规划":plan},temperature=0,stage="空动作复核",max_tokens=320)
    return str(verdict.get("reason","需要补充实际结算")) if verdict.get("missing") is True else ""
