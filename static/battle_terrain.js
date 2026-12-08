"use strict";

/* Procedural Collector's Hand-Painted 2D Tabletop Battle Mat Renderer (seeded & zero-flicker) */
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
    // Organic subtle parchment / stone paper grain filter
    const grain = svgEl("filter", { id: "mat-grain", x: "0%", y: "0%", width: "100%", height: "100%" }, defs);
    svgEl("feTurbulence", { type: "fractalNoise", baseFrequency: biome.key === "dungeon" ? "0.045" : "0.032", numOctaves: 3, seed: 7, result: "noise" }, grain);
    svgEl("feColorMatrix", { type: "saturate", values: "0.18", in: "noise", result: "desat" }, grain);
    svgEl("feComponentTransfer", { in: "desat", result: "soft" }, grain);

    // Subtle soft drop shadow for canopy trees & boulders
    const sh = svgEl("filter", { id: "prop-shadow", x: "-30%", y: "-30%", width: "160%", height: "160%" }, defs);
    svgEl("feDropShadow", { dx: 2, dy: 3, stdDeviation: 2.2, "flood-color": "#111a14", "flood-opacity": "0.28" }, sh);

    // Warm radial torch/lantern pool gradient for dungeons & towns
    const torch = svgEl("radialGradient", { id: "torch-pool", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#f6c166", "stop-opacity": "0.34" }, torch);
    svgEl("stop", { offset: "55%", "stop-color": "#d88a36", "stop-opacity": "0.12" }, torch);
    svgEl("stop", { offset: "100%", "stop-color": "#d88a36", "stop-opacity": "0" }, torch);

    // Sunlit dappled clearing glow for wilds
    const sun = svgEl("radialGradient", { id: "sun-dapple", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#fff8dc", "stop-opacity": "0.26" }, sun);
    svgEl("stop", { offset: "100%", "stop-color": "#fff8dc", "stop-opacity": "0" }, sun);
  }

  function drawCanopyCluster(parent, cx, cy, r, rng) {
    // Ground shadow
    svgEl("ellipse", { cx: cx + r * 0.22, cy: cy + r * 0.34, rx: r * 1.05, ry: r * 0.72, fill: "rgba(18, 30, 20, .2)" }, parent);
    const tones = ["#355238", "#436444", "#557952", "#698c5e"];
    const lobes = 4 + Math.floor(rng() * 3);
    for (let i = 0; i < lobes; i++) {
      const ang = (Math.PI * 2 * i) / lobes + rng() * 0.45;
      const dist = r * (0.28 + rng() * 0.32);
      const lr = r * (0.48 + rng() * 0.28);
      const lx = cx + Math.cos(ang) * dist;
      const ly = cy + Math.sin(ang) * dist;
      svgEl("circle", {
        cx: lx, cy: ly, r: lr,
        fill: tones[i % tones.length],
        stroke: "rgba(28, 44, 28, .45)", "stroke-width": 1, opacity: 0.92
      }, parent);
    }
    // Sunlit highlight crown
    svgEl("circle", { cx: cx - r * 0.16, cy: cy - r * 0.18, r: r * 0.42, fill: "#7fa06a", opacity: 0.55 }, parent);
    svgEl("circle", { cx: cx - r * 0.22, cy: cy - r * 0.22, r: r * 0.2, fill: "#a4bf84", opacity: 0.45 }, parent);
  }

  function drawGrassTuft(parent, x, y, s) {
    svgEl("path", {
      d: `M ${x - s} ${y + s * 0.5} Q ${x - s * 0.4} ${y - s * 0.6} ${x - s * 0.2} ${y - s} M ${x} ${y + s * 0.6} Q ${x + s * 0.1} ${y - s * 0.4} ${x + s * 0.3} ${y - s * 1.1} M ${x + s * 0.7} ${y + s * 0.5} Q ${x + s * 0.9} ${y - s * 0.4} ${x + s * 1.2} ${y - s * 0.7}`,
      fill: "none", stroke: "rgba(74, 98, 60, .42)", "stroke-width": 1.1, "stroke-linecap": "round"
    }, parent);
  }

  function drawBoulder(parent, x, y, r, rng) {
    const pts = [];
    for (let i = 0; i < 6; i++) {
      const a = (Math.PI * 2 * i) / 6 + rng() * 0.3;
      const rad = r * (0.72 + rng() * 0.35);
      pts.push(`${(x + Math.cos(a) * rad).toFixed(1)},${(y + Math.sin(a) * rad).toFixed(1)}`);
    }
    svgEl("ellipse", { cx: x + 2, cy: y + r * 0.4, rx: r * 0.9, ry: r * 0.5, fill: "rgba(24, 30, 24, .18)" }, parent);
    svgEl("polygon", { points: pts.join(" "), fill: "#9e9888", stroke: "#5c5649", "stroke-width": 1.1 }, parent);
    svgEl("polygon", { points: pts.slice(0, 3).join(" "), fill: "rgba(238, 232, 214, .32)" }, parent);
  }

  function drawWildsTerrain(layer, ctx) {
    const { width, height, minX, maxX, project, scale, rng } = ctx;
    // Soft mossy earth contour patches
    for (let i = 0; i < 6; i++) {
      const px = width * (0.1 + rng() * 0.8);
      const py = height * (0.1 + rng() * 0.8);
      svgEl("ellipse", {
        cx: px, cy: py, rx: 45 + rng() * 65, ry: 24 + rng() * 38,
        fill: i % 2 ? "rgba(104, 126, 76, .13)" : "rgba(154, 138, 96, .11)",
        transform: `rotate(${Math.round(rng() * 50 - 25)} ${px} ${py})`
      }, layer);
    }

    // Layered earthen woodland trade road with shoulder verge, wheel ruts & pebbles
    const [rx0, ry0] = project([minX - 24, 0]);
    const [rx1, ry1] = project([maxX + 24, 0]);
    const band = Math.max(24, 13 * scale);
    const midX = (rx0 + rx1) / 2;
    const bend = band * 0.26;
    const roadD = `M ${rx0} ${ry0} Q ${midX} ${ry0 - bend} ${rx1} ${ry1}`;
    const rutTop = `M ${rx0} ${ry0 - band * 0.22} Q ${midX} ${ry0 - bend - band * 0.22} ${rx1} ${ry1 - band * 0.22}`;
    const rutBot = `M ${rx0} ${ry0 + band * 0.22} Q ${midX} ${ry0 - bend + band * 0.22} ${rx1} ${ry1 + band * 0.22}`;

    svgEl("path", { d: roadD, fill: "none", stroke: "rgba(126, 114, 78, .22)", "stroke-width": band + 10, "stroke-linecap": "round" }, layer);
    svgEl("path", { d: roadD, fill: "none", stroke: "#d4c39c", "stroke-width": band, "stroke-linecap": "round", opacity: 0.72 }, layer);
    svgEl("path", { d: roadD, fill: "none", stroke: "#e2d4b2", "stroke-width": band * 0.56, "stroke-linecap": "round", opacity: 0.6 }, layer);
    svgEl("path", { d: rutTop, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": 1.6, "stroke-dasharray": "14 7 5 6" }, layer);
    svgEl("path", { d: rutBot, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": 1.6, "stroke-dasharray": "11 8 6 5" }, layer);

    // Scattered road pebbles & verge grass tufts
    for (let i = 0; i < 18; i++) {
      const gx = 16 + rng() * Math.max(40, width - 32);
      const gy = 26 + rng() * Math.max(40, height - 52);
      if (Math.abs(gy - ry0) < band * 0.45) {
        svgEl("circle", { cx: gx, cy: gy, r: 1 + rng() * 1.6, fill: "rgba(116, 98, 68, .35)" }, layer);
      } else {
        drawGrassTuft(layer, gx, gy, 3.5 + rng() * 2.5);
      }
    }

    // Perimeter woodland canopy clusters framing top/bottom edges cleanly (never burying center tokens!)
    const treeSlots = [
      [width * 0.08, height * 0.14], [width * 0.24, height * 0.1], [width * 0.88, height * 0.15],
      [width * 0.09, height * 0.86], [width * 0.34, height * 0.91], [width * 0.78, height * 0.88], [width * 0.92, height * 0.79]
    ];
    for (const [tx, ty] of treeSlots) {
      if (Math.abs(ty - ry0) > band * 0.72) {
        drawCanopyCluster(layer, tx + (rng() - 0.5) * 20, ty + (rng() - 0.5) * 14, 13 + rng() * 10, rng);
      }
    }
    // 2 mossy rocks near clearing edge
    drawBoulder(layer, width * 0.17, Math.min(height - 34, ry0 + band * 0.85), 6.5, rng);
    drawBoulder(layer, width * 0.83, Math.max(46, ry0 - band * 0.9), 5.5, rng);

    // Warm dappled forest sunlight pools
    svgEl("circle", { cx: width * 0.32, cy: height * 0.48, r: Math.min(width, height) * 0.26, fill: "url(#sun-dapple)" }, layer);
    svgEl("circle", { cx: width * 0.68, cy: height * 0.54, r: Math.min(width, height) * 0.22, fill: "url(#sun-dapple)" }, layer);
  }

  function drawDungeonTerrain(layer, ctx) {
    const { width, height, cell, ox, oy, rng } = ctx;
    // Flagstone variation tiles aligned gently to the 5-ft grid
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
        if (pick > 0.84) {
          svgEl("path", {
            d: `M ${x + step * 0.2} ${y + step * 0.3} L ${x + step * 0.5} ${y + step * 0.55} L ${x + step * 0.72} ${y + step * 0.42}`,
            fill: "none", stroke: "rgba(62, 56, 46, .28)", "stroke-width": 0.9
          }, layer);
        }
      }
    }

    // Rough carved cavern/dungeon stone frame along outer walls
    const wallTop = `M 0 0 L ${width} 0 L ${width} 14 Q ${width * 0.75} 24 ${width * 0.5} 15 T 0 18 Z`;
    const wallBot = `M 0 ${height} L ${width} ${height} L ${width} ${height - 14} Q ${width * 0.7} ${height - 24} ${width * 0.42} ${height - 15} T 0 ${height - 16} Z`;
    svgEl("path", { d: wallTop, fill: "rgba(58, 52, 44, .32)", stroke: "rgba(42, 38, 32, .45)", "stroke-width": 1.2 }, layer);
    svgEl("path", { d: wallBot, fill: "rgba(58, 52, 44, .32)", stroke: "rgba(42, 38, 32, .45)", "stroke-width": 1.2 }, layer);

    // Warm flickering wall torch pools at left/right walls
    for (const [lx, ly] of [[24, height * 0.28], [width - 24, height * 0.68]]) {
      svgEl("circle", { cx: lx, cy: ly, r: 72, fill: "url(#torch-pool)" }, layer);
      svgEl("circle", { cx: lx, cy: ly, r: 3.5, fill: "#e89836", stroke: "#6c3814", "stroke-width": 1 }, layer);
    }
    drawBoulder(layer, width * 0.12, height * 0.84, 7, rng);
    drawBoulder(layer, width * 0.89, height * 0.2, 6, rng);
  }

  function drawTownTerrain(layer, ctx) {
    const { width, height, cell, ox, oy, rng } = ctx;
    // Warm timber plank / cobblestone courtyard subtle pattern
    const step = Math.max(16, cell);
    const startY = ((oy % step) + step) % step - step;
    for (let y = startY; y < height + step; y += step) {
      if (rng() < 0.35) {
        svgEl("rect", { x: 0, y, width, height: step, fill: "rgba(154, 122, 74, .06)" }, layer);
      }
      const jointX = 24 + rng() * Math.max(40, width - 48);
      svgEl("line", { x1: jointX, y1: y, x2: jointX, y2: y + step, stroke: "rgba(118, 92, 56, .2)", "stroke-width": 1 }, layer);
    }
    // Warm street lantern / hearth pools
    for (const [lx, ly] of [[width * 0.16, height * 0.24], [width * 0.84, height * 0.76]]) {
      svgEl("circle", { cx: lx, cy: ly, r: 76, fill: "url(#torch-pool)" }, layer);
    }
  }

  function drawFrame(svg, width, height) {
    const frame = svgEl("g", { "pointer-events": "none", opacity: 0.62 }, svg);
    svgEl("rect", { x: 4, y: 4, width: Math.max(0, width - 8), height: Math.max(0, height - 8), rx: 6, fill: "none", stroke: "rgba(128, 102, 58, .5)", "stroke-width": 1 }, frame);
    // Subtle antique brass corner ticks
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

    // Base radial parchment/stone wash
    svgEl("rect", { width, height, fill: "url(#mat-bg)" }, layer);
    // Soft procedural texture overlay (gives real physical mat feel instead of flat digital color)
    svgEl("rect", { width, height, filter: "url(#mat-grain)", opacity: biome.key === "dungeon" ? 0.16 : 0.11 }, layer);

    const ctx = { width, height, minX, maxX, cell, ox, oy, project, scale, rng };
    if (biome.key === "dungeon") drawDungeonTerrain(layer, ctx);
    else if (biome.key === "town") drawTownTerrain(layer, ctx);
    else drawWildsTerrain(layer, ctx);

    return { drawFrame: () => drawFrame(svg, width, height) };
  }

  window.battleTerrain = { draw };
})();
