"use strict";

/* Declarative Pure Ground-Surface Battle Mat Renderer
 * Single source of truth for biome detection & ground textures.
 * Map-Is-Truth: ZERO fake trees, boulders, or furniture — only flat ground surfaces!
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

  function makeRng(seedStr) {
    let s = hashSeed(seedStr || "aidm-mat") || 1337;
    return () => {
      s ^= s << 13; s ^= s >>> 17; s ^= s << 5;
      return ((s >>> 0) % 100000) / 100000;
    };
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
      grainFreq: "0.036", grainOpacity: 0.12
    },
    {
      key: "coast",
      label: "海岸水畔",
      match: /海|滩|港|码头|栈桥|岸|礁|湾|岛|湖|河畔|溪畔|渡口|浅滩/,
      bgA: "#f2e7cb", bgB: "#e4d4ad",
      gridMinor: "rgba(104, 114, 98, .2)", gridMajor: "rgba(74, 96, 94, .38)",
      accent: "#4d7c84", vignette: "rgba(24, 54, 62, .16)",
      grainFreq: "0.038", grainOpacity: 0.11
    },
    {
      key: "snow",
      label: "雪原冰川",
      match: /雪|冰|冻|寒峰|冰原|冰川/,
      bgA: "#edf2f4", bgB: "#dce5ea",
      gridMinor: "rgba(86, 108, 122, .2)", gridMajor: "rgba(62, 86, 102, .38)",
      accent: "#5e7c90", vignette: "rgba(32, 52, 68, .15)",
      grainFreq: "0.03", grainOpacity: 0.09
    },
    {
      key: "desert",
      label: "沙丘荒漠",
      match: /沙|漠|戈壁|绿洲|沙丘/,
      bgA: "#f4e5c3", bgB: "#e4cca0",
      gridMinor: "rgba(138, 106, 62, .2)", gridMajor: "rgba(116, 84, 44, .38)",
      accent: "#9a713c", vignette: "rgba(68, 44, 18, .16)",
      grainFreq: "0.042", grainOpacity: 0.12
    },
    {
      key: "swamp",
      label: "泥沼湿地",
      match: /沼|泽|泥潭|湿地|毒雾/,
      bgA: "#e1e0cb", bgB: "#cdd0b6",
      gridMinor: "rgba(84, 92, 66, .24)", gridMajor: "rgba(64, 72, 48, .42)",
      accent: "#5b6a48", vignette: "rgba(26, 36, 22, .22)",
      grainFreq: "0.04", grainOpacity: 0.14
    },
    {
      key: "dungeon",
      label: "地城石砖",
      match: /洞|窝点|地窖|矿|井|地下|堡|废墟|墓|暗道|石桥|天桥|岩架|犬舍|神殿|祭坛|塔/,
      bgA: "#e6e0d0", bgB: "#d6cebc",
      gridMinor: "rgba(92, 84, 70, .24)", gridMajor: "rgba(74, 66, 54, .44)",
      accent: "#6e6556", vignette: "rgba(30, 27, 22, .22)",
      grainFreq: "0.045", grainOpacity: 0.16
    },
    {
      key: "indoor",
      label: "室内木堂",
      match: /屋|房|厅|室|酒馆|旅馆|客栈|店|商行|铺|宅|庄园|书房|厨房|卧室|阁楼|仓库|大厅/,
      bgA: "#f2e8d2", bgB: "#e3d3b4",
      gridMinor: "rgba(122, 96, 62, .22)", gridMajor: "rgba(96, 72, 44, .4)",
      accent: "#8a6840", vignette: "rgba(44, 30, 14, .18)",
      grainFreq: "0.032", grainOpacity: 0.11
    },
    {
      key: "town",
      label: "城镇街巷",
      match: /镇|城|村|街|巷|广场|集市|城门|院|凡达林/,
      bgA: "#efe7d6", bgB: "#dfd4bc",
      gridMinor: "rgba(112, 100, 78, .22)", gridMajor: "rgba(90, 78, 58, .4)",
      accent: "#837155", vignette: "rgba(42, 34, 22, .16)",
      grainFreq: "0.038", grainOpacity: 0.13
    },
    {
      key: "road",
      label: "林间商路",
      match: /路|道|径|途|关|驿|货车|牛车|马车|营地/,
      bgA: "#efeada", bgB: "#e0d9c0",
      gridMinor: "rgba(104, 110, 82, .22)", gridMajor: "rgba(78, 90, 62, .4)",
      accent: "#6c7a56", vignette: "rgba(28, 42, 28, .18)",
      grainFreq: "0.032", grainOpacity: 0.11
    },
    {
      key: "wilds",
      label: "荒野林地",
      match: null,
      bgA: "#ece9d6", bgB: "#dad9bc",
      gridMinor: "rgba(98, 108, 76, .22)", gridMajor: "rgba(72, 86, 56, .4)",
      accent: "#61754c", vignette: "rgba(26, 40, 24, .18)",
      grainFreq: "0.032", grainOpacity: 0.11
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

  function addTerrainDefs(defs, biome) {
    const grain = svgEl("filter", { id: "mat-grain", x: "0%", y: "0%", width: "100%", height: "100%" }, defs);
    svgEl("feTurbulence", { type: "fractalNoise", baseFrequency: biome.grainFreq || "0.032", numOctaves: 3, seed: 7, result: "noise" }, grain);
    svgEl("feColorMatrix", { type: "saturate", values: "0.18", in: "noise", result: "desat" }, grain);

    const torch = svgEl("radialGradient", { id: "torch-pool", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#f6c166", "stop-opacity": "0.28" }, torch);
    svgEl("stop", { offset: "55%", "stop-color": "#d88a36", "stop-opacity": "0.1" }, torch);
    svgEl("stop", { offset: "100%", "stop-color": "#d88a36", "stop-opacity": "0" }, torch);

    const sun = svgEl("radialGradient", { id: "sun-dapple", cx: "50%", cy: "50%", r: "50%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#fff8dc", "stop-opacity": "0.22" }, sun);
    svgEl("stop", { offset: "100%", "stop-color": "#fff8dc", "stop-opacity": "0" }, sun);

    const sea = svgEl("linearGradient", { id: "coast-water", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": "#89c0c4", "stop-opacity": "0.34" }, sea);
    svgEl("stop", { offset: "45%", "stop-color": "#4f8fa0", "stop-opacity": "0.52" }, sea);
    svgEl("stop", { offset: "100%", "stop-color": "#2f677b", "stop-opacity": "0.7" }, sea);
  }

  function drawGrassBlade(parent, x, y, s) {
    svgEl("path", {
      d: `M ${x - s} ${y + s * 0.4} Q ${x - s * 0.4} ${y - s * 0.5} ${x - s * 0.2} ${y - s * 0.9} M ${x} ${y + s * 0.5} Q ${x + s * 0.1} ${y - s * 0.4} ${x + s * 0.3} ${y - s} M ${x + s * 0.6} ${y + s * 0.4} Q ${x + s * 0.8} ${y - s * 0.3} ${x + s} ${y - s * 0.6}`,
      fill: "none", stroke: "rgba(74, 98, 60, .34)", "stroke-width": 1, "stroke-linecap": "round"
    }, parent);
  }

  function paintMeadowBase(layer, ctx) {
    const { width, height, rng } = ctx;
    for (let i = 0; i < 6; i++) {
      const px = width * (0.1 + rng() * 0.8);
      const py = height * (0.1 + rng() * 0.8);
      svgEl("ellipse", {
        cx: px, cy: py, rx: 48 + rng() * 64, ry: 26 + rng() * 38,
        fill: i % 2 ? "rgba(104, 126, 76, .12)" : "rgba(154, 138, 96, .1)",
        transform: `rotate(${Math.round(rng() * 50 - 25)} ${px} ${py})`
      }, layer);
    }
  }

  const GROUND_PAINTERS = {
    road(layer, ctx) {
      const { width, height, minX, maxX, project, scale, rng } = ctx;
      paintMeadowBase(layer, ctx);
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

      for (let i = 0; i < 22; i++) {
        const gx = 16 + rng() * Math.max(40, width - 32);
        const gy = 26 + rng() * Math.max(40, height - 52);
        if (Math.abs(gy - ry0) < band * 0.45) {
          svgEl("circle", { cx: gx, cy: gy, r: 0.9 + rng() * 1.4, fill: "rgba(116, 98, 68, .32)" }, layer);
        } else {
          drawGrassBlade(layer, gx, gy, 3 + rng() * 2.2);
        }
      }
      svgEl("circle", { cx: width * 0.34, cy: height * 0.48, r: Math.min(width, height) * 0.28, fill: "url(#sun-dapple)" }, layer);
      svgEl("circle", { cx: width * 0.68, cy: height * 0.52, r: Math.min(width, height) * 0.24, fill: "url(#sun-dapple)" }, layer);
    },

    wilds(layer, ctx) {
      const { width, height, rng } = ctx;
      paintMeadowBase(layer, ctx);
      for (let i = 0; i < 26; i++) {
        const gx = 16 + rng() * Math.max(40, width - 32);
        const gy = 26 + rng() * Math.max(40, height - 52);
        if (rng() < 0.22) {
          svgEl("circle", { cx: gx, cy: gy, r: 0.9 + rng() * 1.4, fill: "rgba(116, 104, 76, .3)" }, layer);
        } else {
          drawGrassBlade(layer, gx, gy, 3 + rng() * 2.4);
        }
      }
      svgEl("circle", { cx: width * 0.38, cy: height * 0.42, r: Math.min(width, height) * 0.3, fill: "url(#sun-dapple)" }, layer);
      svgEl("circle", { cx: width * 0.72, cy: height * 0.58, r: Math.min(width, height) * 0.24, fill: "url(#sun-dapple)" }, layer);
    },

    coast(layer, ctx) {
      const { width, height, rng } = ctx;
      // Soft sand washes across the beach side
      for (let i = 0; i < 5; i++) {
        const px = width * (0.1 + rng() * 0.8);
        const py = height * (0.12 + rng() * 0.48);
        svgEl("ellipse", {
          cx: px, cy: py, rx: 52 + rng() * 68, ry: 22 + rng() * 30,
          fill: i % 2 ? "rgba(196, 168, 114, .14)" : "rgba(255, 248, 224, .18)"
        }, layer);
      }
      // Curved shallow coastal shoreline along lower edge (pure water surface, zero fake rocks)
      const yBase = height * 0.74;
      const waveA = `M 0 ${yBase - 8} Q ${width * 0.28} ${yBase - 24} ${width * 0.55} ${yBase - 6} T ${width} ${yBase - 12} L ${width} ${height} L 0 ${height} Z`;
      const foamLine = `M 0 ${yBase - 8} Q ${width * 0.28} ${yBase - 24} ${width * 0.55} ${yBase - 6} T ${width} ${yBase - 12}`;
      const wetSand = `M 0 ${yBase - 18} Q ${width * 0.28} ${yBase - 34} ${width * 0.55} ${yBase - 16} T ${width} ${yBase - 22}`;
      svgEl("path", { d: wetSand, fill: "none", stroke: "rgba(154, 130, 88, .28)", "stroke-width": 16, "stroke-linecap": "round" }, layer);
      svgEl("path", { d: waveA, fill: "url(#coast-water)" }, layer);
      svgEl("path", { d: foamLine, fill: "none", stroke: "rgba(250, 252, 248, .66)", "stroke-width": 2.4, "stroke-dasharray": "16 8 6 7" }, layer);
      // Gentle water ripples inside the surf
      for (let i = 0; i < 6; i++) {
        const rx = width * (0.08 + i * 0.16 + rng() * 0.05);
        const ry = yBase + 14 + rng() * Math.max(12, height - yBase - 26);
        svgEl("path", {
          d: `M ${rx - 14} ${ry} Q ${rx} ${ry - 3.5} ${rx + 14} ${ry}`,
          fill: "none", stroke: "rgba(235, 248, 248, .38)", "stroke-width": 1.2, "stroke-linecap": "round"
        }, layer);
      }
      // Fine beach pebbles on dry sand
      for (let i = 0; i < 18; i++) {
        const sx = 16 + rng() * Math.max(40, width - 32);
        const sy = 22 + rng() * Math.max(30, yBase - 46);
        svgEl("circle", { cx: sx, cy: sy, r: 0.8 + rng() * 1.4, fill: "rgba(136, 114, 78, .3)" }, layer);
      }
      svgEl("circle", { cx: width * 0.42, cy: height * 0.34, r: Math.min(width, height) * 0.3, fill: "url(#sun-dapple)" }, layer);
    },

    ship(layer, ctx) {
      const { width, height, cell, oy, rng } = ctx;
      const waterMargin = Math.max(18, Math.min(34, height * 0.11));
      // Open sea strips outside top & bottom gunwale rails
      svgEl("rect", { x: 0, y: 0, width, height: waterMargin, fill: "rgba(44, 102, 120, .38)" }, layer);
      svgEl("rect", { x: 0, y: height - waterMargin, width, height: waterMargin, fill: "rgba(44, 102, 120, .38)" }, layer);
      // Staggered ship deck timber planks between gunwales
      const plankH = Math.max(11, Math.min(18, cell * 0.5));
      const startY = waterMargin + ((oy % plankH) + plankH) % plankH - plankH;
      for (let y = startY; y < height - waterMargin; y += plankH) {
        const top = Math.max(waterMargin, y);
        const h = Math.min(height - waterMargin, y + plankH) - top;
        if (h <= 0) continue;
        if (rng() < 0.35) svgEl("rect", { x: 0, y: top, width, height: h, fill: "rgba(136, 98, 52, .08)" }, layer);
        svgEl("line", { x1: 0, y1: top, x2: width, y2: top, stroke: "rgba(92, 66, 36, .22)", "stroke-width": 0.9 }, layer);
        const seam = 26 + rng() * Math.max(40, width - 52);
        svgEl("line", { x1: seam, y1: top, x2: seam, y2: top + h, stroke: "rgba(92, 66, 36, .24)", "stroke-width": 0.9 }, layer);
      }
      // Gunwale timber rails
      svgEl("rect", { x: 0, y: waterMargin - 3, width, height: 6, fill: "#8f693c", stroke: "#51391c", "stroke-width": 1 }, layer);
      svgEl("rect", { x: 0, y: height - waterMargin - 3, width, height: 6, fill: "#8f693c", stroke: "#51391c", "stroke-width": 1 }, layer);
    },

    indoor(layer, ctx) {
      const { width, height, cell, oy, rng } = ctx;
      const step = Math.max(13, Math.min(20, cell * 0.55));
      const startY = ((oy % step) + step) % step - step;
      for (let y = startY; y < height + step; y += step) {
        if (rng() < 0.36) {
          svgEl("rect", { x: 0, y, width, height: step, fill: "rgba(148, 108, 60, .07)" }, layer);
        }
        svgEl("line", { x1: 0, y1: y, x2: width, y2: y, stroke: "rgba(116, 86, 48, .18)", "stroke-width": 0.85 }, layer);
        for (let k = 0; k < 2; k++) {
          const jointX = 24 + rng() * Math.max(40, width - 48);
          svgEl("line", { x1: jointX, y1: y, x2: jointX, y2: y + step, stroke: "rgba(116, 86, 48, .2)", "stroke-width": 0.9 }, layer);
        }
      }
      // Subtle perimeter interior wall shadow trim
      svgEl("rect", { x: 8, y: 8, width: Math.max(0, width - 16), height: Math.max(0, height - 16), rx: 3, fill: "none", stroke: "rgba(74, 52, 30, .24)", "stroke-width": 5 }, layer);
      for (const [lx, ly] of [[width * 0.16, height * 0.24], [width * 0.84, height * 0.76]]) {
        svgEl("circle", { cx: lx, cy: ly, r: 78, fill: "url(#torch-pool)" }, layer);
      }
    },

    town(layer, ctx) {
      const { width, height, cell, ox, oy, rng } = ctx;
      const step = Math.max(18, cell);
      const startX = ((ox % step) + step) % step - step;
      const startY = ((oy % step) + step) % step - step;
      for (let y = startY, row = 0; y < height + step; y += step, row++) {
        const shift = (row % 2) * (step * 0.5);
        for (let x = startX - shift; x < width + step; x += step) {
          const pick = rng();
          if (pick < 0.28) {
            svgEl("rect", {
              x: x + 1.5, y: y + 1.5, width: step - 3, height: step - 3, rx: 2,
              fill: pick < 0.13 ? "rgba(126, 112, 86, .1)" : "rgba(255, 250, 238, .14)"
            }, layer);
          }
        }
      }
      for (const [lx, ly] of [[width * 0.18, height * 0.26], [width * 0.82, height * 0.74]]) {
        svgEl("circle", { cx: lx, cy: ly, r: 72, fill: "url(#torch-pool)" }, layer);
      }
    },

    dungeon(layer, ctx) {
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
    },

    snow(layer, ctx) {
      const { width, height, rng } = ctx;
      for (let i = 0; i < 6; i++) {
        const px = width * (0.1 + rng() * 0.8);
        const py = height * (0.12 + rng() * 0.76);
        svgEl("ellipse", {
          cx: px, cy: py, rx: 56 + rng() * 72, ry: 18 + rng() * 26,
          fill: i % 2 ? "rgba(255, 255, 255, .36)" : "rgba(154, 182, 202, .16)",
          transform: `rotate(${Math.round(rng() * 30 - 15)} ${px} ${py})`
        }, layer);
      }
      for (let i = 0; i < 10; i++) {
        const sx = width * rng();
        const sy = height * rng();
        svgEl("path", {
          d: `M ${sx - 18} ${sy} Q ${sx} ${sy - 4} ${sx + 18} ${sy - 1}`,
          fill: "none", stroke: "rgba(128, 158, 180, .28)", "stroke-width": 1.1
        }, layer);
      }
    },

    desert(layer, ctx) {
      const { width, height, rng } = ctx;
      for (let i = 0; i < 7; i++) {
        const y = height * (0.12 + i * 0.13);
        const amp = 10 + rng() * 14;
        svgEl("path", {
          d: `M 0 ${y} Q ${width * 0.32} ${y - amp} ${width * 0.64} ${y} T ${width} ${y - amp * 0.5}`,
          fill: "none", stroke: "rgba(176, 134, 72, .22)", "stroke-width": 12, "stroke-linecap": "round"
        }, layer);
        svgEl("path", {
          d: `M 0 ${y - 2} Q ${width * 0.32} ${y - amp - 2} ${width * 0.64} ${y - 2} T ${width} ${y - amp * 0.5 - 2}`,
          fill: "none", stroke: "rgba(255, 246, 214, .28)", "stroke-width": 2.4
        }, layer);
      }
    },

    swamp(layer, ctx) {
      const { width, height, rng } = ctx;
      for (let i = 0; i < 6; i++) {
        const px = width * (0.12 + rng() * 0.76);
        const py = height * (0.14 + rng() * 0.72);
        svgEl("ellipse", {
          cx: px, cy: py, rx: 34 + rng() * 48, ry: 18 + rng() * 28,
          fill: i % 2 ? "rgba(74, 98, 86, .2)" : "rgba(104, 112, 72, .16)",
          stroke: i % 2 ? "rgba(62, 82, 70, .18)" : null, "stroke-width": 1
        }, layer);
      }
      for (let i = 0; i < 16; i++) {
        drawGrassBlade(layer, 18 + rng() * Math.max(40, width - 36), 24 + rng() * Math.max(40, height - 48), 2.8 + rng() * 2);
      }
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
    addTerrainDefs(defs, biome);
    const rng = makeRng(seed || biome.key);
    const layer = svgEl("g", { class: "terrain-art", "pointer-events": "none" }, svg);

    svgEl("rect", { width, height, fill: "url(#mat-bg)" }, layer);
    svgEl("rect", { width, height, filter: "url(#mat-grain)", opacity: biome.grainOpacity ?? 0.11 }, layer);

    const ctx = { width, height, minX, maxX, cell, ox, oy, project, scale, rng };
    const painter = GROUND_PAINTERS[biome.key] || GROUND_PAINTERS.wilds;
    painter(layer, ctx);

    return { drawFrame: () => drawFrame(svg, width, height) };
  }

  window.battleTerrain = { detectBiome, draw, BIOMES };
})();
