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
