"use strict";

/* Advanced Tabletop Combat Choreography & Elemental VFX Engine
 * Modular primitives: radial particles, camera micro-shake, rotating arcane hexagrams,
 * 15-ft flame cones, fireball detonations, curved Bezier Magic Missile volleys,
 * crystalline frost beams, forked lightning, sonic shockwaves, tapered blade slashes,
 * true rotated feathered arrows, movement dust trails & kill/XP celebrations.
 */
(function () {
  let lastEncounterKey = null;
  let lastCoords = new Map();
  let lastUnits = new Map();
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

  function later(fn, ms) {
    const id = setTimeout(fn, ms);
    pendingTimers.push(id);
    return id;
  }

  function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }
  function easeOutQuad(t) { return 1 - (1 - t) * (1 - t); }

  function resolvePoint(unit, stage) {
    if (!unit || !stage) return null;
    const direct = stage.screenCoords?.get(unit.slot);
    if (direct) return direct;
    const world = lastCoords.get(unit.slot);
    return world && stage.project ? stage.project(world) : null;
  }

  /* ================= STAGE LIFECYCLE & SMOOTH MOVEMENT ================= */
  function registerStage(stage) {
    lastStage = stage;
    if (!stage || !stage.encounterKey) return;

    if (stage.encounterKey !== lastEncounterKey) {
      lastEncounterKey = stage.encounterKey;
      lastCoords = new Map();
      lastUnits = new Map();
      for (const u of stage.unitMarks) {
        lastCoords.set(u.slot, [...u.xyz]);
        lastUnits.set(u.slot, { slot: u.slot, name: u.name, ally: u.ally, role: u.role });
      }
      if (queuedTurnMsg) {
        const msg = queuedTurnMsg;
        queuedTurnMsg = null;
        runChoreography(msg, stage);
      }
      return;
    }

    const moves = [];
    for (const u of stage.unitMarks) {
      const prev = lastCoords.get(u.slot);
      if (prev) {
        const moved = Math.hypot(u.xyz[0] - prev[0], u.xyz[1] - prev[1], (u.xyz[2] || 0) - (prev[2] || 0));
        if (moved > 0.5) moves.push({ u, fromWorld: prev, toWorld: u.xyz });
      }
      lastCoords.set(u.slot, [...u.xyz]);
      lastUnits.set(u.slot, { slot: u.slot, name: u.name, ally: u.ally, role: u.role });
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
    const dx = from[0] - to[0], dy = from[1] - to[1];
    if (Math.hypot(dx, dy) < 3) return;

    const stroke = u.ally ? "#3e8a69" : "#b84b3c";
    const trail = svgEl("line", {
      x1: from[0], y1: from[1], x2: to[0], y2: to[1],
      stroke, "stroke-width": 2.4, "stroke-dasharray": "4 5", "stroke-linecap": "round", opacity: 0.72
    }, stage.fxLayer);
    const footDot = svgEl("circle", { cx: from[0], cy: from[1], r: 3.5, fill: stroke, opacity: 0.55 }, stage.fxLayer);
    spawnParticles(stage.fxLayer, from, { count: 6, colors: ["#d8c7a0", "#b8a378"], speed: 24, size: 2.3, durMs: 360 });

    const start = performance.now(), dur = 450;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const e = easeOutCubic(p);
      node.setAttribute("transform", `translate(${(dx * (1 - e)).toFixed(1)}, ${(dy * (1 - e)).toFixed(1)})`);
      if (p < 1) requestAnimationFrame(step);
      else {
        node.removeAttribute("transform");
        spawnParticles(stage.fxLayer, to, { count: 5, colors: ["#d8c7a0", "#b8a378"], speed: 20, size: 2.1, durMs: 320 });
        later(() => { trail.remove(); footDot.remove(); }, 620);
      }
    }
    requestAnimationFrame(step);
  }

  /* ================= CORE VISUAL PRIMITIVES ================= */
  function shakeStage(stage, amp = 3.5, durMs = 260) {
    const el = stage?.battleMap;
    if (!el || reducedMotion()) return;
    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / durMs);
      const decay = 1 - p;
      const sx = (Math.sin(p * Math.PI * 7) * amp * decay).toFixed(1);
      const sy = (Math.cos(p * Math.PI * 5) * amp * 0.65 * decay).toFixed(1);
      el.style.transform = p < 1 ? `translate(${sx}px, ${sy}px)` : "";
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function animateLunge(node, from, to) {
    if (!node) return;
    const ang = Math.atan2(to[1] - from[1], to[0] - from[0]);
    const lx = Math.cos(ang) * 14, ly = Math.sin(ang) * 14;
    const start = performance.now(), dur = 280;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const s = p < 0.42 ? easeOutQuad(p / 0.42) : 1 - (p - 0.42) / 0.58;
      node.setAttribute("transform", `translate(${(lx * s).toFixed(1)}, ${(ly * s).toFixed(1)})`);
      if (p < 1) requestAnimationFrame(step);
      else node.removeAttribute("transform");
    }
    requestAnimationFrame(step);
  }

  function animateShake(node, isMiss) {
    if (!node) return;
    const start = performance.now(), dur = isMiss ? 230 : 300;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const amp = isMiss ? 6 : 5.5 * (1 - p);
      const offset = isMiss ? Math.sin(p * Math.PI) * amp : Math.sin(p * Math.PI * 6) * amp;
      node.setAttribute("transform", `translate(${offset.toFixed(1)}, 0)`);
      if (p < 1) requestAnimationFrame(step);
      else node.removeAttribute("transform");
    }
    requestAnimationFrame(step);
  }

  function spawnFloatText(layer, pt, text, cls, rise = 30, dur = 1280) {
    if (!layer || !text || !pt) return;
    const g = svgEl("g", { class: "fx-float " + (cls || "") }, layer);
    const t = svgEl("text", { x: pt[0], y: pt[1] - 18, "text-anchor": "middle", class: "fx-float-text" }, g, text);
    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const yOff = easeOutCubic(p) * rise;
      const op = p < 0.7 ? 1 : 1 - (p - 0.7) / 0.3;
      t.setAttribute("y", (pt[1] - 18 - yOff).toFixed(1));
      g.setAttribute("opacity", Math.max(0, op).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  function spawnParticles(layer, pt, {
    count = 12, colors = ["#ffe28a", "#ff9442"], speed = 42, size = 2.6,
    durMs = 520, shape = "circle", driftY = 0, spreadStart = 0, spreadArc = Math.PI * 2
  } = {}) {
    if (!layer || !pt) return;
    const g = svgEl("g", {}, layer);
    const items = [];
    for (let i = 0; i < count; i++) {
      const ang = spreadStart + (spreadArc * (i + Math.random() * 0.7)) / count;
      const vel = speed * (0.45 + Math.random() * 0.75);
      const r = size * (0.65 + Math.random() * 0.65);
      const fill = colors[i % colors.length];
      let el;
      if (shape === "diamond") {
        el = svgEl("polygon", { points: `0,${-r * 1.4} ${r},0 0,${r * 1.4} ${-r},0`, fill }, g);
      } else {
        el = svgEl("circle", { cx: 0, cy: 0, r: r.toFixed(1), fill }, g);
      }
      items.push({ el, vx: Math.cos(ang) * vel, vy: Math.sin(ang) * vel, spin: (Math.random() - 0.5) * 260 });
    }
    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / durMs);
      const e = easeOutCubic(p);
      const op = Math.max(0, 1 - p * p);
      for (const it of items) {
        const x = pt[0] + it.vx * e;
        const y = pt[1] + it.vy * e + driftY * p;
        const sc = (1 - p * 0.45).toFixed(2);
        it.el.setAttribute("transform", `translate(${x.toFixed(1)}, ${y.toFixed(1)}) rotate(${(it.spin * p).toFixed(0)}) scale(${sc})`);
      }
      g.setAttribute("opacity", op.toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  function spawnShockwave(layer, pt, { color = "#e06c38", innerColor = "#fff3cc", maxR = 30, rings = 2, durMs = 460 } = {}) {
    if (!layer || !pt) return;
    for (let i = 0; i < rings; i++) {
      const delay = i * 75;
      later(() => {
        const c = i === 0 ? color : innerColor;
        const ring = svgEl("circle", {
          cx: pt[0], cy: pt[1], r: 4,
          fill: i === 0 ? color : "none", "fill-opacity": i === 0 ? 0.24 : 0,
          stroke: c, "stroke-width": i === 0 ? 2.8 : 1.7
        }, layer);
        const start = performance.now();
        function step(now) {
          const p = Math.min(1, (now - start) / durMs);
          const e = easeOutCubic(p);
          ring.setAttribute("r", (4 + (maxR * (1 - i * 0.18) - 4) * e).toFixed(1));
          ring.setAttribute("opacity", Math.max(0, 1 - p).toFixed(2));
          if (p < 1) requestAnimationFrame(step);
          else ring.remove();
        }
        requestAnimationFrame(step);
      }, delay);
    }
  }

  /* ================= SIGNATURE SPELL & WEAPON CHOREOGRAPHY ================= */

  // 1. Rotating Geometric Arcane Hexagram Sigil (Shield / Mage Armor / Cast Origin / Buff)
  function spawnArcaneSigil(layer, pt, { color = "#6bb9f0", accent = "#eef8ff", r = 26, durMs = 760, spinDeg = 90 } = {}) {
    if (!layer || !pt) return;
    const g = svgEl("g", { transform: `translate(${pt[0].toFixed(1)}, ${pt[1].toFixed(1)})` }, layer);
    const spin = svgEl("g", {}, g);
    svgEl("circle", { cx: 0, cy: 0, r, fill: color, "fill-opacity": 0.14, stroke: color, "stroke-width": 1.8 }, spin);
    svgEl("circle", { cx: 0, cy: 0, r: (r * 0.82).toFixed(1), fill: "none", stroke: accent, "stroke-width": 0.9, "stroke-dasharray": "4 3" }, spin);
    const hexPts = (offset) => [0, 1, 2].map(i => {
      const a = offset + (i * Math.PI * 2) / 3;
      return `${(Math.cos(a) * r * 0.84).toFixed(1)},${(Math.sin(a) * r * 0.84).toFixed(1)}`;
    }).join(" ");
    svgEl("polygon", { points: hexPts(-Math.PI / 2), fill: "none", stroke: accent, "stroke-width": 1.25, opacity: 0.85 }, spin);
    svgEl("polygon", { points: hexPts(Math.PI / 2), fill: "none", stroke: color, "stroke-width": 1.25, opacity: 0.85 }, spin);
    for (let i = 0; i < 6; i++) {
      const a = (i * Math.PI) / 3;
      svgEl("circle", { cx: (Math.cos(a) * r).toFixed(1), cy: (Math.sin(a) * r).toFixed(1), r: 1.8, fill: accent }, spin);
    }

    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / durMs);
      const sc = p < 0.2 ? 0.55 + 0.52 * easeOutCubic(p / 0.2) : 1.07 - 0.07 * p;
      const op = p < 0.68 ? 0.95 : 0.95 * (1 - (p - 0.68) / 0.32);
      spin.setAttribute("transform", `rotate(${(spinDeg * p).toFixed(1)}) scale(${sc.toFixed(2)})`);
      g.setAttribute("opacity", Math.max(0, op).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  // 2. 15-ft World-Scaled Flame Cone (Burning Hands / Dragon Breath)
  function spawnFlameCone(layer, from, to, stage, onImpact) {
    if (!layer || !from) return;
    window.tabletopFX?.play("fire");
    const aim = to && Math.hypot(to[0] - from[0], to[1] - from[1]) > 4
      ? Math.atan2(to[1] - from[1], to[0] - from[0])
      : 0;
    const len = Math.max(62, Math.min(165, 15 * (stage?.scale || 6)));
    const halfSpread = 0.46; // ~53 deg D&D 5e cone width = length

    const conePath = (dist, spread) => {
      const x1 = from[0] + Math.cos(aim - spread) * dist;
      const y1 = from[1] + Math.sin(aim - spread) * dist;
      const x2 = from[0] + Math.cos(aim + spread) * dist;
      const y2 = from[1] + Math.sin(aim + spread) * dist;
      const mx = from[0] + Math.cos(aim) * (dist * 1.14);
      const my = from[1] + Math.sin(aim) * (dist * 1.14);
      return `M ${from[0].toFixed(1)} ${from[1].toFixed(1)} L ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)} Z`;
    };

    const g = svgEl("g", {}, layer);
    const outer = svgEl("path", { d: conePath(10, halfSpread), fill: "rgba(218, 56, 22, .42)", stroke: "#ff7e29", "stroke-width": 2 }, g);
    const mid = svgEl("path", { d: conePath(8, halfSpread * 0.72), fill: "rgba(255, 148, 38, .55)" }, g);
    const core = svgEl("path", { d: conePath(6, halfSpread * 0.42), fill: "rgba(255, 240, 174, .75)" }, g);

    spawnParticles(layer, from, {
      count: 20, colors: ["#fff2b2", "#ffae34", "#eb4e20", "#c42e18"],
      speed: len * 0.95, size: 3.1, durMs: 620, shape: "diamond",
      spreadStart: aim - halfSpread * 0.95, spreadArc: halfSpread * 1.9
    });
    shakeStage(stage, 3.2, 260);
    later(() => onImpact?.(), 180);

    const start = performance.now(), dur = 640;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const reach = p < 0.35 ? easeOutCubic(p / 0.35) : 1;
      const op = p < 0.55 ? 1 : 1 - (p - 0.55) / 0.45;
      outer.setAttribute("d", conePath(len * reach, halfSpread));
      mid.setAttribute("d", conePath(len * 0.78 * reach, halfSpread * 0.72));
      core.setAttribute("d", conePath(len * 0.52 * reach, halfSpread * 0.42));
      g.setAttribute("opacity", Math.max(0, op).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  // 3. Fireball / Fire Bolt Comet + Multi-Ring Explosive Detonation + Lingering Scorch Glow
  function spawnFireball(layer, from, to, stage, { isAoE = false, onImpact } = {}) {
    if (!layer || !from || !to) return;
    window.tabletopFX?.play("fire");
    spawnArcaneSigil(layer, from, { color: "#ff9b36", accent: "#fff0b2", r: 16, durMs: 360, spinDeg: 60 });
    spawnCurvedBolt(layer, from, to, {
      color: "#fff0b2", tail: "#e84e1b", bend: 0, speedMs: 250, headR: isAoE ? 6.5 : 4.8,
      onArrive: () => {
        const blastR = isAoE ? Math.max(60, Math.min(155, 20 * (stage?.scale || 6))) : 28;
        if (isAoE) {
          // Lingering translucent scorch crater glow
          const scorch = svgEl("circle", { cx: to[0], cy: to[1], r: blastR * 0.72, fill: "rgba(92, 34, 14, .22)", stroke: "rgba(232, 92, 28, .35)", "stroke-width": 1.2 }, layer);
          const s0 = performance.now();
          (function fadeScorch(now) {
            const p = Math.min(1, (now - s0) / 1400);
            scorch.setAttribute("opacity", (1 - p).toFixed(2));
            if (p < 1) requestAnimationFrame(fadeScorch); else scorch.remove();
          })(s0);
        }
        spawnShockwave(layer, to, { color: "#eb5522", innerColor: "#ffe484", maxR: blastR, rings: isAoE ? 3 : 2, durMs: isAoE ? 580 : 420 });
        spawnParticles(layer, to, { count: isAoE ? 24 : 12, colors: ["#fff4bf", "#ffae38", "#e84a1c"], speed: isAoE ? blastR * 0.95 : 44, size: isAoE ? 3.4 : 2.6, durMs: 560, shape: "diamond" });
        shakeStage(stage, isAoE ? 5.2 : 2.5, isAoE ? 340 : 200);
        onImpact?.();
      }
    });
  }

  // 4. Curved Bezier Homing Bolt & 3-Dart Magic Missile Volley!
  function spawnCurvedBolt(layer, from, to, { color = "#f8dcff", tail = "#965ce0", bend = 26, speedMs = 260, headR = 4.2, onArrive } = {}) {
    const mx = (from[0] + to[0]) / 2, my = (from[1] + to[1]) / 2;
    const dx = to[0] - from[0], dy = to[1] - from[1];
    const len = Math.hypot(dx, dy) || 1;
    const cx = mx - (dy / len) * bend;
    const cy = my + (dx / len) * bend;
    const ptAt = (t) => {
      const mt = 1 - t;
      return [mt * mt * from[0] + 2 * mt * t * cx + t * t * to[0], mt * mt * from[1] + 2 * mt * t * cy + t * t * to[1]];
    };

    const glow = svgEl("path", { d: "", fill: "none", stroke: tail, "stroke-width": 6, "stroke-linecap": "round", opacity: 0.35 }, layer);
    const trail = svgEl("path", { d: "", fill: "none", stroke: color, "stroke-width": 2.4, "stroke-linecap": "round", opacity: 0.92 }, layer);
    const head = svgEl("circle", { cx: from[0], cy: from[1], r: headR, fill: "#ffffff", stroke: tail, "stroke-width": 1.6 }, layer);

    const start = performance.now();
    function step(now) {
      const p = Math.min(1, (now - start) / speedMs);
      const t0 = Math.max(0, p - 0.42);
      const segs = [];
      for (let i = 0; i <= 6; i++) {
        const [px, py] = ptAt(t0 + (p - t0) * (i / 6));
        segs.push(`${i === 0 ? "M" : "L"} ${px.toFixed(1)} ${py.toFixed(1)}`);
      }
      const d = segs.join(" ");
      glow.setAttribute("d", d);
      trail.setAttribute("d", d);
      const [hx, hy] = ptAt(p);
      head.setAttribute("cx", hx.toFixed(1));
      head.setAttribute("cy", hy.toFixed(1));
      if (p < 1) requestAnimationFrame(step);
      else {
        glow.remove(); trail.remove(); head.remove();
        onArrive?.();
      }
    }
    requestAnimationFrame(step);
  }

  function spawnMagicMissiles(layer, from, to, stage, { darts = 3, onImpact } = {}) {
    window.tabletopFX?.play("arcane");
    spawnArcaneSigil(layer, from, { color: "#a46cf0", accent: "#f6e0ff", r: 17, durMs: 420, spinDeg: 110 });
    const bends = darts === 1 ? [0] : darts === 2 ? [-28, 28] : [-34, 4, 34];
    bends.forEach((bend, idx) => {
      later(() => {
        spawnCurvedBolt(layer, from, to, {
          color: "#fae6ff", tail: "#995ee3", bend, speedMs: 250, headR: 4.1,
          onArrive: () => {
            spawnShockwave(layer, to, { color: "#a168eb", innerColor: "#fae6ff", maxR: 22, rings: 1, durMs: 320 });
            spawnParticles(layer, to, { count: 7, colors: ["#ffffff", "#e5b8ff", "#9b64e0"], speed: 34, size: 2.4, durMs: 380, shape: "diamond" });
            if (idx === bends.length - 1) {
              shakeStage(stage, 2.4, 200);
              onImpact?.();
            }
          }
        });
      }, idx * 90);
    });
  }

  // 5. Crystalline Frost Beam + Rotating 6-Point Ice Snowflake Shatter (Ray of Frost!)
  function spawnFrostBeam(layer, from, to, stage, onImpact) {
    if (!layer || !from || !to) return;
    window.tabletopFX?.play("frost");
    spawnArcaneSigil(layer, from, { color: "#58bee8", accent: "#e8faff", r: 15, durMs: 360, spinDeg: -75 });

    const pts = [from];
    const segs = 6;
    const nx = -(to[1] - from[1]), ny = to[0] - from[0];
    const len = Math.hypot(nx, ny) || 1;
    for (let i = 1; i < segs; i++) {
      const f = i / segs;
      const j = (i % 2 ? 1 : -1) * 5.5;
      pts.push([from[0] + (to[0] - from[0]) * f + (nx / len) * j, from[1] + (to[1] - from[1]) * f + (ny / len) * j]);
    }
    pts.push(to);
    const ptStr = pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const aura = svgEl("polyline", { points: ptStr, fill: "none", stroke: "#48b2e2", "stroke-width": 8.5, "stroke-linecap": "round", opacity: 0.36 }, layer);
    const beam = svgEl("polyline", { points: ptStr, fill: "none", stroke: "#b8f2ff", "stroke-width": 3.2, "stroke-linecap": "round", "stroke-linejoin": "round" }, layer);
    const core = svgEl("polyline", { points: ptStr, fill: "none", stroke: "#ffffff", "stroke-width": 1.3, "stroke-linecap": "round" }, layer);

    // Flying crystalline diamond shards along the beam midpoint
    const midPt = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];
    spawnParticles(layer, midPt, { count: 7, colors: ["#ffffff", "#a8ecff", "#52bae6"], speed: 26, size: 2.3, durMs: 420, shape: "diamond" });

    // Rotating 6-point ice crystal star bursting at target!
    spawnArcaneSigil(layer, to, { color: "#54bfe8", accent: "#e8fbff", r: 22, durMs: 520, spinDeg: 60 });
    spawnParticles(layer, to, { count: 14, colors: ["#ffffff", "#c4f4ff", "#4ab0e0"], speed: 40, size: 2.8, durMs: 500, shape: "diamond" });
    onImpact?.();

    const start = performance.now(), dur = 430;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const op = Math.max(0, 1 - p);
      aura.setAttribute("opacity", (0.36 * op).toFixed(2));
      beam.setAttribute("opacity", op.toFixed(2));
      core.setAttribute("opacity", op.toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else { aura.remove(); beam.remove(); core.remove(); }
    }
    requestAnimationFrame(step);
  }

  // 6. Forked Chain Lightning (Shocking Grasp / Lightning Bolt / Witch Bolt)
  function spawnLightning(layer, from, to, stage, onImpact) {
    if (!layer || !from || !to) return;
    window.tabletopFX?.play("lightning");
    const makeBolt = (a, b, jitter) => {
      const pts = [a];
      const nx = -(b[1] - a[1]), ny = b[0] - a[0];
      const len = Math.hypot(nx, ny) || 1;
      for (let i = 1; i < 6; i++) {
        const f = i / 6;
        const j = (Math.random() - 0.5) * 2 * jitter;
        pts.push([a[0] + (b[0] - a[0]) * f + (nx / len) * j, a[1] + (b[1] - a[1]) * f + (ny / len) * j]);
      }
      pts.push(b);
      return pts;
    };

    const mainPts = makeBolt(from, to, 12);
    const g = svgEl("g", {}, layer);
    const toStr = arr => arr.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    svgEl("polyline", { points: toStr(mainPts), fill: "none", stroke: "#4f8ef2", "stroke-width": 8, opacity: 0.34, "stroke-linecap": "round" }, g);
    svgEl("polyline", { points: toStr(mainPts), fill: "none", stroke: "#d6ecff", "stroke-width": 2.8, "stroke-linecap": "round", "stroke-linejoin": "round" }, g);
    // Two crackling forked side arcs branching off midpoints
    for (const idx of [2, 4]) {
      const br = mainPts[idx];
      const tip = [br[0] + (Math.random() - 0.5) * 34, br[1] + (Math.random() - 0.5) * 34];
      svgEl("polyline", { points: toStr(makeBolt(br, tip, 7)), fill: "none", stroke: "#9acaff", "stroke-width": 1.5, opacity: 0.85 }, g);
    }

    spawnParticles(layer, to, { count: 14, colors: ["#ffffff", "#b8dcff", "#5494f5"], speed: 48, size: 2.4, durMs: 440, shape: "diamond" });
    shakeStage(stage, 3.4, 240);
    onImpact?.();

    const start = performance.now(), dur = 400;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const flicker = p < 0.5 ? (Math.sin(p * 42) > -0.3 ? 1 : 0.35) : (1 - p) * 2;
      g.setAttribute("opacity", Math.max(0, flicker).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  // 7. Sonic Shockwave (Thunderwave / Shatter)
  function spawnThunderwave(layer, pt, stage, onImpact) {
    if (!layer || !pt) return;
    window.tabletopFX?.play("lightning");
    const r = Math.max(54, Math.min(130, 15 * (stage?.scale || 6)));
    spawnShockwave(layer, pt, { color: "#4c8be0", innerColor: "#dff0ff", maxR: r, rings: 3, durMs: 560 });
    spawnParticles(layer, pt, { count: 16, colors: ["#e8f4ff", "#8cc0ff", "#4c8be0"], speed: r * 0.85, size: 2.5, durMs: 500, shape: "diamond" });
    shakeStage(stage, 4.6, 320);
    onImpact?.();
  }

  // 8. Control / Sleep / Charm Stardust Blossom
  function spawnControlAura(layer, pt, label) {
    if (!layer || !pt) return;
    window.tabletopFX?.play("arcane");
    spawnArcaneSigil(layer, pt, { color: "#9e72d8", accent: "#f8e2ff", r: 30, durMs: 880, spinDeg: 72 });
    spawnParticles(layer, pt, { count: 16, colors: ["#f8e2ff", "#d8b4ff", "#f6d884"], speed: 34, size: 2.5, durMs: 820, driftY: -22, shape: "diamond" });
    if (label) spawnFloatText(layer, pt, label, "fx-control", 28, 1250);
  }

  // 9. Tapered Double-Edge Crescent Melee Blade Slash + Crit Starburst
  function spawnMeleeSlash(layer, from, to, crit, stage) {
    if (!layer || !to) return;
    window.tabletopFX?.play(crit ? "crit" : "slash");
    const ang = from ? Math.atan2(to[1] - from[1], to[0] - from[0]) : 0;
    const deg = (ang * 180) / Math.PI;
    const g = svgEl("g", { transform: `translate(${to[0].toFixed(1)}, ${to[1].toFixed(1)}) rotate(${deg.toFixed(1)})` }, layer);
    const scale = crit ? 1.32 : 1.0;
    const outer = crit ? "#f8c94e" : "#fff4d6";
    const edge = crit ? "#d94a2b" : "#d8bc82";
    // Crescent sword arc curving across target perpendicular to swing
    svgEl("path", {
      d: `M -8 -22 Q 16 0 -8 22 Q 6 0 -8 -22 Z`,
      fill: outer, stroke: edge, "stroke-width": 1.4, transform: `scale(${scale})`
    }, g);
    if (crit) {
      // Crossed secondary crit flare
      svgEl("path", {
        d: `M -16 -14 Q 10 -4 14 18 Q 2 2 -16 -14 Z`,
        fill: "#fff9de", opacity: 0.85
      }, g);
      shakeStage(stage, 4.5, 290);
    }
    spawnParticles(layer, to, {
      count: crit ? 18 : 9,
      colors: crit ? ["#fff8d2", "#f6c444", "#e0522b"] : ["#fff8e2", "#e8cf94", "#c95838"],
      speed: crit ? 52 : 34, size: crit ? 3.0 : 2.2, durMs: 420, shape: "diamond"
    });

    const start = performance.now(), dur = crit ? 420 : 320;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      g.setAttribute("opacity", Math.max(0, 1 - p * p).toFixed(2));
      if (p < 1) requestAnimationFrame(step);
      else g.remove();
    }
    requestAnimationFrame(step);
  }

  // 10. True Angle-Rotated Feathered Arrow / Bolt
  function spawnArrow(layer, from, to, onArrive) {
    if (!layer || !from || !to) return;
    window.tabletopFX?.play("arrow");
    const ang = Math.atan2(to[1] - from[1], to[0] - from[0]);
    const deg = (ang * 180) / Math.PI;

    const streak = svgEl("line", {
      x1: from[0], y1: from[1], x2: from[0], y2: from[1],
      stroke: "rgba(244, 220, 152, .6)", "stroke-width": 2, "stroke-linecap": "round"
    }, layer);
    const arrow = svgEl("g", {}, layer);
    // Shaft, steel broadhead, and dual fletchings
    svgEl("line", { x1: -11, y1: 0, x2: 7, y2: 0, stroke: "#6c4b22", "stroke-width": 2, "stroke-linecap": "round" }, arrow);
    svgEl("polygon", { points: "11,0 5,-3.2 6.5,0 5,3.2", fill: "#eef2f4", stroke: "#465258", "stroke-width": 0.7 }, arrow);
    svgEl("path", { d: "M -11 0 L -14 -3.2 L -8.5 -1.4 M -11 0 L -14 3.2 L -8.5 1.4", fill: "none", stroke: "#d95b42", "stroke-width": 1.3 }, arrow);

    const start = performance.now(), dur = 215;
    function step(now) {
      const p = Math.min(1, (now - start) / dur);
      const x = from[0] + (to[0] - from[0]) * p;
      const y = from[1] + (to[1] - from[1]) * p;
      const tx = from[0] + (to[0] - from[0]) * Math.max(0, p - 0.36);
      const ty = from[1] + (to[1] - from[1]) * Math.max(0, p - 0.36);
      arrow.setAttribute("transform", `translate(${x.toFixed(1)}, ${y.toFixed(1)}) rotate(${deg.toFixed(1)})`);
      streak.setAttribute("x1", tx.toFixed(1)); streak.setAttribute("y1", ty.toFixed(1));
      streak.setAttribute("x2", x.toFixed(1)); streak.setAttribute("y2", y.toFixed(1));
      if (p < 1) requestAnimationFrame(step);
      else {
        arrow.remove(); streak.remove();
        onArrive?.();
      }
    }
    requestAnimationFrame(step);
  }

  // 11. Kill Dissolution & Golden +EXP Celebration
  function spawnKillDissolve(layer, pt, stage) {
    if (!layer || !pt) return;
    window.tabletopFX?.play("kill");
    spawnShockwave(layer, pt, { color: "#a83224", innerColor: "#f3cb6c", maxR: 36, rings: 2, durMs: 560 });
    spawnParticles(layer, pt, { count: 16, colors: ["#f5d076", "#c44532", "#524a3e"], speed: 44, size: 2.8, durMs: 680, driftY: -18, shape: "diamond" });
    shakeStage(stage, 3.0, 220);
  }

  /* ================= SMART RECEIPT COALESCING PARSER ================= */
  function detectKind(line) {
    if (/燃烧之手|龙息|火锥/.test(line)) return "fire_cone";
    if (/火球术/.test(line)) return "fireball";
    if (/魔法飞弹/.test(line)) return "missiles";
    if (/雷鸣波|粉碎音波/.test(line)) return "thunderwave";
    if (/睡眠术|魅惑人类|定身|蛛网术|纠缠术|催眠|恐惧术/.test(line)) return "control";
    if (/治疗|恢复.*生命|疗伤|治愈真言|回气|圣疗|治疗药水/.test(line)) return "heal";
    if (/法师护甲|护盾术|闪避|回避|树肤术|镜像术|加速术|防护善恶|防护能量/.test(line)) return "shield";
    if (/火焰箭|灼热射线|火焰|炽焰|火盆|燃烧/.test(line)) return "fire";
    if (/冷冻射线|冷冻|寒冰|冰霜|冻寒/.test(line)) return "frost";
    if (/电爪|闪电|雷鸣/.test(line)) return "lightning";
    if (/魔能爆|曳光弹|繁彩球|巫术箭|力场/.test(line)) return "arcane";
    if (/短弓|长弓|轻弩|重弩|手弩|弩|投石|标枪|飞镖|投掷|射/.test(line)) return "arrow";
    return "melee";
  }

  function findUnitsInLine(line, units) {
    const names = [...units].sort((a, b) => b.name.length - a.name.length);
    const found = [];
    for (const u of names) {
      if (!u.name) continue;
      const idx = line.indexOf(u.name);
      if (idx !== -1) found.push({ idx, u });
    }
    found.sort((a, b) => a.idx - b.idx);
    return found.map(x => x.u);
  }

  function parseTurnEvents(rolls, liveUnits) {
    const unitMap = new Map();
    for (const u of lastUnits.values()) unitMap.set(u.slot, u);
    for (const u of liveUnits || []) unitMap.set(u.slot, u);
    const allUnits = [...unitMap.values()];
    const hero = allUnits.find(u => u.role === "hero") || allUnits[0];
    const firstFoe = (liveUnits || []).find(u => !u.ally && !u.out) || allUnits.find(u => !u.ally);

    const events = [];
    let pendingCast = null;

    for (const rawLine of rolls || []) {
      const line = String(rawLine || "");
      if (!line || /先攻|加入场景|轮到|回合结束|战斗结束/.test(line)) continue;

      // Level-up threshold celebration
      if (/已满足升至\s*\d+\s*级门槛/.test(line)) {
        events.push({ kind: "levelup", actor: hero, target: hero, label: "★ 可升级！", line });
        continue;
      }

      // Kill / XP reward receipt
      const xpMatch = line.match(/(?:击杀|制服|克服).{0,24}(?:各得|获得)\s*(\d+(?:\.\d+)?)\s*EXP/);
      if (xpMatch) {
        const mentioned = findUnitsInLine(line, allUnits);
        const fallen = mentioned.find(u => !u.ally) || null;
        events.push({ kind: "kill_xp", actor: hero, target: fallen || hero, num: Number(xpMatch[1]), hasFallen: !!fallen, line });
        continue;
      }
      if (/：死亡。/.test(line)) {
        const fallen = findUnitsInLine(line, allUnits)[0];
        if (fallen) events.push({ kind: "kill", actor: hero, target: fallen, line });
        continue;
      }

      // Pure healing receipt ("刘书瑜实际恢复 7 点生命值，当前 HP 8/8。")
      const healMatch = line.match(/实际恢复\s*(\d+)\s*点生命值/);
      if (healMatch) {
        const gained = Number(healMatch[1]);
        const recipients = findUnitsInLine(line, allUnits);
        const prev = events[events.length - 1];
        if (prev && prev.kind === "heal" && (prev.num == null || prev.numFromDice)) {
          prev.num = gained;
          prev.numFromDice = false;
          if (recipients[0]) prev.target = recipients[0];
        } else {
          const target = recipients[0] || hero;
          events.push({ kind: "heal", actor: target, target, num: gained, line });
        }
        continue;
      }

      // Shield spell blocking Magic Missile ("地精的护盾术挡下了 3 枚魔法飞弹。")
      if (/护盾术挡下了/.test(line)) {
        const mentioned = findUnitsInLine(line, allUnits);
        const target = mentioned[0] || firstFoe || hero;
        events.push({ kind: "shield", actor: target, target, spellName: "护盾格挡", line });
        continue;
      }

      // Pure spell cast announcement ("刘书瑜施放冷冻射线（戏法）。") — hold briefly to merge with its roll!
      const castMatch = line.match(/施放([^\s（(。，]+)/);
      if (castMatch && !/d20|d\d+|命中|未命中|伤害|受到/.test(line)) {
        const mentioned = findUnitsInLine(line, allUnits);
        const actor = mentioned[0] || hero;
        const kind = detectKind(line);
        const spellName = castMatch[1];
        // Self-buffs, AoE cones, fireballs, magic missiles, sleep/control, heals play directly!
        if (["shield", "heal", "fire_cone", "fireball", "missiles", "thunderwave", "control"].includes(kind)) {
          const autoTarget = !mentioned[1];
          const target = ["shield", "heal"].includes(kind) ? (mentioned[1] || actor) : (mentioned[1] || firstFoe || actor);
          const ev = { kind, actor, target, targetAuto: autoTarget, spellName, miss: false, crit: false, num: null, line };
          events.push(ev);
          pendingCast = ev;
        } else {
          pendingCast = { kind, actor, target: mentioned[1] || (actor?.ally ? firstFoe : hero), targetAuto: !mentioned[1], spellName, pendingOnly: true };
        }
        continue;
      }

      // Pure harm receipt ("刘书瑜 受到 5 点伤害，剩余 HP 3。") — merge into previous attack/spell event!
      const harmMatch = line.match(/受到\s*(\d+)\s*点伤害/);
      if (harmMatch) {
        const dmg = Number(harmMatch[1]);
        const victims = findUnitsInLine(line, allUnits);
        const victim = victims[0] || null;
        const prev = events[events.length - 1];
        const canMerge = prev && !prev.miss
          && (prev.num == null || prev.numFromDice)
          && !["kill", "kill_xp", "levelup", "shield", "heal"].includes(prev.kind)
          && (!victim || !prev.target || prev.targetAuto || victim.slot === prev.target.slot);
        if (canMerge) {
          prev.num = dmg;
          prev.numFromDice = false;
          if (victim) { prev.target = victim; prev.targetAuto = false; }
        } else {
          events.push({ kind: "damage", actor: hero, target: victim || firstFoe || hero, miss: false, crit: false, num: dmg, line });
        }
        continue;
      }

      // Pure weapon/spell damage roll ("短弓：1d6+2 [3] = 5") — tentatively store until harm confirms!
      const isDamageDiceOnly = /\d+d(?:4|6|8|10|12)\b/.test(line) && !/d20|攻击|命中|未命中|豁免/.test(line);
      if (isDamageDiceOnly) {
        const valM = line.match(/=\s*(\d+)/);
        const prev = events[events.length - 1];
        if (prev && !prev.miss && prev.num == null && valM) {
          prev.num = Number(valM[1]);
          prev.numFromDice = true;
          continue;
        }
      }

      // Attack / spell attack / save line
      const isAttackOrSpell = /d20|攻击|命中|未命中|落空|暴击|重击|豁免/.test(line);
      if (isAttackOrSpell) {
        const mentioned = findUnitsInLine(line, allUnits);
        const isSaveLine = /豁免/.test(line);
        const miss = /未命中|落空|失败|豁免成功/.test(line) && !/减半|攻击.*成功/.test(line);
        const crit = /暴击|重击|自然\s*20|\[20\]/.test(line);
        const dmgM = line.match(/(?:造成|受到)\s*(\d+)/);
        const num = dmgM ? Number(dmgM[1]) : null;
        let kind = detectKind(line);
        let actor = mentioned[0] || null;
        let target = mentioned[1] || null;

        if (pendingCast?.pendingOnly && (!actor || line.includes(pendingCast.spellName) || isSaveLine)) {
          kind = pendingCast.kind;
          if (isSaveLine) {
            target = mentioned[0] || pendingCast.target;
            actor = pendingCast.actor;
          } else {
            actor = actor || pendingCast.actor;
            target = target || pendingCast.target;
          }
          pendingCast = null;
        } else if (pendingCast && !pendingCast.pendingOnly && (line.includes(pendingCast.spellName) || isSaveLine)) {
          // Absorb AoE/save spell roll without duplicating the spell cast animation
          const affected = mentioned.find(u => u.slot !== pendingCast.actor?.slot);
          if (affected && pendingCast.targetAuto) {
            pendingCast.target = affected;
            pendingCast.targetAuto = false;
          }
          if (num != null) { pendingCast.num = num; pendingCast.numFromDice = false; }
          continue;
        } else {
          pendingCast = null;
        }

        actor = actor || hero;
        target = target || (actor?.ally ? firstFoe : hero);
        events.push({ kind, actor, target, miss, crit, num, line });
      }
    }

    // Flush standalone pending cast if no attack roll followed
    if (pendingCast?.pendingOnly) {
      events.push({ kind: pendingCast.kind, actor: pendingCast.actor, target: pendingCast.target, miss: false, crit: false, num: null, line: "" });
    }
    return events;
  }

  /* ================= EVENT PLAYBACK DISPATCHER ================= */
  function playEvent(ev, stage) {
    const layer = stage?.fxLayer;
    if (!layer) return;
    const aPt = resolvePoint(ev.actor, stage);
    const tPt = resolvePoint(ev.target || ev.actor, stage) || aPt;
    if (!aPt && !tPt) return;
    const aNode = ev.actor ? stage.tokenNodes.get(ev.actor.slot) : null;
    const tNode = ev.target ? stage.tokenNodes.get(ev.target.slot) : aNode;

    const finishImpact = (burstColor, maxR = 26) => {
      if (ev.miss) {
        animateShake(tNode, true);
        spawnFloatText(layer, tPt, "未命中", "fx-miss");
        return;
      }
      spawnShockwave(layer, tPt, { color: burstColor, innerColor: ev.crit ? "#fff5c4" : "#fff0d6", maxR: ev.crit ? maxR + 12 : maxR, rings: ev.crit ? 3 : 2 });
      animateShake(tNode, false);
      if (ev.crit) shakeStage(stage, 4.2, 260);
      const label = ev.num != null
        ? (ev.crit ? `★ 暴击 -${ev.num}` : `-${ev.num}`)
        : (ev.crit ? "★ 暴击!" : "命中!");
      spawnFloatText(layer, tPt, label, ev.crit ? "fx-crit" : "fx-dmg");
    };

    switch (ev.kind) {
      case "levelup":
        window.tabletopFX?.play("crit");
        spawnArcaneSigil(layer, aPt, { color: "#d6a438", accent: "#fff6cc", r: 34, durMs: 1100, spinDeg: 140 });
        spawnParticles(layer, aPt, { count: 22, colors: ["#fff6cc", "#f5ca5c", "#d6a438"], speed: 52, size: 3.1, durMs: 920, driftY: -24, shape: "diamond" });
        spawnFloatText(layer, aPt, ev.label || "★ 可升级！", "fx-levelup", 38, 1650);
        return;
      case "kill":
        spawnKillDissolve(layer, tPt, stage);
        return;
      case "kill_xp":
        if (ev.hasFallen) spawnKillDissolve(layer, tPt, stage);
        else window.tabletopFX?.play("kill");
        spawnFloatText(layer, aPt, `+${ev.num} EXP`, "fx-exp", 34, 1500);
        return;
      case "shield":
        window.tabletopFX?.play("shield");
        spawnArcaneSigil(layer, aPt, { color: "#5fa8e8", accent: "#e8f6ff", r: 28, durMs: 820, spinDeg: 100 });
        spawnParticles(layer, aPt, { count: 10, colors: ["#e8f6ff", "#88cbff"], speed: 28, size: 2.2, durMs: 600, driftY: -16, shape: "diamond" });
        spawnFloatText(layer, aPt, ev.spellName || "防护", "fx-buff");
        return;
      case "heal":
        window.tabletopFX?.play("heal");
        spawnArcaneSigil(layer, tPt, { color: "#3ca872", accent: "#d2ffe6", r: 26, durMs: 780, spinDeg: -80 });
        spawnParticles(layer, tPt, { count: 14, colors: ["#d2ffe6", "#7ae8a8", "#f6df8c"], speed: 30, size: 2.5, durMs: 700, driftY: -24, shape: "diamond" });
        spawnFloatText(layer, tPt, ev.num ? `+${ev.num} HP` : "治疗", "fx-heal");
        return;
      case "fire_cone":
        spawnFlameCone(layer, aPt, tPt, stage, () => {
          if (ev.num != null) finishImpact("#ee6524", 28);
          else spawnFloatText(layer, tPt, ev.spellName || "炽焰喷发", "fx-dmg");
        });
        return;
      case "fireball":
        spawnFireball(layer, aPt, tPt, stage, { isAoE: true, onImpact: () => finishImpact("#ee5520", 36) });
        return;
      case "fire":
        spawnFireball(layer, aPt, tPt, stage, { isAoE: false, onImpact: () => finishImpact("#ee6524", 26) });
        return;
      case "missiles":
        spawnMagicMissiles(layer, aPt, tPt, stage, { darts: 3, onImpact: () => finishImpact("#a66ef0", 26) });
        return;
      case "arcane":
        spawnMagicMissiles(layer, aPt, tPt, stage, { darts: 1, onImpact: () => finishImpact("#a66ef0", 24) });
        return;
      case "frost":
        spawnFrostBeam(layer, aPt, tPt, stage, () => finishImpact("#54bfe8", 28));
        return;
      case "lightning":
        spawnLightning(layer, aPt, tPt, stage, () => finishImpact("#5696f5", 30));
        return;
      case "thunderwave":
        spawnThunderwave(layer, aPt, stage, () => {
          if (ev.num != null) finishImpact("#5696f5", 30);
        });
        return;
      case "control":
        spawnControlAura(layer, tPt, ev.spellName || "法术生效");
        return;
      case "arrow":
        spawnArrow(layer, aPt, tPt, () => finishImpact("#c84a36", 22));
        return;
      case "damage":
        finishImpact("#c84a36", 24);
        return;
      default:
        animateLunge(aNode, aPt, tPt);
        later(() => {
          if (ev.miss) window.tabletopFX?.play("slash");
          else spawnMeleeSlash(layer, aPt, tPt, ev.crit, stage);
          finishImpact("#c84a36", 26);
        }, 115);
    }
  }

  function runChoreography(msg, stage) {
    const rollLines = msg?.rolls_raw?.length ? msg.rolls_raw : msg?.rolls;
    if (reducedMotion() || !rollLines?.length) return;
    clearPending();
    lastCombatMsg = msg;
    const stageVisible = !!(stage?.fxLayer && stage?.battleMap && stage.battleMap.offsetParent !== null);
    const events = parseTurnEvents(rollLines, stage?.unitMarks || []);
    if (!stageVisible) {
      // Combat just ended or map is folded: still play celebratory level-up / kill chimes!
      if (events.some(e => e.kind === "levelup")) window.tabletopFX?.play("crit");
      else if (events.some(e => e.kind === "kill_xp" || e.kind === "kill")) window.tabletopFX?.play("kill");
      return;
    }
    events.slice(0, 6).forEach((ev, idx) => {
      later(() => {
        if (lastStage) playEvent(ev, lastStage);
      }, 160 + idx * 460);
    });
  }

  function playTurn(msg, inCombat = true) {
    const rollLines = msg?.rolls_raw?.length ? msg.rolls_raw : msg?.rolls;
    if (!rollLines?.length) return;
    lastCombatMsg = msg;
    if (lastStage) runChoreography(msg, lastStage);
    else if (inCombat) queuedTurnMsg = msg;
    else {
      const txt = rollLines.join(" ");
      if (/已满足升至\s*\d+\s*级门槛/.test(txt)) window.tabletopFX?.play("crit");
      else if (/EXP/.test(txt)) window.tabletopFX?.play("kill");
    }
  }

  function replayLast(fallbackMsg) {
    const target = fallbackMsg || lastCombatMsg;
    if (target && lastStage) {
      runChoreography(target, lastStage);
      return true;
    }
    return false;
  }

  // Trigger a single named VFX primitive directly on the active stage (useful for QA preview)
  function previewEffect(kind) {
    if (!lastStage || !lastStage.unitMarks?.length) return false;
    const hero = lastStage.unitMarks.find(u => u.role === "hero") || lastStage.unitMarks[0];
    const foe = lastStage.unitMarks.find(u => !u.ally && !u.out) || hero;
    playEvent({ kind, actor: hero, target: foe, miss: false, crit: kind === "melee", num: kind === "heal" ? 6 : kind === "kill_xp" ? 50 : 9, hasFallen: true, spellName: "" }, lastStage);
    return true;
  }

  window.combatFX = { registerStage, playTurn, replayLast, previewEffect };
})();
