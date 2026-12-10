"use strict";

const $ = (selector) => document.querySelector(selector);
const element = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = String(text);
  return node;
};

const paths = {
  die: "M12 2 22 8 20 18 12 22 4 18 2 8Z M2 8 8 7 12 2 16 7 22 8 M4 18 8 7 16 7 20 18 M8 7 12 17 16 7 M4 18 12 17 20 18 M12 17 12 22",
  chat: "M4 4H20V16H10L5 20V16H4Z M8 8H17 M8 12H15",
  party: "M15 8A3.5 3.5 0 1 1 8 8A3.5 3.5 0 1 1 15 8 M4 20V17Q5 12 11 12Q18 12 19 17V20Z M17 5Q22 5 21 9Q21 11 19 12 M20 14Q23 15 23 19",
  pack: "M6 9Q6 6 9 6H15Q18 6 18 9L20 19Q20 21 18 21H6Q4 21 4 19Z M9 6V5Q9 2 12 2Q15 2 15 5V6 M6 11H18 M8 15H16V18H8Z",
  book: "M2 4Q7 2 12 6Q17 2 22 4V19Q16 17 12 21Q8 17 2 19Z M12 6V21",
  pin: "M19 10Q19 15 12 22Q5 15 5 10A7 7 0 0 1 19 10Z M14.5 10A2.5 2.5 0 1 1 9.5 10A2.5 2.5 0 1 1 14.5 10",
  clock: "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12 M12 6V12L16 14",
  feather: "M4 21 17 8 M6 17Q5 6 17 3Q22 2 21 6Q20 17 9 18 M12 13 18 12",
  arrow: "M3 12H20 M13 5 20 12 13 19",
  chevron: "M9 5 16 12 9 19",
  close: "M5 5 19 19 M19 5 5 19",
  shield: "M12 2 21 6V12Q21 18 12 22Q3 18 3 12V6Z M8 12 11 15 16 9",
  person: "M16 7A4 4 0 1 1 8 7A4 4 0 1 1 16 7 M3 21Q3 14 9 13H15Q21 14 21 21",
};

function drawIcon(host, name) {
  const path = paths[name];
  if (!path) return;
  const canvas = element("canvas");
  canvas.width = canvas.height = 72;
  canvas.setAttribute("aria-hidden", "true");
  host.replaceChildren(canvas);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(3, 3);
  ctx.strokeStyle = getComputedStyle(host).color;
  ctx.lineWidth = name === "die" ? 1.2 : 1.6;
  ctx.lineCap = ctx.lineJoin = "round";
  ctx.stroke(new Path2D(path));
}

function icon(name) {
  const node = element("i");
  node.dataset.icon = name;
  return node;
}

function refreshIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((node) => drawIcon(node, node.dataset.icon));
}

const panelLabels = {chat:"跑团对话", party:"角色与建卡", inventory:"背包", spells:"法术目录", journal:"冒险日志", rolls:"掷骰记录"};
const abilityNames = {str:"力量",dex:"敏捷",con:"体质",int:"智力",wis:"感知",cha:"魅力"};
const statusNames = {alive:"正常",active:"正常",healthy:"正常",down:"倒地",dying:"濒死",dead:"死亡",stable:"稳定",unconscious:"昏迷",overcome:"已制服"};
let game = null;
let activePanel = "chat";
let visibleCount = 48;
let busy = false;
let error = "";
let outstanding = null;

let activeTable = "";
function storageGet(key) {
  try { return sessionStorage.getItem("aidm." + activeTable + "." + key); } catch { return null; }
}
function storageSet(key, value) {
  try {
    if (value == null) sessionStorage.removeItem("aidm." + activeTable + "." + key);
    else sessionStorage.setItem("aidm." + activeTable + "." + key, value);
  } catch { /* A private browsing profile can disable storage. */ }
}

function cardEntries() {
  const roles = [["hero","主角"]];
  if (game?.party?.companion?.name) roles.push(["companion","同伴"]);
  return roles.map(([key,label]) => ({key,label,card:game?.party?.[key]}));
}
function durationText(minutes) {
  const seconds = Math.max(0, Math.round((minutes || 0) * 60));
  const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600);
  const mins = Math.floor(seconds % 3600 / 60), secs = seconds % 60;
  const parts = [[days,"天"],[hours,"小时"],[mins,"分钟"],[secs,"秒"]].filter(([n])=>n);
  return parts.length ? parts.map(([n,u])=>n+" "+u).join(" ") : "0 分钟";
}
function worldClock(minutes) {
  // Mirrors backend engine/world_clock.py (0 = Day 1 06:00 dawn; day increments at 00:00 midnight).
  const total = Math.max(0, Number(minutes) || 0);
  const clockTotal = Math.floor(total) + 360;
  const day = Math.floor(clockTotal / 1440) + 1;
  const clockMins = clockTotal % 1440;
  const hh = String(Math.floor(clockMins / 60)).padStart(2, "0");
  const mm = String(clockMins % 60).padStart(2, "0");
  const h = clockMins / 60;
  const period = h < 5 ? "深夜" : h < 6 ? "拂晓" : h < 9 ? "清晨" : h < 12 ? "上午" : h < 14 ? "正午" : h < 18 ? "午后" : h < 20 ? "傍晚" : "夜间";
  const glyph = (h >= 6 && h < 18) ? "☀" : "☾";
  return { day, hh, mm, period, glyph, label: `${glyph} 第 ${day} 天 ${hh}:${mm} ${period}` };
}
function dayTime(minutes) {
  const clk = worldClock(minutes);
  return `${clk.label} · 历时 ${durationText(minutes)}`;
}
function memberStatus(card) {
  return statusNames[card.status] || card.status || "";
}
function readPending() {
  return game?.pending || outstanding;
}
function status(label, mode = "") {
  $("#status-label").textContent = label;
  $(".save-status").className = "save-status " + mode;
}
function addButton(container, label, handler, secondary = false) {
  const button = element("button", secondary ? "action-btn secondary" : "action-btn", label);
  button.type = "button";
  button.addEventListener("click", handler);
  container.append(button);
}
function controls() {
  $("#switch-table").disabled=busy;
  $("#combat-difficulty").disabled=busy || !!game?.pending;
  const pending = readPending();
  const rewindBtn = $("#rewind-btn");
  if (rewindBtn) {
    rewindBtn.hidden = !game?.can_rewind;
    rewindBtn.disabled = busy || !!pending || !game?.can_rewind;
  }
  $("#input").disabled = !game || busy || !!pending;
  $("#send").disabled = $("#input").disabled || !$("#input").value.trim();
  document.querySelectorAll(".recall-sites button").forEach(button => {
    button.disabled = $("#input").disabled || !!$("#input").value.trim();
  });
  const notice = $("#notice");
  notice.replaceChildren();
  if (busy) {
    status(game ? "DM 正在处理" : "正在读取", "busy");
    notice.textContent = game ? "DM 正在查阅记录并处理你的行动……" : "";
  } else if (error || pending) {
    status(pending ? "回合待续" : "连接待恢复", "error");
    notice.append(document.createTextNode(error || "上一回合尚待完成，可以从已保存的进度继续。"));
    const buttons = element("span", "notice-actions");
    if (pending && game) {
      addButton(buttons, "继续此回合", () => submitTurn(pending));
      if (game.pending?.can_discard) addButton(buttons, "撤回本次行动", () => discardPending(false), true);
      else addButton(buttons, "强制放弃卡住回合", () => discardPending(true), true);
    } else {
      addButton(buttons, "重新读取", loadGame);
    }
    notice.append(buttons);
  } else {
    status("已保存至本机");
  }
  notice.hidden = !notice.hasChildNodes() || busy && !game;
  $(".conversation").setAttribute("aria-busy", String(busy));
}
function richText(node, text) {
  // Interpret emphasis only. Prose and all server-provided values remain text nodes.
  for (const part of String(text ?? "").split(/(\*\*[^*]+\*\*)/g)) {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) node.append(element("strong", "", part.slice(2,-2)));
    else node.append(document.createTextNode(part));
  }
}
function detailBlock(title, rows) {
  const section = element("details");
  section.append(element("summary", "", title + " · " + rows.length));
  const list = element("ul");
  rows.forEach((row) => list.append(element("li","",row)));
  section.append(list);
  return section;
}
let referenceRequest = 0;
async function openReference({id,query,quote,tableRow}) {
  const ticket = ++referenceRequest;
  const panel = $("#reference-panel");
  const links = $("#reference-links");
  const content = $("#reference-body");
  links.replaceChildren();
  content.textContent = "正在读取本地书库……";
  if (!panel.open) panel.showModal();
  $("#close-reference").onclick = () => panel.close();
  try {
    if (!id) {
      const hits = await request("/api/references?q="+encodeURIComponent(query));
      if (ticket !== referenceRequest) return;
      if (!hits.length) { content.textContent = "没有匹配的本地条目。"; return; }
      id = hits[0].id;
      for (const hit of hits.slice(1)) {
        const btn = element("button","ref-action",hit.title);
        btn.type="button"; btn.onclick=()=>openReference({id:hit.id});
        links.append(btn);
      }
    }
    const ref = await request("/api/reference?id="+encodeURIComponent(id));
    if (ticket !== referenceRequest) return;
    $("#reference-title").textContent = ref.title;
    content.textContent = ref.text;
    if(tableRow) quote=ref.text.match(/^[^\r\n]+(?:\r?\n[，,][^\r\n]*)*/gm)
      ?.find(row=>row.startsWith(tableRow+" ")&&/\b(?:cp|sp|gp)\b/.test(row));
    const offset=quote?ref.text.indexOf(quote):-1;
    if(offset>=0) {
      const mark=element("mark","",quote);
      content.replaceChildren(ref.text.slice(0,offset),mark,ref.text.slice(offset+quote.length));
      mark.scrollIntoView({block:"nearest"});
    }
    if (ref.full_id) {
      const full = element("button","ref-action","查看完整法术");
      full.type="button";
      full.onclick=()=>openReference({id:ref.full_id});
      links.append(full);
    }
  } catch (err) {
    if (ticket === referenceRequest) content.textContent=err.message;
  }
}
function buildMessage(msg, animateDice = false) {
  const user = msg.role === "user";
  const article = element("article", "message " + (user ? "user" : "dm"));
  const header = element("div","message-head");
  header.append(icon(user ? "person" : "die"), element("span","",user ? "你" : "地下城主"));
  const body = element("div","message-body");
  let textShownAsRoll = false;
  article.append(header,body);
  if (msg.rolls?.length) {
    const receiptTranscript = msg.text === msg.rolls.join("\n");
    if (receiptTranscript) textShownAsRoll = true;
    const other = [];
    for (const [index,receipt] of msg.rolls.entries()) {
      const rawReceipt = msg.rolls_raw ? (msg.rolls_raw[index] ?? receipt) : receipt;
      const faces = msg.faces_by_row ? msg.faces_by_row[index] : msg.dice_faces?.[rawReceipt] ?? msg.dice_faces?.[receipt];
      const pendingRoll = /掷出(?:的)?\s*d20\s*(?:为\s*)?\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\][，,]\s*采用\s*\d+/i.test(rawReceipt);
      const legacyRoll = !msg.faces_by_row && (
        /(?:\d*d(?:100|20|12|10|8|6|4)|骰面|伤害骰|掷出)(?:\s*(?:为|是|[:：]))?\s*\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\]/i.test(rawReceipt) ||
        /\d*d(?:100|20|12|10|8|6|4)\s*(?:=|→|[:：]|掷出|为)\s*\d+/i.test(rawReceipt)
      );
      if (!faces?.length && !pendingRoll && !legacyRoll) {
        if (receiptTranscript) {
          const line = element("div");
          richText(line, receipt);
          body.append(line);
        }
        else if(receipt!==msg.text)other.push(receipt);
        continue;
      }
      if (receipt === msg.text) textShownAsRoll = true;
      const newRoll = animateDice && !msg.previewed_roll_rows?.includes(index);
      const isD20Roll = /d20|先攻|出手顺序|豁免|生死判定|抗拒判定|检定|技能判定|攻击|命中判定|命中|隐匿|察觉/i.test(rawReceipt);
      const rollFaces = faces?.length ? faces : (rawReceipt.match(/\[\s*(\d+(?:\s*[,，、]\s*\d+)*)\s*\]/)?.[1]?.split(/[,，、]/).map(Number) || []);
      const isNat20 = isD20Roll && rollFaces.includes(20) && !/劣势/.test(rawReceipt);
      const isNat1 = isD20Roll && rollFaces.length > 0 && rollFaces.every(v => v === 1);
      const toneCls = isNat20 ? " dice-crit" : isNat1 ? " dice-fumble" : "";
      const row = element("div","chat-dice" + toneCls + (newRoll ? " dice-enter" : ""));
      if (rawReceipt && rawReceipt !== receipt) row.title = rawReceipt;
      if (newRoll && !window.diceTray) {
        window.tabletopFX?.play(isNat20 ? "crit" : isNat1 ? "fumble" : "dice");
      }
      const die = element("span","chat-die");
      die.setAttribute("aria-hidden","true");
      if (rollFaces.length === 1 && Number.isFinite(rollFaces[0])) die.textContent = String(rollFaces[0]);
      else die.append(icon("die"));
      const printedFaces = [...receipt.matchAll(/\[\s*(\d+(?:\s*[,，、]\s*\d+)*)\s*\]/g)]
        .map(match => match[1].split(/[,，、]/).map(Number));
      const showsFaces = printedFaces.some(group => group.length === faces?.length &&
        group.every((value, i) => value === faces[i]));
      const result = faces?.length > 1 && !showsFaces ? receipt + "（骰面 " + faces.join("、") + "）" : receipt;
      row.append(die,element("span","",result));
      if (isNat20) row.append(element("em","dice-tag crit","★ 大成功"));
      else if (isNat1) row.append(element("em","dice-tag fumble","✕ 大失败"));
      body.append(row);
    }
    if (other.length) article.append(detailBlock("公开结算",other));
  }
  if (!textShownAsRoll) {
    const narrative = document.createDocumentFragment();
    richText(narrative, msg.text);
    body.prepend(narrative);
  }
  if (msg.open_hero_builder && !game?.party?.hero?.name) {
    body.append(actionButton("继续创建主角", () => {
      selectedActor = "hero";
      selectPanel("party");
    }));
  }
  const answers = msg.reply_options ?? msg.personal_recall_menu?.sites;
  if (!user && msg === game?.messages?.at(-1) && Array.isArray(answers)) {
    const choices = element("div", "recall-sites");
    for (const answer of answers) {
      const button = actionButton(answer, () => {
        if (busy || readPending() || $("#input").value.trim()) return;
        submitTurn({id:crypto.randomUUID(), text:answer});
      });
      button.disabled = busy || !!readPending() || !!$("#input").value.trim();
      choices.append(button);
    }
    body.append(choices);
  }
  if (msg.evidence?.length) {
    const details = element("details"); details.append(element("summary","","条文依据 · " + msg.evidence.length));
    for (const ref of msg.evidence) {
      const q = element("blockquote","rule-quote");
      const button=element("button","ref-action",ref.title);
      button.type="button";button.onclick=()=>openReference({id:ref.clause_id || ref.id,quote:ref.quote});
      q.append(button,element("p","",ref.quote)); details.append(q);
    }
    article.append(details);
  }
  if (msg.sources?.length) article.append(detailBlock("参考出处",msg.sources));
  if (msg.stats) {
    const s = msg.stats;
    const input = "输入 " + (s.input_tokens ?? 0) + " tokens";
    const cached = s.cached_tokens ? "（其中缓存命中 " + s.cached_tokens + "）" : "";
    const usage=["模型调用 " + (s.calls ?? 0) + " 次",input + cached + " · 输出 " + (s.output_tokens ?? 0) + " tokens","API 请求累计耗时 " + ((s.api_ms ?? 0) / 1000).toFixed(2) + " 秒"];
    if(s.unreported_calls)usage.push("以上仅计已返回的 token 数，"+s.unreported_calls+" 次调用缺少完整用量。");
    if(s.elapsed_ms!=null)usage.push("服务端回合总耗时 "+(s.elapsed_ms/1000).toFixed(2)+" 秒（含重试间隔）");
    article.append(detailBlock("本轮用量",usage));
  }
  return article;
}
function renderMessages(scrollToEnd, animateId = null) {
  const log = $("#transcript");
  const oldHeight = log.scrollHeight, oldScroll = log.scrollTop;
  const messages = game?.messages || [];
  log.replaceChildren();
  if (messages.length > visibleCount) {
    const older = element("button","older-btn","载入较早的对话");
    older.type = "button";
    older.onclick = () => { visibleCount += 48; renderMessages(false); };
    log.append(older);
  }
  messages.slice(-visibleCount).forEach((msg) => log.append(buildMessage(msg, !!animateId && msg.action_id === animateId)));
  const pending = readPending();
  if (pending && !messages.some((msg) => msg.action_id === pending.id && msg.role === "user")) {
    log.append(buildMessage({role:"user",text:pending.text}));
  }
  refreshIcons(log);
  log.scrollTop = scrollToEnd ? log.scrollHeight : oldScroll + log.scrollHeight - oldHeight;
}
function initiativeText(card) {
  const dex = card?.abilities?.dex;
  if (dex == null) return "—";
  let mod = Math.floor((dex - 10) / 2);
  if ([...(card.feats || []), ...(card.features || [])].some(f => /警觉/.test(String(f)))) mod += 5;
  if (card.jack_of_all_trades?.bonus) mod += card.jack_of_all_trades.bonus;
  return mod >= 0 ? "+" + mod : String(mod);
}
function formatGold(cp) {
  if (typeof cp !== "number" || Number.isNaN(cp)) return null;
  return (cp / 100).toLocaleString("zh-CN", {maximumFractionDigits: 2}) + " 金币";
}
function buildSlotOrbs(card) {
  const cap = card.slot_max || card.slots || [];
  const cur = card.slots || cap;
  const rows = [];
  if (cap.length && !card.pact?.standalone) {
    cap.forEach((max, i) => {
      const rem = cur[i] ?? 0;
      const total = Math.max(max || 0, rem || 0);
      if (!total) return;
      rows.push({rank: (i + 1) + " 环", rem, total, pact: false});
    });
  }
  if (card.pact) {
    rows.push({rank: "契约 " + card.pact.rank + " 环", rem: card.pact.remaining || 0, total: Math.max(card.pact.max || 0, card.pact.remaining || 0), pact: true});
  }
  return rows;
}
function renderOverview() {
  const members = $("#summary-party");
  members.replaceChildren();
  for (const {label,key,card} of cardEntries()) {
    const row = element("article","member" + (card ? " hud-card" : ""));
    const openTab = (tab) => { selectedActor = key; characterTab = tab; selectPanel(tab === "gear" ? "inventory" : "party", true); };
    if (!card) {
      const head = element("div","hud-head");
      const mark = element("span","member-icon empty");
      mark.append(icon(key === "hero" ? "shield" : "party"));
      const data = element("div");
      data.append(element("h3","",label), element("p","", key === "hero" ? "等待创建角色" : "尚未同行"));
      head.append(mark, data);
      row.append(head);
      row.tabIndex = 0;
      row.setAttribute("role","button"); row.setAttribute("aria-label","查看" + label + "角色卡");
      row.onclick = () => openTab("summary");
      row.onkeydown = (event) => { if (["Enter"," "].includes(event.key)) { event.preventDefault(); row.click(); } };
      members.append(row);
      continue;
    }

    const head = element("div","hud-head");
    const mark = element("span","member-icon");
    mark.append(icon(key === "hero" ? "shield" : "party"));
    const ident = element("div","hud-ident");
    const titleRow = element("div","hud-title-row");
    titleRow.append(element("h3","",card.name), element("span","hud-lv","Lv." + card.level));
    const canLevelUp = !!(card.next_level_xp && (card.xp || 0) >= card.next_level_xp);
    if (canLevelUp) {
      const lvBtn = element("button","hud-levelup-btn","可升级");
      lvBtn.type = "button";
      lvBtn.title = "经验已达下一级门槛，点击前往成长与特性完成升级";
      lvBtn.onclick = (e) => { e.stopPropagation(); openTab("growth"); };
      titleRow.append(lvBtn);
    }
    const subParts = [card.class, card.subclass, card.race].filter(Boolean);
    ident.append(titleRow, element("p","hud-sub",subParts.join(" · ")));
    head.append(mark, ident);
    head.tabIndex = 0; head.setAttribute("role","button"); head.setAttribute("aria-label","打开" + card.name + "角色卡");
    head.onclick = () => openTab("summary");
    head.onkeydown = (e) => { if (["Enter"," "].includes(e.key)) { e.preventDefault(); openTab("summary"); } };
    row.append(head);

    // HP vitality bar with semantic color thresholds
    const hpPct = Math.min(100, Math.max(0, 100 * (card.hp || 0) / (card.max_hp || 1)));
    const hpTone = hpPct <= 30 ? "low" : hpPct <= 60 ? "warn" : "ok";
    const hpBox = element("div","hud-hp");
    const hpMeta = element("div","hud-hp-meta");
    hpMeta.append(element("span","","生命值"), element("strong","hud-hp-val " + hpTone, (card.hp ?? 0) + " / " + (card.max_hp ?? 0) + (card.temp_hp > 0 ? " (+" + card.temp_hp + ")" : "")));
    const track = element("div","hp-track"), health = element("span",hpTone);
    health.style.width = hpPct + "%";
    track.append(health);
    hpBox.append(hpMeta, track);
    row.append(hpBox);

    if (card.next_level_xp || card.xp) {
      const xpBox = element("div","hud-xp" + (canLevelUp ? " ready" : ""));
      const xpMeta = element("div","hud-xp-meta");
      const xpVal = card.next_level_xp ? `${card.xp ?? 0} / ${card.next_level_xp}` : `${card.xp ?? 0} EXP`;
      xpMeta.append(element("span","","经验值"), element("strong","",xpVal));
      const xpTrack = element("div","xp-track"), xpFill = element("span");
      const xpPct = card.next_level_xp ? Math.min(100, Math.max(0, 100 * (card.xp || 0) / card.next_level_xp)) : 100;
      xpFill.style.width = xpPct + "%";
      xpTrack.append(xpFill);
      xpBox.append(xpMeta, xpTrack);
      row.append(xpBox);
    }

    // Core 3-column combat metrics: AC / Speed / Initiative
    const initMod = initiativeText(card);
    const spd = card.effective_speed ?? card.speed;
    const statsGrid = element("div","hud-stats");
    for (const [k, v, accent] of [["护甲 AC", card.ac ?? "—", true], ["速度", spd != null ? spd + " 尺" : "—", false], ["先攻", initMod, false]]) {
      const tile = element("div","hud-stat" + (accent ? " accent" : ""));
      tile.append(element("small","",k), element("strong","",v));
      statsGrid.append(tile);
    }
    row.append(statsGrid);

    // Spell slots / Arcane orbs (for spellcasters)
    const slotRows = buildSlotOrbs(card);
    if (slotRows.length) {
      const slotsBox = element("div","hud-block hud-slots");
      slotsBox.setAttribute("role","button"); slotsBox.tabIndex = 0;
      slotsBox.setAttribute("aria-label","查看法术与法术位");
      slotsBox.onclick = () => openTab("spell");
      slotsBox.onkeydown = (e) => { if (["Enter"," "].includes(e.key)) { e.preventDefault(); openTab("spell"); } };
      const sHead = element("div","hud-block-head");
      sHead.append(element("span","","法术位"), element("small","","点按施法 ›"));
      slotsBox.append(sHead);
      for (const sr of slotRows) {
        const line = element("div","hud-slot-row");
        line.append(element("span","hud-slot-rank",sr.rank));
        const orbs = element("span","slot-orbs");
        for (let idx = 0; idx < sr.total; idx++) {
          orbs.append(element("i","slot-orb" + (idx < sr.rem ? " lit" : " empty") + (sr.pact ? " pact" : "")));
        }
        line.append(orbs, element("b","hud-slot-num" + (sr.rem === 0 ? " spent" : ""), sr.rem + "/" + sr.total));
        slotsBox.append(line);
      }
      row.append(slotsBox);
    }

    // Active status, concentration, class resources (concise scannable pills)
    const chips = [];
    if (card.inspiration) chips.push(["★ 激励", "gold"]);
    if (card.concentration) chips.push(["专注 · " + card.concentration, "arcane"]);
    for (const eff of card.active_effects || []) {
      if (eff.name && eff.name !== card.concentration) chips.push(["✦ " + eff.name, "buff"]);
    }
    for (const [rName, rVal] of Object.entries(card.resources || {})) {
      const txt = rVal.unlimited ? rName + " ∞" : rName + " " + rVal.remaining + "/" + rVal.max;
      chips.push([txt, "res"]);
    }
    for (const cond of card.effective_conditions || []) chips.push([cond.name, "warn"]);
    if (card.exhaustion) chips.push(["力竭 " + card.exhaustion + " 级", "warn"]);
    if (card.mount) chips.push(["坐骑 · " + card.mount.name, "res"]);
    if (chips.length) {
      const chipWrap = element("div","hud-chips");
      for (const [text, tone] of chips.slice(0, 6)) chipWrap.append(element("span","hud-chip " + tone, text));
      row.append(chipWrap);
    }

    // Compact Equipped Gear + Coinage summary
    const eqSlots = card.equipment_view?.slots || {};
    const mainHand = eqSlots["主手"] || "";
    const offHand = eqSlots["副手"] || "";
    const bodyArmor = eqSlots["身体"] || "";
    const goldText = formatGold(card.equipment_view?.wallet_cp);
    const gearBar = element("div","hud-block hud-gear");
    gearBar.setAttribute("role","button"); gearBar.tabIndex = 0;
    gearBar.setAttribute("aria-label","打开装备与行囊");
    gearBar.onclick = () => openTab("gear");
    gearBar.onkeydown = (e) => { if (["Enter"," "].includes(e.key)) { e.preventDefault(); openTab("gear"); } };
    const gHead = element("div","hud-block-head");
    gHead.append(element("span","","随身战备"), goldText ? element("strong","hud-gold",goldText) : element("small","","背包 ›"));
    gearBar.append(gHead);
    const handText = [mainHand, offHand].filter(Boolean).join(" · ") || "空手";
    const gLine = element("p","hud-gear-line", "手持：" + handText + (bodyArmor ? "  |  护甲：" + bodyArmor : ""));
    gearBar.append(gLine);
    row.append(gearBar);

    // Quick panel buttons
    const quick = element("div","hud-actions");
    const addQuick = (txt, tab) => {
      const b = element("button","hud-btn",txt);
      b.type = "button";
      b.onclick = () => openTab(tab);
      quick.append(b);
    };
    addQuick("角色卡","summary");
    addQuick("背包","gear");
    if (slotRows.length || card.spells?.length || card.spellbook?.length) addQuick("法术","spell");
    row.append(quick);

    members.append(row);
  }
  refreshIcons(members);
  const rows = journalEntries();
  if (!game?.combat?.round && game?.party?.hero?.name && rows.length) {
    const agreements = rows.filter(r => r.agreement).slice(0, 2);
    const rawPeople = [...new Set(rows.flatMap(r => r.people || []))];
    const people = rawPeople.filter(p => !rawPeople.some(other => other !== p && other.startsWith(p + "·"))).slice(0, 5);
    if (agreements.length || people.length) {
      const codex = element("article", "hud-codex");
      const cHead = element("div", "hud-block-head");
      const moreBtn = element("button", "hud-link-btn", "冒险手记 ›");
      moreBtn.type = "button";
      moreBtn.onclick = () => { journalTab = agreements.length ? "约定" : "人物"; journalPlace = ""; journalQuery = ""; selectPanel("journal"); };
      cHead.append(element("span", "", "旅途要事"), moreBtn);
      codex.append(cHead);
      if (agreements.length) {
        const ul = element("ul", "codex-list");
        for (const note of agreements) {
          const txt = note.text.replace(/^P\d+[：:.]?\s+/gm, "").trim();
          const li = element("li", "", txt.length > 56 ? txt.slice(0, 55) + "…" : txt);
          if (note.place) li.title = note.place + " · " + txt;
          ul.append(li);
        }
        codex.append(ul);
      }
      if (people.length) {
        const pWrap = element("div", "codex-people");
        for (const person of people) {
          const chip = element("button", "codex-person", person);
          chip.type = "button";
          chip.onclick = () => { journalTab = "人物"; journalPlace = ""; journalQuery = person; selectPanel("journal"); };
          pWrap.append(chip);
        }
        codex.append(pWrap);
      }
      members.append(codex);
    }
  }
  const local = rows.filter(r => r.place && r.place === game.location);
  const placeBtn = $("#place-notes");
  if (placeBtn) placeBtn.hidden = !local.length;
}
function value(container,label,value) {
  const field = element("div","value");
  field.append(element("small","",label),document.createTextNode(String(value ?? "—")));
  container.append(field);
}
function listStrings(items) {
  return Array.isArray(items) ? items.join("、") : Object.entries(items || {}).map(([k,v]) => k + " " + v).join("、");
}
function renderSheet() {
  const body = $("#sheet-body");
  $("#sheet-title").textContent = panelLabels[activePanel];
  body.replaceChildren();
  if (!game) { body.append(element("p","empty-note","正在等待战役存档。")); return; }
  if (activePanel === "party" || activePanel === "inventory") drawCharacterSheet(body);
  else if (activePanel === "spells") {
    if (!spellReturn && game?.party?.hero?.name) { characterTab = "spell"; drawCharacterSheet(body); }
    else drawSpellCatalog(body);
  }
  else if (activePanel === "journal") drawJournal(body);
  else if (activePanel === "rolls") {
    (game.messages || []).filter((msg) => msg.rolls?.length).slice().reverse().forEach((msg) => {
      const group = element("section","roll-group");
      const list = element("ul","ruled-list");
      msg.rolls.forEach((roll, idx) => {
        const li = element("li", "", roll);
        const raw = msg.rolls_raw?.[idx];
        if (raw && raw !== roll) li.title = raw;
        list.append(li);
      });
      group.append(list);
      if (msg.sources?.length) group.append(detailBlock("参考出处",msg.sources));
      body.append(group);
    });
    if (!body.childElementCount) body.append(element("p","empty-note","首次公开掷骰后，骰面、加值和结果会出现在这里。"));
  }
}
function selectPanel(panel, keepTab = false) {
  if(activePanel==="spells"&&panel==="chat")spellReturn=null;
  if (!keepTab && (panel === "party" || panel === "inventory")) characterTab = panel === "inventory" ? "gear" : "summary";
  activePanel = panel;
  document.querySelectorAll("nav [data-panel]").forEach(button => {
    if (button.dataset.panel === panel) button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  });
  refreshIcons($("nav"));
  const modal = $("#sheet");
  if (panel === "chat") { if (modal.open) modal.close(); return; }
  renderSheet();
  window.tabletopFX?.play("page");
  if (!modal.open) modal.showModal();
}
function accept(snapshot, animateId = null) {
  if (!snapshot || !Array.isArray(snapshot.messages) || !snapshot.id) throw new Error("存档响应不完整，请重新读取。");
  game = snapshot;
  window.travelAtlas.update(snapshot.maps, snapshot.id);
  if (game.pending) {
    outstanding = {id:game.pending.id,text:game.pending.text};
    storageSet("pending",JSON.stringify({...outstanding,game:game.id}));
  } else if (outstanding && game.messages.some(msg=>msg.action_id === outstanding.id)) {
    outstanding = null;
    storageSet("pending",null);
  }
  const selector = $("#combat-difficulty");
  selector.replaceChildren(...Object.entries(game.difficulty_options || {}).map(([value,label]) => new Option(label,value)));
  selector.value = game.combat_difficulty;
  $("#location").textContent = game.location || "冒险桌";
  const timeEl = $("#game-time");
  const clk = game.clock || worldClock(game.minutes);
  const elapsed = durationText(game.minutes);
  timeEl.replaceChildren(
    element("span", "clock-now", clk.label),
    element("span", "clock-elapsed", "历时 " + elapsed)
  );
  timeEl.title = `当前游戏时间：第 ${clk.day} 天 ${clk.hh}:${clk.mm}（${clk.period}${clk.daylight ? "，" + clk.daylight : ""}，以第 1 天 06:00 黎明启程计）· 累计历时 ${elapsed}`;
  const combat = game.combat || {};
  renderTactics(combat,game.id);
  const combatBadge = $("#combat-badge");
  combatBadge.hidden = !combat.round;
  if (combat.round) {
    const actor = combat.units?.find(u=>u.slot===combat.active_slot)?.name;
    combatBadge.textContent = "战斗 · 第 " + combat.round + " 轮" + (actor ? " · " + actor + "行动" : "");
  }
  renderMessages(true, animateId);
  renderOverview();
  window.tabletopFX?.syncDaylight(game.minutes, !!combat.round, clk.phase);
  if (animateId) {
    const latestReply = (game.messages || []).find(m => m.action_id === animateId && m.role === "assistant");
    if (latestReply?.rolls?.length) {
      window.diceTray?.showTurnRolls(latestReply);
      const rollBlob = (latestReply.rolls_raw || latestReply.rolls).join(" ");
      if (combat.round || /击杀|死亡|伤害|实际恢复|EXP|已满足升至/.test(rollBlob)) {
        window.combatFX?.playTurn(latestReply, !!combat.round);
      }
    }
  }
}
async function request(path, init) {
  let response;
  if (activeTable && /^\/api\/(game|settings|turn|pending|rewind|catalog|references?)(?:[/?]|$)/.test(path)) path=path.replace("/api/","/api/tables/"+encodeURIComponent(activeTable)+"/");
  try { response = await fetch(path, {...init, cache:"no-store"}); }
  catch { throw new Error("本地服务连接中断，请检查服务后重试。"); }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const rawDetail = typeof payload?.detail === "string" ? payload.detail.trim() : "";
    let friendly = rawDetail || ("本地服务返回错误（" + response.status + "）。");
    if (response.status >= 500) {
      if (/API_KEY|环境变量/i.test(rawDetail)) {
        friendly = "主持服务暂未配置完成，请检查密钥设置后重启服务。";
      } else if (!rawDetail || /^[\[{]|Traceback|Exception|Error:|-10000/i.test(rawDetail)) {
        friendly = "主持人这边刚才卡了一下，请再试一次或换种说法描述行动。";
      }
    }
    const failure = new Error(friendly);
    failure.status = response.status;
    throw failure;
  }
  return payload;
}
$("#combat-difficulty").addEventListener("change", async event => {
  const table = activeTable, selector = event.target;
  selector.disabled = true;
  try {
    const updated = await request("/api/settings", {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({combat_difficulty:selector.value})});
    if (table === activeTable) accept(updated);
  } catch (failure) { error = failure.message; selector.value = game.combat_difficulty; controls(); }
  finally { controls(); }
});
async function loadGame() {
  if (busy) return;
  busy = true; error = ""; controls();
  try {
    const snapshot = await request("/api/game");
    if (!snapshot.pending) {
      try {
        const cached = JSON.parse(storageGet("pending"));
        outstanding = cached?.game === snapshot.id ? {id:cached.id,text:cached.text} : null;
      } catch { outstanding = null; }
    }
    accept(snapshot);
  } catch (err) { error = err.message; }
  finally { busy = false; controls(); if (game && activePanel !== "chat") renderSheet(); }
}
function showTurnProgress(id) {
  let lastPreview, previewNode;
  const seen = new Set();
  function preview(info) {
    if (!info.combat && !info.rolls) return;
    const signature = JSON.stringify([info.rolls, info.faces_by_row, info.combat]);
    if (signature === lastPreview && (!previewNode || previewNode.isConnected)) return;
    lastPreview = signature;
    if (info.combat) renderTactics(info.combat, game.id);
    if (info.rolls?.length) {
      const log = $("#transcript");
      const atEnd = log.scrollHeight - log.clientHeight - log.scrollTop < 40;
      const previewed = [];
      info.rolls.forEach((line, i) => {
        if (seen.has(line)) previewed.push(i);
        seen.add(line);
      });
      const node = buildMessage({role:"assistant", text:info.rolls.join("\n"), rolls:info.rolls,
        rolls_raw:info.rolls_raw, faces_by_row:info.faces_by_row, previewed_roll_rows:previewed}, true);
      if (previewNode?.isConnected) previewNode.replaceWith(node);
      else log.append(node);
      previewNode = node;
      refreshIcons(node);
      if (atEnd) log.scrollTop = log.scrollHeight;
    }
  }
  let stopped = false;
  const start = performance.now();
  const poll = async () => {
    try {
      const info = await request("/api/turn/" + encodeURIComponent(id) + "/progress");
      if (stopped || outstanding?.id !== id) return;
      preview(info);
      const {calls, input_tokens, output_tokens} = info.stats;
      const elapsed = Math.floor((performance.now() - start) / 1000);
      const usage = calls ? ` · 已返回 ${calls} 次调用，已报告 ${input_tokens + output_tokens} token` : "";
      $("#notice").textContent = `${info.label} · 已等候 ${elapsed} 秒${usage}`;
    } catch { /* The main chat request owns connection and retry notices. */ }
    if (!stopped) timer = setTimeout(poll, 2500);
  };
  let timer = setTimeout(poll, 2500);
  return {seen, stop() { stopped = true; clearTimeout(timer); }};
}

async function submitTurn(turn) {
  if (busy || !game) return;
  busy = true; error = "";
  outstanding = {id:turn.id,text:turn.text};
  window.tabletopFX?.play("send");
  storageSet("pending",JSON.stringify({...outstanding,game:game.id}));
  storageSet("draft",null);
  $("#input").value = "";
  renderMessages(true); controls();
  const progress = showTurnProgress(turn.id);
  try {
    const snapshot = await request("/api/turn", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(outstanding)});
    progress.stop();
    const reply = snapshot.messages.find(m => m.action_id === turn.id && m.role === "assistant");
    if (reply?.rolls && progress.seen.size) {
      reply.previewed_roll_rows = [...(reply.previewed_roll_rows || []),
        ...reply.rolls.flatMap((line,i) => progress.seen.has(line) ? [i] : [])];
    }
    accept(snapshot, turn.id);
    if (!snapshot.pending) { outstanding = null; storageSet("pending",null); }
  } catch (err) {
    error = err.message;
    try {
      accept(await request("/api/game"));
      if (!readPending()) error = "";
    } catch { /* Preserve the action UUID while the local service is offline. */ }
  } finally { progress.stop(); busy = false; controls(); if (game && activePanel !== "chat") renderSheet(); if (!readPending()) $("#input").focus(); }
}
async function discardPending(force = false) {
  if (busy || !game?.pending) return;
  if (!force && !game.pending.can_discard) return;
  if (force && !window.confirm("该回合已进入结算阶段但卡住了，强制放弃将清除这一未完成回合且不改动存档。确定放弃吗？")) return;
  busy = true; error = ""; controls();
  try {
    const pending = game.pending;
    const qs = force ? "?force=true" : "";
    const snapshot = await request("/api/pending/" + encodeURIComponent(pending.id) + qs,{method:"DELETE"});
    outstanding = null; storageSet("pending",null);
    accept(snapshot?.messages ? snapshot : await request("/api/game"));
    $("#input").value = pending.text; storageSet("draft",pending.text); $("#input").focus();
  } catch (err) { error = err.message; }
  finally { busy = false; controls(); if (game && activePanel !== "chat") renderSheet(); }
}
async function rewindTurn() {
  if (busy || !game?.can_rewind || readPending()) return;
  if (!window.confirm("回溯上一回合将恢复上一轮前的全部数值、位置与场景，并把你刚才输入的指令放回输入框。确定回溯吗？")) return;
  busy = true; error = ""; controls();
  try {
    const res = await request("/api/rewind", { method: "POST" });
    window.tabletopFX?.play("rewind");
    if (res?.snapshot) accept(res.snapshot);
    else accept(await request("/api/game"));
    if (res?.restored_input) {
      $("#input").value = res.restored_input;
      storageSet("draft", res.restored_input);
      $("#input").focus();
    }
  } catch (err) { error = err.message; }
  finally { busy = false; controls(); if (game && activePanel !== "chat") renderSheet(); }
}
$("#rewind-btn")?.addEventListener("click", rewindTurn);
$("#compose").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("#input").value.trim();
  if (text && !$("#send").disabled) submitTurn({id:crypto.randomUUID(),text});
});
$("#input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault(); $("#compose").requestSubmit();
  }
});
$("#input").addEventListener("input", () => { storageSet("draft",$("#input").value); controls(); });
document.querySelectorAll("[data-panel]").forEach(button => button.addEventListener("click", () => { spellReturn = null; selectPanel(button.dataset.panel); }));
$("#place-notes").addEventListener("click", () => { journalTab="亲历"; journalPlace=game.location; journalQuery=""; selectPanel("journal"); });
$("#close-sheet").addEventListener("click", () => $("#sheet").close());
$("#sheet").addEventListener("close", () => { if (!$("#sheet").open) selectPanel("chat"); });
$("#sheet").addEventListener("click", (event) => {
  if (event.target !== $("#sheet")) return;
  const rect = $("#sheet").getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) $("#sheet").close();
});
$("#input").value = storageGet("draft") || "";
refreshIcons();
