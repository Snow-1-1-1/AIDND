"use strict";

/* Declarative World-Space Hand-Tinted Copperplate & Watercolor Battle Mat Renderer
 * Single source of truth for biome detection & ground textures.
 * Zero screen-stuck artifacts: every plank, nail, bevel, flagstone, contour, road rut,
 * shoreline, and watercolor wash is strictly anchored to world coordinates (feet) via spatial hashing.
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
      bgA: "#e8dbb9", bgB: "#d1bd93",
      gridMinor: "rgba(92, 68, 38, .18)", gridMajor: "rgba(74, 52, 28, .36)",
      accent: "#6e5232", vignette: "rgba(18, 42, 56, .2)",
      grainFreq: "0.036", grainOpacity: 0.055
    },
    {
      key: "coast",
      label: "海岸水畔",
      match: /海|滩|港|码头|栈桥|岸|礁|湾|岛|湖|河畔|溪畔|渡口|浅滩/,
      bgA: "#f3e9cf", bgB: "#e3d2aa",
      gridMinor: "rgba(104, 114, 98, .18)", gridMajor: "rgba(74, 96, 94, .34)",
      accent: "#4d7c84", vignette: "rgba(24, 54, 62, .15)",
      grainFreq: "0.038", grainOpacity: 0.055
    },
    {
      key: "snow",
      label: "雪原冰川",
      match: /雪|冰|冻|寒峰|冰原|冰川/,
      bgA: "#eff4f6", bgB: "#dce5ea",
      gridMinor: "rgba(86, 108, 122, .18)", gridMajor: "rgba(62, 86, 102, .34)",
      accent: "#5e7c90", vignette: "rgba(32, 52, 68, .14)",
      grainFreq: "0.03", grainOpacity: 0.045
    },
    {
      key: "desert",
      label: "沙丘荒漠",
      match: /沙|漠|戈壁|绿洲|沙丘/,
      bgA: "#f5e7c7", bgB: "#e3ca9c",
      gridMinor: "rgba(138, 106, 62, .18)", gridMajor: "rgba(116, 84, 44, .34)",
      accent: "#9a713c", vignette: "rgba(68, 44, 18, .15)",
      grainFreq: "0.042", grainOpacity: 0.055
    },
    {
      key: "swamp",
      label: "泥沼湿地",
      match: /沼|泽|泥潭|湿地|毒雾/,
      bgA: "#e3e2cc", bgB: "#cbd0b4",
      gridMinor: "rgba(84, 92, 66, .2)", gridMajor: "rgba(64, 72, 48, .38)",
      accent: "#5b6a48", vignette: "rgba(26, 36, 22, .2)",
      grainFreq: "0.04", grainOpacity: 0.065
    },
    {
      key: "dungeon",
      label: "地城石砖",
      match: /洞|窝点|地窖|矿|井|地下|堡|废墟|墓|暗道|石桥|天桥|岩架|犬舍|神殿|祭坛|塔/,
      bgA: "#e7e1d1", bgB: "#d4cbb8",
      gridMinor: "rgba(92, 84, 70, .22)", gridMajor: "rgba(74, 66, 54, .4)",
      accent: "#6e6556", vignette: "rgba(30, 27, 22, .2)",
      grainFreq: "0.045", grainOpacity: 0.065
    },
    {
      key: "indoor",
      label: "室内木堂",
      match: /屋|房|厅|室|酒馆|旅馆|客栈|店|商行|铺|宅|庄园|书房|厨房|卧室|阁楼|仓库|大厅/,
      bgA: "#f3ead4", bgB: "#e3d3b4",
      gridMinor: "rgba(122, 96, 62, .19)", gridMajor: "rgba(96, 72, 44, .36)",
      accent: "#8a6840", vignette: "rgba(44, 30, 14, .16)",
      grainFreq: "0.032", grainOpacity: 0.055
    },
    {
      key: "town",
      label: "城镇街巷",
      match: /镇|城|村|街|巷|广场|集市|城门|院|凡达林/,
      bgA: "#f0e8d7", bgB: "#dfd3ba",
      gridMinor: "rgba(112, 100, 78, .19)", gridMajor: "rgba(90, 78, 58, .36)",
      accent: "#837155", vignette: "rgba(42, 34, 22, .15)",
      grainFreq: "0.038", grainOpacity: 0.055
    },
    {
      key: "road",
      label: "林间商路",
      match: /路|道|径|途|关|驿|货车|牛车|马车|营地/,
      bgA: "#f2ecdc", bgB: "#e2dbc1",
      gridMinor: "rgba(104, 110, 82, .18)", gridMajor: "rgba(78, 90, 62, .35)",
      accent: "#6c7a56", vignette: "rgba(28, 42, 28, .16)",
      grainFreq: "0.032", grainOpacity: 0.055
    },
    {
      key: "wilds",
      label: "荒野林地",
      match: null,
      bgA: "#efecd9", bgB: "#dbd9bd",
      gridMinor: "rgba(98, 108, 76, .18)", gridMajor: "rgba(72, 86, 56, .35)",
      accent: "#61754c", vignette: "rgba(26, 40, 24, .16)",
      grainFreq: "0.032", grainOpacity: 0.055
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

    // World-space coastal water gradient anchored to world y = -8 .. -30 ft
    const [, wy0] = ctx.project([0, -8]);
    const [, wy1] = ctx.project([0, -30]);
    const sea = svgEl("linearGradient", { id: "coast-water", gradientUnits: "userSpaceOnUse", x1: "0", y1: wy0, x2: "0", y2: wy1 }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#92c5c6", "stop-opacity": "0.38" }, sea);
    svgEl("stop", { offset: "42%", "stop-color": "#4f8d9c", "stop-opacity": "0.56" }, sea);
    svgEl("stop", { offset: "100%", "stop-color": "#26576b", "stop-opacity": "0.76" }, sea);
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

  // World-space chunked soft watercolor washes + optional copperplate topographic contour loops
  function paintWorldWashes(layer, ctx, { chunkFt = 22, fillA, fillB, contourStroke = null, chance = 0.72, yMin = -Infinity, yMax = Infinity }) {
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
        const rx = (5.5 + tileRand(seedNum, gx, gy, 4) * 6.8) * scale;
        const ry = (3.4 + tileRand(seedNum, gx, gy, 5) * 4.2) * scale;
        const rot = Math.round(tileRand(seedNum, gx, gy, 6) * 50 - 25);
        const tf = `rotate(${rot} ${px} ${py})`;
        svgEl("ellipse", {
          cx: px, cy: py, rx, ry,
          fill: ((gx + gy) & 1) ? fillA : fillB,
          transform: tf
        }, layer);
        // Subtle inner watercolor glaze for painterly hand-tinted depth
        svgEl("ellipse", {
          cx: px - rx * 0.08, cy: py - ry * 0.08, rx: rx * 0.64, ry: ry * 0.62,
          fill: ((gx + gy) & 1) ? fillA : fillB,
          opacity: 0.55,
          transform: tf
        }, layer);
        // Delicate copperplate topographic contour rings strictly anchored to world chunks
        if (contourStroke && tileRand(seedNum, gx, gy, 8) < 0.48) {
          svgEl("ellipse", {
            cx: px, cy: py, rx: rx * 0.88, ry: ry * 0.84,
            fill: "none", stroke: contourStroke, "stroke-width": 0.75,
            "stroke-dasharray": "4 3", transform: tf
          }, layer);
          if (tileRand(seedNum, gx, gy, 9) < 0.45) {
            svgEl("ellipse", {
              cx: px, cy: py, rx: rx * 0.5, ry: ry * 0.46,
              fill: "none", stroke: contourStroke, "stroke-width": 0.65,
              transform: tf
            }, layer);
          }
        }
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

  // World-space staggered plank floorboards with subtle grain hairlines & peg rivets
  function paintWorldPlanks(layer, ctx, { plankFt = 2.5, boardLenFt = 15, yMin = -Infinity, yMax = Infinity, shadeFill, lightFill, seamStroke, nailFill }) {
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

      const tone = tileRand(seedNum, 0, row, 11);
      if (tone < 0.34) {
        svgEl("rect", { x: 0, y: pyTop, width, height: h, fill: shadeFill }, layer);
      } else if (lightFill && tone > 0.72) {
        svgEl("rect", { x: 0, y: pyTop, width, height: h, fill: lightFill }, layer);
      }
      svgEl("line", { x1: 0, y1: pyTop, x2: width, y2: pyTop, stroke: seamStroke, "stroke-width": 0.9 }, layer);
      // Delicate wood-grain center hairline along plank
      if (h >= 8) {
        const gyMid = pyTop + h * (0.35 + tileRand(seedNum, 3, row, 15) * 0.3);
        svgEl("line", { x1: 0, y1: gyMid, x2: width, y2: gyMid, stroke: seamStroke, "stroke-width": 0.45, opacity: 0.4 }, layer);
      }

      if (colMax - colMin <= 40) {
        const stagger = ((row & 1) ? 0.5 : 0) + tileRand(seedNum, 7, row, 12) * 0.35;
        for (let col = colMin; col <= colMax; col++) {
          const jx = (col + stagger) * boardLenFt;
          const [px] = project([jx, 0]);
          if (px >= -2 && px <= width + 2) {
            svgEl("line", { x1: px, y1: pyTop, x2: px, y2: pyBot, stroke: seamStroke, "stroke-width": 0.95 }, layer);
            if (nailFill && h >= 9 && scale >= 5) {
              const nr = Math.min(1.15, Math.max(0.65, scale * 0.085));
              svgEl("circle", { cx: px - 2.6, cy: pyTop + h * 0.28, r: nr, fill: nailFill }, layer);
              svgEl("circle", { cx: px - 2.6, cy: pyTop + h * 0.72, r: nr, fill: nailFill }, layer);
              svgEl("circle", { cx: px + 2.6, cy: pyTop + h * 0.28, r: nr, fill: nailFill }, layer);
              svgEl("circle", { cx: px + 2.6, cy: pyTop + h * 0.72, r: nr, fill: nailFill }, layer);
            }
          }
        }
      }
    }
  }

  const GROUND_PAINTERS = {
    road(layer, ctx) {
      const { project, scale } = ctx;
      const { wx0, wx1 } = visibleWorldBounds(ctx);
      paintWorldWashes(layer, ctx, {
        fillA: "rgba(104, 128, 78, .12)",
        fillB: "rgba(164, 144, 98, .11)",
        contourStroke: "rgba(122, 110, 78, .16)"
      });

      // True world-space winding trade road centered along world y = 0
      const startX = Math.floor((wx0 - 15) / 5) * 5;
      const endX = Math.ceil((wx1 + 15) / 5) * 5;
      const roadY = wx => Math.sin(wx * 0.045) * 1.15;
      const band = Math.max(18, 12.6 * scale);
      const centerD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, roadY));
      const vergeTopD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) + 6.1));
      const vergeBotD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) - 6.1));
      const rutTopD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) + 2.5));
      const rutBotD = polylinePath(sampleWorldCurve(ctx, startX, endX, 4, wx => roadY(wx) - 2.5));

      // Layered watercolor road wash + sunlit crown + engraved verge ink lines
      svgEl("path", { d: centerD, fill: "none", stroke: "rgba(116, 108, 72, .22)", "stroke-width": band + Math.max(6, 1.8 * scale), "stroke-linecap": "round", "stroke-linejoin": "round" }, layer);
      svgEl("path", { d: centerD, fill: "none", stroke: "#d4c29a", "stroke-width": band, "stroke-linecap": "round", "stroke-linejoin": "round", opacity: 0.78 }, layer);
      svgEl("path", { d: centerD, fill: "none", stroke: "#e5d7b6", "stroke-width": band * 0.56, "stroke-linecap": "round", "stroke-linejoin": "round", opacity: 0.68 }, layer);
      svgEl("path", { d: vergeTopD, fill: "none", stroke: "rgba(116, 98, 64, .34)", "stroke-width": 0.9, "stroke-dasharray": "6 4" }, layer);
      svgEl("path", { d: vergeBotD, fill: "none", stroke: "rgba(116, 98, 64, .34)", "stroke-width": 0.9, "stroke-dasharray": "6 4" }, layer);
      svgEl("path", { d: rutTopD, fill: "none", stroke: "rgba(134, 104, 62, .32)", "stroke-width": Math.max(1, 0.16 * scale), "stroke-dasharray": `${(2.0 * scale).toFixed(1)} ${(0.9 * scale).toFixed(1)}` }, layer);
      svgEl("path", { d: rutBotD, fill: "none", stroke: "rgba(134, 104, 62, .32)", "stroke-width": Math.max(1, 0.16 * scale), "stroke-dasharray": `${(1.6 * scale).toFixed(1)} ${(1.1 * scale).toFixed(1)}` }, layer);

      // Subtle copperplate embankment hachure ticks strictly anchored to world x intervals
      const hStep = 5;
      if ((endX - startX) / hStep <= 60) {
        const tickLen = Math.max(2.5, 0.45 * scale);
        for (let wx = Math.floor(wx0 / hStep) * hStep; wx <= wx1 + hStep; wx += hStep) {
          const ry = roadY(wx);
          const [tx1, ty1] = project([wx, ry + 6.4]);
          const [tx2, ty2] = project([wx + 0.3, ry - 6.4]);
          svgEl("line", { x1: tx1, y1: ty1, x2: tx1, y2: ty1 - tickLen, stroke: "rgba(104, 92, 62, .26)", "stroke-width": 0.85 }, layer);
          svgEl("line", { x1: tx2, y1: ty2, x2: tx2, y2: ty2 + tickLen, stroke: "rgba(104, 92, 62, .26)", "stroke-width": 0.85 }, layer);
        }
      }
    },

    wilds(layer, ctx) {
      paintWorldWashes(layer, ctx, {
        fillA: "rgba(102, 128, 76, .13)",
        fillB: "rgba(158, 140, 96, .11)",
        contourStroke: "rgba(110, 104, 72, .18)",
        chance: 0.78
      });
    },

    coast(layer, ctx) {
      const { height, project, scale, seedNum } = ctx;
      const { wx0, wx1, wy0 } = visibleWorldBounds(ctx);
      const shoreY = wx => -9.5 + Math.sin(wx * 0.08) * 1.4 + Math.cos(wx * 0.035) * 0.8;
      paintWorldWashes(layer, ctx, {
        fillA: "rgba(196, 168, 114, .14)",
        fillB: "rgba(255, 248, 224, .2)",
        contourStroke: "rgba(156, 134, 88, .18)",
        yMin: -6
      });

      const startX = Math.floor((wx0 - 15) / 5) * 5;
      const endX = Math.ceil((wx1 + 15) / 5) * 5;
      const shorePts = sampleWorldCurve(ctx, startX, endX, 3, shoreY);
      const wetPts = sampleWorldCurve(ctx, startX, endX, 3, wx => shoreY(wx) + 1.5);
      const surf2Pts = sampleWorldCurve(ctx, startX, endX, 3, wx => shoreY(wx) - 1.6);
      const bathyPts = sampleWorldCurve(ctx, startX, endX, 3, wx => shoreY(wx) - 6.2);
      const foamD = polylinePath(shorePts);
      const wetD = polylinePath(wetPts);
      const surf2D = polylinePath(surf2Pts);
      const bathyD = polylinePath(bathyPts);
      const bottomY = Math.max(height + 20, project([0, Math.min(wy0 - 10, -40)])[1]);
      const waterD = `${foamD} L ${shorePts[shorePts.length - 1][0].toFixed(1)} ${bottomY.toFixed(1)} L ${shorePts[0][0].toFixed(1)} ${bottomY.toFixed(1)} Z`;

      svgEl("path", { d: wetD, fill: "none", stroke: "rgba(148, 122, 80, .3)", "stroke-width": Math.max(6, 2.0 * scale), "stroke-linecap": "round", "stroke-linejoin": "round" }, layer);
      svgEl("path", { d: waterD, fill: "url(#coast-water)" }, layer);
      svgEl("path", { d: bathyD, fill: "none", stroke: "rgba(32, 74, 92, .26)", "stroke-width": 1, "stroke-dasharray": "5 4" }, layer);
      svgEl("path", { d: surf2D, fill: "none", stroke: "rgba(246, 250, 248, .38)", "stroke-width": Math.max(1, 0.16 * scale), "stroke-dasharray": `${(1.4 * scale).toFixed(1)} ${(1.3 * scale).toFixed(1)}` }, layer);
      svgEl("path", { d: foamD, fill: "none", stroke: "rgba(252, 252, 248, .72)", "stroke-width": Math.max(1.5, 0.25 * scale), "stroke-dasharray": `${(1.8 * scale).toFixed(1)} ${(0.8 * scale).toFixed(1)}` }, layer);

      // World-tile calligraphic wave crests strictly inside the sea
      const tileFt = 10;
      const gx0 = Math.floor(wx0 / tileFt) - 1, gx1 = Math.ceil(wx1 / tileFt) + 1;
      const gy0 = Math.floor(wy0 / tileFt) - 1, gy1 = Math.ceil(-9 / tileFt);
      if ((gx1 - gx0) * Math.max(0, gy1 - gy0 + 1) <= 120) {
        for (let gx = gx0; gx <= gx1; gx++) {
          for (let gy = gy0; gy <= gy1; gy++) {
            if (tileRand(seedNum, gx, gy, 31) > 0.56) continue;
            const wx = (gx + 0.2 + tileRand(seedNum, gx, gy, 32) * 0.6) * tileFt;
            const wy = (gy + 0.2 + tileRand(seedNum, gx, gy, 33) * 0.6) * tileFt;
            if (wy > shoreY(wx) - 2.4) continue;
            const [rx, ry] = project([wx, wy]);
            const rw = 1.7 * scale;
            svgEl("path", {
              d: `M ${rx - rw} ${ry} Q ${rx - rw * 0.35} ${ry - rw * 0.26} ${rx} ${ry} Q ${rx + rw * 0.35} ${ry - rw * 0.26} ${rx + rw} ${ry}`,
              fill: "none", stroke: "rgba(240, 250, 250, .42)", "stroke-width": 1.15, "stroke-linecap": "round"
            }, layer);
          }
        }
      }
    },

    ship(layer, ctx) {
      const { width, height, project, scale } = ctx;
      const { wx0, wx1 } = visibleWorldBounds(ctx);
      const deckHalfY = 11.5;
      const [, pyTop] = project([0, deckHalfY]);
      const [, pyBot] = project([0, -deckHalfY]);
      const railH = Math.max(4.5, 0.72 * scale);

      // World-locked open sea above & below the ship hull
      if (pyTop > 0) svgEl("rect", { x: 0, y: 0, width, height: Math.min(height, pyTop), fill: "rgba(34, 88, 108, .44)" }, layer);
      if (pyBot < height) svgEl("rect", { x: 0, y: Math.max(0, pyBot), width, height: Math.max(0, height - Math.max(0, pyBot)), fill: "rgba(34, 88, 108, .44)" }, layer);

      paintWorldPlanks(layer, ctx, {
        plankFt: 2.5, boardLenFt: 15, yMin: -deckHalfY, yMax: deckHalfY,
        shadeFill: "rgba(128, 92, 48, .09)",
        lightFill: "rgba(255, 248, 226, .1)",
        seamStroke: "rgba(86, 60, 32, .26)",
        nailFill: "rgba(68, 48, 24, .42)"
      });

      // Beveled timber gunwale rails at world y = ±11.5 ft + stanchion posts every 10 ft
      for (const py of [pyTop, pyBot]) {
        svgEl("rect", { x: 0, y: py - railH / 2, width, height: railH, fill: "#8f693c", stroke: "#4a3318", "stroke-width": 1.1 }, layer);
        svgEl("line", { x1: 0, y1: py - railH * 0.22, x2: width, y2: py - railH * 0.22, stroke: "rgba(246, 224, 178, .35)", "stroke-width": 0.9 }, layer);
      }
      const p0 = Math.floor(wx0 / 10) * 10, p1 = Math.ceil(wx1 / 10) * 10;
      if ((p1 - p0) / 10 <= 40) {
        for (let wx = p0; wx <= p1; wx += 10) {
          const [px] = project([wx, 0]);
          svgEl("rect", { x: px - 2.2, y: pyTop - railH * 0.62, width: 4.4, height: railH * 1.24, rx: 0.8, fill: "#6e4d26", stroke: "#3e2912", "stroke-width": 0.8 }, layer);
          svgEl("rect", { x: px - 2.2, y: pyBot - railH * 0.62, width: 4.4, height: railH * 1.24, rx: 0.8, fill: "#6e4d26", stroke: "#3e2912", "stroke-width": 0.8 }, layer);
        }
      }
    },

    indoor(layer, ctx) {
      paintWorldPlanks(layer, ctx, {
        plankFt: 2.5, boardLenFt: 15,
        shadeFill: "rgba(146, 106, 58, .08)",
        lightFill: "rgba(255, 250, 234, .12)",
        seamStroke: "rgba(114, 84, 46, .21)",
        nailFill: "rgba(92, 68, 38, .32)"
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
          if (pick >= 0.34) continue;
          const [px, py] = project([gx * tileFt + shiftFt, (gy + 1) * tileFt]);
          const w = Math.max(1, stepPx - 3);
          svgEl("rect", {
            x: px + 1.5, y: py + 1.5, width: w, height: w, rx: 1.5,
            fill: pick < 0.16 ? "rgba(126, 112, 86, .11)" : "rgba(255, 250, 238, .18)",
            stroke: "rgba(120, 108, 84, .14)", "stroke-width": 0.7
          }, layer);
          if (w >= 14) {
            svgEl("line", { x1: px + 3, y1: py + 2.8, x2: px + w - 1, y2: py + 2.8, stroke: "rgba(255, 252, 242, .35)", "stroke-width": 0.7 }, layer);
          }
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
          const w = Math.max(1, stepPx - 3);
          if (pick < 0.34) {
            svgEl("rect", {
              x: px + 1.5, y: py + 1.5, width: w, height: w, rx: 1.5,
              fill: pick < 0.16 ? "rgba(70, 64, 52, .13)" : "rgba(255, 250, 236, .16)",
              stroke: "rgba(86, 78, 64, .18)", "stroke-width": 0.75
            }, layer);
            if (w >= 14) {
              // Subtle NW highlight + SE mortar bevel
              svgEl("path", { d: `M ${px + 2.5} ${py + w} L ${px + 2.5} ${py + 2.5} L ${px + w} ${py + 2.5}`, fill: "none", stroke: "rgba(255, 250, 238, .28)", "stroke-width": 0.75 }, layer);
            }
          }
          if (pick > 0.85) {
            svgEl("path", {
              d: `M ${px + stepPx * 0.2} ${py + stepPx * 0.3} L ${px + stepPx * 0.48} ${py + stepPx * 0.56} L ${px + stepPx * 0.74} ${py + stepPx * 0.42}`,
              fill: "none", stroke: "rgba(58, 52, 42, .3)", "stroke-width": 0.9
            }, layer);
          }
        }
      }
    },

    snow(layer, ctx) {
      paintWorldWashes(layer, ctx, {
        chunkFt: 24,
        fillA: "rgba(255, 255, 255, .42)",
        fillB: "rgba(150, 180, 202, .18)",
        contourStroke: "rgba(116, 146, 168, .2)",
        chance: 0.74
      });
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
        const pts = sampleWorldCurve(ctx, startX, endX, 4, wx => baseY + Math.sin(wx * 0.06 + r) * 1.5);
        const shadePts = sampleWorldCurve(ctx, startX, endX, 4, wx => baseY - 0.8 + Math.sin(wx * 0.06 + r) * 1.5);
        const d = polylinePath(pts);
        const sd = polylinePath(shadePts);
        svgEl("path", { d: sd, fill: "none", stroke: "rgba(166, 122, 62, .22)", "stroke-width": Math.max(4, 1.45 * scale), "stroke-linecap": "round" }, layer);
        svgEl("path", { d, fill: "none", stroke: "rgba(255, 248, 220, .34)", "stroke-width": Math.max(1.2, 0.28 * scale) }, layer);
      }
    },

    swamp(layer, ctx) {
      paintWorldWashes(layer, ctx, {
        chunkFt: 18,
        fillA: "rgba(70, 98, 86, .22)",
        fillB: "rgba(104, 114, 72, .17)",
        contourStroke: "rgba(58, 82, 72, .24)",
        chance: 0.74
      });
    }
  };

  function drawFrame(svg, width, height) {
    const frame = svgEl("g", { "pointer-events": "none", opacity: 0.72 }, svg);
    // Double copperplate cartographer engraving border (architectural sharp corners, zero bubbly rx!)
    svgEl("rect", { x: 3.5, y: 3.5, width: Math.max(0, width - 7), height: Math.max(0, height - 7), fill: "none", stroke: "rgba(128, 102, 58, .55)", "stroke-width": 1.1 }, frame);
    svgEl("rect", { x: 6.5, y: 6.5, width: Math.max(0, width - 13), height: Math.max(0, height - 13), fill: "none", stroke: "rgba(148, 122, 74, .32)", "stroke-width": 0.75 }, frame);
    const c = 12;
    const corners = [
      `M 3.5 ${3.5 + c} L 3.5 3.5 L ${3.5 + c} 3.5`,
      `M ${width - 3.5 - c} 3.5 L ${width - 3.5} 3.5 L ${width - 3.5} ${3.5 + c}`,
      `M 3.5 ${height - 3.5 - c} L 3.5 ${height - 3.5} L ${3.5 + c} ${height - 3.5}`,
      `M ${width - 3.5 - c} ${height - 3.5} L ${width - 3.5} ${height - 3.5} L ${width - 3.5} ${height - 3.5 - c}`
    ];
    for (const d of corners) {
      svgEl("path", { d, fill: "none", stroke: "#a8813c", "stroke-width": 1.8, "stroke-linecap": "square" }, frame);
    }
  }

  function draw({ svg, defs, biome, width, height, minX, maxX, cell, ox, oy, project, scale, seed }) {
    const seedNum = hashSeed(seed || biome.key) || 1337;
    const ctx = { width, height, minX, maxX, cell, ox, oy, project, scale, seedNum };
    addTerrainDefs(defs, biome, ctx);
    const layer = svgEl("g", { class: "terrain-art", "pointer-events": "none" }, svg);

    svgEl("rect", { width, height, fill: "url(#mat-bg)" }, layer);
    svgEl("rect", { width, height, filter: "url(#mat-grain)", opacity: biome.grainOpacity ?? 0.055 }, layer);

    const painter = GROUND_PAINTERS[biome.key] || GROUND_PAINTERS.wilds;
    painter(layer, ctx);

    return { drawFrame: () => drawFrame(svg, width, height) };
  }

  window.battleTerrain = { detectBiome, draw, BIOMES };
})();
