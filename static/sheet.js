"use strict";

let selectedActor = "hero";
let characterTab = "summary";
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
  const card = game.party?.[selectedActor];
  if (!card?.name) {
    const tabs = element("div", "actor-switch");
    cardEntries().forEach(({ key, label, card: c }) => {
      tabs.append(toggleButton(label + (c?.name ? " · " + c.name : ""), selectedActor === key, () => { selectedActor = key; renderSheet(); }));
    });
    if (tabs.childElementCount > 1) root.append(tabs);
    drawBuilder(root);
    return;
  }

  if (characterTab === "race") characterTab = "summary";
  if (characterTab === "downtime" && !card.downtime_projects?.length) characterTab = "summary";

  const tabTitles = { summary: "角色卡", gear: "行囊与装备", spell: "法术书", growth: "成长与升级", downtime: "休整项目" };
  const titleEl = $("#sheet-title");
  if (titleEl) titleEl.textContent = (tabTitles[characterTab] || "角色卡") + " · " + card.name;

  const shell = element("div", "folio-sheet-shell");

  const masthead = element("header", "fs-masthead");
  const ident = element("div", "fs-ident");
  const crestBox = element("span", "fs-crest-mini");
  if (window.sheetIcons) crestBox.append(window.sheetIcons.classCrest(card.class));
  const identText = element("div", "fs-ident-text");
  const topRow = element("div", "fs-ident-top");
  topRow.append(element("h3", "", card.name), element("span", "fs-lv-pill", "Lv." + card.level));
  const canLevelUp = !!(card.next_level_xp && (card.xp || 0) >= card.next_level_xp);
  if (card.inspiration) topRow.append(element("span", "banner-insp", "持有激励"));
  if (canLevelUp) {
    const lvBtn = element("button", "hud-levelup-btn", "可升级");
    lvBtn.type = "button";
    lvBtn.onclick = () => { characterTab = "growth"; renderSheet(); };
    topRow.append(lvBtn);
  }
  const levels = Object.entries(card.class_levels || { [card.class]: card.level })
    .map(([job, lv]) => job + (Object.keys(card.class_levels || {}).length > 1 ? " " + lv : "")).join(" / ");
  identText.append(topRow, element("p", "fs-ident-sub", [actorText(), card.race, levels, card.subclass, card.background].filter(Boolean).join(" · ")));
  ident.append(crestBox, identText);

  const navRight = element("div", "fs-nav-right");
  const entries = cardEntries();
  if (entries.length > 1) {
    const actorWrap = element("div", "fs-actor-pills");
    entries.forEach(({ key, label, card: c }) => {
      const b = element("button", "fs-mode-btn", c?.name || label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(selectedActor === key));
      b.onclick = () => { selectedActor = key; renderSheet(); };
      actorWrap.append(b);
    });
    navRight.append(actorWrap);
  }

  const modeTabs = element("div", "fs-mode-tabs");
  const pages = [["summary", "角色卡"], ["gear", "行囊与装备"], ["spell", "法术书"], ["growth", "成长与升级"]];
  if (card.downtime_projects?.length) pages.push(["downtime", "休整项目"]);
  for (const [id, label] of pages) {
    const btn = element("button", "fs-mode-btn" + (id === "growth" && canLevelUp ? " has-alert" : ""), label);
    btn.type = "button";
    btn.setAttribute("aria-pressed", String(characterTab === id));
    btn.onclick = () => { characterTab = id; renderSheet(); };
    modeTabs.append(btn);
  }
  navRight.append(modeTabs);
  masthead.append(ident, navRight);
  shell.append(masthead);

  const helpers = {
    element, signed, attrNames, memberStatus,
    initiativeText: (c) => typeof initiativeText === "function" ? initiativeText(c) : (c.abilities?.dex == null ? "—" : signed(Math.floor((c.abilities.dex - 10) / 2))),
    durationText, querySubject, actorText, selectedActor, cardEntries,
    section, facts, badges, chatAction, ruleAction, actionButton, iconRefButton,
    openReference, openSpellCatalog, spellSourceActions, renderSlotOrbStrip,
    toChat, readPending, busy, renderSheet,
    switchTab: (tab) => { characterTab = tab; renderSheet(); },
    getRulesMinutes: () => game.rules_minutes ?? game.minutes
  };

  if (characterTab === "gear") {
    window.sheetViews.drawGear(shell, card, helpers);
    badges(shell, "随行载具", (game.vehicles || []).map(v =>
      [v.name, v.status === "parked" ? "停放中" : "随行", v.driver].filter(Boolean).join(" · ")));
    badges(shell, "随行人员", (game.entourage || []).map(m =>
      [m.name, m.role, m.status === "waiting" ? "等候中" : "随行"].filter(Boolean).join(" · ")));
    const owned = row => row.actor_id ? row.actor_id === card.id : row.actor === selectedActor;
    badges(shell, "托管在外", (game.escrow || []).filter(owned).map(r =>
      [r.item + " ×" + r.quantity, r.holder, r.condition].filter(Boolean).join(" · ")));
    badges(shell, "本地待交接", (game.pending_transfers || []).filter(owned).map(r =>
      [(r.direction === "give" ? "交出 " : "领取 ") + r.item + " ×" + r.quantity, r.counterparty, r.condition].filter(Boolean).join(" · ")));
  }
  else if (characterTab === "spell") window.sheetViews.drawSpells(shell, card, helpers);
  else if (characterTab === "downtime") drawDowntime(shell, card);
  else if (characterTab === "growth") drawGrowth(shell, card);
  else window.sheetViews.drawSummary(shell, card, helpers);

  root.append(shell);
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
