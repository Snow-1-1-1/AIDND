"use strict";

let selectedActor = "hero";
let characterTab = "summary";
let gearFilter = "all";
let gearSearch = "";
let bookData, bookTask, bookError = "";
const builders = {hero:{}, companion:{}};
const builderTabs = {hero:"race", companion:"race"};
const categoryNames = {race:"种族",class:"职业",background:"背景",ability:"属性",skill:"技能",gear:"装备",spell:"一环法术",cantrips:"戏法",prepared:"今日准备",subclass:"子职",feat:"专长",ancestry:"龙族先祖",language:"额外语言"};
categoryNames.dragonAncestor="巨龙先祖（术士）";
categoryNames.customBackground="自定义背景";
categoryNames.style="战斗风格";
Object.assign(categoryNames,{blessingSkills:"知识祝福技能",blessingLanguages:"知识祝福语言"});
Object.assign(categoryNames,{raceAbility:"种族加值",raceSkill:"种族技能",racialSpell:"种族戏法",dwarfTool:"矮人工艺",featChoices:"专长选项"});
const featLabels={strike:"巨人打击类型",ability:"专长属性",element:"专长元素",spell_class:"专长施法职业",cantrips:"专长戏法",rituals:"专长仪式",
  spell:"专长一环法术",languages:"专长语言",proficiencies:"专长熟练项",weapons:"专长武器",maneuvers:"专长战技"};
const attrNames = {str:"力量",dex:"敏捷",con:"体质",int:"智力",wis:"感知",cha:"魅力"};


function actionButton(label, handler, cls="chip-btn") {
  const btn = element("button",cls,label);
  btn.type = "button"; btn.onclick = handler;
  return btn;
}
function toggleButton(label, pressed, handler) {
  const btn = actionButton(label,handler,"toggle-btn");
  btn.setAttribute("aria-pressed",String(pressed));
  return btn;
}
function toChat(text) {
  if (busy || readPending()) return;
  const previous = $("#input").value.trimEnd();
  $("#sheet").close();
  $("#input").value = previous ? previous + "\n" + text : text;
  $("#input").dispatchEvent(new Event("input"));
  $("#input").focus();
}
function chatAction(label,text,cls) {
  const button = actionButton(label,()=>toChat(typeof text==="function"?text():text),cls);
  button.disabled = busy || !!readPending();
  return button;
}
function ruleAction(name,sourceId) {
  return actionButton("查原文",()=>openReference({id:sourceId,query:name}),"ref-action");
}
function iconRefButton(label, opts) {
  const btn = actionButton("典", () => openReference(opts), "icon-ref");
  btn.title = label;
  btn.setAttribute("aria-label", label);
  return btn;
}
function renderSlotOrbStrip(card, container) {
  const rows = typeof buildSlotOrbs === "function" ? buildSlotOrbs(card) : [];
  if (!rows.length) return false;
  const wrap = element("div","sheet-slot-list");
  for (const sr of rows) {
    const line = element("div","hud-slot-row");
    line.append(element("span","hud-slot-rank",sr.rank));
    const orbs = element("span","slot-orbs");
    for (let idx = 0; idx < sr.total; idx++) {
      orbs.append(element("i","slot-orb" + (idx < sr.rem ? " lit" : " empty") + (sr.pact ? " pact" : "")));
    }
    line.append(orbs, element("b","hud-slot-num" + (sr.rem === 0 ? " spent" : ""), sr.rem + " / " + sr.total));
    wrap.append(line);
  }
  container.append(wrap);
  return true;
}
function spellSourceActions(name, sourceId, grants) {
  const actions=element("div","tags");
  actions.append(ruleAction(name,sourceId));
  for(const source of grants||[]) {
    actions.append(actionButton(source.name+"原文",()=>openReference({id:source.id}),"ref-action"));
  }
  return actions;
}
function actorText() { return selectedActor==="hero" ? "主角" : "同伴"; }
function querySubject(card) { return actorText()+"「"+card.name+"」"; }
function loadBook() {
  if (bookData || bookTask) return;
  const table=activeTable;
  bookTask = request("/api/catalog")
    .then(data=>{if(table===activeTable){bookData=data.groups; bookError="";}})
    .catch(err=>{if(table===activeTable)bookError=err.message;})
    .finally(()=>{if(table===activeTable){bookTask=null;if(["party","inventory","spells"].includes(activePanel))renderSheet();}});
}
function section(parent, title) {
  const box = element("section","card-section");
  if (title) box.append(element("h4","card-subhead",title));
  parent.append(box); return box;
}
function badges(parent, title, list) {
  if (!list?.length) return;
  const box = section(parent,title), wrap = element("div","tags");
  for (const text of list) wrap.append(element("span","tag",text));
  box.append(wrap);
}
function facts(parent, rows) {
  const grid=element("dl","fact-grid");
  for (const [k,v] of rows) if (v!=null && v!=="") {
    const pair=element("div"); pair.append(element("dt","",k),element("dd","",v)); grid.append(pair);
  }
  if (grid.childElementCount) parent.append(grid);
}
function signed(n) { return n>=0 ? "+"+n : String(n); }
function drawCharacterSheet(root) {
  if (!game.party?.[selectedActor]?.name) selectedActor = "hero";
  const tabs = element("div","actor-switch");
  cardEntries().forEach(({key,label,card})=>{
    const b=toggleButton(label+(card?.name ? " · "+card.name : ""),selectedActor===key,()=>{selectedActor=key;renderSheet();});
    tabs.append(b);
  });
  if (tabs.childElementCount > 1) root.append(tabs);
  const card=game.party?.[selectedActor];
  if (!card?.name) { drawBuilder(root); return; }
  const tabTitles = {summary:"角色卡",gear:"装备与行囊",spell:"法术",race:"种族特质",growth:"成长与特性",downtime:"休整项目"};
  const titleEl = $("#sheet-title");
  if (titleEl) titleEl.textContent = (tabTitles[characterTab] || "角色卡") + " · " + card.name;
  const banner=element("div","sheet-banner");
  const identity=element("div");
  const overlineRow = element("div","banner-overline-row");
  overlineRow.append(element("p","card-overline",actorText()+" · 等级 "+card.level));
  if (card.inspiration) overlineRow.append(element("span","banner-insp","★ 已持有激励"));
  identity.append(overlineRow, element("h3","character-name",card.name));
  const levels=Object.entries(card.class_levels || {[card.class]:card.level}).map(([job,level])=>job+(Object.keys(card.class_levels||{}).length>1 ? " "+level : "")).join(" / ");
  identity.append(element("p","identity-line",[card.race,levels,card.subclass,card.background].filter(Boolean).join(" · ")));
  const vitals=element("div","vitals");
  const initStr = typeof initiativeText === "function" ? initiativeText(card) : (card.abilities?.dex == null ? "—" : signed(Math.floor((card.abilities.dex - 10) / 2)));
  const spd = card.effective_speed ?? card.speed;
  const hpText = card.hp + " / " + card.max_hp + (card.temp_hp > 0 ? " +" + card.temp_hp : "");
  for(const [label,value] of [["生命",hpText],["护甲 AC",card.ac],["速度",spd != null ? spd + " 尺" : "—"],["先攻",initStr]]) {
    const box=element("div"); box.append(element("small","",label),element("strong","",value));vitals.append(box);
  }
  banner.append(identity,vitals);root.append(banner);
  const nav=element("div","card-tabs");
  const pages=[["summary","角色"],["gear","装备与行囊"],["spell","法术"],["race","种族特质"],["growth","成长与特性"]];
  if(card.downtime_projects?.length) pages.push(["downtime","休整项目"]);
  else if(characterTab==="downtime") characterTab="summary";
  for(const [id,title] of pages) {
    nav.append(toggleButton(title,characterTab===id,()=>{characterTab=id;renderSheet();}));
  }
  root.append(nav);
  if(characterTab==="gear") drawGear(root,card);
  else if(characterTab==="spell") drawSpells(root,card);
  else if(characterTab==="race") drawRace(root,card);
  else if(characterTab==="downtime") drawDowntime(root,card);
  else if(characterTab==="growth") drawGrowth(root,card);
  else drawSummary(root,card);
}

function drawRace(root,card) {
  const profile=card.racial_profile||{}, traits=profile.traits||[];
  const group=section(root,card.race||"种族特质");
  facts(group,[["种族属性加值",profile.ability_bonuses?.join("、")],["其中自选",profile.ability_choices?.join("、")]]);
  for(const trait of traits) {
    const detail=element("details","racial-trait"), heading=element("summary");
    heading.append(element("strong","",trait.name),element("span","small",trait.origin));
    detail.append(heading);
    if(trait.selection)detail.append(element("p","feature-record","角色选择 · "+trait.selection));
    if(trait.source) {
      detail.append(element("blockquote","racial-quote",trait.source.quote));
      detail.append(ruleAction(trait.name,trait.source.id));
    }
    group.append(detail);
  }
  if(!traits.length)group.append(element("p","empty-note","当前角色卡未登记可展示的种族特质。"));
  const lang=section(root,"语言"), pool=profile.language_selection;
  facts(lang,[["种族固定",profile.native_languages?.join("、")],
    ["角色掌握", (profile.languages||card.languages||[]).join("、")]]);
  if(pool?.selected.length) {
    const slots=[[pool.racial_count,card.race],[pool.background_count,(pool.background||"角色")+"背景"]]
      .filter(([n])=>n).map(([n,label])=>label+" "+n+" 门").join("、");
    lang.append(element("p","feature-record","建卡自选（"+slots+"） · "+pool.selected.join("、")));
  }
  if(profile.language_source) {
    const detail=element("details","racial-trait");
    detail.append(element("summary","","种族语言原文"),element("blockquote","racial-quote",profile.language_source.quote),
      ruleAction("语言",profile.language_source.id));
    lang.append(detail);
  }
  if(card.language_profile?.length) {
    const sources=element("details","racial-trait");
    sources.append(element("summary","","每门语言的来源与文字"));
    for(const entry of card.language_profile) {
      const row=element("div","feature-record");
      row.append(element("strong","",entry.name+" · "+entry.category));
      const provenance=entry.grants.map(g=>g.label).join("、")||"旧记录未记载取得来源";
      row.append(element("p","small",provenance+(entry.script?" · "+(entry.script==="—"?"表中未列文字":entry.script+"文字"):"")));
      for(const g of entry.grants)if(g.ref)row.append(ruleAction(g.label,g.ref));
      sources.append(row);
    }
    lang.append(sources);
  }
  for(const [caption,id] of [["标准语言表","phb:r123-324"],["特种语言表","phb:r123-578"],["原初语方言与语言选择","phb:r123-0"]]) {
    lang.append(actionButton(caption,()=>openReference({id}),"ref-action"));
  }
}

function drawSummary(root,card) {
  const rulesMinutes=game.rules_minutes??game.minutes;

  // 1. Core 6 D&D Ability Medallions right at the top
  const saveSet = new Set(card.saves || []);
  const attributes=element("div","attributes");
  for(const [key,label] of Object.entries(attrNames)) {
    const score=card.abilities?.[key], cell=element("div","attribute" + (saveSet.has(key) ? " prof-save" : ""));
    if (saveSet.has(key)) cell.title = label + "豁免熟练";
    cell.append(element("small","",label + (saveSet.has(key) ? " · 豁免" : "")),element("strong","",score??"—"),element("span","",score==null?"—":signed(Math.floor((score-10)/2))));
    attributes.append(cell);
  }
  root.append(attributes);

  // 2. Core Combat Readiness & Spell/Class Resources Dashboard
  const dash = element("div","summary-dash");
  const combatBox = element("div","dash-panel");
  combatBox.append(element("h4","dash-title","战备与基础状态"));
  const slots=card.equipment_view?.slots;
  const combatRows = [];
  if(slots) combatRows.push(["主手",slots["主手"]||"空手"],["副手",slots["副手"]||"空手"],["护甲",slots["身体"]||"未着甲"]);
  combatRows.push(
    ["状态",memberStatus(card)],
    ["生命骰",card.hit_pool?Object.entries(card.hit_pool).map(([die,r])=>"d"+die+"："+r.remaining+" / "+r.max).join("、"):card.hit_die?card.hit_dice+"d"+card.hit_die:null],
    ["经验值",card.next_level_xp ? card.xp+" / "+card.next_level_xp : card.xp],
    ["黑暗视觉",card.darkvision?card.darkvision+" 尺":null],
    ["体型",card.size],
    ["坐骑",card.mount?card.mount.name+" · HP "+card.mount.hp+" / "+card.mount.max_hp:null],
    ["专注",card.concentration],
    ["死亡豁免",card.status==="dying" ? "成功 "+(card.death_success||0)+" / 3 · 失败 "+(card.death_fail||0)+" / 3" : null],
    ["伤势",card.status==="stable" ? "已稳定，仍处于昏迷" : null]
  );
  facts(combatBox, combatRows);
  if(card.spell_dice?.party_targets?.length) combatBox.append(element("p","small","本次专注的队内目标 · "+card.spell_dice.party_targets.join("、")));
  if(card.concentration)combatBox.append(chatAction("结束专注",card.thoughts?(selectedActor==="hero"?"我":"让同伴")+"结束侦测思想的专注。":"让"+querySubject(card)+"主动结束对「"+card.concentration+"」的专注。"));
  if(card.shield_policy)combatBox.append(chatAction("取消护盾术预设","取消"+querySubject(card)+"的护盾术反应安排。"));
  if(card.short_rest_recovery) {
    const song=card.short_rest_recovery.song_die;
    if(song) {
      facts(combatBox,[["休憩曲","下一粒生命骰额外恢复 1d"+song]]);
      combatBox.append(ruleAction("休憩曲","phb:r54-88"));
    }
    for(const [die,pool] of Object.entries(card.hit_pool||{})) {
      if(pool.remaining>0)combatBox.append(chatAction("使用一粒 d"+die+" 生命骰",(selectedActor==="hero"?"我":"同伴")+"用一粒 d"+die+" 生命骰"));
    }
  }
  if(card.jack_of_all_trades) {
    facts(combatBox,[["万事通","未计入熟练加值的属性检定 +"+card.jack_of_all_trades.bonus]]);
    combatBox.append(ruleAction("万事通",card.jack_of_all_trades.source));
  }
  dash.append(combatBox);

  const hasSlots = (card.slot_max?.some(n=>n>0) || card.slots?.some(n=>n>0) || card.pact);
  const hasResources = Object.keys(card.resources||{}).length > 0;
  if (hasSlots || hasResources) {
    const resBox = element("div","dash-panel");
    resBox.append(element("h4","dash-title","法术位与职业资源"));
    renderSlotOrbStrip(card, resBox);
    if (hasResources) {
      facts(resBox, Object.entries(card.resources).map(([name,r])=>[name,r.unlimited||name==="荒野形态"&&card.class_levels?.["德鲁伊"]>=20?"不限次数":r.remaining+" / "+r.max]));
      if(card.ki_view) {
        facts(resBox,[["气豁免 DC",String(card.ki_view.dc)],["气的恢复",card.ki_view.recovery]]);
        resBox.append(ruleAction("气",card.ki_view.source));
      }
    }
    dash.append(resBox);
  }
  root.append(dash);

  // 3. Conditional active combat/companion/effect sections (only rendered when present)
  if(card.form) {
    const f=card.form, box=section(root,"当前形态");
    if(f.kind==="荒野形态"&&Object.keys(f.gear||{}).length)facts(box,[["装备选择",Object.entries(f.gear).map(([i,m])=>i+"（"+({drop:"掉落",meld:"融入",wear:"着装"}[m])+"）").join("、")]]);
    facts(box,[["当前形态",f.name+" · CR "+f.cr],["原本身份",[f.normal_race,f.normal_class].filter(Boolean).join(" · ")],["恢复原形时的生命",f.normal_hp+" / "+f.normal_max_hp],["自然攻击",f.attacks.join("、")],["移动方式",f.movement],["感官",f.senses]]);
    box.append(element("p","small",f.kind==="荒野形态"?"荒野形态保留智力、感知、魅力和已有专注。装备按变身时的选择处理。":"阵营与个性保留。装备融入形体，无法说话、施法或执行需要手的动作。"));
  }
  if(card.observed_beasts?.length) badges(root,"亲眼见过的野兽",card.observed_beasts);
  if(card.effective_conditions?.length || card.exhaustion) {
    const states=section(root,"当前异常状态");
    for(const v of card.effective_conditions||[])states.append(chatAction(v.name+" · PHB "+v.page,"查规则："+v.name+"状态如何影响行动？"));
    if(card.exhaustion) {
      states.append(chatAction("力竭 "+card.exhaustion+" 级 · PHB 291","查规则：力竭怎样恢复？"));
      states.append(element("p","small",(card.exhaustion_effects||[]).join("，")+"。"));
      if(card.unexhausted_max_hp!=null)
        facts(states,[["当前生命上限",card.max_hp],["解除力竭减半后的上限",card.unexhausted_max_hp]]);
    }
  }
  const others=card.other_conditions??card.conditions??[];
  badges(root,"其他状态",others);
  const diceEffects=card.spell_dice?.benefits||[];
  if(card.active_effects?.length) {
    const group=section(root,"持续生效中的效果");
    for(const info of diceEffects) {
      const effect=card.active_effects.find(e=>e.name===info.spell);
      const row=element("div","effect-record");
      const seconds=Math.max(0,Math.round((info.until-rulesMinutes)*60));
      row.append(element("strong","",info.spell),element("small","",info.caster+"施放 · "+(info.applied?"生效":"与同名法术重合")+" · 剩余 "+seconds+" 秒"));
      if(effect?.summary)row.append(element("p","small",effect.summary));
      if(info.applied && ["提升抗性","神导术"].includes(info.spell)) {
        const kind=info.spell==="神导术"?"属性检定":"豁免";
        row.append(chatAction(info.reserved?"取消预留":"下次"+kind+"使用","让"+querySubject(card)+"下次"+kind+(info.reserved?"不用":"使用")+info.spell+"。","ref-action"));
      }
      row.append(iconRefButton(info.spell+"原文",{id:info.source,query:info.spell}));group.append(row);
    }
    for(const effect of card.active_effects) {
      if(diceEffects.some(e=>e.spell===effect.name))continue;
      const row=element("div","effect-record");
      const seconds=Math.max(0,Math.round((effect.until-rulesMinutes)*60));
      const duration=effect.suspended ? "石化中暂停" : effect.turn_limit ? effect.turn_limit : effect.next_turn_start ? "至本人下回合开始" : effect.end_turns ? "至本人下回合结束" : seconds<60 ? "剩余 "+seconds+" 秒" : "剩余 "+Math.ceil(seconds/60)+" 分钟";
      row.append(element("strong","",effect.name),element("small","",[duration,effect.repeat_save?"回合末再掷豁免":""].filter(Boolean).join(" · ")));
      if(effect.summary)row.append(element("p","small",effect.summary));
      if(effect.rule_source)row.append(iconRefButton(effect.name+"原文",{id:effect.rule_source,query:effect.name}));
      group.append(row);
    }
  }
  badges(root,"伤害抗性",card.resistances||[]);
  if(card.familiar) {
    const pet=card.familiar, box=section(root,"魔宠"), person=selectedActor==="hero"?"我":"让同伴";
    facts(box,[["形态",pet.form+" · "+pet.creature_type],["所在",{present:"现身",pocket:"小位面",vanished:"形体已消失"}[pet.presence]],
      ["生命",pet.hp+" / "+pet.max_hp],["护甲等级",pet.ac],["移动",pet.movement],["感官",pet.senses],["下回合指令",pet.pending_orders?.join("、")],
      ["心灵交流",pet.within_100?"一百尺内可用":pet.within_link?"缚主之音 · 同一位面":"目前不可用"],["视听",pet.linked_senses?"正借用魔宠的感官":null],
      ["当前协助",pet.active_help]]);
    box.append(ruleAction("获得魔宠",pet.source));
    if(pet.chain) {
      const pact=ruleAction("链之魔契","phb:r107-1496");pact.textContent="链之魔契条文";box.append(pact);
      facts(box,[["代为攻击",pet.attacks?.join("、")]]);
    }
    if(pet.voice) {
      const link=ruleAction("缚主之音","phb:r111-1500");link.textContent="缚主之音条文";box.append(link);
    }
    if(pet.within_link)box.append(chatAction("借用感官",person+"借用魔宠的感官。"));
    if(pet.presence==="present")box.append(chatAction("暂时解散",person+"暂时解散魔宠。"));
    if(pet.presence==="pocket")box.append(chatAction("召回魔宠",person+"召回魔宠。"));
  }
  if(card.thoughts) {
    const box=section(root,"侦测思想");
    facts(box,[["剩余时间",card.thoughts.remaining+" 秒"],["感应到的心念",card.thoughts.handles.join("、")]]);
    const prefix=selectedActor==="hero"?"我":"让同伴";
    box.append(chatAction("搜索附近心念",prefix+"搜索三十尺内的思想。"),ruleAction("侦测思想",card.thoughts.source));
    if(card.thoughts.focused)box.append(chatAction("深入当前目标（对方会察觉）",prefix+"尝试深入当前目标的思想。"));
    for(const handle of card.thoughts.handles)box.append(chatAction("读取"+handle,prefix+"读取"+handle+"的表层念头。"));
  }
  if(card.beast_companion) {
    const beast=card.beast_companion, box=section(root,"野兽伴侣");
    facts(box,[["名字",beast.name],["种类",beast.species+" · CR "+beast.cr],["体型",beast.size],
      ["生命",beast.hp+" / "+beast.max_hp],["护甲等级",beast.ac],["移动",beast.movement],
      ["可用生命骰",beast.hit_dice+" / "+beast.hit_dice_max+" d"+beast.hit_die],
      ["状态",[({alive:"存活",dead:"死亡",stable:"稳定",dying:"濒死"})[beast.status]||beast.status,...(beast.conditions||[])].join(" · ")],
      ["临时生命",beast.temp_hp||null],["感官",beast.senses],["技能",Object.entries(beast.skill_bonus).map(([name,bonus])=>name+" "+(bonus>=0?"+":"")+bonus).join("、")],
      ["攻击",beast.attacks.map(a=>a.name+" "+(a.attack_bonus>=0?"+":"")+a.attack_bonus+" 命中，"+a.damage+" 伤害").join("；")]]);
    box.append(ruleAction("游侠伴侣","phb:r93-1280"));
  }
  if(card.dragon_wings){
    const wings=card.dragon_wings, box=section(root,"龙翼");
    facts(box,[["状态",wings.extended?"已展开":"已收起"],["飞行速度",wings.extended?wings.speed+" 尺":null]]);
    const action=wings.extended?"收起龙翼":"展开龙翼";
    box.append(chatAction(action,actorText()+action+"。"),ruleAction("龙翼",wings.source));
  }
  if(card.affinity_resistance){
    const affinity=card.affinity_resistance, box=section(root,"元素亲和");
    facts(box,[["限时抗性",affinity.element],["剩余时间",durationText(affinity.remaining_minutes)]]);
    box.append(ruleAction("元素亲和",affinity.source));
  }
  if(card.dragon_breath){
    const breath=card.dragon_breath, box=section(root,"吐息武器");
    facts(box,[["先祖",breath.ancestry],["范围",breath.area],["伤害",breath.dice+" "+breath.element],
      ["豁免",breath.save_name+" DC "+breath.dc+"，成功减半"],["使用",(breath.ref.startsWith("ftd:")?"替换一次攻击 · 长休恢复":"一个动作 · 短休或长休恢复")+" · 剩余 "+breath.remaining+" 次"]]);
    box.append(ruleAction("龙裔特质",breath.ref));
  }
  if(card.dancing_lights) {
    const lights=card.dancing_lights, box=section(root,"舞光术光源");
    facts(box,[["形态",lights.shape],["所在地点",lights.place],["光源位置",lights.points.map(p=>(Array.isArray(p)?"（"+p.join("，")+"）":p)+"尺").join("、")],
      ["光照","每处半径10尺微光"],["专注剩余",Math.max(0,Math.round((lights.until-rulesMinutes)*60))+"秒"]]);
    if(!lights.at_scene)box.append(element("p","small","光源仍在原处，与当前场景的距离待确认。"));
    box.append(ruleAction("舞光术",lights.source));
  }
  if(card.knowledge_domain){
    const knowledge=card.knowledge_domain,box=section(root,"知识祝福");
    facts(box,[["双倍熟练",knowledge.skills.join("、")],["所学语言",knowledge.languages.join("、")||"可选择两门"]]);
    box.append(ruleAction("知识祝福",knowledge.source));
    if(card.blessing_language_choices?.length>=2) {
      const selectLang=label=>{
        const select=element("select","wide-field");select.setAttribute("aria-label",label);
        const empty=element("option","",label);empty.value="";select.append(empty);
        for(const lang of card.blessing_language_choices)select.append(element("option","",lang));
        return select;
      };
      const first=selectLang("知识祝福第一门语言"),second=selectLang("知识祝福第二门语言");
      const send=actionButton("把两门语言带入聊天",()=>toChat("为"+actorText()+"「"+card.name+"」选择知识祝福语言："+first.value+"、"+second.value+"。"),"action-btn");
      const update=()=>{send.disabled=!first.value||!second.value||first.value===second.value||busy||!!readPending();};
      first.onchange=second.onchange=update;update();
      box.append(first,second,send);
    }
    if(knowledge.temporary){
      const current=knowledge.temporary, temporary=section(root,"岁月知识");
      facts(temporary,[["临时熟练",current.subject],["到期时间","游戏第 "+current.until+" 分钟"]]);
      temporary.append(ruleAction("岁月知识",current.source));
    }
  }

  // 4. Scannable Proficiencies & Expertise Chips
  const trained=section(root,"熟练与专精");
  const skillChips = element("div","tags prof-tags");
  for (const s of (card.saves || [])) skillChips.append(element("span","worn","豁免 · " + (attrNames[s] || s)));
  const expSet = new Set(card.expertise || []);
  for (const sk of (card.skills || [])) {
    const mod = card.base_skill_modifiers?.[sk];
    const txt = sk + (mod != null ? " " + signed(mod) : "") + (expSet.has(sk) ? " ★" : "");
    skillChips.append(element("span", expSet.has(sk) ? "spell-note" : "tag", txt));
  }
  if (skillChips.childElementCount) trained.append(skillChips);
  const toolTraining=card.tool_training_bonuses
    ? Object.entries(card.tool_training_bonuses).map(([name,bonus])=>name+" "+signed(bonus))
    : (card.tools||[]);
  facts(trained,[["护甲熟练",(card.armor_training||[]).join("、")],["语言",(card.languages||[]).join("、")],["工具熟练",toolTraining.join("、")]]);
  if(card.base_save_modifiers){
    const det=element("details","racial-trait");
    det.append(element("summary","","展开全部 6 项基础豁免加值"));
    facts(det,Object.entries(card.base_save_modifiers).map(([key,value])=>[attrNames[key],signed(value)]));
    trained.append(det);
  }
  if(card.base_skill_modifiers){
    const det=element("details","racial-trait");
    det.append(element("summary","","展开全部 18 项技能基础检定加值"));
    facts(det,Object.entries(card.base_skill_modifiers).map(([name,value])=>[name,signed(value)]));
    trained.append(det);
  }

  // 5. Secondary Flavor & Archive Drawer (Height/Weight, Roleplay, Creation Origin — folded cleanly!)
  const archive = element("details","archive-drawer");
  archive.append(element("summary","","人物档案、体貌与建卡记录"));
  const archiveBody = element("div","archive-body");
  const physical=card.physical_profile;
  if(physical){
    const appRow = element("div","archive-block");
    appRow.append(element("strong","","身高与体重"), element("p","small",physical.description));
    const appBtns = element("div","tags");
    appBtns.append(ruleAction("身高体重表","phb:r121-1534"));
    if(physical.editable)appBtns.append(chatAction("按手册掷骰","为"+actorText()+"按手册掷身高和体重。","ref-action"),
      actionButton("手动登记",()=>toChat("为"+actorText()+"登记身高＿厘米，体重＿公斤。"),"ref-action"));
    appRow.append(appBtns);
    archiveBody.append(appRow);
  }
  const profile=card.roleplay||{}, plan=card.inspiration_plan||{};
  const rollType={attack:"攻击检定",check:"属性检定",save:"豁免检定"}[plan.roll];
  const planned=rollType && [plan.ability==="death"?"死亡":attrNames[plan.ability],rollType].filter(Boolean).join(" · ");
  const rpRows = [["个性特点",Array.isArray(profile.traits)?profile.traits.join("；"):null],["理想",profile.ideal],
    ["牵绊",profile.bond],["缺点",profile.flaw],["激励",card.inspiration?"已持有":"未持有"],
    ["获得缘由",card.inspiration_reason],["预留",card.inspiration?planned:null]];
  if (rpRows.some(([,v])=>v!=null && v!=="")) {
    const rpBlock = element("div","archive-block");
    rpBlock.append(element("strong","","扮演与激励"));
    facts(rpBlock, rpRows);
    archiveBody.append(rpBlock);
  }
  if(card.ability_generation) {
    const origin=card.ability_generation;
    const abBlock = element("div","archive-block");
    const method={array:"标准数组",point_buy:"27 点购点",rolled:"掷骰"}[origin.method] || origin.method;
    abBlock.append(element("strong","","建卡属性来源 · " + method));
    const parts = Object.entries(attrNames).map(([key,label])=>label+" "+origin.base[key]+(origin.racial[key]?signed(origin.racial[key]):"")).join(" · ");
    abBlock.append(element("p","small",parts));
    if(origin.dice?.length)abBlock.append(element("p","small","原始骰组 "+origin.dice.map(row=>row.join("、")).join(" / ")));
    if(origin.method==="point_buy")abBlock.append(element("p","small","已用 "+origin.spent+" / 27 点"));
    abBlock.append(ruleAction("决定属性值","phb:r12-1647"));
    archiveBody.append(abBlock);
  }
  if (archiveBody.childElementCount) { archive.append(archiveBody); root.append(archive); }
}

function classifyGearItem(it) {
  if (it.category === "武器" || it.category === "防具" || it.is_shield) return "combat";
  if (it.casting_gear || it.potion_source || it.attunement || it.wear_bonus || it.wear_source ||
      /法术书|材料包|法器|法杖|魔杖|圣徽|药水|药剂|卷轴|戒指|护符|斗篷|魔导|符文|钥匙|地图|密信/.test(it.name || "")) return "arcane";
  return "supply";
}

function drawGear(root,card) {
  const gear=card.equipment_view || {};
  const slots=gear.slots||{"主手":card.hands?.main,"副手":card.hands?.off||(card.shield?"盾牌":""),"身体":card.armor};

  // 1. Visual Equipped Paper-Doll Slots (Main Hand / Off Hand / Body)
  const sectionGear=section(root,"当前装备"), grid=element("div","equipped-grid armory-slots");
  const slotIcons = {"主手":"⚔","副手":"⛨","身体":"❖"};
  for(const [name,item] of Object.entries(slots)) {
    const b=element("div","equipped-item" + (item ? " filled" : " empty-slot"));
    const top = element("div","slot-card-top");
    top.append(element("small","", (slotIcons[name] || "◈") + " " + name));
    const weapon=gear.items?.find(row=>row.name===item && row.weapon_base);
    if (weapon) top.append(iconRefButton("查看基础武器原文",{id:"phb:r149-0",tableRow:weapon.weapon_base}));
    b.append(top, element("strong","",item || (name === "身体" ? "未着甲" : "空手")));
    if(weapon) {
      const sub = [weapon.detail, (weapon.weapon_traits || "").replace(/\s+/g, " · ")].filter(Boolean).join(" · ");
      if (sub) b.append(element("small","slot-sub",sub));
      if(weapon.martial_arts_die) {
        const ma = element("div","slot-extra");
        ma.append(element("small","","武艺 "+weapon.martial_arts_die), iconRefButton("查看武艺原文",{id:"phb:r78-76"}));
        b.append(ma);
      }
    }
    grid.append(b);
  }
  sectionGear.append(grid);

  // 2. Compact 3-Column Armory Summary Strip: AC Breakdown | Gold Purse | Carry Load
  const summaryStrip = element("div","gear-dashboard");

  // AC Card
  const acCard = element("div","gear-stat-card");
  const acHead = element("div","gear-stat-head");
  acHead.append(element("small","","护甲等级"));
  const acRefs = element("div","tags");
  acRefs.append(iconRefButton("查看护甲等级规则",{id:"phb:r14-1381"}));
  const contributions=card.ac_explanation||[];
  if(card.armor||card.shield) acRefs.append(iconRefButton("查看护甲与盾牌数值表",{id:"phb:r145-624",tableRow:card.armor?(contributions[0]?.name||card.armor):"盾牌"}));
  acHead.append(acRefs);
  acCard.append(acHead, element("strong","gear-big-val","AC " + card.ac));
  if(contributions.length) acCard.append(element("p","small",contributions.map((p,i)=>(i===0 ? p.value : signed(p.value))+" "+p.name).join(" ")));
  if(gear.speed!=null) acCard.append(element("p","small","移速 "+gear.speed+" 尺"));
  if(gear.dressing) {
    const d=gear.dressing;
    acCard.append(element("p","small",(d.don?"正在穿上":"正在脱下")+d.name+" · "+d.rounds+"/"+d.required+" 轮"));
    const dBtns = element("div","tags");
    dBtns.append(chatAction("继续","让"+querySubject(card)+"继续"+(d.don?"穿上":"脱下")+d.name+"。","ref-action"),
      chatAction("停止","让"+querySubject(card)+"停止穿脱甲。","ref-action"));
    acCard.append(dBtns);
  }
  summaryStrip.append(acCard);

  // Purse / Coinage Card
  const purseCard = element("div","gear-stat-card purse");
  const purseHead = element("div","gear-stat-head");
  purseHead.append(element("small","","随身钱袋"));
  purseCard.append(purseHead, element("strong","gear-big-val gold", (gear.wallet_cp/100).toLocaleString("zh-CN",{maximumFractionDigits:2}) + " 金币"));
  const coins=(gear.items||[]).filter(item=>item.category==="钱币");
  if(coins.length) {
    const cWrap = element("div","tags");
    for (const c of coins) cWrap.append(element("span","coin-pill",c.name + " ×" + c.quantity));
    purseCard.append(cWrap);
  }
  if(gear.history?.length) {
    const history=element("details","compact-details");
    history.append(element("summary","","最近收支（"+gear.history.length+"）"));
    for(const entry of gear.history) {
      const cash=entry.cash_change_cp;
      const payment=Number.isFinite(cash)?(cash<0?"付 ":"收 ")+Math.abs(cash)+" 铜":"";
      const coinsChanged=Object.entries(entry.coin_changes||{}).map(([coin,count])=>coin+" "+signed(count)).join("、");
      const row=element("div","history-row");
      row.append(element("strong","",entry.item+" "+(entry.quantity>0?"+":"")+entry.quantity),
        element("small","",[entry.merchant,payment,coinsChanged].filter(Boolean).join(" · ")));
      history.append(row);
    }
    purseCard.append(history);
  }
  summaryStrip.append(purseCard);

  // Carry Weight Card (if available)
  if(card.carrying) {
    const load=card.carrying;
    const pounds=v=>Number(v.toFixed(2))+" 磅";
    const loadCard = element("div","gear-stat-card");
    const loadHead = element("div","gear-stat-head");
    loadHead.append(element("small","","随身负重"), iconRefButton("抬举与载重规则",{id:"phb:r176-105"}));
    loadCard.append(loadHead, element("strong","gear-big-val",(load.exact?"":"≥ ")+pounds(load.known_lb)));
    if (load.capacity_lb) {
      const pct = Math.min(100, Math.round(100 * load.known_lb / load.capacity_lb));
      const bar = element("div","hp-track load-track"), fill = element("span", pct > 85 ? "low" : pct > 60 ? "warn" : "ok");
      fill.style.width = pct + "%";
      bar.append(fill);
      loadCard.append(bar, element("p","small","上限 "+pounds(load.capacity_lb) + (load.unknown.length ? " · 另 "+load.unknown.length+" 项未计重" : "")));
    }
    const wList=element("details","compact-details");
    wList.append(element("summary","","逐项重量"));
    if(load.unknown.length) wList.append(element("p","small","未计重："+load.unknown.join("、")));
    facts(wList,load.rows.map(row=>[row.name+" ×"+row.quantity,row.lb==null?"待定":pounds(row.lb)]));
    loadCard.append(wList);
    summaryStrip.append(loadCard);
  }
  root.append(summaryStrip);

  // Special conditional gear blocks (damaged items, weapon bonds, magic attunement)
  if(card.item_condition_rows?.length){
    const conditions=section(root,"物品状况");
    for(const item of card.item_condition_rows){
      const detail=element("details","racial-trait"),title=element("summary");
      title.append(element("strong","",item.name+" · "+item.status));detail.append(title);
      facts(detail,[["损坏记录",item.defect],["保管人",item.holder],["现场依据",item.source]]);
      if(item.rule_source)detail.append(ruleAction("修复术",item.rule_source));
      conditions.append(detail);
    }
  }
  if(card.weapon_bonds?.length) {
    const bonds=section(root,"联结武器");
    for(const item of card.weapon_bonds) {
      const row=element("details","racial-trait");row.append(element("summary","",item.item));
      facts(row,[["实物编号",item.id]]);row.append(ruleAction("武器联结原文",item.source));bonds.append(row);
    }
  }
  const attuned=card.attuned||[], worn=card.worn_magic||{}, charges=card.item_charges||{};
  if(attuned.length||Object.keys(worn).length||Object.keys(charges).length) {
    const magic=section(root,"魔法物品与同调");
    facts(magic,[["同调 "+attuned.length+" / 3",attuned.join("、")||"无"],["穿戴",Object.keys(worn).join("、")||"无"]]);
    for(const [name,res] of Object.entries(charges)) {
      const row=element("div","feature-row");row.append(element("span","",name),element("strong","","充能 "+res.remaining+" / "+res.max));
      magic.append(row);
    }
  }

  // 3. Smart Categorized Backpack (Weapons/Armor -> Arcane/Consumables -> Compact 2-Column Supplies)
  const rawItems = (gear.items || Object.entries(card.inventory||{}).filter(([,q])=>q>0).map(([name,quantity])=>({name,quantity,category:"随身物品",equipped:[]})))
    .filter(it => it.category !== "钱币");
  const packSection = section(root,"行囊物品");
  if(!rawItems.length) { packSection.append(element("p","empty-note","行囊里暂时没有物品。")); return; }

  const grouped = {combat:[], arcane:[], supply:[]};
  for (const it of rawItems) grouped[classifyGearItem(it)].push(it);
  if (gearFilter !== "all" && !grouped[gearFilter]?.length) gearFilter = "all";

  // Category Filter Bar + Search
  const controls = element("div","pack-toolbar");
  const filterWrap = element("div","pack-filters");
  const filterDefs = [
    ["all","全部",rawItems.length],
    ["combat","武器防具",grouped.combat.length],
    ["arcane","施法与关键",grouped.arcane.length],
    ["supply","冒险杂物",grouped.supply.length],
  ];
  for (const [id, lbl, count] of filterDefs) {
    if (id !== "all" && !count) continue;
    filterWrap.append(toggleButton(lbl + " " + count, gearFilter === id, () => { gearFilter = id; renderSheet(); }));
  }
  controls.append(filterWrap);
  if (rawItems.length > 6) {
    const search = element("input","pack-search");
    search.type = "search"; search.placeholder = "筛选物品名称…"; search.value = gearSearch;
    search.setAttribute("aria-label","筛选行囊物品");
    search.oninput = () => { gearSearch = search.value; renderPackBody(); };
    controls.append(search);
  }
  packSection.append(controls);

  const packBody = element("div","pack-body");
  packSection.append(packBody);

  const buildItemRefs = (it) => {
    const btns = [];
    if(it.weapon_source) btns.push(iconRefButton("基础武器表",{id:it.weapon_source,quote:it.weapon_quote}));
    if(it.wear_source) btns.push(iconRefButton("饰品原文",{id:it.wear_source}));
    if(it.item_source) btns.push(iconRefButton("物品原文",{id:it.item_source}));
    if(it.supply_source) btns.push(iconRefButton("价格与重量原表",{id:it.supply_source,quote:it.supply_quote}));
    if(it.potion_source) btns.push(iconRefButton("药水恢复量表",{id:it.potion_source}));
    if(it.shillelagh_source) btns.push(iconRefButton("橡棍术原文",{id:it.shillelagh_source}));
    if(it.armor_rules) {
      btns.push(iconRefButton("护甲表",{id:it.armor_source||"phb:p145",quote:it.armor_quote}));
      btns.push(iconRefButton("穿脱用时与熟练",{id:"phb:p146"}));
    }
    return btns;
  };

  const buildItemMeta = (it) => {
    const bits = [];
    if (it.detail) bits.push(it.detail);
    if (it.properties) bits.push(it.properties);
    if (it.attunement) bits.push(it.attunement);
    if (it.wear_bonus) bits.push(it.wear_bonus);
    if (it.container_status) {
      const cd = [it.container_status];
      if(it.visible_liquid) cd.push(it.visible_liquid);
      if(it.visible_contents?.length) cd.push(it.visible_contents.map(v=>v.name+" ×"+v.quantity).join("、"));
      else if(it.visible_contents && !it.visible_liquid) cd.push("空");
      else if(it.visible_liquid==="") cd.push("已倒空");
      bits.push(cd.join(" · "));
    }
    return bits.join(" · ");
  };

  const buildItemActions = (it) => {
    const acts = [];
    if (it.potion_source) {
      acts.push(chatAction("饮用",(selectedActor==="companion"?"同伴":"我")+"喝下一瓶"+it.name+"。","gear-act primary"));
    }
    if(["武器","防具"].includes(it.category)||it.casting_gear) {
      const subject="让"+querySubject(card);
      if(!it.equipped?.length && (it.category==="武器"||it.casting_gear)) {
        for(const slot of ["主手","副手"]) acts.push(chatAction(slot,subject+"将"+it.name+"换至"+slot+"。","gear-act"));
      } else if((it.category==="武器"||it.casting_gear) && it.equipped?.length>1) {
        for(const slot of it.equipped) acts.push(chatAction("卸"+slot,subject+"收起"+slot+"的"+it.name+"。","gear-act"));
      } else if(it.is_shield && !it.equipped?.length && slots["副手"]) {
        acts.push(chatAction("换至副手",subject+"将"+it.name+"换至副手。","gear-act"));
      } else {
        const phrase=it.equipped?.length ? "卸下"+it.name : "装备"+it.name;
        acts.push(chatAction(it.equipped?.length?"卸下":"装备",subject+phrase+"。","gear-act" + (it.equipped?.length ? "" : " primary")));
      }
    }
    return acts;
  };

  function renderPackBody() {
    packBody.replaceChildren();
    const q = gearSearch.trim().toLowerCase();
    const match = (it) => !q || (it.name||"").toLowerCase().includes(q) || (it.detail||"").toLowerCase().includes(q);
    const groupsToShow = gearFilter === "all" ? ["combat","arcane","supply"] : [gearFilter];
    const groupTitles = {combat:"⚔ 武器与防具", arcane:"✦ 施法器、消耗品与关键物品", supply:"🎒 冒险杂物与补给"};
    let shown = 0;

    for (const key of groupsToShow) {
      const rows = grouped[key].filter(match);
      if (!rows.length) continue;
      shown += rows.length;
      if (gearFilter === "all") packBody.append(element("h5","pack-group-head",groupTitles[key] + "（" + rows.length + "）"));

      if (key === "supply") {
        // Ultra-clean 2-column compact pocket grid for mundane supplies!
        const gridEl = element("div","supply-grid");
        for (const it of rows) {
          const tile = element("div","supply-tile");
          const left = element("div","supply-info");
          left.append(element("strong","",it.name));
          const meta = buildItemMeta(it);
          if (meta) left.append(element("small","",meta));
          const right = element("div","supply-right");
          right.append(element("span","qty-pill","×" + it.quantity));
          for (const btn of buildItemRefs(it).slice(0, 1)) right.append(btn);
          tile.append(left, right);
          gridEl.append(tile);
        }
        packBody.append(gridEl);
      } else {
        // Prominent RPG gear cards for Weapons/Armor & Arcane/Consumables
        const listEl = element("div","gear-card-list");
        for (const it of rows) {
          const cardEl = element("div","gear-card " + key + (it.equipped?.length ? " is-equipped" : ""));
          const info = element("div","gear-card-info");
          const nameRow = element("div","gear-name-row");
          nameRow.append(element("strong","",it.name));
          if (it.equipped?.length) nameRow.append(element("span","worn","已装备 · " + it.equipped.join("/")));
          if (it.quantity > 1) nameRow.append(element("span","qty-pill","×" + it.quantity));
          info.append(nameRow);
          const meta = buildItemMeta(it);
          if (meta) info.append(element("small","gear-meta",meta));
          const right = element("div","gear-card-actions");
          for (const act of buildItemActions(it)) right.append(act);
          for (const refBtn of buildItemRefs(it)) right.append(refBtn);
          cardEl.append(info, right);
          listEl.append(cardEl);
        }
        packBody.append(listEl);
      }
    }
    if (!shown) packBody.append(element("p","empty-note","没有匹配「" + gearSearch + "」的物品。"));
  }
  renderPackBody();
}
function drawSpells(root,card) {
  if(card.blade_barrier) {
    const wall=card.blade_barrier, box=section(root,"正在维持剑刃护壁");
    const point=p=>"（"+p.join("，")+"）尺";
    const shape=wall.shape==="环形墙"
      ? [["环心",point(wall.point)],["直径",wall.diameter+" 尺"]]
      : [["起点",point(wall.point)],["终点",point(wall.end)]];
    facts(box,[["地点",wall.place],["墙形",wall.shape],...shape,["高度",wall.height+" 尺"],
      ["厚度",wall.thickness+" 尺"],["敏捷豁免 DC",wall.dc],["专注剩余",wall.remaining_seconds+" 秒"]]);
    box.append(ruleAction("剑刃护壁原文",wall.source));
  }
  if(card.prayer_progress) {
    const progress=card.prayer_progress, box=section(root,"正在施展治疗祷言");
    facts(box,[["已投入动作",progress.actions+" / "+progress.required],["受术者",progress.targets.join("、")]]);
    if(progress.can_continue)box.append(chatAction("继续祷告","我继续祷告。","ref-action"));
    if(selectedActor==="hero")box.append(chatAction("停止施法","我主动结束专注，停止施展治疗祷言。","ref-action"));
  }
  if(card.knight_spell_origins) {
    const box=section(root,"奥法骑士任意学派名额");
    for(const [name,entry] of Object.entries(card.knight_spell_origins).filter(([,v])=>v.open)) {
      facts(box,[[entry.slot_level?"战士 "+entry.slot_level+" 级名额":"旧角色已知跨学派法术",name]]);
    }
    box.append(ruleAction("奥法骑士施法原文","phb:r75-0"));
  }
  root.append(actionButton("浏览全部法术",()=>openSpellCatalog(),"ref-action"));
  if(card.transcriptions?.length) {
    const log=section(root,"最近抄录");
    for(const entry of [...card.transcriptions].reverse()) {
      const row=element("details","spell-row");
      row.append(element("summary","",entry.spell+" · "+(entry.success?"已抄入"+entry.book:"抄录失败")));
      facts(row,[["原本",entry.item],["用时",entry.minutes+" 分钟"],["开支",entry.fee+" 金币"]]);
      const refs=element("div","tags");
      if(entry.scroll) {
        row.append(element("p","small","本次使用的卷轴已被摧毁。"));
        refs.append(actionButton("卷轴检定原文",()=>openReference({id:"dmg:r148-980"}),"ref-action"));
      }
      refs.append(actionButton("抄录规则原文",()=>openReference({id:entry.book==="仪式书"?"phb:r169-0":"phb:r114-301"}),"ref-action"));
      row.append(refs);log.append(row);
    }
  }
  const cap=card.slot_max||card.slots||[];
  if(cap.length && !card.pact?.standalone) {
    const box=section(root,"法术位"), strip=element("div","slot-strip");
    (card.slots||cap).forEach((n,i)=>{
      const max=cap[i]||0;
      const total=Math.max(max,n||0);
      if(!total)return;
      const cell=element("div","slot-cell");
      const orbs=element("span","slot-orbs");
      for(let idx=0;idx<total;idx++) orbs.append(element("i","slot-orb"+(idx<n?" lit":" empty")));
      cell.append(element("small","",(i+1)+" 环"), orbs, element("b","",max?n+" / "+max:n+" 额外"));
      strip.append(cell);
    });box.append(strip);
  }
  const spells=card.spellbook || (card.spells||[]).map(name=>({name,origins:[card.class],readiness:(card.prepared||[]).includes(name)?"已准备":"已习得"}));
  if(card.preparation_limits?.some(p=>p.limit)) {
    const prep=section(root,"今日准备");
    for(const p of card.preparation_limits.filter(p=>p.limit)) {
      const fixed=p.automatic?" · 始终准备 "+p.automatic+" 项":"";
      prep.append(element("p","feature-record",p.class+"自选 "+p.selected+" / "+p.limit+" 项"+fixed));
      for(const [tag,label] of [["已准备","自选法术"],["始终准备","始终准备法术"]]) {
        const names=spells.filter(sp=>sp.labels_by_origin?.[p.class]?.includes(tag)).map(sp=>sp.name);
        if(names.length)prep.append(element("p","small",label+" · "+names.join("、")));
      }
      if(p.source) {
        const level=p.class+" "+p.class_level+" 级"+(p.counted_levels!==p.class_level?"（折半向下取整，计 "+p.counted_levels+"）":"");
        prep.append(element("p","small",level+"，"+p.ability+"调整值 "+signed(p.modifier)+"，可自选 "+p.limit+" 项，最高可准备 "+p.max_rank+" 环法术。"),
                    ruleAction(p.class+"准备规则",p.source));
      }
      if(p.first)prep.append(element("p","small","刚获得本职业的施法能力，可在聊天中选择第一份准备清单。"));
    }
  }
  if(card.pact) {
    const p=card.pact; root.append(element("p","small","契约法术位 · "+p.rank+" 环 "+p.remaining+" / "+p.max+" · 短休恢复"+(p.pearl_slots?" · 珍珠恢复的 3 环契约位 "+p.pearl_slots:"")));
  }
  if(!spells.length) {root.append(element("p","empty-note","角色卡尚未记录法术。"));return;}
  const ready=spells.filter(s=>s.available||s.ritual).length;
  const list=section(root,"法术清单 · "+spells.length+" 项");
  list.append(element("p","small","当前可选 "+ready+" 项，施法时还会核对目标、距离和行动。"));
  const bookRows=spells.filter(sp=>sp.scopes_by_origin?.["法师"]?.includes("book"));
  const unprepared=new Set(bookRows.filter(sp=>!sp.scopes_by_origin["法师"].includes("prepared")).map(sp=>sp.name));
  if(bookRows.length){
    const label=element("label","small");
    const filter=element("input");
    filter.type="checkbox";
    label.append(filter,"只看法术书中未准备的法术（"+unprepared.size+"）");
    list.append(label);
    filter.onchange=()=>{
      for(const row of list.querySelectorAll(".spell-row"))row.hidden=filter.checked&&!unprepared.has(row.dataset.spell);
    };
  }
  spells.forEach(sp=>{
    const line=element("details","spell-row");
    line.dataset.spell=sp.name;
    const sum=element("summary"), block=element("div");
    const sources=sp.origins?.length>1 && sp.labels_by_origin
      ? Object.entries(sp.labels_by_origin).map(([origin,tags])=>origin+"·"+tags.join("/"))
      : [...(sp.origins||[]),...(sp.labels||[]).filter(t=>t!=="戏法")];
    block.append(element("strong","",sp.name),element("small","",[sp.rank==null?"":sp.rank===0?"戏法":sp.rank+" 环",...sources].filter(Boolean).join(" · ")));
    sum.append(block,element("span",sp.available?"worn":"spell-note",sp.readiness));line.append(sum);
    for(const pool of sp.feature_uses||[]) {
      const recharge={long:"长休后恢复",short:"短休或长休后恢复"}[pool.rest];
      line.append(element("p","small",[pool.origin+"剩余 "+pool.remaining+"/"+pool.max+" 次",recharge].filter(Boolean).join(" · ")));
    }
    facts(line,[["施法时间",sp.time],["施法距离",sp.distance],["持续时间",sp.duration],["成分",sp.components],...(sp.casting||[]).map(c=>[[c.origin,c.spell_list && c.spell_list+"列表",c.ability].filter(Boolean).join(" · "),"攻击 "+signed(c.attack)+" / 豁免 DC "+c.dc]),["出处",sp.source]]);
    const materials={...sp.usable_materials};
    let recipient;
    if(["法师护甲","树肤术","防护能量伤害","疗伤术","治愈真言"].includes(sp.name) && sp.available) {
      const label=element("label","small","受术者");
      recipient=element("select","wide-field");
      recipient.append(new Option("在对话中指定",""),new Option("自己","自己"));
      for(const member of cardEntries()) {
        if(member.key!==selectedActor && member.card?.name)
          recipient.append(new Option(member.card.name,member.label+"「"+member.card.name+"」"));
      }
      label.append(recipient);line.append(label);
    }
    let alterChoice;
    if(sp.name==="变身术" && sp.available) {
      const label=element("label","small","变身术选项");
      alterChoice=element("select","wide-field");
      for(const [title,value] of [["在对话中指定",""],["水生适应","水生适应"],
          ["改变外貌","改变外貌，"],...["钝击","挥砍","穿刺"].map(type=>["天生武器（"+type+"）","天生武器，造成"+type+"伤害"])]) {
        alterChoice.append(new Option(title,value));
      }
      label.append(alterChoice);line.append(label);
    }
    let wardType;
    let energyType;
    if(sp.name==="防护能量伤害" && sp.available) {
      const label=element("label","small","抵抗的伤害类型");
      energyType=element("select","wide-field");
      energyType.append(new Option("在对话中指定",""));
      for(const type of ["强酸","冷冻","火焰","闪电","雷鸣"])energyType.append(new Option(type,type));
      label.append(energyType);line.append(label);
    }
    if(sp.name==="防护善恶"&&sp.available) {
      const label=element("label","small","防护的生物类型");
      wardType=element("select","wide-field");
      wardType.append(new Option("待选择",""));
      for(const type of ["异怪","天界生物","元素生物","精类生物","邪魔","不死生物"])wardType.append(new Option(type,type));
      label.append(wardType);line.append(label);
    }
    for(const [origin,item] of Object.entries(materials)) {
      const options=sp.material_choices?.[origin]||[item];
      if(options.length===1){facts(line,[[origin+"可用材料",item]]);continue;}
      const label=element("label","small",origin+"施法材料"), select=element("select","wide-field");
      for(const name of options)select.append(new Option(name,name));
      select.onchange=()=>{materials[origin]=select.value;};
      label.append(select);line.append(label);
    }
    for(const [origin,reasons] of Object.entries(sp.ritual_blockers||{})) {
      line.append(element("p","small",origin+"仪式施法："+reasons.join("；")+"。"));
    }
    if(sp.ritual_minutes!=null) {
      facts(line,[["仪式施法时间",durationText(sp.ritual_minutes)],
        ["所缺书籍",sp.missing_ritual_books?.join(" 或 ")],
        ["开始仪式",card.concentration?"将结束对「"+card.concentration+"」的专注":null]]);
    }
    const actions=spellSourceActions(sp.name,sp.source_id,sp.grant_sources);
    if(sp.available && sp.name==="护盾术")actions.append(chatAction("预设反应","如果"+querySubject(card)+"被攻击命中或成为魔法飞弹目标，则立即用反应施放护盾术。","ref-action"));
    else if(sp.available) {
      for(const origin of sp.methods) {
        const multi=sp.origins.length>1;
        const draft=()=>"让"+querySubject(card)+(multi?"使用"+origin+"来源":"")+"施放「"+sp.name+"」，"+
          (materials[origin]?"使用材料「"+materials[origin]+"」，":"")+(wardType?.value?"防护"+wardType.value+"，":"")+
          (energyType?.value?"抵抗"+energyType.value+"，":"")+
          (alterChoice?.value?"选择"+alterChoice.value:"")+(recipient?.value?"目标是"+recipient.value+"。":"");
        actions.append(chatAction(multi?"用"+origin+"施放":"施放",draft,"ref-action"));
      }
    }
    for(const [origin,scopes] of Object.entries(sp.scopes_by_origin||{})) {
      if(!scopes.includes("ritual"))continue;
      actions.append(chatAction("用"+origin+"举行仪式",()=>"让"+querySubject(card)+"使用"+origin+"来源以仪式施放「"+sp.name+"」"+
        (materials[origin]?"，使用材料「"+materials[origin]+"」":"")+"。","ref-action"));
    }
    if(sp.ritual_minutes!=null)actions.append(chatAction("询问仪式施法","查规则："+querySubject(card)+"以仪式施放「"+sp.name+"」需要多久，有哪些条件？","ref-action"));
    line.append(actions);list.append(line);
  });
}
function drawDowntime(root,card) {
  for(const project of card.downtime_projects) {
    const box=section(root,project.name);
    if(project.status) box.append(element("strong","worn",project.status));
    box.append(element("p","small",project.detail));
    if(project.source) box.append(ruleAction(project.name,project.source));
  }
  root.append(actionButton("查看当前行囊",()=>{characterTab="gear";renderSheet();}));
}
function drawGrowth(root,card) {
  if(card.oath_atonement) {
    const trial=card.oath_atonement;
    facts(section(root,"破誓者的救赎"),[["状态",trial.status],["阵营",card.alignment],["守护神",trial.deity],["神圣誓言",trial.oath],["试炼",trial.trial],["完成条件",trial.criterion],["危险",trial.risk]].filter(([,value])=>value));
  }
  const sectionBase=section(root,"职业与背景");
  if(card.custom_background) {
    const b=card.custom_background, group=section(root,"自定义背景 · "+card.background);
    facts(group,[["技能范例",b.skill_base],["背景技能",(b.skills||[]).join("、")],
      ["工具与语言",[...(b.tools||[]),...(b.languages||[])].join("、")],["特性",card.background_feature+" · "+b.feature_from],
      ["装备范例",b.equipment_mode==="范例装备包"?b.base:null],["装备方式",b.equipment_mode],
      ["重复熟练替换",Object.entries(b.replacements||{}).map(([old,replacement])=>old+" → "+replacement).join("、")]]);
    group.append(ruleAction("自定义背景","phb:p125-s8:1"));
  }
  if(card.downtime_projects?.length) {
    sectionBase.append(actionButton("查看休整项目（"+card.downtime_projects.length+"）",()=>{characterTab="downtime";renderSheet();}));
  }
  facts(sectionBase,[["种族",card.race],["背景",card.background],["背景特性",card.background_feature],["职业等级",Object.entries(card.class_levels||{[card.class]:card.level}).map(([k,v])=>k+" "+v+" 级").join("、")],
    ["子职",Object.entries(card.subclasses||{}).map(([k,v])=>k+" · "+v).filter(Boolean).join("、")||card.subclass||"尚未选择"],["战斗风格",card.styles?.join("、")||card.style]]);
  if(card.next_level_xp && card.xp>=card.next_level_xp) sectionBase.append(chatAction("选择升级选项","请按《玩家手册》带"+querySubject(card)+"完成升级，列出本级可选能力。"));
  sectionBase.append(actionButton("查看"+card.race+"的种族特质",()=>{characterTab="race";renderSheet();}));
  const group=section(root,"专长");
  if(!card.feats?.length)group.append(element("p","empty-note","角色卡上没有专长。"));
  else for(const name of new Set(card.feats)) {
    const row=element("div","feature-row");
    row.append(element("span","",name),ruleAction(name,card.feat_sources?.[name]));
    group.append(row);
  }
  for(const [key,val] of Object.entries(card.choices||{})) {
    if(key.startsWith("专长·")&&val&&typeof val==="object"&&!Array.isArray(val)) {
      const details=key==="专长·元素导师"&&card.adept_elements?.length?{...val,element:card.adept_elements}:val;
      const rows=Object.entries(details).map(([k,v])=>[featLabels[k]||(k==="spells"?"习得法术":k),
        k==="ability"?attrNames[v]:Array.isArray(v)?v.join("、"):v]);
      if(rows.length)facts(section(root,key),rows);
      continue;
    }
    if(val==null||val===""||typeof val==="object"&&!Array.isArray(val))continue;
    const labels={ancestry:"龙裔血统",style:"战斗风格",domain:"神圣领域",expertise:"专精",cantrip:"种族戏法",terrain:"偏好地形"};
    const shown=key==="种族属性加值"&&Array.isArray(val)?val.map(k=>(attrNames[k]||k)+" +1"):val;
    const row=element("p","small",(labels[key]||key)+" · "+(Array.isArray(shown)?shown.join("、"):shown)); root.append(row);
  }
  growthOptions(root,card);
  if(card.features?.length) {
    const feats=section(root,"职业成长记录");
    card.features.forEach(entry=>feats.append(element("p","feature-record",typeof entry==="string"?entry:entry.name||entry.text||"")));
  }
}
function buildDraft() {
  const mem=builders[selectedActor];
  if(!mem._loaded) {
    try { Object.assign(mem,JSON.parse(storageGet("builder."+selectedActor)||"{}")); } catch {}
    if(selectedActor==="hero" && !mem.name?.trim() && game.unfinished_hero_name)mem.name=game.unfinished_hero_name;
    mem._loaded=true;
  }
  if(selectedActor==="hero" && bookData && !mem._recoveredChoices && game.unfinished_hero_choices) {
    const recovered=game.unfinished_hero_choices;
    const allocation=game.unfinished_ability_allocation;
    if(allocation && !game.ability_drafts?.hero && !mem.abilityMethod && !mem.ability) {
      mem.abilityMethod=allocation.method==="point_buy"?"27点购点":"标准数组";
      mem.ability=Object.entries(allocation.base).map(([key,v])=>attrNames[key]+v).join("，");
    }
    for(const key of ["race","class","background"]) {
      const value=recovered[key];
      if(!mem[key] && bookData[key]?.some(entry=>entry.name===value))mem[key]=value;
    }
    if(mem.background==="骗子" && !mem.scamProp && game.unfinished_scam_prop)mem.scamProp=game.unfinished_scam_prop;
    if(mem.class==="战士" && !mem.style && recovered.style)mem.style=recovered.style;
    if(mem.background===recovered.background && !mem.artisanKit && game.unfinished_background_kit)
      mem.artisanKit=game.unfinished_background_kit;
    if(mem.race===recovered.race && !Array.isArray(mem.raceAbility) && game.unfinished_race_abilities?.length)
      mem.raceAbility=game.unfinished_race_abilities.map(key=>attrNames[key]);
    if(mem.race===recovered.race && !Array.isArray(mem.raceSkill) && game.unfinished_race_skills?.length)
      mem.raceSkill=[...game.unfinished_race_skills];
    if(mem.class===recovered.class && mem.race===recovered.race && mem.background===recovered.background && !Array.isArray(mem.skill) && game.unfinished_class_skills?.length)
      mem.skill=[...game.unfinished_class_skills];
    if(mem.race===recovered.race && mem.background===recovered.background && !Array.isArray(mem.language) && game.unfinished_extra_languages?.length)
      mem.language=[...game.unfinished_extra_languages];
    if(mem.race===recovered.race && !mem.racialSpell && game.unfinished_racial_cantrip)
      mem.racialSpell=game.unfinished_racial_cantrip;
    if(mem.race===recovered.race && !mem.dwarfTool && game.unfinished_dwarf_tool)
      mem.dwarfTool=game.unfinished_dwarf_tool;
    const first=game.unfinished_first_feat;
    if(mem.race==="变体人类" && !mem.feat && first) {
      const feat=bookData.feat?.find(row=>row.name===first.name);
      if(feat) {
        mem.feat=feat.name;
        mem.featParams={};
        const data=first.choices, spells=Array.isArray(data.spells)?data.spells:[];
        for(const [key,count] of Object.entries(feat.parameters)) {
          let value=data[key];
          if(key==="ability")value=attrNames[value];
          if(key==="cantrips" || key==="rituals")value=spells.slice(0,count);
          if(key==="spell")value=spells[2];
          const values=Array.isArray(value)?value:[value];
          if(values.length===count && values.every(v=>typeof v==="string" && v))mem.featParams[key]=values;
        }
      }
    }
    if(!mem.subclass && mem.class===recovered.class &&
       bookData.subclass?.some(entry=>entry.level===1 && entry.owner===mem.class && entry.name===recovered.subclass)) {
      mem.subclass=recovered.subclass;
    }
    const ancestors=game.unfinished_ancestors;
    const magic=game.unfinished_class_spells;
    if(mem.class===recovered.class && magic?.spell) {
      const skipDaily=mem.noDailySpells && ["牧师","德鲁伊"].includes(mem.class);
      const local=mem.spell||[];
      const ranks=new Map(bookData.spell.map(row=>[row.name,row.rank]));
      const localRanks=new Set(local.map(name=>ranks.get(name)));
      let recoverable=magic.spell;
      if(mem.class==="牧师" && mem.subclass!==recovered.subclass) {
        const automatic=bookData.class.find(job=>job.name==="牧师")?.magic?.domain[mem.subclass]||[];
        recoverable=recoverable.filter(name=>!automatic.includes(name));
        if(!localRanks.has(1) && magic.spell.some(n=>automatic.includes(n)) && !recoverable.some(n=>ranks.get(n)===1))
          mem.noDailySpells=true;
      }
      if(mem.class==="邪术师" && mem.subclass!==recovered.subclass) {
        const expanded=bookData.class.find(job=>job.name===mem.class)?.magic?.expanded[mem.subclass]||[];
        recoverable=recoverable.filter(name=>expanded.includes(name) ||
          bookData.spell.some(row=>row.name===name && row.owners.includes(mem.class)));
      }
      mem.spell=[...local,...recoverable.filter(name=>!localRanks.has(ranks.get(name)) && !(skipDaily && ranks.get(name)>0))];
      if(magic.noDailySpells && !localRanks.has(1))mem.noDailySpells=true;
      if(Array.isArray(magic.prepared) && !mem.prepared?.length && !mem.noDailySpells) {
        mem.prepared=magic.prepared.filter(name=>mem.spell.includes(name));
        mem.noDailySpells=mem.prepared.length===0;
      }
    }
    if(mem.class==="牧师" && mem.subclass==="知识领域") {
      for(const key of ["blessingSkills","blessingLanguages"]) {
        const picks=game.unfinished_knowledge_blessing?.[key];
        if(!mem[key]?.length && picks?.length)mem[key]=[...picks];
      }
    }
    if(mem.race==="龙裔" && !mem.ancestry && ancestors?.ancestry)mem.ancestry=ancestors.ancestry;
    if(mem.class==="术士" && mem.subclass==="龙族血脉" && !mem.dragonAncestor && ancestors?.dragonAncestor)
      mem.dragonAncestor=ancestors.dragonAncestor;
    Object.defineProperty(mem,"_recoveredChoices",{value:true,configurable:true});
  }
  if(game.ability_drafts?.[selectedActor] && !mem.abilityMethod && !mem.ability)mem.abilityMethod="掷骰";
  return mem;
}
function saveDraft(model) { storageSet("builder."+selectedActor,JSON.stringify(model)); }
function raceFields(model) {
  return [["种族加值",model.raceAbility],["种族技能",model.raceSkill],["种族戏法",model.racialSpell?[model.racialSpell]:[]],
    ["巨龙先祖",model.subclass==="龙族血脉"&&model.dragonAncestor?[model.dragonAncestor]:[]],
    ["矮人工艺",model.dwarfTool?[model.dwarfTool]:[]],["龙族先祖",model.ancestry?[model.ancestry]:[]],
    ["首级专长",model.feat?[model.feat]:[]],...Object.entries(model.featParams||{}).map(([key,v])=>[featLabels[key],v.filter(Boolean)])];
}
function blessingFields(model) {
  return model.class==="牧师"&&model.subclass==="知识领域"?
    [["知识祝福技能",model.blessingSkills],["知识祝福语言",model.blessingLanguages]]:[];
}
function builderText(model,job) {
  const draft=game.ability_drafts?.[selectedActor];
  const scores=model.abilityMethod==="掷骰"&&draft?
    Object.entries(rolledAssignments(model,draft)).map(([key,value])=>attrNames[key]+value).join("、"):model.ability;
  const pairs = [["名字",model.name],["种族",model.race],["职业",model.class],["背景",model.background],
                 ["属性（种族加值前）",scores],["生成属性方式",model.abilityMethod],["额外语言",model.language],["职业技能",model.skill],["起始装备",usesStartingWealth(model)?"":Object.entries(model.gear||{}).map(([i,v])=>"第"+(+i+1)+"组 "+v).join("、")],
                 ...buildSpellFields(model,job),["子职",model.subclass],["战斗风格",model.style],["建卡饰品",model.rollTrinket?"按饰品表掷骰":""],["职业工具",model.classTools],...blessingFields(model),...raceFields(model),...backgroundPairs(model)];
  return "我想为"+actorText()+"建卡。"+pairs.filter(([,v])=>v?.length)
    .map(([k,v])=>k+"选"+(Array.isArray(v)?v.join("、"):v)+"。").join("")+"请保留这些选择，按手册带我完成剩余步骤。"+bodyDraft(model);
}
function bodyDraft(model) {
  if(model.bodyMethod==="roll")return "身高与体重按手册掷骰。";
  if(model.bodyMethod==="manual"&&model.heightCm&&model.weightKg)return "身高"+model.heightCm+"厘米，体重"+model.weightKg+"公斤。";
  return "";
}
function spellSelections(model) {
  const spellRows=bookData.spell;
  return [0,1].map(rank=>(model.spell||[]).filter(name=>spellRows.some(s=>s.name===name&&s.rank===rank)));
}
function wizardBook(leveled,magic) {
  if(leveled.length)return leveled;
  return (magic?.recommended||[]).filter(name=>bookData.spell.some(s=>s.name===name&&s.rank===1));
}
function buildSpellFields(model,job) {
  const [cantrips,leveled]=spellSelections(model);
  const mode=job?.magic?.mode;
  const label=mode==="book"?"法术书一环法术":mode==="prepared"?"今日准备":"已知一环法术";
  const daily=mode==="prepared"?leveled:model.prepared;
  const preparation=daily?.length?daily:model.noDailySpells?["无"]:[];
  return [["职业戏法",cantrips],[label,mode==="prepared"?preparation:leveled],
          ["今日准备",mode==="book"?preparation:[]]];
}
function abilitySelection(model) {
  if(model.abilityMethod==="掷骰") {
    const draft=game.ability_drafts?.[selectedActor];
    if(!draft)return null;
    const assigned=rolledAssignments(model,draft);
    const sorted=nums=>[...nums].sort((a,b)=>a-b).join(",");
    return Object.keys(assigned).length===6 && sorted(Object.values(assigned))===sorted(draft.pool)?assigned:null;
  }
  const result=fixedAssignments(model);
  if(!result||Object.keys(result).length!==6)return null;
  const values=Object.values(result);
  const legal=model.abilityMethod==="27点购点"?values.reduce((sum,v)=>sum+pointCosts[v-8],0)<=27:
    values.sort((a,b)=>a-b).join(",")==="8,10,12,13,14,15";
  return legal?result:null;
}
const pointCosts=[0,1,2,3,4,5,7,9];
function fixedAssignments(model) {
  if(!model.ability)return {};
  const names=Object.entries(attrNames);
  const fields=model.ability.trim().split(/[、，,\s]+/);
  const result={};
  for(const field of fields) {
    const entry=names.find(([,name])=>field.startsWith(name));
    if(!entry||entry[0] in result)return null;
    const number=field.slice(entry[1].length);
    if(!/^(?:[89]|1[0-5])$/.test(number))return null;
    result[entry[0]]=Number(number);
  }
  return result;
}
function fixedControls(block,model) {
  const pointBuy=model.abilityMethod==="27点购点";
  const choices=fixedAssignments(model)||{};
  const spent=Object.values(choices).reduce((sum,v)=>sum+pointCosts[v-8],0);
  block.append(element("p","small",pointBuy?"剩余 "+(27-spent)+" / 27 点":"标准数组每个数值可分配一次"));
  const group=element("div","roll-distribution");
  for(const [key,name] of Object.entries(attrNames)) {
    const label=element("label","",name),input=element("select","wide-field");
    input.setAttribute("aria-label","基础"+name);
    const empty=element("option","","待分配");empty.value="";input.append(empty);
    for(const v of pointBuy?[8,9,10,11,12,13,14,15]:[15,14,13,12,10,8]) {
      const option=element("option","",String(v));option.value=String(v);
      option.disabled=pointBuy?spent-(pointCosts[choices[key]-8]||0)+pointCosts[v-8]>27:
        Object.entries(choices).some(([other,value])=>other!==key && value===v);
      input.append(option);
    }
    input.value=choices[key]??"";
    input.onchange=()=>{
      if(input.value)choices[key]=Number(input.value);else delete choices[key];
      model.ability=Object.entries(choices).map(([k,v])=>attrNames[k]+v).join("，");
      saveDraft(model);renderSheet();
    };
    label.append(input);group.append(label);
  }
  block.append(group);
}
function rolledAssignments(model,draft) {
  return model.rollPool===JSON.stringify([draft.pool,draft.assigned])?{...model.rollChoices}:{...draft.assigned};
}
function rolledControls(block,model) {
  const draft=game.ability_drafts?.[selectedActor];
  if(!draft) {
    block.append(chatAction("掷六组初始属性","为"+actorText()+"掷六组初始属性。","action-btn"));
    return;
  }
  const choices=rolledAssignments(model,draft);
  block.append(element("p","small","实际骰值 "+draft.pool.join("、")));
  const group=element("div","roll-distribution");
  for(const [key,name] of Object.entries(attrNames)) {
    const label=element("label","",name), input=element("select","wide-field");
    input.setAttribute("aria-label","掷骰分配"+name);
    const empty=element("option","","待分配");empty.value="";input.append(empty);
    for(const n of [...new Set(draft.pool)].sort((a,b)=>b-a)) {
      const available=draft.pool.filter(v=>v===n).length-Object.entries(choices).filter(([k,v])=>k!==key&&v===n).length;
      const opt=element("option","",String(n));opt.value=String(n);opt.disabled=available<=0;
      input.append(opt);
      if(available<=0 && choices[key]!=null && choices[key]!==n) {
        for(const [other,value] of Object.entries(choices)) {
          if(value!==n)continue;
          const swap=element("option","",n+"（与"+attrNames[other]+"对调）");
          swap.value="swap:"+other;input.append(swap);
        }
      }
    }
    input.value=choices[key]??"";
    input.onchange=()=>{
      if(input.value.startsWith("swap:")) {
        const other=input.value.slice(5);
        [choices[key],choices[other]]=[choices[other],choices[key]];
      } else if(input.value)choices[key]=Number(input.value);
      else delete choices[key];
      model.rollPool=JSON.stringify([draft.pool,draft.assigned]);model.rollChoices=choices;
      saveDraft(model);renderSheet();
    };
    label.append(input);group.append(label);
  }
  block.append(group);
}
const gearCategories=["军用","军用近战","简易","简易近战","乐器"];
const prettyGear=s=>s.replaceAll("*"," × ").replaceAll("+"," 和 ");
const rawGear=s=>s.replaceAll(/\s/g,"").replaceAll("×","*").replaceAll("和","+");
function gearSections(model,job) {
  if((usesStartingWealth(model))||!Object.keys(model.gear||{}).length)return [];
  return job.gear.map((group,i)=>{
    if(model.gear[i])return rawGear(model.gear[i]);
    return !group.includes("|")&&!group.split("+").some(v=>gearCategories.includes(v))?group:"";
  });
}
function missingGearChoices(model,job) {
  const missing=[];
  gearSections(model,job).forEach((value,i)=>{
    const group=job.gear[i];
    const pending=(value || group).split("+").filter(part=>gearCategories.includes(part));
    if(value && !pending.length)return;
    const label=part=>part==="乐器" ? part : part+"武器";
    const choice=(!value && group.includes("|"))
      ? group.split("|").map(prettyGear).join(" 或 ")
      : pending.map(label).join("、");
    missing.push("第 "+(i+1)+" 组（"+choice+"）");
  });
  return missing;
}
function quickBuildText(model,job) {
  const scores=abilitySelection(model);
  const pairs=[["职业技能",model.skill],["战斗风格",model.style?[model.style]:[]],...buildSpellFields(model,job),
    ["子职",model.subclass?[model.subclass]:[]],["职业工具",model.classTools],...blessingFields(model),
    [(model.abilityMethod||"标准数组")+"属性",scores?Object.entries(scores).map(([k,v])=>attrNames[k]+v):[]],
    ["起始装备",gearSections(model,job).map(s=>prettyGear(s).replaceAll(" ",""))],["建卡饰品",model.rollTrinket?["按饰品表掷骰"]:[]],["额外语言",model.language],...raceFields(model),...backgroundPairs(model)];
  const fields=pairs.filter(([,v])=>v?.length).map(([k,v])=>k+"选"+v.join("、")+"。").join("");
  const [cantrips,leveled]=spellSelections(model);
  const partial=(cantrips.length>0 && cantrips.length<job.magic?.cantrips) ||
    (leveled.length>0 && job.magic?.mode!=="prepared" && leveled.length<job.magic?.known);
  return "请为"+actorText()+"「"+model.name+"」建卡：种族为"+model.race+"，职业为"+model.class+"，背景为"+model.background+"。"+fields+(fields&&!partial?"保留以上自选，":"")+"其余按手册快速建卡。"+bodyDraft(model);
}
function chooseBuild(key,row) {
  const model=buildDraft();
  if(["spell","prepared","skill","language","raceAbility","raceSkill","blessingSkills","blessingLanguages"].includes(key)) {
    const values=model[key]||[];
    model[key]=values.includes(row.name)?values.filter(v=>v!==row.name):[...values,row.name];
    if(key==="prepared" || key==="spell" && ["牧师","德鲁伊"].includes(model.class) && bookData.spell.some(s=>s.name===row.name&&s.rank===1))delete model.noDailySpells;
    if(key==="spell" && values.includes(row.name))model.prepared=(model.prepared||[]).filter(s=>s!==row.name);
  } else {
    if(key==="class"||key==="subclass"){delete model.blessingSkills;delete model.blessingLanguages;delete model.dragonAncestor;}
    if(key==="class"){delete model.style;delete model.noDailySpells;}
    if(key==="class" && model.class!==row.name) {
      delete model.classTools;
      if(model.skill)model.skill=model.skill.filter(name=>row.skills?.includes(name));
      delete model.spell;delete model.prepared;delete model.gear;delete model.gearTypes;delete model.subclass;
    }
    if(key==="background" && model.background!==row.name) {
      const granted=selectedBackgroundSkills(model,row);
      if(model.skill)model.skill=model.skill.filter(name=>!granted.includes(name));
      if(model.raceSkill)model.raceSkill=model.raceSkill.filter(name=>!granted.includes(name));
      if(!row.kit_options?.includes(model.artisanKit))delete model.artisanKit;
    }
    if(key==="race"&&model.race!==row.name) {
      for(const k of ["raceAbility","raceSkill","racialSpell","dwarfTool","feat","featParams","ancestry","language"])delete model[k];
      if(model.skill && row.skills?.length)model.skill=model.skill.filter(name=>!row.skills.includes(name));
    }
    if(key==="feat")delete model.featParams;
    model[key]=model[key]===row.name?null:row.name;
    if(key==="subclass" && model.class==="牧师" && model.subclass && model.spell?.length) {
      const automatic=bookData.class.find(job=>job.name==="牧师").magic.domain[model.subclass]||[];
      if(model.spell.some(name=>automatic.includes(name))) {
        model.spell=model.spell.filter(name=>!automatic.includes(name));
        model.noDailySpells=!spellSelections(model)[1].length;
      }
    }
  }
  saveDraft(model);renderSheet();
}
function handbookChoices(key) {
  return [...(bookData[key]||[]),...(bookData["dmg_"+key]||[])];
}
function featControls(root,model,feat,unavailableLanguages) {
  const names=rows=>rows.map(r=>r.name);
  const caster=model.featParams?.spell_class?.[0]||"法师";
  const spells=bookData.spell.filter(s=>s.owners.includes(caster));
  const featSpells=feat.spell_choices?.[caster]||[];
  const options={strike:feat.strikes,ability:feat.casting_attributes||feat.attributes,element:["强酸","冷冻","火焰","闪电","雷鸣"],spell_class:feat.spell_classes,
    cantrips:featSpells,rituals:featSpells,spell:names(spells.filter(s=>s.rank===1)),languages:names(bookData.language),
    proficiencies:names([...bookData.skill,...bookData.feat_tools]),weapons:names(bookData.weapon),maneuvers:names(bookData.maneuver)};
  for(const [key,count] of Object.entries(feat.parameters)) {
    const label=featLabels[key];
    root.append(element("p","small",label+(count>1?" · "+count+" 项":"")));
    const chosen=model.featParams?.[key]||[];
    for(let i=0;i<count;i++) {
      const field=element("select","wide-field");field.setAttribute("aria-label",label+" "+(i+1));
      const empty=element("option","","待选择");empty.value="";field.append(empty);
      for(const n of options[key]) {
        const item=element("option","",n);item.value=n;
        item.disabled=(chosen.includes(n)&&chosen[i]!==n)||(key==="languages" && unavailableLanguages.has(n));
        field.append(item);
      }
      field.value=chosen[i]||"";
      field.onchange=()=>{
        model.featParams??={};
        const values=Array.from({length:count},(_,j)=>j===i?field.value:chosen[j]||"");
        if(values.some(Boolean))model.featParams[key]=values;else delete model.featParams[key];
        if(key==="spell_class") {
          const nextClass=field.value;
          const nextFeatSpells=feat.spell_choices?.[nextClass]||[];
          const firstLevel=names(bookData.spell.filter(s=>s.rank===1&&s.owners.includes(nextClass)));
          for(const dependent of ["cantrips","spell","rituals"]) {
            const previous=model.featParams[dependent];
            if(!previous)continue;
            const allowed=dependent==="spell"?firstLevel:nextFeatSpells;
            const retained=previous.map(name=>allowed.includes(name)?name:"");
            model.featParams[dependent]=retained;
          }
        }
        saveDraft(model);renderSheet();
      };
      root.append(field);
    }
  }
}
function drawBuilder(root) {
  const model=buildDraft();
  const ruling=game.linguist_ruling;
  const approvedLanguage=name=>selectedActor==="hero" && ruling?.languages?.includes(name) &&
    ["name","race","class","background"].every(key=>model[key]===ruling.identity[key]);
  root.append(actionButton("查法术目录",()=>openSpellCatalog(model.class),"ref-action"));
  let quick;
  const gearHint=element("p","small");
  gearHint.setAttribute("aria-live","polite");
  const acceptableName=()=>model.name && /^[\p{L}\p{N}_·•．. '’\-]{1,60}$/u.test(model.name) && /\p{L}/u.test(model.name)
    && !/待定|未定|未命名|没想好|还没想好|随便起|你来取|由你决定|暂不确定/.test(model.name);
  function updateQuick() {
    if(!quick)return;
    const scores=abilitySelection(model);
    const guided=(model.ability||model.abilityMethod)&&!scores;
    const missingGear=missingGearChoices(model,job);
    const gearComplete=!missingGear.length;
    gearHint.hidden=gearComplete;
    gearHint.textContent=gearComplete?"":"请在「装备」里补选："+missingGear.join("、")+"。";
    const languagesValid=!model.language?.length||model.language.length===languages&&model.language.every(n=>
      bookData.language.some(l=>l.name===n&&l.standard)&&!unavailableExtraLanguages.has(n));
    const [cantrips,leveled]=spellSelections(model);
    const skills=selectedBackgroundSkills(model,base);
    const allowedSkills=job.skills.filter(n=>!skills.includes(n)&&!race.skills.includes(n)&&!model.raceSkill?.includes(n));
    const complete=(items,limit)=>!items?.length||items.length===limit;
    const raceComplete=(complete(model.raceAbility,2)||(race.size_choices?.length&&model.raceAbility?.length===3))&&(model.raceAbility||[]).every(n=>race.ability_choices?.includes(n))
      &&complete(model.raceSkill,race.skill_count)&&(model.raceSkill||[]).every(n=>!skills.includes(n)&&!model.skill?.includes(n))
      &&Object.entries(model.featParams||{}).every(([key,list])=>list.length===feat?.parameters[key]&&list.every(Boolean)&&new Set(list).size===list.length)
      &&!(model.featParams?.languages||[]).some(n=>unavailableFeatLanguages.has(n)||(!bookData.language.find(l=>l.name===n)?.standard && !approvedLanguage(n)));
    const canUse=names=>names.every(n=>eligibleSpell.some(s=>s.name===n));
    const subAllowed=!model.subclass||bookData.subclass.some(s=>s.owner===model.class&&s.level===1&&s.name===model.subclass);
    const book=wizardBook(leveled,magic);
    const cap=preparedLimit;
    const withinCap=(values,limit)=>!values?.length || limit!=null&&values.length<=limit;
    const spellsComplete=withinCap(cantrips,magic?.cantrips)&&withinCap(leveled,magic?.mode==="prepared"?cap:magic?.known)
      && canUse([...cantrips,...leveled]) && cantrips.length+leveled.length===(model.spell||[]).length
      && !(model.prepared||[]).some(s=>magic?.mode!=="book"||!book.includes(s))
      && withinCap(model.prepared,cap);
    quick.hidden=guided||!subAllowed;
    const blessingReady=blessingFields(model).every(([,items])=>complete(items,2))
      &&(model.blessingLanguages||[]).every(n=>blessingLanguages.some(l=>l.name===n&&l.standard));
    quick.disabled=quick.hidden||busy||!!readPending()||!acceptableName()||model.bodyMethod==="manual"&&!bodyDraft(model)||!gearComplete||!languagesValid||!raceComplete||!blessingReady||!validCustomBackground(model,unavailableBackgroundLanguages)||!complete(model.skill,job.skill_count)
      ||!(model.skill||[]).every(n=>allowedSkills.includes(n))||!spellsComplete;
    quick.title=!acceptableName()?"先填写角色姓名":quick.disabled?"已开始自选的组需选够数量；也可以带入聊天和 DM 讨论。":"按已选选项创建角色，其余采用手册推荐";
  }
  const head=element("div","builder-head"), heading=element("div");
  heading.append(element("small","card-overline","角色创建"),element("h3","character-name","创建你的冒险者"));
  const name=element("input","name-field");name.placeholder="角色姓名";name.setAttribute("aria-label","角色姓名");name.maxLength=60;
  name.value=model.name||"";name.oninput=()=>{model.name=name.value.trim();saveDraft(model);updateQuick();};head.append(heading,name);root.append(head);
  const appearance=element("details","racial-trait"), caption=element("summary");caption.textContent="身高与体重（可选）";appearance.append(caption);
  const method=element("select","wide-field");method.setAttribute("aria-label","身高体重方式");
  for(const [value,label] of [["","暂不登记"],["roll","按玩家手册掷骰"],["manual","手动登记"]]){
    const opt=element("option","",label);opt.value=value;method.append(opt);
  }
  method.value=model.bodyMethod||"";appearance.append(method);
  const measures=element("div","physique-measures");appearance.append(measures);
  for(const [key,label] of [["heightCm","身高（厘米）"],["weightKg","体重（公斤）"]]){
    const field=element("input","wide-field");field.type="number";field.min="0.01";field.step="any";field.placeholder=label;
    field.setAttribute("aria-label",label);field.value=model[key]||"";
    field.oninput=()=>{model[key]=field.validity.valid?field.value:"";saveDraft(model);updateQuick();};measures.append(field);
  }
  measures.hidden=model.bodyMethod!=="manual";
  method.onchange=()=>{model.bodyMethod=method.value;measures.hidden=method.value!=="manual";saveDraft(model);updateQuick();};
  appearance.append(ruleAction("查看身高体重表","phb:r121-1534"));root.append(appearance);
  if(!bookData) {
    root.append(element("p","empty-note",bookError||"正在从本地手册载入选项……"));
    if(bookError)root.append(actionButton("重新载入",()=>{bookError="";loadBook();renderSheet();}));else loadBook();
    root.append(chatAction("用聊天建卡","请一步步帮我建立"+actorText()+"的角色卡。"));
    return;
  }
  const job=(bookData.class||[]).find(c=>c.name===model.class), base=bookData.background.find(b=>b.name===model.background), custom=model.customBackground;
  const bg=custom&&base?{...base,extra_languages:0,skills:selectedBackgroundSkills(model,base)}:base;
  const magic=job?.magic, subclass=model.subclass||magic?.default_subclass;
  const domain=magic?.domain[subclass]||[], expanded=magic?.expanded[subclass]||[];
  const eligibleSpell=magic?bookData.spell.filter(s=>s.rank<=1 && (s.owners.includes(model.class)||expanded.includes(s.name)) && !domain.includes(s.name)):[];
  const feat=bookData.feat.find(f=>f.name===model.feat);
  const race=handbookChoices("race").find(r=>r.name===model.race);
  function preparationPreview() {
    const scores=abilitySelection(model), base=magic?.prepared_limits[model.race];
    if(!base || !scores&&(model.ability||model.abilityMethod==="掷骰"||model.abilityMethod==="27点购点"))return null;
    const attr=magic.casting_ability,label=attrNames[attr],bonus=magic.racial_bonus[model.race];
    const defaults=job.priority.filter(k=>model.race!=="半精灵"||k!=="cha").slice(0,2);
    const picks=model.raceAbility||[];
    let byRace=0;
    if(race?.size_choices?.length && [2,3].includes(picks.length)){
      byRace=Number(picks.includes(label))+Number(picks.length===2 && picks[0]===label)-bonus;
    }else if(picks.length===2){
      byRace=Number(picks.includes(label))-Number(defaults.includes(attr));
    }
    const featAttr=model.featParams?.ability?.[0]||feat?.attributes?.[0];
    const score=(scores?.[attr]??15)+bonus+byRace+Number(featAttr===label);
    const modifier=Math.floor((score-10)/2);
    return {label,score,modifier,limit:Math.max(1,(model.class==="奇械师"?0:1)+modifier)};
  }
  const preparation=preparationPreview(),preparedLimit=preparation?.limit;
  const leveledLimit=magic?.mode==="prepared"?preparedLimit:magic?.known;
  const blessing=bookData.subclass.find(s=>s.name===model.subclass&&s.owner===model.class&&s.blessing_skills);
  const sharedLanguages=[...(race?.native_languages||["通用语"]),...(model.featParams?.languages||[])];
  if(subclass==="龙族血脉")sharedLanguages.push("龙语");
  const backgroundTraining=model.customBackground?.training||[];
  const extraLanguages=model.language||[], blessingChoices=blessing?(model.blessingLanguages||[]):[];
  const unavailableFeatLanguages=new Set([...(race?.native_languages||["通用语"]),...extraLanguages,...backgroundTraining,...blessingChoices]);
  if(subclass==="龙族血脉")unavailableFeatLanguages.add("龙语");
  const unavailableExtraLanguages=new Set([...sharedLanguages,...backgroundTraining,...blessingChoices]);
  const unavailableBackgroundLanguages=new Set([...sharedLanguages,...extraLanguages,...blessingChoices]);
  const otherLanguages=new Set([...sharedLanguages,...extraLanguages,...backgroundTraining]);
  const blessingLanguages=bookData.language.filter(l=>!otherLanguages.has(l.name));
  const merchant=model.background==="公会商人" && !model.customBackground;
  const languages=(race?.extra_languages||0)+(bg?.extra_languages||0)+Number(merchant && model.merchantTraining==="额外语言");
  const choices=["race","class","background","ability"];
  if(base)choices.push("customBackground");
  if(race?.ability_choices?.length)choices.push("raceAbility");
  if(race?.skill_count)choices.push("raceSkill");
  if(race?.innate_class)choices.push("racialSpell");
  if(race?.tool_choices?.length)choices.push("dwarfTool");
  if(job)choices.push("skill","gear");
  if(model.class==="战士")choices.push("style");
  if(magic) {
    choices.push("cantrips",magic.mode==="prepared"?"prepared":"spell");
    if(magic.mode==="book")choices.push("prepared");
  }
  if(bookData.ancestry.some(row=>(row.owner||"龙裔")===model.race))choices.push("ancestry");
  if(model.subclass==="龙族血脉")choices.push("dragonAncestor");
  if(languages>0 || model.language?.length)choices.push("language");
  if(bookData.subclass?.some(s=>s.owner===model.class&&s.level===1))choices.push("subclass");
  if(blessing)choices.push("blessingSkills","blessingLanguages");
  if(model.race==="变体人类"){
    choices.push("feat");
    if(feat&&Object.keys(feat.parameters).length)choices.push("featChoices");
  }
  const tab=choices.includes(builderTabs[selectedActor])?builderTabs[selectedActor]:"race";
  const nav=element("div","builder-tabs");
  choices.forEach(key=>nav.append(toggleButton(categoryNames[key],key===tab,()=>{builderTabs[selectedActor]=key;renderSheet();})));
  root.append(nav);
  const block=section(root,categoryNames[tab]);
  const useWealth=usesStartingWealth(model);
  if(tab==="gear"){
    const field=element("label"),check=document.createElement("input");
    check.type="checkbox";check.checked=!!model.rollTrinket;
    check.onchange=()=>{model.rollTrinket=check.checked;saveDraft(model);updateQuick();};
    field.append(check,"按饰品表掷一件建卡饰品（d100）");block.append(field);
  }
  if(tab==="gear" && !custom && job?.starting_wealth){
    const field=element("label","","起装方式"),select=element("select","wide-field");
    for(const name of ["职业与背景装备包","职业起始财富"])select.append(new Option(name,name));
    select.selectedIndex=useWealth?1:0;
    select.onchange=()=>{model.startingWealth=select.selectedIndex===1;saveDraft(model);renderSheet();};
    field.append(select);block.append(field);
    const wealth=job.starting_wealth;
    if(wealth)block.append(element("p","small",job.name+"起始财富 "+wealth.formula+"，可得 "+wealth.min_gp+" 至 "+wealth.max_gp+" 金币。"),actionButton("查看职业起始财富表",()=>openReference({id:wealth.source}),"ref-action"));
  }
  if(tab==="background" && merchant) {
    const field=element("label","","公会商人熟练项"), select=element("select","wide-field");
    for(const name of ["工匠工具","领航工具","额外语言"])select.append(new Option(name,name));
    select.value=model.merchantTraining||"工匠工具";
    select.onchange=()=>{model.merchantTraining=select.value;saveDraft(model);renderSheet();};
    field.append(select);block.append(field);
  }
  if(tab==="background" && !custom && base?.gaming_choices?.length){
    const field=element("label","","赌具熟练"), select=element("select","wide-field");
    select.setAttribute("aria-label","赌具熟练");
    select.append(new Option("按手册补齐",""));
    for(const name of base.gaming_choices)select.append(new Option(name,name));
    select.value=model.gamingSet||"";
    select.onchange=()=>{model.gamingSet=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  const souvenir=model.background==="士兵"?["士兵战利品","soldierTrophy",["匕首","毁坏的武器","军旗碎片"]]:
    ["艺人","角斗士"].includes(model.background)?["倾慕者信物","admirerToken",["情书","一缕头发","饰品"]]:
    ["水手","海盗"].includes(model.background)?["水手护身符","sailorCharm",["兔脚","穿孔小石头","按饰品表掷骰"]]:null;
  if(tab==="background" && souvenir && !custom && !useWealth){
    const [label,key,options]=souvenir;
    const field=element("label","",label), select=element("select","wide-field");
    select.append(new Option("暂不指定",""));
    for(const name of options)select.append(new Option(name,name));
    select.value=model[key]||"";
    select.onchange=()=>{model[key]=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  if(tab==="background" && base?.kit_options?.length && !custom && !useWealth) {
    const field=element("label","","背景起始装备");
    const select=element("select","wide-field");
    select.setAttribute("aria-label","背景起始装备");
    for(const value of ["",...base.kit_options]) {
      const option=element("option","",value||"按手册推荐");option.value=value;select.append(option);
    }
    select.value=model.artisanKit||"";
    select.onchange=()=>{model.artisanKit=select.value;saveDraft(model);};
    field.append(select);block.append(field);
  }
  if(tab==="background" && model.background==="骗子" && !model.customBackground && !useWealth) {
    const field=element("label","", "起始行骗道具");
    const select=element("select","wide-field");
    for(const [value,label] of [["作弊骰子","作弊骰子（一套，默认）"],["彩色液体塞口瓶","彩色液体塞口瓶 × 10"],["暗号纸牌","暗号纸牌（一套）"],["伪造的公爵玺戒","伪造的公爵玺戒"]]) {
      const option=element("option","",label);option.value=value;select.append(option);
    }
    select.value=model.scamProp||"作弊骰子";
    select.onchange=()=>{model.scamProp=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  let rows=handbookChoices(tab);
  if(tab==="customBackground") {
    customBackgroundControls(block,model,updateQuick,unavailableBackgroundLanguages);
  } else if(tab==="featChoices") {
    featControls(block,model,feat,unavailableFeatLanguages);
  } else if(tab==="ability") {
    block.append(element("p","small","先分配六项基础属性，再加种族加值。"));
    const method=element("select","wide-field");method.setAttribute("aria-label","属性生成方式");
    for(const label of ["标准数组","27点购点","掷骰"]){const opt=element("option","",label);opt.value=label;method.append(opt);}
    method.value=model.abilityMethod||"标准数组";
    method.onchange=()=>{
      const previous=model.abilityMethod||"标准数组";
      model.fixedAbilityDrafts??={};
      if(previous!=="掷骰")model.fixedAbilityDrafts[previous]=model.ability||"";
      model.abilityMethod=method.value;
      model.ability=model.fixedAbilityDrafts[method.value]||"";
      saveDraft(model);renderSheet();
    };
    block.append(method);
    if(model.abilityMethod==="掷骰")rolledControls(block,model);
    else fixedControls(block,model);
    block.append(ruleAction("决定属性值",model.abilityMethod==="27点购点"?"phb:r13-1029":"phb:r12-1647"));
    if(model.ability||model.abilityMethod||model.rollChoices)block.append(actionButton("清除本地属性选择",()=>{
      delete model.ability;delete model.fixedAbilityDrafts;delete model.abilityMethod;delete model.rollChoices;delete model.rollPool;
      saveDraft(model);renderSheet();
    }));
  } else if(tab==="gear" && useWealth) {
    block.append(element("p","small","创建角色时按职业掷财富骰，结果计入钱包。"));
  } else if(tab==="gear") {
    block.append(element("p","small","每组选择一套装备。选择武器类别或乐器后，再指定具体物品。"));
    block.append(actionButton("载入职业起始装备",()=>{
      model.gear={};model.gearTypes={};
      job.gear_defaults.forEach((g,i)=>{model.gear[i]=prettyGear(g);model.gearTypes[i]=job.gear[i].split("|")[0];});
      saveDraft(model);renderSheet();
    }));
    if(Object.keys(model.gear||{}).length)block.append(actionButton("清除装备选择",()=>{delete model.gear;delete model.gearTypes;saveDraft(model);renderSheet();}));
    (job.gear||[]).forEach((group,i)=>{
      const select=element("select","wide-field");select.setAttribute("aria-label","起始装备第 "+(i+1)+" 组");
      const def=element("option","","第 "+(i+1)+" 组 · 由 DM 引导");def.value="";select.append(def);
      group.split("|").forEach(text=>{const opt=element("option","",prettyGear(text));opt.value=text;select.append(opt);});
      const existing=rawGear(model.gear?.[i]||"");
      const template=model.gearTypes?.[i]||(group.split("|").includes(existing)?existing:"");
      select.value=template;
      select.onchange=()=>{
        model.gear??={};model.gearTypes??={};
        if(select.value){model.gearTypes[i]=select.value;model.gear[i]=prettyGear(select.value);}
        else {delete model.gear[i];delete model.gearTypes[i];}
        saveDraft(model);renderSheet();
      };
      block.append(select);
      template.split("+").forEach((category,j)=>{
        if(!gearCategories.includes(category))return;
        const row=element("select","wide-field");row.setAttribute("aria-label","第 "+(i+1)+" 组第 "+(j+1)+" 件具体物品");
        const choices=category==="乐器"?bookData.instrument:bookData.weapon.filter(w=>w.category.startsWith(category));
        const placeholder=element("option","","选一件"+category);placeholder.value=category;row.append(placeholder);
        choices.forEach(v=>{const opt=element("option","",v.name);opt.value=v.name;row.append(opt);});
        row.value=existing.split("+")[j]||category;
        row.onchange=()=>{const parts=rawGear(model.gear[i]).split("+");parts[j]=row.value;model.gear[i]=prettyGear(parts.join("+"));saveDraft(model);updateQuick();};
        block.append(row);
      });
    });
    block.append(actionButton("查看"+job.name+"起始装备原文",()=>openReference({id:job.gear_source,query:job.name+"起始装备"}),"ref-action"));
  } else {
    if(tab==="blessingSkills")rows=bookData.skill.filter(s=>blessing.blessing_skills.includes(s.name));
    if(tab==="blessingLanguages")rows=bookData.language.filter(l=>blessingLanguages.includes(l)||model.blessingLanguages?.includes(l.name));
    if(tab==="blessingSkills"||tab==="blessingLanguages"){
      block.append(element("p","small",tab==="blessingSkills"?"任选两项，相关检定使用双倍熟练加值。":"另学两门语言。特种语言可带入聊天与 DM 商定。"),
        ruleAction("知识祝福",blessing.blessing_source));
    }
    if(tab==="raceAbility")rows=race.ability_choices.map(name=>({name,detail:race.size_choices?.length?"按所选次序加值":"+1",source:race.source}));
    if(tab==="raceSkill")rows=bookData.skill.filter(s=>model.raceSkill?.includes(s.name)||(!bg?.skills.includes(s.name)&&!model.skill?.includes(s.name)));
    if(tab==="racialSpell")rows=bookData.spell.filter(s=>s.rank===0&&s.owners.includes(race.innate_class));
    if(tab==="dwarfTool")rows=race.tool_choices.map(name=>({name,detail:name==="泥瓦匠工具"?"种族条文称石匠工具":"工匠工具熟练",source:"《玩家手册》· 第 20 页"}));
    if(tab==="skill") rows=rows.filter(s=>model.skill?.includes(s.name)||(job.skills.includes(s.name)&&!bg?.skills?.includes(s.name)&&!race?.skills?.includes(s.name)&&!model.raceSkill?.includes(s.name)));
    let selection=tab;
    const spellTab=["spell","cantrips","prepared"].includes(tab);
    if(spellTab) {
      const [cantrips,leveled]=spellSelections(model);
      const wizardPrep=tab==="prepared"&&magic.mode==="book";
      const inBook=wizardPrep?wizardBook(leveled,magic):[];
      selection=wizardPrep?"prepared":"spell";
      rows=eligibleSpell.filter(s=>s.rank===(tab==="cantrips"?0:1)&&(!wizardPrep||inBook.includes(s.name)));
      const count=tab==="cantrips"?magic.cantrips:tab==="prepared"?preparedLimit:leveledLimit;
      const picked=wizardPrep?(model.prepared||[]):tab==="cantrips"?cantrips:leveled;
      const kind=tab==="cantrips"?"职业戏法":tab==="prepared"?"今日准备":magic.mode==="book"?"法术书内的一环法术":"已知一环法术";
      block.append(element("p","small",kind+"已选 "+picked.length+(count?" / "+count:"")+"。"+
        (wizardPrep?"从法术书选择，可以少于上限。":magic.mode==="prepared"?(preparedLimit?"可按当天需要少选。":"准备数量按最终感知计算。"):"")));
      if(tab==="prepared"&&domain.length)block.append(element("p","small","领域常备："+domain.join("、")+"。"));
      if(tab==="prepared")block.append(element("p","small",preparation?
        preparation.label+" "+preparation.score+"（调整值 "+signed(preparation.modifier)+"），加上 1 个职业等级，每日最多自选 "+preparedLimit+" 个法术。":
        "确定种族和属性分配后，这里会显示每日准备上限。"));
      if(tab==="prepared")block.append(actionButton(model.noDailySpells?"改为按手册推荐准备":"今天先不自选准备法术",()=>{
        if(model.noDailySpells)delete model.noDailySpells;
        else {
          model.noDailySpells=true;
          if(wizardPrep)model.prepared=[];
          else model.spell=(model.spell||[]).filter(name=>!leveled.includes(name));
        }
        saveDraft(model);renderSheet();
      }));
      if(tab==="spell" && expanded.length)block.append(element("p","small",subclass+"的一环扩展选项："+expanded.join("、")+"。选中后占用一个已知法术名额。"),ruleAction(subclass+"扩展法术表",magic.expanded_sources?.[subclass]));
      if(!wizardPrep&&magic.recommended.length) {
        const suggested=rows.filter(s=>magic.recommended.includes(s.name)).map(s=>s.name);
        if(suggested.length)block.append(actionButton("采用手册推荐的"+(tab==="cantrips"?"戏法":"一环法术"),()=>{
          const rest=(model.spell||[]).filter(n=>!picked.includes(n));
          model.spell=[...rest,...magic.recommended.filter(n=>suggested.includes(n))];
          if(tab!=="cantrips")model.prepared=(model.prepared||[]).filter(n=>model.spell.includes(n));
          saveDraft(model);renderSheet();
        }));
      }
    }
    if(tab==="language") rows=rows.filter(r=>model.language?.includes(r.name)||!unavailableExtraLanguages.has(r.name));
    if(tab==="ancestry")rows=rows.filter(row=>(row.owner||"龙裔")===model.race);
    if(tab==="subclass") rows=rows.filter(s=>s.level===1&&s.owner===model.class);
    const search=element("input","wide-field");search.type="search";search.placeholder="搜索"+categoryNames[tab];search.setAttribute("aria-label",search.placeholder);
    if(rows.length>18)block.append(search);
    if(tab==="skill")block.append(element("p","small","可从职业技能中选择 "+job.skill_count+" 项。"),actionButton("查看"+job.name+"技能熟练原文",()=>openReference({id:job.skill_source}),"ref-action"));
    if(tab==="skill" && ["吟游诗人","武僧"].includes(model.class)){
      const limit=model.class==="吟游诗人"?3:1;
      const choices=bookData.instrument.map(row=>row.name);
      if(model.class==="武僧")choices.push(...bookData.artisan_tools);
      const picked=model.classTools||[];
      for(let i=0;i<limit;i++){
        const label="职业工具熟练 "+(i+1);
        const field=element("label","",label), select=element("select","wide-field");
        select.setAttribute("aria-label",label);
        select.append(new Option("按手册补齐",""));
        for(const name of choices)if(name===picked[i]||!picked.includes(name))select.append(new Option(name,name));
        select.value=picked[i]||"";
        select.onchange=()=>{
          const next=picked.slice();next[i]=select.value;
          model.classTools=next.filter(Boolean);saveDraft(model);renderSheet();
        };
        field.append(select);block.append(field);
      }
    }
    if(tab==="language"){
      const count=model.language?.length||0;
      const hint=count>languages?"当前已选 "+count+" 项，请点击已选语言移除 "+(count-languages)+" 项。":"";
      block.append(element("p","small","角色可从额外语言中选择 "+languages+" 项。"+hint));
    }
    if(tab==="raceSkill")block.append(element("p","small","从技能中选择 "+race.skill_count+" 项种族熟练。"));
    if(tab==="raceAbility")block.append(element("p","small",(race.size_choices?.length?"先后选两项加 2、1，或选三项各加 1。":"选择两个不同属性，各加 1。")+(model.race==="半精灵"?"魅力另加 2。":"")));
    const grid=element("div","book-grid");
    function show() {
      grid.replaceChildren();
      for(const row of rows.filter(r=>(r.name+r.detail).includes(search.value.trim()))) {
        const picked=Array.isArray(model[selection])?model[selection].includes(row.name):model[selection]===row.name;
        const tile=actionButton("",()=>chooseBuild(selection,row),"book-option");tile.setAttribute("aria-pressed",String(picked));
        if((tab==="blessingSkills"||tab==="blessingLanguages")&&!picked&&(model[tab]||[]).length>=2)tile.disabled=true;
        if(tab==="language"&&!picked && (model.language||[]).length>=languages)tile.disabled=true;
        if(tab==="skill"&&!picked && (model.skill||[]).length>=job.skill_count)tile.disabled=true;
        if(tab==="raceAbility"&&!picked&&(model.raceAbility||[]).length>=(race.size_choices?.length?3:2))tile.disabled=true;
        if(tab==="raceSkill"&&!picked&&(model.raceSkill||[]).length>=race.skill_count)tile.disabled=true;
        const conflict=picked&&((tab==="raceSkill"&&(bg?.skills?.includes(row.name)||model.skill?.includes(row.name)))||
          (tab==="skill"&&(bg?.skills?.includes(row.name)||race?.skills?.includes(row.name)||model.raceSkill?.includes(row.name))));
        tile.append(element("strong","",row.name+(picked?" ✓":"")),element("span","",conflict?"熟练项重复，点击取消。":row.detail),element("small","",row.source));
        if(tab==="race")tile.append(element("span","",row.size+" · 步行 "+row.speed+" 尺 · "+(row.darkvision?"黑暗视觉 "+row.darkvision+" 尺":"无天生黑暗视觉")));
        if(tab==="class") {
          const branch=bookData.subclass.find(s=>s.owner===row.name);
          if(branch)tile.append(element("span","",branch.level+" 级选择子职业"));
        }
        grid.append(tile);
      }
      if(!grid.childElementCount)grid.append(element("p","empty-note","没有匹配的选项。"));
    }
    search.oninput=show;show();block.append(grid);
    const picked=model[selection], last=Array.isArray(picked)?picked.filter(n=>rows.some(r=>r.name===n)).at(-1):picked;
    if(tab==="class" && last) {
      const branches=section(block,last+"的子职业");
      for(const branch of handbookChoices("subclass").filter(s=>s.owner===last)) {
        const label=branch.name+(branch.optional?"（城主指南可选）":"");
        branches.append(actionButton(label,()=>openReference({id:branch.source_id,query:branch.name}),"ref-action"));
      }
    }
    if(last)block.append(actionButton("查「"+last+"」的原文",()=>openReference({query:last,id:
      ["spell","cantrips","prepared","racialSpell"].includes(tab)?bookData.spell.find(s=>s.name===last)?.source_id:
      tab==="dragonAncestor"?"phb:r102-1563":tab==="ancestry"?(rows.find(r=>r.name===last)?.source_id||"phb:p34"):
      ["language","blessingLanguages"].includes(tab)?bookData.language.find(s=>s.name===last)?.source_id:rows.find(r=>r.name===last)?.source_id}),"ref-action"));
  }
  const chosen=element("div","builder-footer");
  if(choices.includes("featChoices")) {
    const exotic=(model.featParams?.languages||[]).filter(name=>!approvedLanguage(name) && bookData.language.some(row=>row.name===name && !row.standard));
    if(exotic.length) {
      const names=exotic.join("、");
      chosen.append(element("p","small",names+"属于特种语言。《玩家手册》第 123 页允许经 DM 准许选用。"),
        ruleAction("查看语言选择原文","phb:r123-0"),
        chatAction("与 DM 商定专长语言",()=>builderText(model,job)+"请依据本战役设定裁定是否允许我用语言学家专长选择"+names+"。"));
    }
    (model.featParams?.languages||[]).forEach((name,index)=>{
      if(unavailableFeatLanguages.has(name))chosen.append(actionButton(name+"已有其他来源，改选专长语言",()=>{
        builderTabs[selectedActor]="featChoices";renderSheet();
        document.querySelector('#sheet-body select[aria-label="专长语言 '+(index+1)+'"]')?.focus();
      }));
    });
    for(const [key,count] of Object.entries(feat.parameters)) {
      const values=model.featParams?.[key]||[];
      const duplicate=values.findIndex((value,i)=>value && values.indexOf(value)<i);
      if(duplicate>=0)chosen.append(actionButton(featLabels[key]+"重复："+values[duplicate]+"，改选第 "+(duplicate+1)+" 项",()=>{
        builderTabs[selectedActor]="featChoices";renderSheet();
        document.querySelector('#sheet-body select[aria-label="'+featLabels[key]+' '+(duplicate+1)+'"]')?.focus();
      }));
      const selected=values.filter(Boolean).length;
      if(selected>0 && selected<count)chosen.append(actionButton(featLabels[key]+"还需选择 "+(count-selected)+" 项",()=>{
        builderTabs[selectedActor]="featChoices";
        renderSheet();
        document.querySelector('#sheet-body select[aria-label^="'+featLabels[key]+' "]:has(option:checked[value=""])')?.focus();
      }));
    }
  }
  const countedChoices=[["skill","职业技能",job?.skill_count],["raceAbility","种族加值",race?.size_choices?.length&&model.raceAbility?.length===3?3:2],
    ["raceSkill","种族技能",race?.skill_count],["language","额外语言",languages],
    ["blessingSkills","知识祝福技能",2],["blessingLanguages","知识祝福语言",2]];
  for(const [key,title,limit] of countedChoices) {
    if(!choices.includes(key)||!model[key]?.length||limit==null)continue;
    const excess=model[key].length-limit;
    if(!excess)continue;
    const label=excess>0?title+"已超出名额，需取消 "+excess+" 项":title+"还需选择 "+(-excess)+" 项";
    chosen.append(actionButton(label,()=>{
      builderTabs[selectedActor]=key;
      renderSheet();
    }));
  }
  if(magic?.mode==="book" && model.prepared?.length) {
    const book=wizardBook(spellSelections(model)[1],magic);
    for(const spell of model.prepared.filter(name=>!book.includes(name))) {
      chosen.append(actionButton(spell+"（不在当前法术书，取消准备）",()=>chooseBuild("prepared",{name:spell})));
    }
  }
  const unavailable=(model.spell||[]).filter(name=>!eligibleSpell.some(row=>row.name===name));
  if(job && unavailable.length) {
    const correction=element("div","tags");
    for(const name of unavailable) {
      const reason=domain.includes(name)?"由领域自动准备":"当前职业或子职无法选取";
      correction.append(actionButton(name+"（"+reason+"，移出自选）",()=>chooseBuild("spell",{name})));
    }
    chosen.append(correction);
  }
  const step=choices.indexOf(tab);
  if(step>0)chosen.append(actionButton("上一步",()=>{builderTabs[selectedActor]=choices[step-1];renderSheet();}));
  if(step+1<choices.length)chosen.append(actionButton("下一步 · "+categoryNames[choices[step+1]],()=>{builderTabs[selectedActor]=choices[step+1];renderSheet();}));
  const labels=[model.race,model.class,model.background].filter(Boolean);
  chosen.append(element("span","small",labels.join(" · ")||"可先选一项，再与 DM 商量其余选择。"));
  if(job?.source_id)chosen.append(actionButton("查看"+job.name+"快速建卡原文",()=>openReference({id:job.source_id}),"ref-action"));
  const button=actionButton("与 DM 讨论（暂不建卡）",()=>toChat(builderText(model,job)),"action-btn");button.disabled=busy||!!readPending();chosen.append(button);
  if(job && bg && bookData.race.some(r=>r.name===model.race)) {
    quick=actionButton("创建角色（其余按手册推荐）",()=>{
      if(busy||readPending())return;
      const draft=$("#input").value;
      selectPanel("chat");
      submitTurn({id:crypto.randomUUID(),text:quickBuildText(model,job)});
      if(draft){$("#input").value=draft;storageSet("draft",draft);}
    },"action-btn");
    updateQuick();
    chosen.append(gearHint,quick);
  }
  root.append(chosen);
}
function growthOptions(root,card) {
  const area=section(root,"查看成长选项");
  if(!bookData) {
    area.append(actionButton(bookError?"重试读取手册":"打开手册选项",()=>{bookError="";loadBook();}));
    return;
  }
  const typeSelect=element("select","wide-field"), search=element("input","wide-field");
  search.type="search";search.placeholder="按名称筛选";search.setAttribute("aria-label","按名称筛选成长选项");typeSelect.setAttribute("aria-label","成长选项类型");
  for(const [key,label] of Object.entries({subclass:"子职",feat:"专长",class:"兼职职业",spell:"职业法术"})) {
    const opt=element("option","",label);opt.value=key;typeSelect.append(opt);
  }
  const list=element("div","growth-results");
  const eligible=card.advancement_choices||{};
  if(eligible.feat_jobs?.length) {
    const opt=element("option","","属性值提升");opt.value="ability";typeSelect.append(opt);
  }
  const health=element("select","wide-field");
  health.setAttribute("aria-label","升级生命值算法");
  for(const [value,label] of [["fixed","升级生命值 · 取职业固定值"],["rolled","升级生命值 · 掷职业生命骰"]]) {
    const opt=element("option","",label);opt.value=value;health.append(opt);
  }
  function populate() {
    list.replaceChildren();
    const key=typeSelect.value, levels=card.class_levels || {[card.class]:card.level};
    health.hidden=key==="spell" || !Object.keys(eligible).length;
    if(key==="ability") {
      search.hidden=true;
      const choices=element("select","wide-field");
      choices.setAttribute("aria-label","分配两点属性");
      const scores=Object.entries(attrNames);
      for(const [i,[a,left]] of scores.entries()) {
        for(const [b,right] of scores.slice(i)) {
          const same=a===b, x=card.abilities[a], y=card.abilities[b];
          if(x+(same?2:1)>20 || y+1>20)continue;
          const label=same?left+" "+x+" → "+(x+2):left+" "+x+" → "+(x+1)+"、"+right+" "+y+" → "+(y+1);
          const opt=element("option","",label);
          opt.value=same?left+"加2点":left+"和"+right+"各加1点";
          choices.append(opt);
        }
      }
      if(!choices.length){list.append(element("p","empty-note","当前属性均无法再分配两点。"));return;}
      list.append(choices);
      for(const job of eligible.feat_jobs) {
        const button=actionButton(job+"升级并分配属性",()=>toChat(querySubject(card)+"升到"+job+(levels[job]+1)+"级，"+choices.value+
          (health.value==="rolled"?"，生命值掷职业生命骰。":"，生命值取固定值。")));
        button.disabled=busy||!!readPending();list.append(button);
      }
      return;
    }
    if(key==="spell"){
      search.hidden=true;
      for(const job of Object.keys(levels))if(bookData.spell.some(s=>s.owners.includes(job)))
        list.append(actionButton("浏览"+job+"法术",()=>openSpellCatalog(job),"ref-action"));
      if(!list.childElementCount)list.append(actionButton("浏览全部法术",()=>openSpellCatalog(),"ref-action"));
      return;
    }
    search.hidden=false;
    const rows=handbookChoices(key).filter(r=>
      (key!=="subclass"||Object.hasOwn(levels,r.owner))
      && (key!=="class"||!Object.hasOwn(levels,r.name))
      && r.name.includes(search.value.trim()));
    for(const r of rows) {
      const item=element("div","grown-option"), desc=element("div");
      desc.append(element("strong","",r.name),element("small","",r.detail),element("small","",r.source));
      item.append(desc,ruleAction(r.name,r.source_id));
      const offer=(label,choice)=>{
        const method=health.value==="rolled"?"，这次生命值掷职业生命骰":"，这次生命值取固定值";
        const draft="我要为"+querySubject(card)+choice+method+"。若本级还有必须自选的项目，请列出选项让我决定。";
        item.append(chatAction(label,draft,"chip-btn"));
      };
      if(key==="subclass"&&eligible.subclasses?.[r.owner]?.includes(r.name))
        offer("选择此子职","提升"+r.owner+"到职业等级 "+(levels[r.owner]+1)+"，子职选择「"+r.name+"」");
      if(key==="feat"&&eligible.feats?.includes(r.name))
        for(const job of eligible.feat_jobs)offer(job+"升级选此专长","提升"+job+"到职业等级 "+(levels[job]+1)+"，用这次属性值提升机会选择专长「"+r.name+"」");
      if(key==="class"&&eligible.multiclass?.includes(r.name))
        offer("选择此兼职","升级并首次兼职「"+r.name+"」，取得该职业第 1 级");
      list.append(item);
    }
    if(!rows.length)list.append(element("p","empty-note","当前筛选没有匹配的选项。"));
  }
  typeSelect.onchange=populate;health.onchange=()=>{if(typeSelect.value!=="ability")populate();};search.oninput=populate;populate();area.append(typeSelect,health,search,list);
}
