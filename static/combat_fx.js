"use strict";

/* Battle Mat Combat Choreography: Smooth Movement Glides, Weapon Slashes, Arrows, Elemental Spells & Floating Numbers */
(function () {
  let lastEncounterKey = null;
  let lastCoords = new Map();
  let lastStage = null;
  let queuedTurnMsg = null;
  let lastCombatMsg = null;
  let pendingTimers = [];

  function svgEl(tag, attrs, parent, text) {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v != null) n.setAttribute(k, String(v));
    }
    if (text != null) n.textContent = text;
    if (parent) parent.append(n);
    return n;
  }

  function reducedMotion() {
    return !!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  }

  function clearPending() {
    for (const id of pendingTimers) clearTimeout(id);
    pendingTimers = [];
  }

  function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }

  function registerStage(stage) {
    lastStage = stage;
    if (!stage || !stage.encounterKey) return;

    if (stage.encounterKey !== lastEncounterKey) {
      lastEncounterKey = stage.encounterKey;
      lastCoords = new Map();
      for (const u of stage.unitMarks) lastCoords.set(u.slot, [...u.xyz]);
      if (queuedTurnMsg) {
        const msg = queuedTurnMsg;
        queuedTurnMsg = null;
        runChoreography(msg, stage);
      }
      return;
    }

    // Detect & smoothly animate unit movement deltas
    const moves = [];
    for (const u of stage.unitMarks) {
      const prev = lastCoords.get(u.slot);
      if (prev) {
        const moved = Math.hypot(u.xyz[0] - prev[0], u.xyz[1] - prev[1], (u.xyz[2] || 0) - (prev[2] || 0));
        if (moved > 0.5) moves.push({ u, fromWorld: prev, toWorld: u.xyz });
      }
      lastCoords.set(u.slot, [...u.xyz]);
    }
    if (moves.length && !reducedMotion()) {
      for (const m of moves) animateMove(m, stage);
    }

    if (queuedTurnMsg) {
      const msg = queuedTurnMsg;
      queuedTurnMsg = null;
      runChoreography(msg, stage);
    }
  }

  function animateMove({ u, fromWorld, toWorld }, stage) {
    const node = stage.tokenNodes.get(u.slot);
    if (!node || !stage.fxLayer) return;
    const from = stage.project(fromWorld);
    const to = stage.project(toWorld);
    const dx = from[0] - to[0];
    const dy = from[1] - to[1];
    if (Math.hypot(dx, dy) < 3) return;

    // Fading step trail behind moving token
    const trail = svgEl("line", {
      x1: from[0], y1: from[1], x2: to[0], y2: to[1],
      stroke: u.ally ? "#4b9172" : "#b85042",
      "stroke-width": 2.4, "stroke-dasharray": "4 5", "stroke-linecap": "round", opacity: 0.72
    }, stage.fxLayer);
    const footDot = svgEl("circle", { cx: from[0], cy: from[1], r: 3.5, fill: u.ally ? "#4b9172" : "#b85042", opacity: 0.5 }, stage.fxLayer);

    const start = performance.now();
    const dur = 440;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const e = easeOutCubic(p);
      node.setAttribute("transform", `translate(${(dx * (1 - e)).toFixed(1)}, ${(dy * (1 - e)).toFixed(1)})`);
      if (p < 1) requestAnimationFrame(step);
      else {
        node.removeAttribute("transform");
        setTimeout(() => { trail.remove(); footDot.remove(); }, 550);
      }
    }
    requestAnimationFrame(step);
  }

  function animateLunge(node, from, to) {
    if (!node) return;
    const ang = Math.atan2(to[1] - from[1], to[0] - from[0]);
    const lx = Math.cos(ang) * 11, ly = Math.sin(ang) * 11;
    const start = performance.now();
    const dur = 260;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const s = p < 0.45 ? p / 0.45 : 1 - (p - 0.45) / 0.55;
      node.setAttribute("transform", `translate(${(lx * s).toFixed(1)}, ${(ly * s).toFixed(1)})`);
      if (p < 1) requestAnimationFrame(step);
      else node.removeAttribute("transform");
    }
    requestAnimationFrame(step);
  }

  function animateShake(node, isMiss) {
    if (!node) return;
    const start = performance.now();
    const dur = isMiss ? 220 : 280;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const amp = isMiss ? 5 : 4.5 * (1 - p);
      const offset = isMiss ? Math.sin(p * Math.PI) * amp : Math.sin(p * Math.PI * 5) * amp;
      node.setAttribute("transform", `translate(${offset.toFixed(1)}, 0)`);
      if (p < 1) requestAnimationFrame(step);
      else node.removeAttribute("transform");
    }
    requestAnimationFrame(step);
  }

  function spawnFloatText(layer, pt, text, cls) {
    if (!layer || !text) return;
    const g = svgEl("g", { class: "fx-float " + (cls || "") }, layer);
    const t = svgEl("text", { x: pt[0], y: pt[1] - 18, "text-anchor": "middle", class: "fx-float-text" }, g, text);
    const start = performance.now();
    const dur = 1150;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const yOff = easeOutCubic(p) * 28;
      const op = p < 0.72 ? 1 : 1 - (p - 0.72) / 0.28;
      t.setAttribute("y", (pt[1] - 18 - yOff).toFixed(1));
      g.setAttribute("opacity", Math.max(0, op).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  function spawnBurst(layer, pt, color, maxR, strokeW = 2.5) {
    const ring = svgEl("circle", { cx: pt[0], cy: pt[1], r: 4, fill: color, "fill-opacity": 0.28, stroke: color, "stroke-width": strokeW }, layer);
    const start = performance.now();
    const dur = 420;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const e = easeOutCubic(p);
      ring.setAttribute("r", (4 + (maxR - 4) * e).toFixed(1));
      ring.setAttribute("opacity", (1 - p).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else ring.remove();
    }
    requestAnimationFrame(step);
  }

  function spawnSlash(layer, pt, color = "#fff4d2") {
    const path = svgEl("path", {
      d: `M ${pt[0] - 16} ${pt[1] - 12} Q ${pt[0] + 4} ${pt[1] - 16} ${pt[0] + 17} ${pt[1] + 13}`,
      fill: "none", stroke: color, "stroke-width": 3.4, "stroke-linecap": "round"
    }, layer);
    const start = performance.now();
    const dur = 320;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      path.setAttribute("opacity", (1 - p).toFixed(2));
      path.setAttribute("stroke-width", (3.8 * (1 - p * 0.6)).toFixed(1));
      if (p < 1) requestAnimationFrame(step);
      else path.remove();
    }
    requestAnimationFrame(step);
  }

  function spawnProjectile(layer, from, to, { color, tail, speedMs = 260, jagged = false, onArrive }) {
    if (jagged) {
      // Jagged lightning / frost beam spanning from -> to
      const pts = [from];
      const segs = 5;
      const nx = -(to[1] - from[1]), ny = to[0] - from[0];
      const len = Math.hypot(nx, ny) || 1;
      for (let i = 1; i < segs; i++) {
        const f = i / segs;
        const j = (i % 2 ? 1 : -1) * 7;
        pts.push([from[0] + (to[0] - from[0]) * f + (nx / len) * j, from[1] + (to[1] - from[1]) * f + (ny / len) * j]);
      }
      pts.push(to);
      const poly = svgEl("polyline", {
        points: pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" "),
        fill: "none", stroke: color, "stroke-width": 2.8, "stroke-linecap": "round", "stroke-linejoin": "round"
      }, layer);
      const glow = svgEl("polyline", {
        points: pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" "),
        fill: "none", stroke: tail || color, "stroke-width": 6, opacity: 0.35
      }, layer);
      onArrive?.();
      const start = performance.now();
      function step(now) {
        const p = Math.min(1, (now - start) / 380);
        poly.setAttribute("opacity", (1 - p).toFixed(2));
        glow.setAttribute("opacity", (0.35 * (1 - p)).toFixed(2));
        if (p < 1) requestAnimationFrame(step);
        else { poly.remove(); glow.remove(); }
      }
      requestAnimationFrame(step);
      return;
    }

    const trail = svgEl("line", {
      x1: from[0], y1: from[1], x2: from[0], y2: from[1],
      stroke: tail || color, "stroke-width": 3, "stroke-linecap": "round", opacity: 0.75
    }, layer);
    const head = svgEl("circle", { cx: from[0], cy: from[1], r: 4.5, fill: color, stroke: "#fff", "stroke-width": 1.1 }, layer);
    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / speedMs);
      const cx = from[0] + (to[0] - from[0]) * p;
      const cy = from[1] + (to[1] - from[1]) * p;
      const tx = from[0] + (to[0] - from[0]) * Math.max(0, p - 0.35);
      const ty = from[1] + (to[1] - from[1]) * Math.max(0, p - 0.35);
      head.setAttribute("cx", cx.toFixed(1));
      head.setAttribute("cy", cy.toFixed(1));
      trail.setAttribute("x1", tx.toFixed(1));
      trail.setAttribute("y1", ty.toFixed(1));
      trail.setAttribute("x2", cx.toFixed(1));
      trail.setAttribute("y2", cy.toFixed(1));
      if (p < 1) requestAnimationFrame(step);
      else {
        head.remove();
        trail.remove();
        onArrive?.();
      }
    }
    requestAnimationFrame(step);
  }

  function classifyEvent(line, units) {
    const names = [...units].sort((a, b) => b.name.length - a.name.length);
    const found = [];
    for (const u of names) {
      const idx = line.indexOf(u.name);
      if (idx !== -1) found.push({ idx, u });
    }
    found.sort((a, b) => a.idx - b.idx);
    const hero = units.find(u => u.role === "hero") || units[0];
    const firstFoe = units.find(u => !u.ally && !u.out);

    let actor = found[0]?.u || hero;
    let target = found[1]?.u || (actor?.ally ? firstFoe : hero);
    const isSelfSpell = /法师护甲|护盾术|闪避|回避|树肤术|镜像术|加速术|回气/.test(line);
    const isHeal = /治疗|恢复.*生命|疗伤|治愈真言|回气|圣疗|治疗药水/.test(line);
    const isFire = /火焰箭|火球|燃烧之手|灼热射线|火焰|炽焰|火盆/.test(line);
    const isFrost = /冷冻射线|冷冻|寒冰|冰霜|冻寒/.test(line);
    const isLightning = /电爪|闪电|雷鸣/.test(line);
    const isArcane = /魔法飞弹|魔能爆|曳光弹|繁彩球|巫术箭|力场/.test(line);
    const isRanged = /短弓|长弓|弩|投石|标枪|飞镖|投掷|射/.test(line);
    const isAttack = /攻击|命中|未命中|落空|暴击|重击/.test(line) || isFire || isFrost || isLightning || isArcane;
    const isDamageOnly = /伤害|扣除|失去.*HP|受到\s*\d+\s*点/.test(line) && !/攻击|未命中/.test(line);

    if (isSelfSpell) target = actor;
    const miss = /未命中|落空|豁免成功/.test(line) && !/减半/.test(line);
    const crit = /暴击|重击|自然\s*20|\[20\]/.test(line);
    const dmgMatch = line.match(/(?:受到|造成|伤害[：:=]?\s*(?:[^=]*=\s*)?)(\d+)/) || line.match(/=\s*(\d+)/);
    const num = dmgMatch ? Number(dmgMatch[1]) : null;

    if (!isAttack && !isSelfSpell && !isHeal && !isDamageOnly) return null;

    let kind = "melee";
    if (isHeal) kind = "heal";
    else if (isSelfSpell) kind = "shield";
    else if (isFire) kind = "fire";
    else if (isFrost) kind = "frost";
    else if (isLightning) kind = "lightning";
    else if (isArcane) kind = "arcane";
    else if (isRanged) kind = "arrow";
    else if (isDamageOnly) kind = "damage";

    return { kind, actor, target, miss, crit, num, line };
  }

  function playEvent(ev, stage) {
    const layer = stage.fxLayer;
    if (!layer || !ev.actor) return;
    const aPt = stage.screenCoords.get(ev.actor.slot);
    const tPt = ev.target ? stage.screenCoords.get(ev.target.slot) : aPt;
    if (!aPt || !tPt) return;
    const aNode = stage.tokenNodes.get(ev.actor.slot);
    const tNode = ev.target ? stage.tokenNodes.get(ev.target.slot) : aNode;

    const finishImpact = (burstColor) => {
      if (ev.miss) {
        animateShake(tNode, true);
        spawnFloatText(layer, tPt, "未命中", "fx-miss");
        return;
      }
      spawnBurst(layer, tPt, burstColor, ev.crit ? 34 : 24, ev.crit ? 3.2 : 2.2);
      animateShake(tNode, false);
      const label = ev.num != null
        ? (ev.crit ? `★ 暴击 -${ev.num}` : `-${ev.num}`)
        : (ev.crit ? "★ 暴击!" : "命中!");
      spawnFloatText(layer, tPt, label, ev.crit ? "fx-crit" : "fx-dmg");
    };

    if (ev.kind === "shield") {
      spawnBurst(layer, aPt, "#5fa4e6", 28, 2.6);
      spawnFloatText(layer, aPt, "⛨ 防护", "fx-buff");
    } else if (ev.kind === "heal") {
      spawnBurst(layer, tPt, "#3fa672", 28, 2.6);
      spawnFloatText(layer, tPt, ev.num ? `+${ev.num} HP` : "✦ 治疗", "fx-heal");
    } else if (ev.kind === "fire") {
      spawnProjectile(layer, aPt, tPt, { color: "#ffae38", tail: "#e04c1e", speedMs: 250, onArrive: () => finishImpact("#ee6524") });
    } else if (ev.kind === "frost") {
      spawnProjectile(layer, aPt, tPt, { color: "#b6f0ff", tail: "#4ab0e0", speedMs: 240, jagged: true, onArrive: () => finishImpact("#54bfe8") });
    } else if (ev.kind === "lightning") {
      spawnProjectile(layer, aPt, tPt, { color: "#e4f4ff", tail: "#5696f5", jagged: true, onArrive: () => finishImpact("#5696f5") });
    } else if (ev.kind === "arcane") {
      spawnProjectile(layer, aPt, tPt, { color: "#f6d6ff", tail: "#9b64e0", speedMs: 230, onArrive: () => finishImpact("#a96ef0") });
    } else if (ev.kind === "arrow") {
      spawnProjectile(layer, aPt, tPt, { color: "#f2d28b", tail: "#9c7232", speedMs: 210, onArrive: () => finishImpact("#c84a36") });
    } else if (ev.kind === "damage") {
      finishImpact("#c84a36");
    } else {
      animateLunge(aNode, aPt, tPt);
      setTimeout(() => {
        if (!ev.miss) spawnSlash(layer, tPt, ev.crit ? "#f8d468" : "#fff5dc");
        finishImpact("#c84a36");
      }, 110);
    }
  }

  function runChoreography(msg, stage) {
    if (reducedMotion() || !msg?.rolls?.length || !stage?.unitMarks?.length) return;
    clearPending();
    lastCombatMsg = msg;

    const raw = [];
    for (const line of msg.rolls) {
      const ev = classifyEvent(line, stage.unitMarks);
      if (ev) raw.push(ev);
    }
    // Merge an attack hit line with its immediately following damage-only line so floating number shows `-7` cleanly!
    const events = [];
    for (let i = 0; i < raw.length; i++) {
      const cur = raw[i];
      const next = raw[i + 1];
      if (cur.kind !== "damage" && !cur.miss && next && next.kind === "damage") {
        cur.num = next.num;
        events.push(cur);
        i++;
      } else {
        events.push(cur);
      }
    }
    events.slice(0, 5).forEach((ev, idx) => {
      const tid = setTimeout(() => {
        if (lastStage) playEvent(ev, lastStage);
      }, 180 + idx * 420);
      pendingTimers.push(tid);
    });
  }

  function playTurn(msg) {
    if (!msg?.rolls?.length) return;
    lastCombatMsg = msg;
    if (lastStage) runChoreography(msg, lastStage);
    else queuedTurnMsg = msg;
  }

  function replayLast(fallbackMsg) {
    const target = fallbackMsg || lastCombatMsg;
    if (target && lastStage) {
      runChoreography(target, lastStage);
      return true;
    }
    return false;
  }

  window.combatFX = { registerStage, playTurn, replayLast };
})();
