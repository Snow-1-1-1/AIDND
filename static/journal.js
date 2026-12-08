"use strict";

let journalTab = "亲历", journalPlace = "", journalQuery = "";

function exportChronicle() {
  if (!game) return;
  const hero = game.party?.hero;
  const title = document.querySelector("#campaign-title")?.textContent || "旅人手记";
  const lines = [`# ${title} · 冒险战报`, ""];
  if (hero?.name) {
    lines.push(`- **主角**：${hero.name}（Lv.${hero.level || 1} ${hero.race || ""} · ${hero.class || ""}${hero.subclass ? " / " + hero.subclass : ""}）`);
  }
  lines.push(`- **当前地点**：${game.location || "未知"}`);
  lines.push(`- **游戏时间**：${typeof worldClock === "function" ? worldClock(game.minutes).label : ""}（历时 ${typeof durationText === "function" ? durationText(game.minutes) : ""}）`, "");
  const notes = journalEntries().reverse();
  const vows = notes.filter(n => n.agreement);
  if (vows.length) {
    lines.push("## 重要约定与线索", "");
    for (const v of vows) lines.push(`- ${v.place ? `[${v.place}] ` : ""}${v.text.replace(/\s+/g, " ").trim()}`);
    lines.push("");
  }
  lines.push("## 跑团实录", "");
  for (const msg of game.messages || []) {
    lines.push(msg.role === "user" ? `### ▸ 玩家行动\n\n> ${msg.text.replace(/\n/g, "\n> ")}\n` : `### ◆ 地下城主\n\n${msg.text}\n`);
    if (msg.rolls?.length) {
      for (const r of msg.rolls) lines.push(`- 🎲 ${r}`);
      lines.push("");
    }
  }
  const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${(hero?.name || "旅人手记").replace(/[\\/:*?"<>|]/g, "_")}_冒险战报.md`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function journalEntries() {
  if (Array.isArray(game.notebook)) return [...game.notebook].reverse();
  return [...(game.journal || [])].reverse().map(text => ({text, place:"", people:[], agreement:false}));
}

function drawJournal(root) {
  if (game.active_rules?.length) {
    root.append(element("h3","","持续生效中"));
    for (const rule of game.active_rules) {
      const left = rule.until == null ? "" : " · 剩余 " + Math.max(0,rule.until-game.rules_minutes).toFixed(1) + " 分钟";
      root.append(element("p","",rule.label + left));
    }
  }
  const entries = journalEntries();
  const renown = game.renown;
  if (!renown?.enabled && journalTab==="组织声望") journalTab="亲历";
  if (!entries.length && !renown?.enabled) {
    root.append(element("p","empty-note","第一次遇见的人、听到的约定，会从这里翻到。"));
    return;
  }
  const locations = [...new Set(entries.map(n=>n.place).filter(Boolean))];
  if (!locations.includes(journalPlace)) journalPlace = "";
  const tabs = element("div","journal-tabs"), tools = element("div","journal-tools");
  const results = element("section","journal-results");
  tabs.setAttribute("role","group"); tabs.setAttribute("aria-label","手记分类");
  const labels = ["亲历","人物","约定"];
  if (renown?.enabled) labels.push("组织声望");
  for (const label of labels) {
    const button = toggleButton(label,journalTab===label,()=>{
      journalTab=label;
      for (const b of tabs.children) b.setAttribute("aria-pressed",String(b===button));
      renderResults();
    });
    tabs.append(button);
  }
  const search = element("input");
  search.type="search"; search.placeholder="查人名、地点或原话"; search.setAttribute("aria-label","搜索手记"); search.value=journalQuery;
  search.oninput=()=>{journalQuery=search.value;renderResults();};
  tools.append(search);
  if (locations.length) {
    const select = element("select"); select.setAttribute("aria-label","筛选手记地点");
    for (const place of ["",...locations]) {
      const option = element("option","",place ? (place===game.location ? place+" · 此地" : place) : "全部地点");
      option.value=place;select.append(option);
    }
    select.value=journalPlace;
    select.onchange=()=>{journalPlace=select.value;renderResults();};
    tools.append(select);
  }
  function record(note) {
    const item=element("article","journal-entry");
    const meta=[note.place,Number.isFinite(note.minutes) ? dayTime(note.minutes) : ""].filter(Boolean).join(" · ");
    if(meta) item.append(element("small","journal-meta",meta));
    item.append(element("p","",note.text.replace(/^P\d+[：:.]?\s+/gm,""))); return item;
  }
  function renderResults() {
    results.replaceChildren();
    tools.hidden=journalTab==="组织声望";
    if (journalTab==="组织声望") {
      drawRenown(results,renown);
      return;
    }
    const query=journalQuery.trim().toLocaleLowerCase();
    const matching=entries.filter(n=>(!journalPlace || n.place===journalPlace) &&
      [n.text,n.place,...n.people].some(t=>(t||"").toLocaleLowerCase().includes(query)));
    if(journalTab==="人物"){
      const people=new Map();
      for (const note of matching) for(const name of note.people) {
        if(!people.has(name)) people.set(name,[]);
        people.get(name).push(note);
      }
      for (const [name,history] of people) {
        const details=element("details","journal-person");
        const summary=element("summary");
        summary.append(element("strong","",name),element("small","",history.length+" 段见闻"));
        details.append(summary);
        history.forEach(note=>details.append(record(note)));
        details.append(chatAction("在聊天中提起","我想再打听一下"+name+"的近况。","ref-action"));
        results.append(details);
      }
    } else {
      for(const note of matching.filter(n=>journalTab!=="约定" || n.agreement)) results.append(record(note));
    }
    if (!results.childElementCount) {
      const empty=journalTab==="约定" ? "还没有记下谈及约定的原话。" : journalTab==="人物" ? "还没有记下提到姓名或称呼的见闻。" : "还没有亲历记录。";
      results.append(element("p","empty-note",journalPlace || query ? "这个范围内没有相符的记录。" : empty));
    }
  }
  const exportBtn = element("button", "journal-export-btn", "⬇ 导出战报 (.md)");
  exportBtn.type = "button";
  exportBtn.onclick = exportChronicle;
  tools.append(exportBtn);
  root.append(tabs,tools,results);renderResults();
}

function drawRenown(root,renown) {
  for (const org of renown.organizations) {
    const details=element("details","journal-person");
    const summary=element("summary");
    summary.append(element("strong","",org.name),element("small","",org.points+" 点声望"));
    details.append(summary);
    for (const entry of org.history) {
      const row=element("article","journal-entry");
      row.append(element("strong","",entry.task));
      const change=entry.points>0 ? "+"+entry.points : String(entry.points);
      row.append(element("p","","声望 "+change+(entry.basis ? " · "+entry.basis : "")));
      if (entry.witness) row.append(element("p","",entry.witness));
      const source=entry.rule_source || entry.source;
      if (typeof source==="string" && /^(dmg|phb):/.test(source)) row.append(ruleAction("声望",source));
      details.append(row);
    }
    root.append(details);
  }
  for (const project of renown.projects) {
    const row=element("article","journal-entry");
    row.append(element("strong","",project.title),element("p","journal-meta",[project.organization,project.contact,project.status].filter(Boolean).join(" · ")));
    if (project.requirement) row.append(element("p","",project.requirement));
    root.append(row);
  }
  if (!root.childElementCount) root.append(element("p","empty-note","还没有与组织往来的公开记录。"));
}
