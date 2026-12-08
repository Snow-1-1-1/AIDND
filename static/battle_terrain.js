"use strict";

/* Pure Ground-Surface Tabletop Battle Mat Renderer (Map-Is-Truth: ZERO fake trees/boulders; all props come from real scene entities) */
(function () {
  function svgEl(tag, attrs, parent) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v != null) node.setAttribute(k, String(v));
    }
    if (parent) parent.append(node);
    return node;
  }

  function hashSeed(str) {
    let h = 2166136261 >>> 0;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function makeRng(seedStr) {
    let s = hashSeed(seedStr || "aidm-mat") || 1337;
    return () => {
      s ^= s << 13; s ^= s >>> 17; s ^= s << 5;
      return ((s >>> 0) % 100000) / 100000;
    };
  }

  function addTerrainDefs(defs, biome) {
    const grain = svgEl("filter", { id: "mat-grain", x: "0%", y: "0%", width: "100%", height: "100%" }, defs);
    svgEl("feTurbulence", { type: "fractalNoise", baseFrequency: biome.key === "dungeon" ? "0.045" : "0.032", numOctaves: 3, seed: 7, result: "noise" }, grain);
    svgEl("feColorMatrix", { type: "saturate", values: "0.18", in: "noise", result: "desat" }, grain);

    const torch = svgEl("radialGradient", { id: "torch-pool", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#f6c166", "stop-opacity": "0.28" }, torch);
    svgEl("stop", { offset: "55%", "stop-color": "#d88a36", "stop-opacity": "0.1" }, torch);
    svgEl("stop", { offset: "100%", "stop-color": "#d88a36", "stop-opacity": "0" }, torch);

    const sun = svgEl("radialGradient", { id: "sun-dapple", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#fff8dc", "stop-opacity": "0.22" }, sun);
    svgEl("stop", { offset: "100%", "stop-color": "#fff8dc", "stop-opacity": "0" }, sun);
  }

  function drawGrassBlade(parent, x, y, s) {
    svgEl("path", {
      d: `M ${x - s} ${y + s * 0.4} Q ${x - s * 0.4} ${y - s * 0.5} ${x - s * 0.2} ${y - s * 0.9} M ${x} ${y + s * 0.5} Q ${x + s * 0.1} ${y - s * 0.4} ${x + s * 0.3} ${y - s} M ${x + s * 0.6} ${y + s * 0.4} Q ${x + s * 0.8} ${y - s * 0.3} ${x + s} ${y - s * 0.6}`,
      fill: "none", stroke: "rgba(74, 98, 60, .34)", "stroke-width": 1, "stroke-linecap": "round"
    }, parent);
  }

  function drawWildsGround(layer, ctx) {
    const { width, height, minX, maxX, project, scale, rng } = ctx;
    // Soft mossy meadow ground wash (flat ground only — no fake trees or boulders!)
    for (let i = 0; i < 6; i++) {
      const px = width * (0.1 + rng() * 0.8);
      const py = height * (0.1 + rng() * 0.8);
      svgEl("ellipse", {
        cx: px, cy: py, rx: 48 + rng() * 64, ry: 26 + rng() * 38,
        fill: i % 2 ? "rgba(104, 126, 76, .12)" : "rgba(154, 138, 96, .1)",
        transform: `rotate(${Math.round(rng() * 50 - 25)} ${px} ${py})`
      }, layer);
    }

    // Layered earthen woodland trade road along Y = 0 with twin wheel ruts & verges
    const [rx0, ry0] = project([minX - 24, 0]);
    const [rx1, ry1] = project([maxX + 24, 0]);
    const band = Math.max(24, 13 * scale);
    const midX = (rx0 + rx1) / 2;
    const bend = band * 0.22;
    const roadD = `M ${rx0} ${ry0} Q ${midX} ${ry0 - bend} ${rx1} ${ry1}`;
    const rutTop = `M ${rx0} ${ry0 - band * 0.22} Q ${midX} ${ry0 - bend - band * 0.22} ${rx1} ${ry1 - band * 0.22}`;
    const rutBot = `M ${rx0} ${ry0 + band * 0.22} Q ${midX} ${ry0 - bend + band * 0.22} ${rx1} ${ry1 + band * 0.22}`;

    svgEl("path", { d: roadD, fill: "none", stroke: "rgba(126, 114, 78, .22)", "stroke-width": band + 10, "stroke-linecap": "round" }, layer);
    svgEl("path", { d: roadD, fill: "none", stroke: "#d4c39c", "stroke-width": band, "stroke-linecap": "round", opacity: 0.74 }, layer);
    svgEl("path", { d: roadD, fill: "none", stroke: "#e2d4b2", "stroke-width": band * 0.56, "stroke-linecap": "round", opacity: 0.62 }, layer);
    svgEl("path", { d: rutTop, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": 1.6, "stroke-dasharray": "14 7 5 6" }, layer);
    svgEl("path", { d: rutBot, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": 1.6, "stroke-dasharray": "11 8 6 5" }, layer);

    // Subtle ground pebbles & short grass blades (strictly ground texture)
    for (let i = 0; i < 22; i++) {
      const gx = 16 + rng() * Math.max(40, width - 32);
      const gy = 26 + rng() * Math.max(40, height - 52);
      if (Math.abs(gy - ry0) < band * 0.45) {
        svgEl("circle", { cx: gx, cy: gy, r: 0.9 + rng() * 1.4, fill: "rgba(116, 98, 68, .32)" }, layer);
      } else {
        drawGrassBlade(layer, gx, gy, 3 + rng() * 2.2);
      }
    }

    // Dappled clearing sunlight wash
    svgEl("circle", { cx: width * 0.34, cy: height * 0.48, r: Math.min(width, height) * 0.28, fill: "url(#sun-dapple)" }, layer);
    svgEl("circle", { cx: width * 0.68, cy: height * 0.52, r: Math.min(width, height) * 0.24, fill: "url(#sun-dapple)" }, layer);
  }

  function drawDungeonGround(layer, ctx) {
    const { width, height, cell, ox, oy, rng } = ctx;
    const step = Math.max(18, cell);
    const startX = ((ox % step) + step) % step - step;
    const startY = ((oy % step) + step) % step - step;
    for (let x = startX; x < width + step; x += step) {
      for (let y = startY; y < height + step; y += step) {
        const pick = rng();
        if (pick < 0.28) {
          svgEl("rect", {
            x: x + 1.5, y: y + 1.5, width: step - 3, height: step - 3, rx: 2,
            fill: pick < 0.12 ? "rgba(74, 68, 56, .12)" : "rgba(255, 250, 236, .14)"
          }, layer);
        }
        if (pick > 0.85) {
          svgEl("path", {
            d: `M ${x + step * 0.2} ${y + step * 0.3} L ${x + step * 0.5} ${y + step * 0.55} L ${x + step * 0.72} ${y + step * 0.42}`,
            fill: "none", stroke: "rgba(62, 56, 46, .26)", "stroke-width": 0.9
          }, layer);
        }
      }
    }
    for (const [lx, ly] of [[28, height * 0.28], [width - 28, height * 0.7]]) {
      svgEl("circle", { cx: lx, cy: ly, r: 74, fill: "url(#torch-pool)" }, layer);
    }
  }

  function drawTownGround(layer, ctx) {
    const { width, height, cell, ox, oy, rng } = ctx;
    const step = Math.max(16, cell);
    const startY = ((oy % step) + step) % step - step;
    for (let y = startY; y < height + step; y += step) {
      if (rng() < 0.35) {
        svgEl("rect", { x: 0, y, width, height: step, fill: "rgba(154, 122, 74, .06)" }, layer);
      }
      const jointX = 24 + rng() * Math.max(40, width - 48);
      svgEl("line", { x1: jointX, y1: y, x2: jointX, y2: y + step, stroke: "rgba(118, 92, 56, .2)", "stroke-width": 1 }, layer);
    }
    for (const [lx, ly] of [[width * 0.16, height * 0.24], [width * 0.84, height * 0.76]]) {
      svgEl("circle", { cx: lx, cy: ly, r: 76, fill: "url(#torch-pool)" }, layer);
    }
  }

  function drawFrame(svg, width, height) {
    const frame = svgEl("g", { "pointer-events": "none", opacity: 0.62 }, svg);
    svgEl("rect", { x: 4, y: 4, width: Math.max(0, width - 8), height: Math.max(0, height - 8), rx: 6, fill: "none", stroke: "rgba(128, 102, 58, .5)", "stroke-width": 1 }, frame);
    const c = 11;
    const corners = [
      `M 4 ${4 + c} L 4 4 L ${4 + c} 4`,
      `M ${width - 4 - c} 4 L ${width - 4} 4 L ${width - 4} ${4 + c}`,
      `M 4 ${height - 4 - c} L 4 ${height - 4} L ${4 + c} ${height - 4}`,
      `M ${width - 4 - c} ${height - 4} L ${width - 4} ${height - 4} L ${width - 4} ${height - 4 - c}`
    ];
    for (const d of corners) {
      svgEl("path", { d, fill: "none", stroke: "#b89048", "stroke-width": 1.8, "stroke-linecap": "round" }, frame);
    }
  }

  function draw({ svg, defs, biome, width, height, minX, maxX, cell, ox, oy, project, scale, seed }) {
    addTerrainDefs(defs, biome);
    const rng = makeRng(seed || biome.key);
    const layer = svgEl("g", { class: "terrain-art", "pointer-events": "none" }, svg);

    svgEl("rect", { width, height, fill: "url(#mat-bg)" }, layer);
    svgEl("rect", { width, height, filter: "url(#mat-grain)", opacity: biome.key === "dungeon" ? 0.16 : 0.11 }, layer);

    const ctx = { width, height, minX, maxX, cell, ox, oy, project, scale, rng };
    if (biome.key === "dungeon") drawDungeonGround(layer, ctx);
    else if (biome.key === "town") drawTownGround(layer, ctx);
    else drawWildsGround(layer, ctx);

    return { drawFrame: () => drawFrame(svg, width, height) };
  }

  window.battleTerrain = { draw };
})();
