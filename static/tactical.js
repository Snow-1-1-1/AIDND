"use strict";

const tacticalPanel = document.querySelector("#tactics");
const tacticalDetails = tacticalPanel.querySelector("details");
const battleMap = tacticalPanel.querySelector(".battle-map");
const targetPopover = tacticalPanel.querySelector(".target-popover");
const template = tacticalPanel.querySelector("#map-template");
const expandBtn = tacticalPanel.querySelector('[data-map="expand"]');
const deskEl = document.querySelector(".desk");

let tacticalKey = null;
let tacticalView = null;
let selectedSlot = null;
let selectedObjectId = null;
let battleExpanded = false;
let showFullLabels = false;
let highlightUnitOnMap = null;

const camera = { zoom: 1, dx: 0, dy: 0 };
let drag = null;
let dragMoved = false;
let paintPointer = null;

function distanceLabel(u) {
  return (u.distance <= 5 ? "贴身 " : "距主角 ") + Number(u.distance.toFixed(1)) + " 尺";
}

function svgNode(tag, attrs, parent, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value != null) node.setAttribute(key, String(value));
  }
  if (text != null) node.textContent = text;
  if (parent) parent.append(node);
  return node;
}

function resetCamera() {
  Object.assign(camera, { zoom: 1, dx: 0, dy: 0 });
}

function syncLayoutState() {
  const inCombat = !!tacticalView?.round;
  const folded = !tacticalDetails.open;
  document.body.classList.toggle("in-combat", inCombat);
  if (deskEl) {
    deskEl.classList.toggle("in-combat", inCombat);
    deskEl.classList.toggle("tactics-folded", inCombat && folded);
  }
  fitBattleHeight();
}

function fitBattleHeight() {
  if (!tacticalView?.round || !tacticalDetails.open) {
    battleMap.style.height = "";
    return;
  }
  const sideBySide = window.innerWidth >= 1024 && !battleExpanded;
  if (!battleExpanded && !sideBySide) {
    battleMap.style.height = "";
    return;
  }
  const panelRect = tacticalPanel.getBoundingClientRect();
  if (!panelRect.height) return;
  const summaryH = tacticalPanel.querySelector("summary")?.offsetHeight || 36;
  const listH = tacticalPanel.querySelector("ol")?.offsetHeight || 44;
  const popH = (!battleExpanded && targetPopover && !targetPopover.hidden) ? targetPopover.offsetHeight + 8 : 0;
  const chrome = summaryH + listH + popH + 26;
  const avail = Math.max(battleExpanded ? 320 : 210, Math.floor(panelRect.height - chrome));
  battleMap.style.height = avail + "px";
}

function setExpanded(next) {
  battleExpanded = !!next;
  tacticalPanel.classList.toggle("battle-expanded", battleExpanded);
  document.body.classList.toggle("battle-modal-open", battleExpanded);
  if (expandBtn) {
    expandBtn.setAttribute("aria-pressed", String(battleExpanded));
    expandBtn.textContent = battleExpanded ? "✕ 收起战场" : "⛶ 放大战场";
  }
  if (battleExpanded && !tacticalDetails.open) tacticalDetails.open = true;
  syncLayoutState();
  requestAnimationFrame(() => { fitBattleHeight(); drawBattleMap(); });
}

function detectBiome() {
  const loc = (typeof game !== "undefined" && game?.location) ? game.location : "";
  if (/洞|窝点|地窖|矿|井|地下|堡|废墟|墓|暗道|石桥|天桥|岩架|犬舍/.test(loc)) {
    return {
      key: "dungeon",
      label: "地城石砖",
      bgA: "#e6e0d0", bgB: "#d6cebc",
      gridMinor: "rgba(92, 84, 70, .24)", gridMajor: "rgba(74, 66, 54, .44)",
      accent: "#6e6556", road: "rgba(116, 108, 94, .18)",
      vignette: "rgba(30, 27, 22, .22)"
    };
  }
  if (/凡达林|镇|城|旅馆|店|商行|酒馆|屋|厅|街|铺|庄园|门/.test(loc)) {
    return {
      key: "town",
      label: "城镇木石",
      bgA: "#f2ead6", bgB: "#e5d9bc",
      gridMinor: "rgba(128, 106, 74, .22)", gridMajor: "rgba(104, 84, 54, .4)",
      accent: "#8c724c", road: "rgba(154, 130, 92, .18)",
      vignette: "rgba(48, 36, 18, .16)"
    };
  }
  return {
    key: "wilds",
    label: "林间商路",
    bgA: "#efeada", bgB: "#e0d9c0",
    gridMinor: "rgba(104, 110, 82, .22)", gridMajor: "rgba(78, 90, 62, .4)",
    accent: "#6c7a56", road: "rgba(176, 152, 108, .26)",
    vignette: "rgba(28, 42, 28, .18)"
  };
}

function tokenGlyph(u, foeIdx) {
  if (u.role === "hero") return (u.name || "主").slice(0, 1);
  if (u.ally) return (u.name || "友").slice(0, 1);
  return foeIdx > 0 ? String(foeIdx) : (u.name || "敌").slice(0, 1);
}

function estimateLabelWidth(text) {
  let px = 14;
  for (const ch of String(text)) px += ch.charCodeAt(0) > 127 ? 11.5 : 6.8;
  return Math.max(42, px);
}

function draftToComposer(text) {
  const input = document.querySelector("#input");
  if (!input || input.disabled) return;
  const prev = input.value.trimEnd();
  input.value = prev ? prev + "\n" + text : text;
  input.dispatchEvent(new Event("input"));
  if (battleExpanded) setExpanded(false);
  input.focus();
}

const COVER_META = {
  half: { short: "半掩", label: "半身掩护 (+2 AC)" },
  three_quarters: { short: "¾掩", label: "四分之三掩护 (+5 AC)" },
  total: { short: "全掩", label: "全身掩护" }
};

function clearSelection() {
  selectedSlot = null;
  selectedObjectId = null;
  syncSelectedBadges();
  renderTargetPopover();
  fitBattleHeight();
  drawBattleMap();
  if (typeof game !== "undefined" && game) window.commandDock?.render(game);
}

window.tacticsSelection = () => {
  const units = tacticalView?.units || [];
  const landmarks = tacticalView?.landmarks || [];
  const unit = selectedSlot ? units.find(item => item.slot === selectedSlot && !item.out) || null : null;
  const object = !unit && selectedObjectId ? landmarks.find(item => (item.id || item.name) === selectedObjectId) || null : null;
  return { unit, object };
};

function makeActionButton(label, handler, cls = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "target-act" + (cls ? " " + cls : "");
  b.textContent = label;
  b.onclick = handler;
  return b;
}

function renderUnitPopover(u) {
  const info = document.createElement("div");
  info.className = "target-pop-info";
  const nameEl = document.createElement("strong");
  nameEl.textContent = u.name;
  const metaParts = [];
  if (Number.isFinite(u.distance)) metaParts.push(distanceLabel(u));
  if (u.height) metaParts.push("高度 " + u.height + " 尺");
  if (!u.ally && u.wound) metaParts.push(u.wound);
  if (u.ally && u.hp != null) metaParts.push("HP " + u.hp + "/" + u.max_hp);
  if (u.cover_label) metaParts.push("⛨ " + u.cover_label + (u.cover_source ? "（" + u.cover_source + "）" : ""));
  if (u.readied) metaParts.push("⏳ 预备：" + u.readied.trigger);
  if (u.conditions?.length) metaParts.push(u.conditions.join("、"));
  const metaEl = document.createElement("span");
  metaEl.textContent = metaParts.join(" · ");
  info.append(nameEl, metaEl);

  const actions = document.createElement("div");
  actions.className = "target-pop-actions";
  if (!u.ally) {
    actions.append(makeActionButton("攻击", () => draftToComposer("我攻击" + u.name + "。"), "primary"));
    if (Number.isFinite(u.distance) && u.distance <= 5) {
      actions.append(makeActionButton("擒抱", () => draftToComposer("我尝试擒抱" + u.name + "。")));
      actions.append(makeActionButton("推倒", () => draftToComposer("我尝试将" + u.name + "推倒在地。")));
    } else {
      actions.append(makeActionButton("靠近", () => draftToComposer("我向" + u.name + "靠近。")));
    }
  } else if (u.role !== "hero") {
    actions.append(makeActionButton("协助", () => draftToComposer("我协助" + u.name + "。")));
    actions.append(makeActionButton("靠近", () => draftToComposer("我向" + u.name + "靠近。")));
  }
  actions.append(makeActionButton("取消", clearSelection, "ghost"));
  targetPopover.append(info, actions);
}

function renderObjectPopover(obj) {
  const info = document.createElement("div");
  info.className = "target-pop-info";
  const nameEl = document.createElement("strong");
  nameEl.textContent = obj.name;
  const metaParts = [];
  if (Number.isFinite(obj.distance)) metaParts.push(distanceLabel(obj));
  if (obj.state) metaParts.push(obj.state);
  else if (obj.condition) metaParts.push(obj.condition);
  if (!obj.destroyed && COVER_META[obj.cover]) metaParts.push("⛨ " + COVER_META[obj.cover].label);
  if (obj.difficult) metaParts.push("困难地形");
  if (obj.hazard) metaParts.push("危险区" + (obj.hazard_type ? "·" + obj.hazard_type : "") + (obj.hazard_radius ? " " + obj.hazard_radius + "尺" : ""));
  if (obj.note) metaParts.push(obj.note);
  const metaEl = document.createElement("span");
  metaEl.textContent = metaParts.join(" · ") || "战场场景物体";
  info.append(nameEl, metaEl);

  const actions = document.createElement("div");
  actions.className = "target-pop-actions";
  const near = Number.isFinite(obj.distance) && obj.distance <= 5;
  if (obj.loot || obj.kind === "loot") {
    actions.append(makeActionButton("拾取", () => draftToComposer((near ? "我" : `我移动到${obj.name}旁并`) + `拾取${obj.name}。`), "cover-act"));
  } else if (!obj.destroyed) {
    if (COVER_META[obj.cover]) {
      const coverDraft = near ? `我蹲在${obj.name}后方作为掩护。` : `我移动到${obj.name}旁并借其作为掩护。`;
      actions.append(makeActionButton("借掩体", () => draftToComposer(coverDraft), "cover-act"));
    }
    if (obj.kind === "door" || /门|闸/.test(obj.name)) {
      const closed = !obj.state || /关|闭/.test(obj.state);
      actions.append(makeActionButton(closed ? "开门" : "关门", () => draftToComposer((near ? "我" : `我靠近${obj.name}并`) + (closed ? `推开${obj.name}。` : `关上${obj.name}。`))));
    } else if (obj.kind === "light" || obj.kind === "hazard" || /火|盆|灯|油/.test(obj.name)) {
      actions.append(makeActionButton("踢翻/点燃", () => draftToComposer((near ? "我" : `我靠近${obj.name}并`) + `踢翻${obj.name}制造火焰障碍。`)));
    } else if (obj.kind !== "terrain") {
      actions.append(makeActionButton("互动", () => draftToComposer((near ? "我" : `我靠近${obj.name}并`) + `与${obj.name}互动：`)));
    }
    if (obj.destructible || obj.kind !== "terrain") {
      actions.append(makeActionButton("破坏", () => draftToComposer(`我攻击${obj.name}，试图破坏它。`), "primary"));
    }
  }
  if (!near && Number.isFinite(obj.distance)) {
    actions.append(makeActionButton("靠近", () => draftToComposer(`我移动到${obj.name}旁。`)));
  }
  actions.append(makeActionButton("取消", clearSelection, "ghost"));
  targetPopover.append(info, actions);
}

function renderTargetPopover() {
  if (!targetPopover) return;
  const units = tacticalView?.units || [];
  const landmarks = tacticalView?.landmarks || [];
  const u = selectedSlot ? units.find(item => item.slot === selectedSlot && !item.out) : null;
  const obj = !u && selectedObjectId ? landmarks.find(item => (item.id || item.name) === selectedObjectId) : null;
  if (!u && !obj) {
    selectedSlot = null;
    selectedObjectId = null;
    targetPopover.hidden = true;
    targetPopover.replaceChildren();
    fitBattleHeight();
    return;
  }
  targetPopover.hidden = false;
  targetPopover.replaceChildren();
  if (u) renderUnitPopover(u);
  else renderObjectPopover(obj);
  fitBattleHeight();
  if (typeof game !== "undefined" && game) window.commandDock?.render(game);
}

function drawLandmarkIcon(g, obj, x, y, accent, scale) {
  const name = obj.name || "";
  const kind = obj.kind || "prop";
  const destroyed = !!obj.destroyed;
  const flipped = obj.state === "翻倒";
  const opened = /开/.test(obj.state || "");
  const sz = Array.isArray(obj.size) && obj.size.length === 2 ? obj.size : [5, 5];
  const pw = Math.max(18, Math.min(120, sz[0] * scale));
  const ph = Math.max(14, Math.min(110, sz[1] * scale));
  const rad = Math.max(10, Math.min(48, Math.max(pw, ph) * 0.46));

  if (obj.difficult) {
    svgNode("rect", {
      x: x - pw / 2, y: y - ph / 2, width: pw, height: ph, rx: 5,
      fill: "rgba(126, 98, 52, .16)", stroke: "rgba(116, 88, 44, .48)",
      "stroke-width": 1.1, "stroke-dasharray": "4 3"
    }, g);
  }
  const body = svgNode("g", destroyed ? { opacity: .48 } : {}, g);
  if (/响动/.test(name)) {
    for (const r of [5, 10, 15]) {
      svgNode("circle", { cx: x, cy: y, r, fill: "none", stroke: "#9c6d2c", "stroke-width": r === 5 ? 1.5 : 1, opacity: r === 5 ? .85 : r === 10 ? .5 : .28, "stroke-dasharray": r > 5 ? "3 2" : null }, body);
    }
    svgNode("circle", { cx: x, cy: y, r: 2.5, fill: "#9c6d2c" }, body);
    return;
  }
  if (kind === "loot" || obj.loot) {
    svgNode("ellipse", { cx: x + 1, cy: y + 4.5, rx: 7, ry: 3.5, fill: "rgba(20, 24, 18, .22)" }, body);
    svgNode("circle", { cx: x, cy: y, r: 6.5, fill: "#d9a944", stroke: "#694a12", "stroke-width": 1.3 }, body);
    svgNode("polygon", { points: `${x},${y - 4} ${x + 1.4},${y - 1.2} ${x + 4},${y} ${x + 1.4},${y + 1.2} ${x},${y + 4} ${x - 1.4},${y + 1.2} ${x - 4},${y} ${x - 1.4},${y - 1.2}`, fill: "#fff7d6" }, body);
    return;
  }
  if (kind === "door" || /门|闸/.test(name)) {
    const dw = Math.max(18, pw * 0.85), dh = Math.max(7, Math.min(12, ph));
    if (opened) {
      svgNode("rect", { x: x - dw / 2, y: y - 7, width: dw, height: 14, rx: 1.5, fill: "none", stroke: "#7a5b35", "stroke-width": 1.2, "stroke-dasharray": "3 2" }, body);
      svgNode("line", { x1: x - dw / 2 + 1, y1: y + 6, x2: x + dw * 0.25, y2: y - 6, stroke: "#8a5f2f", "stroke-width": 2.6, "stroke-linecap": "round" }, body);
    } else {
      svgNode("rect", { x: x - dw / 2, y: y - dh / 2, width: dw, height: dh, rx: 1.5, fill: "#8c5f30", stroke: "#4a3016", "stroke-width": 1.4 }, body);
      svgNode("circle", { cx: x + dw * 0.25, cy: y, r: 1.6, fill: "#ecc978" }, body);
    }
  } else if (kind === "light" || kind === "hazard" || /火|盆|灯|油/.test(name)) {
    const br = Math.max(8, Math.min(14, rad * 0.6));
    svgNode("ellipse", { cx: x + 1.5, cy: y + br * 0.55, rx: br * 0.95, ry: br * 0.45, fill: "rgba(22, 18, 12, .24)" }, body);
    svgNode("circle", { cx: x, cy: y, r: br, fill: obj.hazard ? "#8f381b" : "#6f604e", stroke: "#3b2c1d", "stroke-width": 1.4 }, body);
    if (obj.hazard || /燃|亮/.test(obj.state || "")) {
      svgNode("path", { d: `M ${x} ${y - br * 0.8} C ${x + br * 0.55} ${y - 1} ${x + br * 0.45} ${y + br * 0.5} ${x} ${y + br * 0.6} C ${x - br * 0.45} ${y + br * 0.5} ${x - br * 0.55} ${y - 1} ${x} ${y - br * 0.8} Z`, fill: "#f2a438", stroke: "#d95620", "stroke-width": .9 }, body);
    }
  } else if (/车|马/.test(name)) {
    // True 2-square (10×5 ft) hand-drawn wooden cargo wagon with wheels, crates, tarp & front shafts!
    const w = Math.max(30, pw * 0.92), h = Math.max(16, ph * 0.86);
    const tf = flipped ? `rotate(-18 ${x} ${y})` : null;
    const wg = svgNode("g", tf ? { transform: tf } : {}, body);
    // Ground shadow
    svgNode("rect", { x: x - w / 2 + 2.5, y: y - h / 2 + 3.5, width: w, height: h, rx: 3.5, fill: "rgba(22, 20, 14, .24)" }, wg);
    // Front pull shafts pointing right (+X toward road)
    svgNode("line", { x1: x + w / 2 - 1, y1: y - h * 0.28, x2: x + w / 2 + 8, y2: y - h * 0.22, stroke: "#6d4e29", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
    svgNode("line", { x1: x + w / 2 - 1, y1: y + h * 0.28, x2: x + w / 2 + 8, y2: y + h * 0.22, stroke: "#6d4e29", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
    // 4 timber wheels peeking outside the frame
    for (const [wx, wy] of [[-w * 0.3, -h / 2 - 1.5], [w * 0.28, -h / 2 - 1.5], [-w * 0.3, h / 2 - 0.5], [w * 0.28, h / 2 - 0.5]]) {
      svgNode("rect", { x: x + wx - 4, y: y + wy, width: 8, height: 2.2, rx: 1, fill: "#4a3319" }, wg);
    }
    // Wagon timber body & wood planks
    svgNode("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2.8, fill: "#b08852", stroke: "#543a1c", "stroke-width": 1.5 }, wg);
    svgNode("rect", { x: x - w / 2 + 2.5, y: y - h / 2 + 2.5, width: w - 5, height: h - 5, rx: 1.5, fill: "#c6a36e", stroke: "#7a582e", "stroke-width": .9 }, wg);
    // Canvas tarp & supply crates inside cargo bed
    svgNode("rect", { x: x - w * 0.36, y: y - h * 0.3, width: w * 0.44, height: h * 0.6, rx: 2, fill: "#e6dbc0", stroke: "#8f7b56", "stroke-width": .9 }, wg);
    svgNode("rect", { x: x + w * 0.14, y: y - h * 0.28, width: w * 0.22, height: h * 0.56, rx: 1.2, fill: "#9e703b", stroke: "#593b1a", "stroke-width": .9 }, wg);
  } else if (kind === "container" || /箱|桶|桌|柜/.test(name)) {
    const w = Math.max(16, pw * 0.78), h = Math.max(13, ph * 0.76);
    const tf = flipped ? `rotate(-15 ${x} ${y})` : null;
    const cg = svgNode("g", tf ? { transform: tf } : {}, body);
    svgNode("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 2, fill: "rgba(22, 20, 14, .2)" }, cg);
    svgNode("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#b58b52", stroke: "#5c4020", "stroke-width": 1.35 }, cg);
    svgNode("line", { x1: x - w / 2 + 1, y1: y, x2: x + w / 2 - 1, y2: y, stroke: "#715129", "stroke-width": 1 }, cg);
  } else if (/大树|古树|松树|橡树|树冠|树/.test(name) && !/树丛/.test(name)) {
    // True footprint-scaled hand-painted layered tree canopy (slightly translucent so tokens on top pop!)
    const tr = Math.max(15, Math.min(34, rad * 0.85));
    svgNode("ellipse", { cx: x + tr * 0.22, cy: y + tr * 0.32, rx: tr * 1.05, ry: tr * 0.74, fill: "rgba(18, 30, 20, .2)" }, body);
    const lobes = [[0, -0.32, 0.62, "#395a3d"], [0.36, 0.1, 0.58, "#476c48"], [-0.36, 0.14, 0.58, "#4d744d"], [0.05, 0.34, 0.54, "#5d8457"], [-0.14, -0.14, 0.52, "#739864"]];
    for (const [dx, dy, rf, fill] of lobes) {
      svgNode("circle", { cx: x + dx * tr, cy: y + dy * tr, r: tr * rf, fill, stroke: "rgba(26, 42, 26, .45)", "stroke-width": 1, opacity: 0.88 }, body);
    }
    svgNode("circle", { cx: x - tr * 0.16, cy: y - tr * 0.18, r: tr * 0.25, fill: "#9eb87e", opacity: 0.52 }, body);
    svgNode("circle", { cx: x, cy: y, r: Math.max(3, tr * 0.16), fill: "#694d2c", opacity: 0.65 }, body);
  } else if (/灌木|树丛|荆棘|草|林/.test(name)) {
    // Footprint-scaled mossy bush / thorny brush cluster
    const br = Math.max(11, Math.min(26, rad * 0.72));
    svgNode("ellipse", { cx: x + 2, cy: y + br * 0.38, rx: br * 1.05, ry: br * 0.62, fill: "rgba(22, 32, 20, .18)" }, body);
    svgNode("circle", { cx: x - br * 0.42, cy: y + br * 0.12, r: br * 0.62, fill: "#5a7a48", stroke: "#3a522e", "stroke-width": 1, opacity: .88 }, body);
    svgNode("circle", { cx: x + br * 0.42, cy: y + br * 0.06, r: br * 0.58, fill: "#4d6d3f", stroke: "#344a2a", "stroke-width": 1, opacity: .88 }, body);
    svgNode("circle", { cx: x, cy: y - br * 0.22, r: br * 0.62, fill: "#75965c", stroke: "#3f5832", "stroke-width": 1, opacity: .9 }, body);
    svgNode("circle", { cx: x - br * 0.12, cy: y - br * 0.28, r: br * 0.24, fill: "#9db87c", opacity: .55 }, body);
  } else if (/桥/.test(name)) {
    const w = Math.max(24, pw * 0.9), h = Math.max(14, ph * 0.85);
    svgNode("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#b8a789", stroke: "#655844", "stroke-width": 1.3 }, body);
    for (const f of [-0.3, 0, 0.3]) svgNode("line", { x1: x + w * f, y1: y - h / 2, x2: x + w * f, y2: y + h / 2, stroke: "#756750", "stroke-width": 1 }, body);
  } else if (/石|岩|柱|墙/.test(name)) {
    const r = Math.max(9, Math.min(20, rad * 0.68));
    svgNode("ellipse", { cx: x + 2, cy: y + r * 0.45, rx: r * 0.95, ry: r * 0.5, fill: "rgba(24, 30, 24, .2)" }, body);
    svgNode("polygon", { points: `${x - r * 0.9},${y + r * 0.5} ${x - r * 0.7},${y - r * 0.65} ${x + r * 0.25},${y - r * 0.95} ${x + r},${y - r * 0.15} ${x + r * 0.65},${y + r * 0.8}`, fill: "#a69e8e", stroke: "#585144", "stroke-width": 1.3 }, body);
  } else if (/水|溪|河|池/.test(name)) {
    svgNode("path", { d: `M ${x - 10} ${y - 2} Q ${x - 5} ${y - 5} ${x} ${y - 2} T ${x + 10} ${y - 2}`, fill: "none", stroke: "#487e99", "stroke-width": 1.5 }, body);
    svgNode("path", { d: `M ${x - 9} ${y + 3} Q ${x - 4} ${y} ${x + 1} ${y + 3} T ${x + 9} ${y + 3}`, fill: "none", stroke: "#487e99", "stroke-width": 1.3 }, body);
  } else if (kind === "mechanism" || /绳|杆|钟|机关/.test(name)) {
    svgNode("circle", { cx: x, cy: y, r: 7.5, fill: "#c6a664", stroke: "#5e4921", "stroke-width": 1.3 }, body);
    svgNode("line", { x1: x, y1: y, x2: x + 7, y2: y - 7, stroke: "#4a3818", "stroke-width": 2, "stroke-linecap": "round" }, body);
  } else {
    svgNode("polygon", { points: `${x},${y - 8} ${x + 8},${y} ${x},${y + 8} ${x - 8},${y}`, fill: "#c9b896", stroke: accent, "stroke-width": 1.3 }, body);
  }
  if (destroyed) {
    svgNode("line", { x1: x - 7, y1: y - 7, x2: x + 7, y2: y + 7, stroke: "#6c2a21", "stroke-width": 1.7 }, g);
    svgNode("line", { x1: x + 7, y1: y - 7, x2: x - 7, y2: y + 7, stroke: "#6c2a21", "stroke-width": 1.7 }, g);
  }
}

function drawBattleMap() {
  if (!tacticalView || !tacticalDetails.open || !battleMap.clientWidth) return;
  const width = battleMap.clientWidth;
  const height = battleMap.clientHeight;
  const biome = detectBiome();

  const units = tacticalView.units.filter(u => !u.out && Number.isFinite(u.position));
  const hero = units.find(u => u.role === "hero");
  const xyz = u => u.coords || [u.position, 0, u.height || 0];

  let foeCounter = 0;
  const unitMarks = units.map(u => ({
    ...u,
    foeIndex: !u.ally ? ++foeCounter : 0
  }));
  const terrainMarks = [
    ...(tacticalView.landmarks || []).map(m => ({ ...m, terrain: true, isObject: true, oid: m.id || m.name })),
    ...(tacticalView.sounds || []).map(coords => ({ coords: Array.isArray(coords) ? coords : [coords, 0, 0], name: "响动", terrain: true, isObject: false }))
  ];
  const allMarks = [...terrainMarks, ...unitMarks];

  // Pure 2D Top-Down projection: +X right (forward), +Y up (screen -y), including full object footprints!
  const pts = [];
  for (const m of allMarks) {
    const [x, y] = xyz(m);
    pts.push([x, -y]);
    if (m.isObject && Array.isArray(m.size) && m.size.length === 2) {
      pts.push([x - m.size[0] / 2, -y - m.size[1] / 2], [x + m.size[0] / 2, -y + m.size[1] / 2]);
    }
  }
  if (!pts.length) pts.push([0, 0]);
  const padFeet = 9;
  const minX = Math.min(...pts.map(p => p[0])) - padFeet;
  const maxX = Math.max(...pts.map(p => p[0])) + padFeet;
  const minY = Math.min(...pts.map(p => p[1])) - padFeet;
  const maxY = Math.max(...pts.map(p => p[1])) + padFeet;
  const spanX = Math.max(30, maxX - minX);
  const spanY = Math.max(18, maxY - minY);

  const marginX = Math.min(54, width * 0.08);
  const marginY = Math.min(34, height * 0.16);
  const baseScale = Math.max(1.5, Math.min(12, (width - marginX * 2) / spanX, (height - marginY * 2) / spanY));
  const scale = baseScale * camera.zoom;
  const cxWorld = (minX + maxX) / 2;
  const cyWorld = (minY + maxY) / 2;
  const ox = width / 2 - cxWorld * scale + camera.dx;
  const oy = height / 2 - cyWorld * scale + camera.dy;

  const project = ([x, y]) => [ox + x * scale, oy - y * scale];
  const screenToWorld = ([px, py]) => [(px - ox) / scale, (oy - py) / scale, 0];

  const svg = svgNode("svg", {
    width: "100%", height, viewBox: `0 0 ${width} ${height}`,
    role: "group", "aria-label": "2D 俯视战棋桌，每格五尺"
  }, document.createDocumentFragment());

  const defs = svgNode("defs", {}, svg);

  // Warm tabletop parchment/stone radial background gradient
  const bgGrad = svgNode("radialGradient", { id: "mat-bg", cx: "50%", cy: "46%", r: "68%" }, defs);
  svgNode("stop", { offset: "0%", "stop-color": biome.bgA }, bgGrad);
  svgNode("stop", { offset: "100%", "stop-color": biome.bgB }, bgGrad);

  // Soft edge vignette for collector tabletop mat feel
  const vigGrad = svgNode("radialGradient", { id: "mat-vig", cx: "50%", cy: "50%", r: "62%" }, defs);
  svgNode("stop", { offset: "65%", "stop-color": "#000", "stop-opacity": "0" }, vigGrad);
  svgNode("stop", { offset: "100%", "stop-color": biome.vignette, "stop-opacity": "1" }, vigGrad);

  // Token gradients (Emerald Ally / Oxblood Foe)
  const allyGrad = svgNode("radialGradient", { id: "tok-ally", cx: "35%", cy: "30%", r: "70%" }, defs);
  svgNode("stop", { offset: "0%", "stop-color": "#37775c" }, allyGrad);
  svgNode("stop", { offset: "100%", "stop-color": "#1a3e30" }, allyGrad);

  const foeGrad = svgNode("radialGradient", { id: "tok-foe", cx: "35%", cy: "30%", r: "70%" }, defs);
  svgNode("stop", { offset: "0%", "stop-color": "#b44738" }, foeGrad);
  svgNode("stop", { offset: "100%", "stop-color": "#6b2219" }, foeGrad);

  // Crisp 2D 5ft minor + 25ft major square grid patterns
  const cell = 5 * scale;
  const major = 25 * scale;
  const gMod = (v, m) => ((v % m) + m) % m;
  const patMinor = svgNode("pattern", { id: "grid-5", width: cell, height: cell, patternUnits: "userSpaceOnUse", x: gMod(ox, cell), y: gMod(oy, cell) }, defs);
  svgNode("path", { d: `M ${cell} 0 L 0 0 0 ${cell}`, fill: "none", stroke: biome.gridMinor, "stroke-width": 1 }, patMinor);
  const patMajor = svgNode("pattern", { id: "grid-25", width: major, height: major, patternUnits: "userSpaceOnUse", x: gMod(ox, major), y: gMod(oy, major) }, defs);
  svgNode("path", { d: `M ${major} 0 L 0 0 0 ${major}`, fill: "none", stroke: biome.gridMajor, "stroke-width": 1.15 }, patMajor);

  // Rich hand-painted procedural tabletop terrain (woodland canopy, dungeon flagstones, town timber)
  const terrainArt = window.battleTerrain?.draw({
    svg, defs, biome, width, height, minX, maxX, cell, ox, oy, project, scale,
    seed: ((typeof game !== "undefined" && game?.location) ? game.location : biome.key) + ":" + (tacticalView.encounter || 1)
  });
  if (!terrainArt) {
    svgNode("rect", { width, height, fill: "url(#mat-bg)" }, svg);
  }
  svgNode("rect", { width, height, fill: "url(#grid-5)" }, svg);
  svgNode("rect", { width, height, fill: "url(#grid-25)" }, svg);
  svgNode("rect", { width, height, fill: "url(#mat-vig)", "pointer-events": "none" }, svg);
  terrainArt?.drawFrame();

  const line = (a, b, attrs, parent = svg) => svgNode("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], ...attrs }, parent);

  // Spell Zones (Lights, AoE areas, Walls)
  for (const z of tacticalView.zones || []) {
    const [zx, zy] = project(z.coords);
    const isLight = z.shape === "light";
    const fill = isLight ? "rgba(242, 206, 114, .22)" : "rgba(56, 118, 96, .22)";
    const stroke = isLight ? "#c29234" : "#2f6b54";
    if (z.shape === "box") {
      const bw = (z.length || 10) * scale, bh = (z.width || 10) * scale;
      svgNode("rect", { x: zx - bw / 2, y: zy - bh / 2, width: bw, height: bh, rx: 4, fill, stroke, "stroke-width": 1.4, "stroke-dasharray": "5 3" }, svg);
    } else if (z.end) {
      line([zx, zy], project(z.end), { stroke, "stroke-width": Math.max(4, 2 * scale), "stroke-linecap": "round", opacity: .55 });
    } else {
      svgNode("circle", { cx: zx, cy: zy, r: (z.radius || 10) * scale, fill, stroke, "stroke-width": 1.4, "stroke-dasharray": isLight ? "4 4" : "6 3" }, svg);
    }
    svgNode("text", { x: zx, y: zy + 4, "text-anchor": "middle", class: "zone-label", fill: stroke }, svg, z.name);
  }

  // Active environmental hazard zones on scene objects (fire, oil slicks, hazards)
  for (const m of terrainMarks) {
    if (!m.isObject || !m.hazard) continue;
    const [hx, hy] = project(xyz(m));
    const hr = Math.max(12, (m.hazard_radius || 5) * scale);
    svgNode("circle", { cx: hx, cy: hy, r: hr, fill: "rgba(218, 92, 34, .18)", stroke: "#c94e1c", "stroke-width": 1.6, "stroke-dasharray": "5 3" }, svg);
  }

  // Hero remaining movement radius aura
  if (hero && tacticalView.active_slot === "hero" && tacticalView.budget?.feet > 0) {
    const [hx, hy] = project(xyz(hero));
    const mr = tacticalView.budget.feet * scale;
    svgNode("circle", { cx: hx, cy: hy, r: mr, fill: "rgba(42, 108, 82, .06)", stroke: "#2d6a51", "stroke-width": 1.5, "stroke-dasharray": "6 5", opacity: .82 }, svg);
  }

  // AoE template overlay layer
  const overlay = svgNode("g", { "pointer-events": "none" }, svg);
  // Real interactive scene props sit BELOW unit tokens so combatants are never hidden under tree canopies!
  const propLayer = svgNode("g", { class: "prop-layer" }, svg);
  // Measurement guide layer (hover / locked target)
  const guide = svgNode("g", { "pointer-events": "none" }, svg);
  const tokenLayer = svgNode("g", {}, svg);
  const fxLayer = svgNode("g", { class: "fx-layer", "pointer-events": "none" }, svg);
  const labelLayer = svgNode("g", { "pointer-events": "none" }, svg);

  // Size medium-creature tokens strictly inside a 5-ft square so adjacent 5-ft tokens NEVER collide!
  const tokenR = Math.max(9.5, Math.min(15, cell * 0.43));
  const tokenCoords = [];
  const tokenNodes = new Map();
  const screenCoords = new Map();
  const pieces = [];

  function drawMeasurement(targetItem) {
    guide.replaceChildren();
    if (!hero || !targetItem || (!targetItem.isObject && (targetItem.terrain || targetItem.slot === hero.slot))) return;
    const hp = xyz(hero), tp = xyz(targetItem);
    const a = project(hp), b = project(tp);
    const ringR = targetItem.isObject ? 15 : tokenR + 6;
    line(a, b, { stroke: "#b88938", "stroke-width": 2, "stroke-dasharray": "5 4" }, guide);
    svgNode("circle", { cx: b[0], cy: b[1], r: ringR, fill: "none", stroke: "#d59f3c", "stroke-width": 1.8, "stroke-dasharray": "4 3" }, guide);
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
    const dz = tp[2] - hp[2];
    const distNum = Number((targetItem.distance ?? Math.hypot(tp[0] - hp[0], tp[1] - hp[1], dz)).toFixed(1));
    const distTxt = distNum + " 尺" + (dz ? (dz > 0 ? " ↑" : " ↓") + Math.abs(dz) + "尺" : "");
    // In minimalist token mode, display a crisp floating callout nameplate for hovered/selected enemies right above their ring!
    if (!showFullLabels && !targetItem.isObject && !targetItem.ally) {
      const callout = `${targetItem.foeIndex ? targetItem.foeIndex + ". " : ""}${targetItem.name} · ${distTxt}`;
      const cw = estimateLabelWidth(callout) + 6;
      const cx = Math.max(8, Math.min(width - cw - 8, b[0] - cw / 2));
      const cy = Math.max(40, b[1] - ringR - 25);
      svgNode("rect", { x: cx, y: cy, width: cw, height: 20, rx: 10, fill: "rgba(25, 44, 36, .92)", stroke: "#dfc080", "stroke-width": 1.2 }, guide);
      svgNode("text", { x: cx + cw / 2, y: cy + 14, "text-anchor": "middle", class: "measure-pill-text", fill: "#fff5d8" }, guide, callout);
    } else if (Math.hypot(b[0] - a[0], b[1] - a[1]) >= 46) {
      const bw = estimateLabelWidth(distTxt);
      const pillY = Math.max(40, my - 24);
      svgNode("rect", { x: mx - bw / 2, y: pillY, width: bw, height: 19, rx: 9.5, fill: "#1e372d", stroke: "#dfc080", "stroke-width": 1.2 }, guide);
      svgNode("text", { x: mx, y: pillY + 13.5, "text-anchor": "middle", class: "measure-pill-text", fill: "#fff5d8" }, guide, distTxt);
    }
  }

  function restoreLockedMeasurement() {
    const locked = selectedSlot
      ? unitMarks.find(item => item.slot === selectedSlot)
      : selectedObjectId
        ? terrainMarks.find(item => item.isObject && item.oid === selectedObjectId)
        : null;
    if (locked) drawMeasurement(locked); else guide.replaceChildren();
  }

  // Interactive scene props, landmarks & heard sounds (rendered at real grid footprint under tokens)
  for (const m of terrainMarks) {
    const [x, y] = project(xyz(m));
    const isSel = m.isObject && selectedObjectId === m.oid;
    const hitR = m.isObject ? Math.max(15, Math.min(34, ((Math.max(...(m.size || [5, 5]))) * scale) * 0.45)) : 12;
    const g = svgNode("g", {
      class: "map-landmark" + (m.isObject ? " is-interactive" : "") + (isSel ? " is-selected" : ""),
      tabindex: m.isObject ? 0 : null,
      role: m.isObject ? "button" : null,
      "aria-label": m.isObject ? m.name + (m.state ? " " + m.state : "") + (COVER_META[m.cover] ? " " + COVER_META[m.cover].label : "") : null
    }, propLayer);
    if (m.isObject) {
      svgNode("circle", { cx: x, cy: y, r: hitR, fill: "transparent" }, g);
    }
    if (isSel) {
      svgNode("circle", { cx: x, cy: y, r: hitR + 3, fill: "rgba(217, 169, 76, .14)", stroke: "#c99230", "stroke-width": 2, "stroke-dasharray": "4 3" }, g);
    }
    drawLandmarkIcon(g, m, x, y, biome.accent, scale);
    if (m.isObject) {
      g.addEventListener("pointerenter", () => drawMeasurement(m));
      g.addEventListener("focus", () => drawMeasurement(m));
      g.addEventListener("pointerleave", restoreLockedMeasurement);
      g.addEventListener("blur", restoreLockedMeasurement);
      const toggleObj = () => {
        selectedSlot = null;
        selectedObjectId = selectedObjectId === m.oid ? null : m.oid;
        syncSelectedBadges();
        renderTargetPopover();
        drawBattleMap();
      };
      g.addEventListener("click", (e) => {
        if (dragMoved) return;
        e.stopPropagation();
        toggleObj();
      });
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggleObj();
        }
      });
    }
  }

  // Draw sculpted VTT tokens
  for (const u of unitMarks) {
    const p = xyz(u);
    const [x, y] = project(p);
    const elevated = p[2] > 0;
    const isActive = u.slot === tacticalView.active_slot;
    const isSelected = u.slot === selectedSlot;
    tokenCoords.push({ x, y, r: tokenR + 4 });

    const g = svgNode("g", {
      class: "vtt-token" + (isActive ? " is-active" : "") + (isSelected ? " is-selected" : ""),
      tabindex: 0, role: "button",
      "aria-label": u.name + " " + (Number.isFinite(u.distance) ? distanceLabel(u) : "") + (u.wound ? " " + u.wound : "")
    }, tokenLayer);
    tokenNodes.set(u.slot, g);
    screenCoords.set(u.slot, [x, y]);

    // Ground shadow (offset downward if airborne/elevated on bridge!)
    svgNode("ellipse", {
      cx: x + (elevated ? 4 : 1.5),
      cy: y + (elevated ? tokenR + 6 : tokenR * 0.72),
      rx: tokenR * (elevated ? 0.72 : 0.92),
      ry: tokenR * 0.36,
      fill: "rgba(18, 26, 20, .28)"
    }, g);

    // Subtle enemy wound status arc (amber for light wound, fiery coral for heavy wound)
    if (!u.ally && (u.wound === "轻伤" || u.wound === "重伤")) {
      svgNode("circle", {
        cx: x, cy: y, r: tokenR + 2.6, fill: "none",
        stroke: u.wound === "重伤" ? "#e85d3c" : "#e3a63e",
        "stroke-width": 2.2,
        "stroke-dasharray": u.wound === "重伤" ? `${(tokenR * 2.2).toFixed(1)} 99` : `${(tokenR * 4.4).toFixed(1)} 99`,
        transform: `rotate(-90 ${x} ${y})`
      }, g);
    }

    // Active turn golden beacon ring
    if (isActive) {
      svgNode("circle", { cx: x, cy: y, r: tokenR + 5, fill: "none", stroke: "#d9a94c", "stroke-width": 2.2, class: "active-halo" }, g);
    }
    if (isSelected) {
      svgNode("circle", { cx: x, cy: y, r: tokenR + 7.5, fill: "none", stroke: "#c44536", "stroke-width": 1.8, "stroke-dasharray": "4 3" }, g);
    }

    // Token coin body
    const rim = isActive ? "#f0cf82" : u.ally ? "#e4d2a4" : u.wound === "重伤" ? "#f29d7a" : "#f5e9cf";
    const disc = svgNode("circle", {
      cx: x, cy: y, r: tokenR,
      fill: u.ally ? "url(#tok-ally)" : "url(#tok-foe)",
      stroke: rim, "stroke-width": isActive ? 2.8 : 2.1
    }, g);
    svgNode("circle", { cx: x, cy: y, r: tokenR - 3, fill: "none", stroke: "rgba(255, 248, 226, .28)", "stroke-width": 1 }, g);

    // Centered crisp token glyph
    svgNode("text", { x, y: y + 4.5, "text-anchor": "middle", class: "token-glyph", fill: "#fff7e2" }, g, tokenGlyph(u, u.foeIndex));

    // Elevation badge ONLY when z != 0 (e.g. ↑20尺 on bridge / flying!)
    if (p[2]) {
      const zTxt = (p[2] > 0 ? "↑" : "↓") + Math.abs(p[2]) + "尺";
      const zw = estimateLabelWidth(zTxt) - 4;
      svgNode("rect", { x: x + tokenR - 5, y: y - tokenR - 6, width: zw, height: 15, rx: 7.5, fill: "#1e4b63", stroke: "#b7e4f8", "stroke-width": 1 }, g);
      svgNode("text", { x: x + tokenR - 5 + zw / 2, y: y - tokenR + 4.5, "text-anchor": "middle", class: "z-badge-text", fill: "#eef9ff" }, g, zTxt);
    }

    g.addEventListener("pointerenter", () => drawMeasurement(u));
    g.addEventListener("focus", () => drawMeasurement(u));
    g.addEventListener("pointerleave", restoreLockedMeasurement);
    g.addEventListener("blur", restoreLockedMeasurement);
    g.addEventListener("click", (e) => {
      if (dragMoved) return;
      e.stopPropagation();
      selectedObjectId = null;
      selectedSlot = selectedSlot === u.slot ? null : u.slot;
      syncSelectedBadges();
      renderTargetPopover();
      drawBattleMap();
    });
    g.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        selectedObjectId = null;
        selectedSlot = selectedSlot === u.slot ? null : u.slot;
        syncSelectedBadges();
        renderTargetPopover();
        drawBattleMap();
      }
    });
    pieces.push([u, disc]);
  }

  // True 2D collision-free pill label placement (tests 18 radial slots against tokens, HUD & existing labels!)
  const placedBoxes = [
    { x: 0, y: 0, w: 145, h: 36 },                     // reserve top-left biome badge
    { x: Math.max(0, width - 310), y: 0, w: 310, h: 40 }, // reserve top-right floating map-tools
    { x: 0, y: Math.max(0, height - 30), w: 150, h: 30 }  // reserve bottom-left scale bar + compass
  ];
  const labelHeight = 19;
  const collides = (bx, by, bw, bh) => {
    if (bx < 4 || by < 4 || bx + bw > width - 4 || by + bh > height - 6) return true;
    for (const o of placedBoxes) {
      if (bx < o.x + o.w + 4 && bx + bw + 4 > o.x && by < o.y + o.h + 3 && by + bh + 3 > o.y) return true;
    }
    for (const t of tokenCoords) {
      const nx = Math.max(bx, Math.min(t.x, bx + bw));
      const ny = Math.max(by, Math.min(t.y, by + bh));
      if (Math.hypot(t.x - nx, t.y - ny) < t.r + 2) return true;
    }
    return false;
  };

  for (const m of [...unitMarks, ...terrainMarks]) {
    const [tx, ty] = project(xyz(m));
    const isTerrain = !!m.terrain;
    // Minimalist VTT default: enemies wear bold numbers (1/2/3) inside their sculpted coin; full names show in initiative pips, hover callout & popover!
    if (!showFullLabels && !isTerrain && !m.ally) continue;
    const title = !isTerrain && m.foeIndex ? `${m.foeIndex}. ${m.name}` : m.name;
    const coverTag = isTerrain && m.isObject && !m.destroyed && COVER_META[m.cover] ? COVER_META[m.cover].short : "";
    const titleW = estimateLabelWidth(title);
    const tagW = coverTag ? 23 : 0;
    const bw = titleW + (coverTag ? tagW + 2 : 0);
    const bh = isTerrain ? 17 : labelHeight;
    const rx = isTerrain && Array.isArray(m.size) && m.size.length === 2
      ? Math.max(12, Math.min(38, m.size[0] * scale * 0.48))
      : (isTerrain ? 11 : tokenR);
    const ry = isTerrain && Array.isArray(m.size) && m.size.length === 2
      ? Math.max(11, Math.min(32, m.size[1] * scale * 0.48))
      : (isTerrain ? 11 : tokenR);
    const r = Math.max(rx, ry);

    const candidates = [
      [tx - bw / 2, ty - ry - bh - 5],            // top
      [tx - bw / 2, ty + ry + 6],                 // bottom
      [tx + rx + 8, ty - bh / 2],                 // right
      [tx - rx - bw - 8, ty - bh / 2],            // left
      [tx + rx + 6, ty - ry - bh - 4],            // top-right
      [tx + rx + 6, ty + ry + 5],                 // bottom-right
      [tx - rx - bw - 6, ty - ry - bh - 4],       // top-left
      [tx - rx - bw - 6, ty + ry + 5],            // bottom-left
      [tx - bw / 2, ty - ry - bh - 24],           // far top
      [tx - bw / 2, ty + ry + 25],                // far bottom
      [tx + rx + 24, ty - ry - bh - 8],           // wide top-right
      [tx + rx + 24, ty + ry + 8],                // wide bottom-right
      [tx + rx + 28, ty - bh / 2],                // far right
      [tx - rx - bw - 24, ty - ry - bh - 8],      // wide top-left
      [tx - rx - bw - 24, ty + ry + 8],           // wide bottom-left
      [tx - rx - bw - 28, ty - bh / 2],           // far left
      [tx + rx + 42, ty - bh / 2],                // extra right
      [tx - rx - bw - 42, ty - bh / 2],           // extra left
    ];

    let chosen = candidates.find(([cx, cy]) => !collides(cx, cy, bw, bh));
    if (!chosen) {
      // Spiral fallback that STILL avoids token circles!
      let fx = Math.max(6, Math.min(width - bw - 6, tx + rx + 14));
      let fy = Math.max(38, Math.min(height - bh - 10, ty - bh / 2));
      for (let step = 0; step < 12; step++) {
        const tryY = Math.max(38, Math.min(height - bh - 10, ty + (step % 2 ? 1 : -1) * (ry + 10 + Math.floor(step / 2) * (bh + 4))));
        if (!collides(fx, tryY, bw, bh)) { fy = tryY; break; }
      }
      chosen = [fx, fy];
    }

    const [lx, ly] = chosen;
    placedBoxes.push({ x: lx, y: ly, w: bw, h: bh });

    // Draw subtle leader line if label was pushed away from its token
    const nearX = Math.max(lx, Math.min(tx, lx + bw));
    const nearY = Math.max(ly, Math.min(ty, ly + bh));
    if (Math.hypot(nearX - tx, nearY - ty) > r + 9) {
      line([tx, ty], [nearX, nearY], {
        stroke: isTerrain ? "rgba(110, 98, 76, .5)" : m.ally ? "rgba(38, 88, 66, .5)" : "rgba(148, 56, 44, .5)",
        "stroke-width": 1.1, "stroke-dasharray": "2 2"
      }, labelLayer);
    }

    const bgFill = isTerrain ? "rgba(248, 243, 229, .92)" : m.ally ? "rgba(250, 247, 238, .94)" : "rgba(253, 246, 238, .94)";
    const bdStroke = isTerrain ? "rgba(142, 128, 98, .6)" : m.ally ? "rgba(38, 92, 68, .55)" : "rgba(154, 58, 46, .55)";
    const txtColor = isTerrain ? "#4d4536" : m.ally ? "#1b4433" : "#7e2a20";
    svgNode("rect", { x: lx, y: ly, width: bw, height: bh, rx: bh / 2, fill: bgFill, stroke: bdStroke, "stroke-width": 1 }, labelLayer);
    svgNode("text", { x: lx + titleW / 2, y: ly + bh * 0.72, "text-anchor": "middle", class: "vtt-label-text", fill: txtColor }, labelLayer, title);
    if (coverTag) {
      const txBox = lx + titleW - 1;
      const twBox = tagW + 1.5;
      svgNode("rect", { x: txBox, y: ly + 1.5, width: twBox, height: bh - 3, rx: (bh - 3) / 2, fill: "#1d3d31", stroke: "#d9b76a", "stroke-width": 0.75 }, labelLayer);
      svgNode("text", { x: txBox + twBox / 2, y: ly + bh * 0.72, "text-anchor": "middle", class: "cover-badge-text", fill: "#faf0d4" }, labelLayer, coverTag);
    }
  }

  // Expose clean hover hook for initiative strip chips
  highlightUnitOnMap = (slot) => {
    const u = slot ? unitMarks.find(item => item.slot === slot) : null;
    if (u) drawMeasurement(u);
    else restoreLockedMeasurement();
  };

  // Re-render locked target or scene object measurement if one is selected
  restoreLockedMeasurement();

  // Append overlays cleanly in z-order (real scene props sit below unit tokens so tokens are never hidden!)
  svg.append(overlay, propLayer, tokenLayer, guide, labelLayer, fxLayer);

  // Tasteful Cartographer HUD overlays: Top-left biome pill (when width allows clear spacing from top-right tools) + bottom-left compass & scale bar
  const hudLayer = svgNode("g", { "pointer-events": "none" }, svg);
  if (width >= 475) {
    const badgeText = biome.label + " · 5 尺/格";
    const badgeW = estimateLabelWidth(badgeText) + 4;
    svgNode("rect", { x: 10, y: 8, width: badgeW, height: 21, rx: 10.5, fill: "rgba(25, 42, 36, .76)", stroke: "rgba(220, 190, 128, .45)", "stroke-width": 1 }, hudLayer);
    svgNode("text", { x: 10 + badgeW / 2, y: 22, "text-anchor": "middle", class: "hud-svg-text", fill: "#f6e9c8" }, hudLayer, badgeText);
  }

  // Crisp bottom-left scale bar + subtle mini compass rose right beside it (leaving top-right clean for map tools!)
  const rulerY = height - 10;
  const rulerFeet = Math.max(5, Math.round(58 / scale / 5) * 5);
  const rulerPx = rulerFeet * scale;
  const crx = 22, cry = rulerY - 3;
  svgNode("circle", { cx: crx, cy: cry, r: 10.5, fill: "rgba(25, 42, 36, .74)", stroke: "rgba(220, 190, 128, .55)", "stroke-width": 1 }, hudLayer);
  svgNode("polygon", { points: `${crx},${cry - 7} ${crx + 2.5},${cry} ${crx},${cry - 1.5} ${crx - 2.5},${cry}`, fill: "#e6c57f" }, hudLayer);
  svgNode("polygon", { points: `${crx},${cry + 7} ${crx + 2},${cry} ${crx},${cry + 1.5} ${crx - 2},${cry}`, fill: "rgba(230, 197, 127, .38)" }, hudLayer);
  svgNode("rect", { x: 38, y: rulerY - 12, width: rulerPx + 36, height: 18, rx: 9, fill: "rgba(250, 245, 232, .85)", stroke: "rgba(156, 140, 106, .5)", "stroke-width": 1 }, hudLayer);
  line([46, rulerY - 3], [46 + rulerPx, rulerY - 3], { stroke: "#5c503a", "stroke-width": 1.6 }, hudLayer);
  line([46, rulerY - 6], [46, rulerY], { stroke: "#5c503a", "stroke-width": 1.4 }, hudLayer);
  line([46 + rulerPx, rulerY - 6], [46 + rulerPx, rulerY], { stroke: "#5c503a", "stroke-width": 1.4 }, hudLayer);
  svgNode("text", { x: 50 + rulerPx, y: rulerY + 0.5, class: "scale-text", fill: "#463e2e" }, hudLayer, rulerFeet + "尺");

  // AoE Spell Template interactive painter (exact 2D square grid + glowing geometry)
  paintPointer = (px, py) => {
    overlay.replaceChildren();
    for (const [, el] of pieces) el.classList.remove("in-template");
    if (!template.value || !hero) return;
    const h = xyz(hero);
    const pointer = screenToWorld([px, py]).map(n => 5 * Math.round(n / 5));
    const isSphere = template.value === "sphere";
    const isCone = template.value === "cone";
    const center = isSphere ? pointer : h;
    const r = isSphere ? 20 : template.value === "range" ? 30 : 15;
    const aim = [pointer[0] - h[0], pointer[1] - h[1]];
    const len = Math.hypot(aim[0], aim[1]) || 1;

    function includes(p) {
      const dx = p[0] - center[0], dy = p[1] - center[1], dz = (p[2] || 0) - (center[2] || 0);
      if (Math.hypot(dx, dy, dz) > r + 0.001) return false;
      if (!isCone) return true;
      const along = (dx * aim[0] + dy * aim[1]) / len;
      const perp = Math.abs(dx * aim[1] - dy * aim[0]) / len;
      return along > 0 && Math.hypot(perp, dz) <= along / 2;
    }

    // Highlight affected 5-ft cells
    for (let gx = Math.floor((center[0] - r) / 5) * 5; gx <= center[0] + r; gx += 5) {
      for (let gy = Math.floor((center[1] - r) / 5) * 5; gy <= center[1] + r; gy += 5) {
        if (includes([gx, gy, 0])) {
          const [sx, sy] = project([gx, gy]);
          svgNode("rect", { x: sx - cell / 2, y: sy - cell / 2, width: cell, height: cell, fill: "rgba(218, 152, 46, .28)", stroke: "rgba(196, 128, 28, .42)", "stroke-width": 1 }, overlay);
        }
      }
    }
    // Smooth glowing outer geometry
    const [cx, cy] = project(center);
    if (isCone) {
      const ux = aim[0] / len, uy = aim[1] / len;
      const px1 = center[0] + (ux * r - uy * (r / 2)), py1 = center[1] + (uy * r + ux * (r / 2));
      const px2 = center[0] + (ux * r + uy * (r / 2)), py2 = center[1] + (uy * r - ux * (r / 2));
      const [s1x, s1y] = project([px1, py1]), [s2x, s2y] = project([px2, py2]);
      svgNode("polygon", { points: `${cx},${cy} ${s1x},${s1y} ${s2x},${s2y}`, fill: "rgba(226, 158, 48, .18)", stroke: "#c47d1e", "stroke-width": 2 }, overlay);
    } else {
      svgNode("circle", { cx, cy, r: r * scale, fill: "rgba(226, 158, 48, .14)", stroke: "#c47d1e", "stroke-width": 2, "stroke-dasharray": isSphere ? null : "6 4" }, overlay);
    }
    for (const [m, el] of pieces) el.classList.toggle("in-template", !m.terrain && includes(xyz(m)));
  };

  battleMap.replaceChildren(svg);
  window.combatFX?.registerStage({
    encounterKey: tacticalKey,
    unitMarks: unitMarks.map(u => ({ ...u, xyz: xyz(u) })),
    tokenNodes,
    screenCoords,
    project,
    fxLayer
  });
}

function zoomMap(factor) {
  camera.zoom = Math.min(6, Math.max(0.4, camera.zoom * factor));
  drawBattleMap();
}

tacticalPanel.querySelector(".map-tools").addEventListener("click", event => {
  const btn = event.target.closest("[data-map]");
  if (!btn) return;
  switch (btn.dataset.map) {
    case "in": return zoomMap(1.25);
    case "out": return zoomMap(0.8);
    case "reset": resetCamera(); drawBattleMap(); return;
    case "labels": {
      showFullLabels = !showFullLabels;
      btn.setAttribute("aria-pressed", String(showFullLabels));
      btn.textContent = showFullLabels ? "🏷 全名" : "🏷 简标";
      drawBattleMap();
      return;
    }
    case "replay": {
      const msgs = (typeof game !== "undefined" && Array.isArray(game?.messages)) ? game.messages : [];
      const latestRoll = [...msgs].reverse().find(m => m.role === "assistant" && m.rolls?.length);
      if (latestRoll) {
        window.diceTray?.replayLast(latestRoll);
        window.combatFX?.replayLast(latestRoll);
      }
      return;
    }
    case "expand": setExpanded(!battleExpanded); return;
  }
});

template.addEventListener("change", drawBattleMap);

battleMap.addEventListener("wheel", e => {
  e.preventDefault();
  zoomMap(e.deltaY < 0 ? 1.15 : 1 / 1.15);
}, { passive: false });

battleMap.addEventListener("pointerdown", e => {
  if (e.button !== 0) return;
  drag = { x: e.clientX, y: e.clientY, id: e.pointerId, captured: false };
  dragMoved = false;
});

battleMap.addEventListener("pointermove", e => {
  if (drag) {
    const mx = e.clientX - drag.x, my = e.clientY - drag.y;
    if (!dragMoved && Math.hypot(mx, my) > 4) {
      dragMoved = true;
      drag.captured = true;
      try { battleMap.setPointerCapture(drag.id); } catch {}
    }
    if (dragMoved) {
      camera.dx += mx;
      camera.dy += my;
      drag.x = e.clientX;
      drag.y = e.clientY;
      drawBattleMap();
    }
    return;
  }
  const r = battleMap.getBoundingClientRect();
  paintPointer?.(e.clientX - r.left, e.clientY - r.top);
});

battleMap.addEventListener("pointerup", () => { drag = null; });
battleMap.addEventListener("pointercancel", () => { drag = null; });
battleMap.addEventListener("lostpointercapture", () => { drag = null; });
battleMap.addEventListener("click", () => {
  if (!dragMoved && (selectedSlot || selectedObjectId)) {
    clearSelection();
  }
});

battleMap.addEventListener("keydown", e => {
  const step = { ArrowLeft: [24, 0], ArrowRight: [-24, 0], ArrowUp: [0, 24], ArrowDown: [0, -24] }[e.key];
  if (step) { e.preventDefault(); camera.dx += step[0]; camera.dy += step[1]; drawBattleMap(); }
});

document.addEventListener("keydown", e => {
  if (e.key === "Escape" && battleExpanded) {
    e.preventDefault();
    setExpanded(false);
  }
});

function syncSelectedBadges() {
  for (const li of tacticalPanel.querySelectorAll("ol li")) {
    li.classList.toggle("selected", !!selectedSlot && li.dataset.slot === selectedSlot);
  }
}

function renderTactics(view, table) {
  tacticalPanel.hidden = !view.round;
  tacticalView = view.round ? view : null;
  if (!view.round) {
    tacticalKey = null;
    selectedSlot = null;
    selectedObjectId = null;
    if (battleExpanded) setExpanded(false);
    renderTargetPopover();
    syncLayoutState();
    return;
  }
  const key = "aidm.tactics." + table + "." + view.encounter;
  if (key !== tacticalKey) {
    tacticalKey = key;
    selectedSlot = null;
    selectedObjectId = null;
    resetCamera();
    try { tacticalDetails.open = sessionStorage.getItem(key) !== "folded"; } catch { tacticalDetails.open = true; }
  }
  const list = tacticalPanel.querySelector("ol");
  list.replaceChildren();
  let foePipCounter = 0;
  for (const u of view.units) {
    const badge = document.createElement("li");
    badge.className = u.ally ? "ally" : "foe";
    badge.dataset.slot = u.slot;
    if (u.slot === view.active_slot) badge.setAttribute("aria-current", "step");
    if (u.slot === selectedSlot) badge.classList.add("selected");
    if (u.out) badge.classList.add("out");
    const name = document.createElement("strong");
    if (!u.ally && !u.out) {
      const pip = document.createElement("span");
      pip.className = "foe-pip";
      pip.textContent = String(++foePipCounter);
      name.append(pip, document.createTextNode(u.name));
    } else {
      name.textContent = u.name;
    }
    badge.append(name);
    const labels = [u.ally ? "HP " + u.hp + "/" + u.max_hp + (u.temp_hp ? " +" + u.temp_hp : "") : u.wound];
    if (!u.ally && Number.isFinite(u.distance)) labels.push(distanceLabel(u));
    if (u.ally && u.out) labels.push(u.wound);
    if (u.height) labels.push("↑" + u.height + "尺");
    if (u.cover_label) labels.push("⛨ " + u.cover_label);
    if (u.readied) labels.push("⏳ 预备中");
    if (u.surprised) labels.push("受突袭");
    badge.append(document.createTextNode([...labels, ...u.conditions].join(" · ")));
    if (!u.out) {
      badge.style.cursor = "pointer";
      badge.addEventListener("pointerenter", () => highlightUnitOnMap?.(u.slot));
      badge.addEventListener("pointerleave", () => highlightUnitOnMap?.(null));
      badge.onclick = () => {
        selectedObjectId = null;
        selectedSlot = selectedSlot === u.slot ? null : u.slot;
        syncSelectedBadges();
        renderTargetPopover();
        drawBattleMap();
      };
    }
    list.append(badge);
  }
  const b = view.budget, budget = tacticalPanel.querySelector(".turn-budget");
  budget.hidden = !b;
  budget.textContent = b ? `动作 ${b.action} · 附赠 ${b.bonus} · 反应 ${b.reaction} · 移动 ${b.feet} 尺` + (b.free_interact ? " · 免费互动 1" : "") + (b.haste ? ` · 加速 ${b.haste}` : "") : "";
  renderTargetPopover();
  syncLayoutState();
  requestAnimationFrame(() => { fitBattleHeight(); drawBattleMap(); });
}

tacticalDetails.addEventListener("toggle", () => {
  if (tacticalKey) { try { sessionStorage.setItem(tacticalKey, tacticalDetails.open ? "open" : "folded"); } catch {} }
  if (!tacticalDetails.open && battleExpanded) setExpanded(false);
  syncLayoutState();
  requestAnimationFrame(() => { fitBattleHeight(); drawBattleMap(); });
});

window.addEventListener("resize", () => {
  fitBattleHeight();
  drawBattleMap();
});

new ResizeObserver(drawBattleMap).observe(battleMap);
