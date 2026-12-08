"use strict";

/* Declarative World-Space Pure Ground-Surface Battle Mat Renderer
 * Single source of truth for biome detection & ground textures.
 * Zero screen-stuck artifacts: every plank, flagstone, crack, road, shoreline,
 * and ground wash is strictly anchored to world coordinates (feet) via spatial hashing.
 */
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

  // Deterministic 0..1 spatial hash strictly keyed to world tile coordinates (gx, gy)
  function tileRand(seedNum, gx, gy, salt) {
    let h = (seedNum ^ Math.imul(gx | 0, 374761393) ^ Math.imul(gy | 0, 668265263) ^ Math.imul((salt || 0) | 0, 2147483647)) >>> 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177) >>> 0;
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  // Ordered by specificity: explicit ship / coast / climate / dungeon / indoor / town / road -> natural wilds fallback
  const BIOMES = [
    {
      key: "ship",
      label: "海船甲板",
      match: /甲板|船舱|舱面|船舷|帆船|战舰|货船|海盗船|画舫|驳船/,
      bgA: "#e6d8b9", bgB: "#d2bf97",
      gridMinor: "rgba(92, 68, 38, .22)", gridMajor: "rgba(74, 52, 28, .42)",
      accent: "#6e5232", vignette: "rgba(18, 42, 56, .2)",
      grainFreq: "0.036", grainOpacity: 0.06
    },
    {
      key: "coast",
      label: "海岸水畔",
      match: /海|滩|港|码头|栈桥|岸|礁|湾|岛|湖|河畔|溪畔|渡口|浅滩/,
      bgA: "#f2e7cb", bgB: "#e4d4ad",
      gridMinor: "rgba(104, 114, 98, .2)", gridMajor: "rgba(74, 96, 94, .38)",
      accent: "#4d7c84", vignette: "rgba(24, 54, 62, .16)",
      grainFreq: "0.038", grainOpacity: 0.06
    },
    {
      key: "snow",
      label: "雪原冰川",
      match: /雪|冰|冻|寒峰|冰原|冰川/,
      bgA: "#edf2f4", bgB: "#dce5ea",
      gridMinor: "rgba(86, 108, 122, .2)", gridMajor: "rgba(62, 86, 102, .38)",
      accent: "#5e7c90", vignette: "rgba(32, 52, 68, .15)",
      grainFreq: "0.03", grainOpacity: 0.05
    },
    {
      key: "desert",
      label: "沙丘荒漠",
      match: /沙|漠|戈壁|绿洲|沙丘/,
      bgA: "#f4e5c3", bgB: "#e4cca0",
      gridMinor: "rgba(138, 106, 62, .2)", gridMajor: "rgba(116, 84, 44, .38)",
      accent: "#9a713c", vignette: "rgba(68, 44, 18, .16)",
      grainFreq: "0.042", grainOpacity: 0.06
    },
    {
      key: "swamp",
      label: "泥沼湿地",
      match: /沼|泽|泥潭|湿地|毒雾/,
      bgA: "#e1e0cb", bgB: "#cdd0b6",
      gridMinor: "rgba(84, 92, 66, .24)", gridMajor: "rgba(64, 72, 48, .42)",
      accent: "#5b6a48", vignette: "rgba(26, 36, 22, .22)",
      grainFreq: "0.04", grainOpacity: 0.07
    },
    {
      key: "dungeon",
      label: "地城石砖",
      match: /洞|窝点|地窖|矿|井|地下|堡|废墟|墓|暗道|石桥|天桥|岩架|犬舍|神殿|祭坛|塔/,
      bgA: "#e6e0d0", bgB: "#d6cebc",
      gridMinor: "rgba(92, 84, 70, .24)", gridMajor: "rgba(74, 66, 54, .44)",
      accent: "#6e6556", vignette: "rgba(30, 27, 22, .22)",
      grainFreq: "0.045", grainOpacity: 0.07
    },
    {
      key: "indoor",
      label: "室内木堂",
      match: /屋|房|厅|室|酒馆|旅馆|客栈|店|商行|铺|宅|庄园|书房|厨房|卧室|阁楼|仓库|大厅/,
      bgA: "#f2e8d2", bgB: "#e3d3b4",
      gridMinor: "rgba(122, 96, 62, .22)", gridMajor: "rgba(96, 72, 44, .4)",
      accent: "#8a6840", vignette: "rgba(44, 30, 14, .18)",
      grainFreq: "0.032", grainOpacity: 0.06
    },
    {
      key: "town",
      label: "城镇街巷",
      match: /镇|城|村|街|巷|广场|集市|城门|院|凡达林/,
      bgA: "#efe7d6", bgB: "#dfd4bc",
      gridMinor: "rgba(112, 100, 78, .22)", gridMajor: "rgba(90, 78, 58, .4)",
      accent: "#837155", vignette: "rgba(42, 34, 22, .16)",
      grainFreq: "0.038", grainOpacity: 0.06
    },
    {
      key: "road",
      label: "林间商路",
      match: /路|道|径|途|关|驿|货车|牛车|马车|营地/,
      bgA: "#efeada", bgB: "#e0d9c0",
      gridMinor: "rgba(104, 110, 82, .22)", gridMajor: "rgba(78, 90, 62, .4)",
      accent: "#6c7a56", vignette: "rgba(28, 42, 28, .18)",
      grainFreq: "0.032", grainOpacity: 0.06
    },
    {
      key: "wilds",
      label: "荒野林地",
      match: null,
      bgA: "#ece9d6", bgB: "#dad9bc",
      gridMinor: "rgba(98, 108, 76, .22)", gridMajor: "rgba(72, 86, 56, .4)",
      accent: "#61754c", vignette: "rgba(26, 40, 24, .18)",
      grainFreq: "0.032", grainOpacity: 0.06
    }
  ];

  const BIOME_BY_KEY = Object.fromEntries(BIOMES.map(b => [b.key, b]));

  function detectBiome(location, landmarks) {
    const loc = String(location || "");
    for (const biome of BIOMES) {
      if (biome.match && biome.match.test(loc)) return biome;
    }
    if (Array.isArray(landmarks) && landmarks.some(m => /货车|马车|牛车/.test(String(m?.name || "")))) {
      return BIOME_BY_KEY.road;
    }
    return BIOME_BY_KEY.wilds;
  }

  function addTerrainDefs(defs, biome, ctx) {
    const grain = svgEl("filter", { id: "mat-grain", x: "0%", y: "0%", width: "100%", height: "100%" }, defs);
    svgEl("feTurbulence", { type: "fractalNoise", baseFrequency: biome.grainFreq || "0.032", numOctaves: 3, seed: 7, result: "noise" }, grain);
    svgEl("feColorMatrix", { type: "saturate", values: "0.14", in: "noise", result: "desat" }, grain);

    // World-space coastal water gradient anchored to world y = -8 .. -28 ft
    const [, wy0] = ctx.project([0, -8]);
    const [, wy1] = ctx.project([0, -28]);
    const sea = svgEl("linearGradient", { id: "coast-water", gradientUnits: "userSpaceOnUse", x1: "0", y1: wy0, x2: "0", y2: wy1 }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#89c0c4", "stop-opacity": "0.34" }, sea);
    svgEl("stop", { offset: "45%", "stop-color": "#4f8fa0", "stop-opacity": "0.52" }, sea);
    svgEl("stop", { offset: "100%", "stop-color": "#2f677b", "stop-opacity": "0.7" }, sea);
  }

  function visibleWorldBounds(ctx) {
    const { width, height, ox, oy, scale } = ctx;
    return {
      wx0: -ox / scale,
      wx1: (width - ox) / scale,
      wy0: (oy - height) / scale,
      wy1: oy / scale
    };
  }

  // World-space chunked soft watercolor ground wash (moves & scales 1:1 with world camera!)
  function paintWorldWashes(layer, ctx, { chunkFt = 22, fillA, fillB, chance = 0.72, yMin = -Infinity, yMax = Infinity }) {
    const { project, scale, seedNum } = ctx;
    const { wx0, wx1, wy0, wy1 } = visibleWorldBounds(ctx);
    const gx0 = Math.floor(wx0 / chunkFt) - 1;
    const gx1 = Math.ceil(wx1 / chunkFt) + 1;
    const gy0 = Math.floor(Math.max(wy0, yMin) / chunkFt) - 1;
    const gy1 = Math.ceil(Math.min(wy1, yMax) / chunkFt) + 1;
    if ((gx1 - gx0) * (gy1 - gy0) > 160) return;

    for (let gx = gx0; gx <= gx1; gx++) {
      for (let gy = gy0; gy <= gy1; gy++) {
        const pick = tileRand(seedNum, gx, gy, 1);
        if (pick > chance) continue;
        const wx = (gx + 0.15 + tileRand(seedNum, gx, gy, 2) * 0.7) * chunkFt;
        const wy = (gy + 0.15 + tileRand(seedNum, gx, gy, 3) * 0.7) * chunkFt;
        if (wy < yMin || wy > yMax) continue;
        const [px, py] = project([wx, wy]);
        const rx = (5.5 + tileRand(seedNum, gx, gy, 4) * 6.5) * scale;
        const ry = (3.2 + tileRand(seedNum, gx, gy, 5) * 4.2) * scale;
        const rot = Math.round(tileRand(seedNum, gx, gy, 6) * 50 - 25);
        svgEl("ellipse", {
          cx: px, cy: py, rx, ry,
          fill: ((gx + gy) & 1) ? fillA : fillB,
          transform: `rotate(${rot} ${px} ${py})`
        }, layer);
      }
    }
  }

  function sampleWorldCurve(ctx, wxStart, wxEnd, stepFt, yFn) {
    const pts = [];
    const s = Math.max(2, stepFt);
    for (let wx = wxStart; wx <= wxEnd + s * 0.5; wx += s) {
      pts.push(ctx.project([wx, yFn(wx)]));
    }
    return pts;
  }

  function polylinePath(pts) {
    if (!pts.length) return "";
    return "M " + pts.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join(" L ");
  }

  // World-space staggered plank floorboards (locked to world feet!)
  function paintWorldPlanks(layer, ctx, { plankFt = 2.5, boardLenFt = 15, yMin = -Infinity, yMax = Infinity, shadeFill, seamStroke }) {
    const { width, project, scale, seedNum } = ctx;
    const { wx0, wx1, wy0, wy1 } = visibleWorldBounds(ctx);
    const rowMin = Math.floor(Math.max(wy0, yMin) / plankFt);
    const rowMax = Math.ceil(Math.min(wy1, yMax) / plankFt);
    if (rowMax - rowMin > 120) return;

    const colMin = Math.floor(wx0 / boardLenFt) - 1;
    const colMax = Math.ceil(wx1 / boardLenFt) + 1;

    for (let row = rowMin; row <= rowMax; row++) {
      const wyBot = Math.max(yMin, row * plankFt);
      const wyTop = Math.min(yMax, (row + 1) * plankFt);
      if (wyTop <= wyBot) continue;
      const [, pyTop] = project([0, wyTop]);
      const [, pyBot] = project([0, wyBot]);
      const h = pyBot - pyTop;
      if (h <= 0.5) continue;

      if (tileRand(seedNum, 0, row, 11) < 0.36) {
        svgEl("rect", { x: 0, y: pyTop, width, height: h, fill: shadeFill }, layer);
      }
      svgEl("line", { x1: 0, y1: pyTop, x2: width, y2: pyTop, stroke: seamStroke, "stroke-width": 0.85 }, layer);

      if (colMax - colMin <= 40) {
        const stagger = ((row & 1) ? 0.5 : 0) + tileRand(seedNum, 7, row, 12) * 0.35;
        for (let col = colMin; col <= colMax; col++) {
          const jx = (col + stagger) * boardLenFt;
          const [px] = project([jx, 0]);
          if (px >= -2 && px <= width + 2) {
            svgEl("line", { x1: px, y1: pyTop, x2: px, y2: pyBot, stroke: seamStroke, "stroke-width": 0.9 }, layer);
          }
        }
      }
    }
  }

  const GROUND_PAINTERS = {
    road(layer, ctx) {
      const { scale } = ctx;
      const { wx0, wx1 } = visibleWorldBounds(ctx);
      paintWorldWashes(layer, ctx, { fillA: "rgba(104, 126, 76, .12)", fillB: "rgba(154, 138, 96, .1)" });

      // True world-space winding trade road centered along world y = 0 (moves & scales seamlessly on pan/zoom!)
      const startX = Math.floor((wx0 - 15) / 5) * 5;
      const endX = Math.ceil((wx1 + 15) / 5) * 5;
      const roadY = wx => Math.sin(wx * 0.045) * 1.15;
      const band = Math.max(18, 12.5 * scale);
      const centerD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, roadY));
      const rutTopD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) + 2.6));
      const rutBotD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) - 2.6));

      svgEl("path", { d: centerD, fill: "none", stroke: "rgba(126, 114, 78, .22)", "stroke-width": band + Math.max(4, scale), "stroke-linecap": "round", "stroke-linejoin": "round" }, layer);
      svgEl("path", { d: centerD, fill: "none", stroke: "#d4c39c", "stroke-width": band, "stroke-linecap": "round", "stroke-linejoin": "round", opacity: 0.74 }, layer);
      svgEl("path", { d: centerD, fill: "none", stroke: "#e2d4b2", "stroke-width": band * 0.56, "stroke-linecap": "round", "stroke-linejoin": "round", opacity: 0.62 }, layer);
      svgEl("path", { d: rutTopD, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": Math.max(1, 0.16 * scale), "stroke-dasharray": `${(1.8 * scale).toFixed(1)} ${(0.9 * scale).toFixed(1)}` }, layer);
      svgEl("path", { d: rutBotD, fill: "none", stroke: "rgba(134, 108, 68, .28)", "stroke-width": Math.max(1, 0.16 * scale), "stroke-dasharray": `${(1.5 * scale).toFixed(1)} ${(1.1 * scale).toFixed(1)}` }, layer);
    },

    wilds(layer, ctx) {
      paintWorldWashes(layer, ctx, { fillA: "rgba(104, 126, 76, .13)", fillB: "rgba(154, 138, 96, .1)", chance: 0.78 });
    },

    coast(layer, ctx) {
      const { height, project, scale, seedNum } = ctx;
      const { wx0, wx1, wy0 } = visibleWorldBounds(ctx);
      const shoreY = wx => -9.5 + Math.sin(wx * 0.08) * 1.4 + Math.cos(wx * 0.035) * 0.8;
      paintWorldWashes(layer, ctx, { fillA: "rgba(196, 168, 114, .14)", fillB: "rgba(255, 248, 224, .18)", yMin: -6 });

      const startX = Math.floor((wx0 - 15) / 5) * 5;
      const endX = Math.ceil((wx1 + 15) / 5) * 5;
      const shorePts = sampleWorldCurve(ctx, startX, endX, 3, shoreY);
      const wetPts = sampleWorldCurve(ctx, startX, endX, 3, wx => shoreY(wx) + 1.4);
      const foamD = polylinePath(shorePts);
      const wetD = polylinePath(wetPts);
      const bottomY = Math.max(height + 20, project([0, Math.min(wy0 - 10, -40)])[1]);
      const waterD = `${foamD} L ${shorePts[shorePts.length - 1][0].toFixed(1)} ${bottomY.toFixed(1)} L ${shorePts[0][0].toFixed(1)} ${bottomY.toFixed(1)} Z`;

      svgEl("path", { d: wetD, fill: "none", stroke: "rgba(154, 130, 88, .28)", "stroke-width": Math.max(6, 1.8 * scale), "stroke-linecap": "round", "stroke-linejoin": "round" }, layer);
      svgEl("path", { d: waterD, fill: "url(#coast-water)" }, layer);
      svgEl("path", { d: foamD, fill: "none", stroke: "rgba(250, 252, 248, .66)", "stroke-width": Math.max(1.4, 0.24 * scale), "stroke-dasharray": `${(1.8 * scale).toFixed(1)} ${(0.9 * scale).toFixed(1)}` }, layer);

      // World-tile water wave ripples strictly inside the sea (below shoreline)
      const tileFt = 10;
      const gx0 = Math.floor(wx0 / tileFt) - 1, gx1 = Math.ceil(wx1 / tileFt) + 1;
      const gy0 = Math.floor(wy0 / tileFt) - 1, gy1 = Math.ceil(-9 / tileFt);
      if ((gx1 - gx0) * Math.max(0, gy1 - gy0 + 1) <= 120) {
        for (let gx = gx0; gx <= gx1; gx++) {
          for (let gy = gy0; gy <= gy1; gy++) {
            if (tileRand(seedNum, gx, gy, 31) > 0.55) continue;
            const wx = (gx + 0.2 + tileRand(seedNum, gx, gy, 32) * 0.6) * tileFt;
            const wy = (gy + 0.2 + tileRand(seedNum, gx, gy, 33) * 0.6) * tileFt;
            if (wy > shoreY(wx) - 2.2) continue;
            const [rx, ry] = project([wx, wy]);
            const rw = 1.6 * scale;
            svgEl("path", {
              d: `M ${rx - rw} ${ry} Q ${rx} ${ry - rw * 0.28} ${rx + rw} ${ry}`,
              fill: "none", stroke: "rgba(235, 248, 248, .38)", "stroke-width": 1.2, "stroke-linecap": "round"
            }, layer);
          }
        }
      }
    },

    ship(layer, ctx) {
      const { width, height, project, scale } = ctx;
      const deckHalfY = 11.5;
      const [, pyTop] = project([0, deckHalfY]);
      const [, pyBot] = project([0, -deckHalfY]);
      const railH = Math.max(4, 0.65 * scale);

      // World-locked open ocean above & below the ship hull
      if (pyTop > 0) svgEl("rect", { x: 0, y: 0, width, height: Math.min(height, pyTop), fill: "rgba(44, 102, 120, .38)" }, layer);
      if (pyBot < height) svgEl("rect", { x: 0, y: Math.max(0, pyBot), width, height: Math.max(0, height - Math.max(0, pyBot)), fill: "rgba(44, 102, 120, .38)" }, layer);

      paintWorldPlanks(layer, ctx, {
        plankFt: 2.5, boardLenFt: 15, yMin: -deckHalfY, yMax: deckHalfY,
        shadeFill: "rgba(136, 98, 52, .08)", seamStroke: "rgba(92, 66, 36, .23)"
      });

      // World-locked timber gunwale rails at y = ±11.5 ft
      svgEl("rect", { x: 0, y: pyTop - railH / 2, width, height: railH, fill: "#8f693c", stroke: "#51391c", "stroke-width": 1 }, layer);
      svgEl("rect", { x: 0, y: pyBot - railH / 2, width, height: railH, fill: "#8f693c", stroke: "#51391c", "stroke-width": 1 }, layer);
    },

    indoor(layer, ctx) {
      paintWorldPlanks(layer, ctx, {
        plankFt: 2.5, boardLenFt: 15,
        shadeFill: "rgba(148, 108, 60, .07)", seamStroke: "rgba(116, 86, 48, .19)"
      });
    },

    town(layer, ctx) {
      const { project, scale, seedNum } = ctx;
      const { wx0, wx1, wy0, wy1 } = visibleWorldBounds(ctx);
      const tileFt = 5;
      const gx0 = Math.floor(wx0 / tileFt) - 1, gx1 = Math.ceil(wx1 / tileFt) + 1;
      const gy0 = Math.floor(wy0 / tileFt) - 1, gy1 = Math.ceil(wy1 / tileFt) + 1;
      if ((gx1 - gx0) * (gy1 - gy0) > 420) return;

      const stepPx = tileFt * scale;
      for (let gy = gy0; gy <= gy1; gy++) {
        const shiftFt = (gy & 1) ? tileFt * 0.5 : 0;
        for (let gx = gx0; gx <= gx1; gx++) {
          const pick = tileRand(seedNum, gx, gy, 41);
          if (pick >= 0.28) continue;
          const [px, py] = project([gx * tileFt + shiftFt, (gy + 1) * tileFt]);
          svgEl("rect", {
            x: px + 1.5, y: py + 1.5, width: Math.max(1, stepPx - 3), height: Math.max(1, stepPx - 3), rx: 2,
            fill: pick < 0.13 ? "rgba(126, 112, 86, .1)" : "rgba(255, 250, 238, .14)"
          }, layer);
        }
      }
    },

    dungeon(layer, ctx) {
      const { project, scale, seedNum } = ctx;
      const { wx0, wx1, wy0, wy1 } = visibleWorldBounds(ctx);
      const tileFt = 5;
      const gx0 = Math.floor(wx0 / tileFt) - 1, gx1 = Math.ceil(wx1 / tileFt) + 1;
      const gy0 = Math.floor(wy0 / tileFt) - 1, gy1 = Math.ceil(wy1 / tileFt) + 1;
      if ((gx1 - gx0) * (gy1 - gy0) > 420) return;

      const stepPx = tileFt * scale;
      for (let gx = gx0; gx <= gx1; gx++) {
        for (let gy = gy0; gy <= gy1; gy++) {
          const pick = tileRand(seedNum, gx, gy, 51);
          const [px, py] = project([gx * tileFt, (gy + 1) * tileFt]);
          if (pick < 0.28) {
            svgEl("rect", {
              x: px + 1.5, y: py + 1.5, width: Math.max(1, stepPx - 3), height: Math.max(1, stepPx - 3), rx: 2,
              fill: pick < 0.12 ? "rgba(74, 68, 56, .12)" : "rgba(255, 250, 236, .14)"
            }, layer);
          }
          if (pick > 0.86) {
            svgEl("path", {
              d: `M ${px + stepPx * 0.2} ${py + stepPx * 0.3} L ${px + stepPx * 0.5} ${py + stepPx * 0.55} L ${px + stepPx * 0.72} ${py + stepPx * 0.42}`,
              fill: "none", stroke: "rgba(62, 56, 46, .26)", "stroke-width": 0.9
            }, layer);
          }
        }
      }
    },

    snow(layer, ctx) {
      paintWorldWashes(layer, ctx, { chunkFt: 24, fillA: "rgba(255, 255, 255, .36)", fillB: "rgba(154, 182, 202, .16)", chance: 0.72 });
    },

    desert(layer, ctx) {
      const { scale } = ctx;
      const { wx0, wx1, wy0, wy1 } = visibleWorldBounds(ctx);
      const startX = Math.floor((wx0 - 15) / 5) * 5;
      const endX = Math.ceil((wx1 + 15) / 5) * 5;
      const rowMin = Math.floor(wy0 / 10) - 1;
      const rowMax = Math.ceil(wy1 / 10) + 1;
      if (rowMax - rowMin > 30) return;

      for (let r = rowMin; r <= rowMax; r++) {
        const baseY = r * 10;
        const pts = sampleWorldCurve(ctx, startX, endX, 4, wx => baseY + Math.sin(wx * 0.06 + r) * 1.4);
        const d = polylinePath(pts);
        svgEl("path", { d, fill: "none", stroke: "rgba(176, 134, 72, .2)", "stroke-width": Math.max(4, 1.3 * scale), "stroke-linecap": "round" }, layer);
        svgEl("path", { d, fill: "none", stroke: "rgba(255, 246, 214, .24)", "stroke-width": Math.max(1.2, 0.25 * scale) }, layer);
      }
    },

    swamp(layer, ctx) {
      paintWorldWashes(layer, ctx, { chunkFt: 18, fillA: "rgba(74, 98, 86, .2)", fillB: "rgba(104, 112, 72, .16)", chance: 0.72 });
    }
  };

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
    const seedNum = hashSeed(seed || biome.key) || 1337;
    const ctx = { width, height, minX, maxX, cell, ox, oy, project, scale, seedNum };
    addTerrainDefs(defs, biome, ctx);
    const layer = svgEl("g", { class: "terrain-art", "pointer-events": "none" }, svg);

    svgEl("rect", { width, height, fill: "url(#mat-bg)" }, layer);
    svgEl("rect", { width, height, filter: "url(#mat-grain)", opacity: biome.grainOpacity ?? 0.06 }, layer);

    const painter = GROUND_PAINTERS[biome.key] || GROUND_PAINTERS.wilds;
    painter(layer, ctx);

    return { drawFrame: () => drawFrame(svg, width, height) };
  }

  window.battleTerrain = { detectBiome, draw, BIOMES };
})();
