"use strict";

/* Declarative Footprint-Scaled Hand-Inked & Watercolor Scene Entity Renderer
 * Renders real battlefield objects (indoor, coastal, ship, dungeon, wilds & arbitrary AI props)
 * on propLayer strictly beneath unit tokens, using true [length, width] grid proportions
 * and a consistent NW sunlit / SE sepia-shadow cartographer light angle.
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

  const KIND_STYLE = {
    cover: { fill: "#b6aa94", stroke: "#584f3f", inner: "#ccc2ae", accent: "#6e634f" },
    container: { fill: "#b88f56", stroke: "#593e1e", inner: "#cca66f", accent: "#78562b" },
    hazard: { fill: "#a84a32", stroke: "#5c2014", inner: "#c7684a", accent: "#f2a438" },
    light: { fill: "#c99646", stroke: "#694818", inner: "#e0b363", accent: "#fff0b3" },
    mechanism: { fill: "#c2a567", stroke: "#5b4822", inner: "#d8bf87", accent: "#4d3c19" },
    terrain: { fill: "#9e9882", stroke: "#575445", inner: "#b4ae98", accent: "#6c6856" },
    door: { fill: "#8f6132", stroke: "#4a3016", inner: "#a87743", accent: "#ecc978" },
    prop: { fill: "#c5b595", stroke: "#645740", inner: "#d8cab0", accent: "#78694e" }
  };

  const SHADOW = "rgba(28, 24, 16, .22)";

  function rotatedGroup(body, flipped, deg, x, y) {
    return svgEl("g", flipped ? { transform: `rotate(${deg} ${x} ${y})` } : {}, body);
  }

  // Ordered declarative prop renderers — add new prop families without touching tactical.js
  const PROP_RENDERERS = [
    {
      test: (_, name) => /响动/.test(name),
      draw({ body, x, y }) {
        for (const r of [5, 10, 15]) {
          svgEl("circle", { cx: x, cy: y, r, fill: "none", stroke: "#9c6d2c", "stroke-width": r === 5 ? 1.5 : 1, opacity: r === 5 ? .88 : r === 10 ? .52 : .28, "stroke-dasharray": r > 5 ? "3 2" : null }, body);
        }
        svgEl("circle", { cx: x, cy: y, r: 2.5, fill: "#9c6d2c" }, body);
      }
    },
    {
      test: (obj, _, kind) => kind === "loot" || !!obj.loot,
      draw({ body, x, y }) {
        svgEl("ellipse", { cx: x + 1.5, cy: y + 4.5, rx: 7, ry: 3.5, fill: SHADOW }, body);
        svgEl("circle", { cx: x, cy: y, r: 6.5, fill: "#d9a944", stroke: "#694a12", "stroke-width": 1.3 }, body);
        svgEl("polygon", { points: `${x},${y - 4.2} ${x + 1.4},${y - 1.2} ${x + 4.2},${y} ${x + 1.4},${y + 1.2} ${x},${y + 4.2} ${x - 1.4},${y + 1.2} ${x - 4.2},${y} ${x - 1.4},${y - 1.2}`, fill: "#fff7d6" }, body);
      }
    },
    {
      test: (_, name, kind) => kind === "door" || /门|闸/.test(name),
      draw({ body, x, y, pw, ph, opened }) {
        const dw = Math.max(18, pw * 0.85), dh = Math.max(7, Math.min(12, ph));
        if (opened) {
          svgEl("rect", { x: x - dw / 2, y: y - 7, width: dw, height: 14, rx: 1, fill: "none", stroke: "#7a5b35", "stroke-width": 1.15, "stroke-dasharray": "3 2" }, body);
          svgEl("line", { x1: x - dw / 2 + 1, y1: y + 6, x2: x + dw * 0.25, y2: y - 6, stroke: "#8a5f2f", "stroke-width": 2.8, "stroke-linecap": "round" }, body);
          svgEl("circle", { cx: x - dw / 2 + 1, cy: y + 6, r: 1.5, fill: "#4a3016" }, body);
        } else {
          svgEl("rect", { x: x - dw / 2 + 1.5, y: y - dh / 2 + 2, width: dw, height: dh, rx: 1.2, fill: SHADOW }, body);
          svgEl("rect", { x: x - dw / 2, y: y - dh / 2, width: dw, height: dh, rx: 1.2, fill: "#8c5f30", stroke: "#4a3016", "stroke-width": 1.35 }, body);
          svgEl("line", { x1: x - dw / 2 + 2, y1: y - dh / 2 + 1.5, x2: x + dw / 2 - 2, y2: y - dh / 2 + 1.5, stroke: "rgba(252, 232, 190, .35)", "stroke-width": 0.9 }, body);
          svgEl("circle", { cx: x + dw * 0.28, cy: y, r: 1.7, fill: "#ecc978", stroke: "#5c4119", "stroke-width": 0.6 }, body);
        }
      }
    },
    {
      test: (_, name) => /窗/.test(name),
      draw({ body, x, y, pw, ph, opened }) {
        const w = Math.max(18, pw * 0.86), h = Math.max(6, Math.min(11, ph));
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1, fill: opened ? "rgba(182, 220, 232, .32)" : "#b7d8e2", stroke: "#5c462c", "stroke-width": 1.35, "stroke-dasharray": opened ? "3 2" : null }, body);
        svgEl("line", { x1: x, y1: y - h / 2, x2: x, y2: y + h / 2, stroke: "#5c462c", "stroke-width": 1.1 }, body);
        if (!opened) svgEl("line", { x1: x - w * 0.35, y1: y - h * 0.2, x2: x - w * 0.12, y2: y + h * 0.2, stroke: "rgba(255, 255, 255, .65)", "stroke-width": 1 }, body);
      }
    },
    {
      test: (_, name) => /梯|阶/.test(name),
      draw({ body, x, y, pw, ph }) {
        const w = Math.max(22, pw * 0.88), h = Math.max(14, ph * 0.84);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 1.5, fill: SHADOW }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#b8a789", stroke: "#5e513e", "stroke-width": 1.3 }, body);
        const steps = Math.max(4, Math.min(7, Math.round(w / 6)));
        for (let i = 1; i < steps; i++) {
          const sx = x - w / 2 + (w * i) / steps;
          svgEl("line", { x1: sx, y1: y - h / 2 + 1, x2: sx, y2: y + h / 2 - 1, stroke: "#6f614b", "stroke-width": 1.05 }, body);
          svgEl("line", { x1: sx + 1, y1: y - h / 2 + 1, x2: sx + 1, y2: y + h / 2 - 1, stroke: "rgba(255, 250, 236, .35)", "stroke-width": 0.7 }, body);
        }
        svgEl("path", { d: `M ${x - w * 0.25} ${y} L ${x + w * 0.26} ${y} M ${x + w * 0.14} ${y - 3} L ${x + w * 0.26} ${y} L ${x + w * 0.14} ${y + 3}`, fill: "none", stroke: "#4a3e2c", "stroke-width": 1.2, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name, kind) => kind === "mechanism" || /绞盘|船锚|铁锚|拉杆|机关|吊钟|警钟|滑轮/.test(name),
      draw({ body, x, y }) {
        svgEl("ellipse", { cx: x + 1.8, cy: y + 2.5, rx: 8.5, ry: 7.5, fill: SHADOW }, body);
        svgEl("circle", { cx: x, cy: y, r: 8.2, fill: "#c6a664", stroke: "#5e4921", "stroke-width": 1.35 }, body);
        svgEl("circle", { cx: x, cy: y, r: 5.8, fill: "none", stroke: "rgba(92, 70, 30, .42)", "stroke-width": 0.85, "stroke-dasharray": "2 2" }, body);
        svgEl("circle", { cx: x, cy: y, r: 3.1, fill: "#7a5e2a", stroke: "#4a3818", "stroke-width": 0.8 }, body);
        svgEl("line", { x1: x, y1: y, x2: x + 7.5, y2: y - 7.5, stroke: "#4a3818", "stroke-width": 2.1, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name) => /船舷|矮墙|石墙|木墙|围墙|栅栏|栏杆/.test(name),
      draw({ body, name, x, y, pw, ph }) {
        const w = Math.max(20, pw * 0.92), h = Math.max(8, Math.min(16, ph * 0.8));
        const wood = /栅|栏|船舷|木/.test(name);
        svgEl("rect", { x: x - w / 2 + 1.8, y: y - h / 2 + 2.4, width: w, height: h, rx: 1.2, fill: SHADOW }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.2, fill: wood ? "#9b7242" : "#9c9484", stroke: wood ? "#4f361a" : "#504a3e", "stroke-width": 1.35 }, body);
        svgEl("line", { x1: x - w / 2 + 1.5, y1: y - h / 2 + 1.4, x2: x + w / 2 - 1.5, y2: y - h / 2 + 1.4, stroke: "rgba(255, 248, 226, .35)", "stroke-width": 0.9 }, body);
        const joints = wood ? [-0.3, 0, 0.3] : [-0.25, 0.25];
        for (const f of joints) {
          svgEl("line", { x1: x + w * f, y1: y - h / 2, x2: x + w * f, y2: y + h / 2, stroke: wood ? "#5d3f1d" : "#6a6354", "stroke-width": 1 }, body);
        }
      }
    },
    {
      test: (obj, name, kind) => kind === "light" || kind === "hazard" || /壁炉|火炉|火盆|篝火|火堆|吊灯|油灯|灯柱|火把|油洼|酸池|毒雾|熔岩/.test(name),
      draw({ body, obj, name, x, y, pw, ph, rad }) {
        const isAcid = /酸|毒/.test(name);
        const lit = !isAcid && (obj.hazard || /燃|亮|火|壁炉|火炉/.test((obj.state || "") + name));
        if (/壁炉|火炉/.test(name)) {
          const w = Math.max(20, pw * 0.86), h = Math.max(14, ph * 0.74);
          if (lit) svgEl("ellipse", { cx: x, cy: y + h * 0.22, rx: w * 0.85, ry: h * 0.82, fill: "rgba(244, 168, 56, .18)" }, body);
          svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 1.5, fill: SHADOW }, body);
          svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#8f6753", stroke: "#473026", "stroke-width": 1.35 }, body);
          svgEl("line", { x1: x - w / 2 + 2, y1: y - h / 2 + 1.5, x2: x + w / 2 - 2, y2: y - h / 2 + 1.5, stroke: "rgba(250, 228, 198, .35)", "stroke-width": 0.9 }, body);
          svgEl("rect", { x: x - w * 0.34, y: y - h * 0.28, width: w * 0.68, height: h * 0.56, rx: 1.2, fill: "#341e15" }, body);
          svgEl("ellipse", { cx: x, cy: y, rx: w * 0.23, ry: h * 0.22, fill: "#f2a438", stroke: "#d95620", "stroke-width": 1 }, body);
          svgEl("circle", { cx: x, cy: y, r: Math.min(w, h) * 0.12, fill: "#fff2b2" }, body);
          return;
        }
        const br = Math.max(8, Math.min(15, rad * 0.62));
        if (lit) svgEl("circle", { cx: x, cy: y, r: br * 1.75, fill: "rgba(244, 168, 56, .17)" }, body);
        svgEl("ellipse", { cx: x + 1.8, cy: y + br * 0.55, rx: br * 0.96, ry: br * 0.46, fill: SHADOW }, body);
        svgEl("circle", { cx: x, cy: y, r: br, fill: isAcid ? "#496d38" : obj.hazard ? "#8f381b" : "#6f604e", stroke: "#3b2c1d", "stroke-width": 1.35 }, body);
        if (isAcid) {
          svgEl("circle", { cx: x - br * 0.28, cy: y - br * 0.18, r: br * 0.24, fill: "#a4d464", opacity: 0.85 }, body);
          svgEl("circle", { cx: x + br * 0.26, cy: y + br * 0.16, r: br * 0.18, fill: "#c6ec86", opacity: 0.85 }, body);
        } else if (lit) {
          svgEl("line", { x1: x - br * 0.5, y1: y + br * 0.35, x2: x + br * 0.5, y2: y - br * 0.35, stroke: "#472c18", "stroke-width": 2, "stroke-linecap": "round" }, body);
          svgEl("line", { x1: x - br * 0.5, y1: y - br * 0.35, x2: x + br * 0.5, y2: y + br * 0.35, stroke: "#472c18", "stroke-width": 2, "stroke-linecap": "round" }, body);
          svgEl("path", { d: `M ${x} ${y - br * 0.82} C ${x + br * 0.55} ${y - 1} ${x + br * 0.45} ${y + br * 0.5} ${x} ${y + br * 0.6} C ${x - br * 0.45} ${y + br * 0.5} ${x - br * 0.55} ${y - 1} ${x} ${y - br * 0.82} Z`, fill: "#f2a438", stroke: "#d95620", "stroke-width": .9 }, body);
          svgEl("circle", { cx: x, cy: y + br * 0.1, r: br * 0.22, fill: "#fff2b6" }, body);
        }
      }
    },
    {
      test: (_, name) => /(?:渔|帆|小|木|划|渡|驳)?[船舟艇筏](?!舷|锚|舱|板)/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(30, pw * 0.92), h = Math.max(16, ph * 0.86);
        const bg = rotatedGroup(body, flipped, -16, x, y);
        const hull = `M ${x + w * 0.52} ${y} Q ${x + w * 0.26} ${y - h * 0.52} ${x - w * 0.34} ${y - h * 0.44} L ${x - w * 0.48} ${y - h * 0.28} L ${x - w * 0.48} ${y + h * 0.28} L ${x - w * 0.34} ${y + h * 0.44} Q ${x + w * 0.26} ${y + h * 0.52} ${x + w * 0.52} ${y} Z`;
        svgEl("path", { d: hull, transform: "translate(2.4 3.2)", fill: SHADOW }, bg);
        svgEl("path", { d: hull, fill: "#9e7342", stroke: "#4c3216", "stroke-width": 1.45 }, bg);
        const inner = `M ${x + w * 0.38} ${y} Q ${x + w * 0.18} ${y - h * 0.36} ${x - w * 0.3} ${y - h * 0.3} L ${x - w * 0.38} ${y - h * 0.18} L ${x - w * 0.38} ${y + h * 0.18} L ${x - w * 0.3} ${y + h * 0.3} Q ${x + w * 0.18} ${y + h * 0.36} ${x + w * 0.38} ${y} Z`;
        svgEl("path", { d: inner, fill: "#c8a370", stroke: "#6d4c26", "stroke-width": 0.9 }, bg);
        // Interior deck seam + hull ribs + stowed wooden oar
        svgEl("line", { x1: x - w * 0.34, y1: y, x2: x + w * 0.32, y2: y, stroke: "rgba(92, 62, 28, .35)", "stroke-width": 0.8 }, bg);
        for (const f of [-0.18, 0.12]) {
          svgEl("rect", { x: x + w * f - 2, y: y - h * 0.34, width: 4, height: h * 0.68, rx: 0.8, fill: "#8c6234", stroke: "#4f361a", "stroke-width": 0.8 }, bg);
        }
        svgEl("line", { x1: x - w * 0.28, y1: y - h * 0.2, x2: x + w * 0.22, y2: y - h * 0.14, stroke: "#64441e", "stroke-width": 1.35, "stroke-linecap": "round" }, bg);
      }
    },
    {
      test: (_, name) => /码头|栈桥|木桥|石桥|绳桥|桥/.test(name),
      draw({ body, name, x, y, pw, ph }) {
        const w = Math.max(26, pw * 0.92), h = Math.max(15, ph * 0.86);
        const stone = /石桥/.test(name);
        svgEl("rect", { x: x - w / 2 + 2.2, y: y - h / 2 + 2.8, width: w, height: h, rx: 1.5, fill: SHADOW }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: stone ? "#b3aa98" : "#b5905c", stroke: stone ? "#5c5548" : "#5c4220", "stroke-width": 1.35 }, body);
        const planks = Math.max(4, Math.min(8, Math.round(w / 8)));
        for (let i = 1; i < planks; i++) {
          const px = x - w / 2 + (w * i) / planks;
          svgEl("line", { x1: px, y1: y - h / 2 + 1, x2: px, y2: y + h / 2 - 1, stroke: stone ? "#787061" : "#74542b", "stroke-width": 0.95 }, body);
        }
        if (!stone) {
          for (const [px, py] of [[-w * 0.42, -h * 0.42], [w * 0.42, -h * 0.42], [-w * 0.42, h * 0.42], [w * 0.42, h * 0.42]]) {
            svgEl("circle", { cx: x + px, cy: y + py, r: 2.3, fill: "#5a3d1c", stroke: "#3b260f", "stroke-width": 0.7 }, body);
          }
        }
      }
    },
    {
      test: (_, name) => /货车|马车|牛车|车/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(34, pw * 0.94), h = Math.max(18, ph * 0.88);
        const wg = rotatedGroup(body, flipped, -18, x, y);
        // Grounded NW->SE wagon cast shadow
        svgEl("rect", { x: x - w / 2 + 3, y: y - h / 2 + 4, width: w, height: h, rx: 3, fill: SHADOW }, wg);
        // Twin front draft shafts + wooden cross-yoke bar
        svgEl("line", { x1: x + w / 2 - 1, y1: y - h * 0.28, x2: x + w / 2 + 10, y2: y - h * 0.22, stroke: "#694a26", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
        svgEl("line", { x1: x + w / 2 - 1, y1: y + h * 0.28, x2: x + w / 2 + 10, y2: y + h * 0.22, stroke: "#694a26", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
        svgEl("line", { x1: x + w / 2 + 7.5, y1: y - h * 0.34, x2: x + w / 2 + 7.5, y2: y + h * 0.34, stroke: "#523819", "stroke-width": 2.1, "stroke-linecap": "round" }, wg);
        // Four iron-rimmed wooden wheels peeking out
        for (const [wx, wy] of [[-w * 0.31, -h / 2 - 2], [w * 0.27, -h / 2 - 2], [-w * 0.31, h / 2 - 0.5], [w * 0.27, h / 2 - 0.5]]) {
          svgEl("rect", { x: x + wx - 4.5, y: y + wy, width: 9, height: 2.5, rx: 0.9, fill: "#463018", stroke: "#2d1e0d", "stroke-width": 0.6 }, wg);
        }
        // Timber wagon frame + plank floorbed
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#a47a44", stroke: "#4c3316", "stroke-width": 1.45 }, wg);
        svgEl("rect", { x: x - w / 2 + 2.2, y: y - h / 2 + 2.2, width: w - 4.4, height: h - 4.4, rx: 1, fill: "#c29c64", stroke: "#75542b", "stroke-width": 0.85 }, wg);
        // Arched canvas tarp with NW sunlit crown, SE fold shade & 3 structural wooden hoop seams
        const tx = x - w * 0.42, tw = w * 0.56, ty = y - h * 0.36, th = h * 0.72;
        svgEl("rect", { x: tx, y: ty, width: tw, height: th, rx: 2.2, fill: "#ebe1c7", stroke: "#7d6b4a", "stroke-width": 1 }, wg);
        svgEl("rect", { x: tx + 1, y: y + th * 0.04, width: tw - 2, height: th * 0.44, rx: 1, fill: "rgba(138, 118, 82, .22)" }, wg);
        svgEl("line", { x1: tx + 2, y1: y - th * 0.18, x2: tx + tw - 2, y2: y - th * 0.18, stroke: "rgba(255, 253, 245, .75)", "stroke-width": 1.4, "stroke-linecap": "round" }, wg);
        for (const f of [0.25, 0.52, 0.78]) {
          svgEl("line", { x1: tx + tw * f, y1: ty + 0.8, x2: tx + tw * f, y2: ty + th - 0.8, stroke: "rgba(116, 98, 68, .5)", "stroke-width": 0.9 }, wg);
        }
        // Front wooden driver bench + cargo lashings
        svgEl("rect", { x: x + w * 0.18, y: y - h * 0.33, width: w * 0.22, height: h * 0.66, rx: 1, fill: "#956834", stroke: "#503516", "stroke-width": 0.95 }, wg);
        svgEl("line", { x1: x + w * 0.21, y1: y - h * 0.28, x2: x + w * 0.21, y2: y + h * 0.28, stroke: "rgba(246, 224, 178, .35)", "stroke-width": 0.8 }, wg);
      }
    },
    {
      test: (_, name) => /床|榻/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(22, pw * 0.88), h = Math.max(16, ph * 0.84);
        const bg = rotatedGroup(body, flipped, -12, x, y);
        svgEl("rect", { x: x - w / 2 + 2.2, y: y - h / 2 + 2.8, width: w, height: h, rx: 2, fill: SHADOW }, bg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#8e6236", stroke: "#4c3116", "stroke-width": 1.35 }, bg);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2, width: w - 4, height: h - 4, rx: 1.2, fill: "#f2ead8" }, bg);
        svgEl("rect", { x: x - w / 2 + 3.5, y: y - h * 0.3, width: w * 0.22, height: h * 0.6, rx: 1.8, fill: "#fffdf6", stroke: "#c7ba9d", "stroke-width": 0.85 }, bg);
        svgEl("rect", { x: x - w * 0.14, y: y - h / 2 + 2, width: w * 0.62 - 2, height: h - 4, rx: 1.2, fill: "#964134", stroke: "#692a20", "stroke-width": 0.9 }, bg);
        svgEl("line", { x1: x - w * 0.06, y1: y - h / 2 + 2.5, x2: x - w * 0.06, y2: y + h / 2 - 2.5, stroke: "#f0e6d2", "stroke-width": 1.4 }, bg);
      }
    },
    {
      test: (_, name) => /吧台|柜台|长桌|餐桌|圆桌|桌/.test(name),
      draw({ body, name, x, y, pw, ph, flipped }) {
        const tg = rotatedGroup(body, flipped, -15, x, y);
        if (/圆桌/.test(name)) {
          const r = Math.max(10, Math.min(24, Math.min(pw, ph) * 0.44));
          svgEl("circle", { cx: x + 2.2, cy: y + 2.8, r, fill: SHADOW }, tg);
          svgEl("circle", { cx: x, cy: y, r, fill: "#b5854b", stroke: "#563a1a", "stroke-width": 1.35 }, tg);
          svgEl("circle", { cx: x, cy: y, r: r * 0.72, fill: "none", stroke: "rgba(92, 62, 28, .34)", "stroke-width": 0.85 }, tg);
          svgEl("path", { d: `M ${x - r * 0.5} ${y - r * 0.45} A ${r * 0.7} ${r * 0.7} 0 0 1 ${x + r * 0.35} ${y - r * 0.55}`, fill: "none", stroke: "rgba(255, 244, 214, .42)", "stroke-width": 1.1 }, tg);
          return;
        }
        const w = Math.max(20, pw * 0.88), h = Math.max(11, ph * 0.8);
        svgEl("rect", { x: x - w / 2 + 2.2, y: y - h / 2 + 2.8, width: w, height: h, rx: 1.5, fill: SHADOW }, tg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#b5864c", stroke: "#563918", "stroke-width": 1.35 }, tg);
        svgEl("line", { x1: x - w / 2 + 2, y1: y - h / 2 + 1.5, x2: x + w / 2 - 2, y2: y - h / 2 + 1.5, stroke: "rgba(255, 244, 214, .38)", "stroke-width": 0.9 }, tg);
        svgEl("line", { x1: x - w / 2 + 2, y1: y, x2: x + w / 2 - 2, y2: y, stroke: "rgba(90, 58, 24, .36)", "stroke-width": 0.85 }, tg);
      }
    },
    {
      test: (_, name) => /书架|书柜|货架|衣柜|柜/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(18, pw * 0.86), h = Math.max(10, ph * 0.76);
        const sg = rotatedGroup(body, flipped, -14, x, y);
        svgEl("rect", { x: x - w / 2 + 1.8, y: y - h / 2 + 2.4, width: w, height: h, rx: 1.2, fill: SHADOW }, sg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.2, fill: "#8c5f32", stroke: "#492e14", "stroke-width": 1.35 }, sg);
        const colors = ["#98392b", "#2f5742", "#c49a48", "#3e5770"];
        const slots = Math.max(3, Math.min(6, Math.round(w / 5)));
        for (let i = 0; i < slots; i++) {
          svgEl("rect", { x: x - w / 2 + 2 + i * ((w - 4) / slots), y: y - h / 2 + 2, width: Math.max(2, (w - 4) / slots - 1), height: h - 4, fill: colors[i % colors.length], opacity: 0.82 }, sg);
        }
      }
    },
    {
      test: (_, name) => /椅|凳|沙发/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const s = Math.max(10, Math.min(18, Math.min(pw, ph) * 0.7));
        const cg = rotatedGroup(body, flipped, -25, x, y);
        svgEl("rect", { x: x - s / 2 + 1.5, y: y - s / 2 + 2, width: s, height: s, rx: 1.5, fill: SHADOW }, cg);
        svgEl("rect", { x: x - s / 2, y: y - s / 2, width: s, height: s, rx: 1.5, fill: "#b88a50", stroke: "#5c3f1d", "stroke-width": 1.2 }, cg);
        svgEl("rect", { x: x - s / 2, y: y - s / 2, width: s, height: s * 0.3, rx: 1, fill: "#7d5428" }, cg);
      }
    },
    {
      test: (_, name) => /帐|棚/.test(name),
      draw({ body, x, y, pw, ph }) {
        const w = Math.max(24, pw * 0.88), h = Math.max(20, ph * 0.86);
        svgEl("rect", { x: x - w / 2 + 2.8, y: y - h / 2 + 3.4, width: w, height: h, rx: 2, fill: SHADOW }, body);
        svgEl("polygon", { points: `${x - w / 2},${y - h / 2} ${x + w / 2},${y - h / 2} ${x + w / 2},${y + h / 2} ${x - w / 2},${y + h / 2}`, fill: "#e8dcc2", stroke: "#756548", "stroke-width": 1.35 }, body);
        svgEl("polygon", { points: `${x - w / 2},${y - h / 2} ${x + w / 2},${y - h / 2} ${x},${y}`, fill: "rgba(255, 252, 242, .45)" }, body);
        svgEl("polygon", { points: `${x - w / 2},${y + h / 2} ${x + w / 2},${y + h / 2} ${x},${y}`, fill: "rgba(116, 98, 68, .22)" }, body);
        svgEl("line", { x1: x - w * 0.34, y1: y, x2: x + w * 0.34, y2: y, stroke: "#645338", "stroke-width": 1.6, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name) => /桶/.test(name),
      draw({ body, x, y, rad, flipped }) {
        const r = Math.max(7.5, Math.min(14, rad * 0.6));
        const bg = rotatedGroup(body, flipped, -22, x, y);
        svgEl("ellipse", { cx: x + 1.8, cy: y + 2.4, rx: r, ry: flipped ? r * 0.72 : r, fill: SHADOW }, bg);
        svgEl("circle", { cx: x, cy: y, r, fill: "#a87842", stroke: "#4c3218", "stroke-width": 1.35 }, bg);
        svgEl("circle", { cx: x, cy: y, r: r * 0.72, fill: "none", stroke: "#524236", "stroke-width": 1.1 }, bg);
        svgEl("line", { x1: x - r * 0.52, y1: y, x2: x + r * 0.52, y2: y, stroke: "rgba(74, 48, 22, .4)", "stroke-width": 0.8 }, bg);
        svgEl("circle", { cx: x + r * 0.28, cy: y - r * 0.24, r: 1.2, fill: "#462e14" }, bg);
      }
    },
    {
      test: (_, name, kind) => kind === "container" || /箱|筐|袋/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(16, pw * 0.78), h = Math.max(13, ph * 0.76);
        const cg = rotatedGroup(body, flipped, -15, x, y);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.6, width: w, height: h, rx: 1.5, fill: SHADOW }, cg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#b58b52", stroke: "#5c4020", "stroke-width": 1.35 }, cg);
        svgEl("line", { x1: x - w / 2 + 1.5, y1: y - h / 2 + 1.5, x2: x + w / 2 - 1.5, y2: y + h / 2 - 1.5, stroke: "rgba(98, 68, 32, .45)", "stroke-width": 0.9 }, cg);
        svgEl("line", { x1: x - w / 2 + 1.5, y1: y, x2: x + w / 2 - 1.5, y2: y, stroke: "#715129", "stroke-width": 0.95 }, cg);
      }
    },
    {
      test: (_, name) => /大树|古树|松树|橡树|椰树|棕榈|树冠|树/.test(name) && !/树丛|树篱/.test(name),
      draw({ body, name, x, y, rad }) {
        const tr = Math.max(16, Math.min(36, rad * 0.86));
        svgEl("ellipse", { cx: x + tr * 0.26, cy: y + tr * 0.34, rx: tr * 1.06, ry: tr * 0.76, fill: "rgba(22, 30, 18, .22)" }, body);
        if (/椰|棕榈/.test(name)) {
          const fronds = 7;
          for (let i = 0; i < fronds; i++) {
            const ang = (i * Math.PI * 2) / fronds + 0.25;
            const len = tr * (0.98 + (i % 2) * 0.12);
            const tipX = x + Math.cos(ang) * len;
            const tipY = y + Math.sin(ang) * len;
            const sideX = -Math.sin(ang) * tr * 0.34;
            const sideY = Math.cos(ang) * tr * 0.34;
            const midX = x + Math.cos(ang) * len * 0.52;
            const midY = y + Math.sin(ang) * len * 0.52;
            const fill = i % 2 ? "#467642" : "#5e914e";
            svgEl("path", {
              d: `M ${x} ${y} Q ${midX + sideX} ${midY + sideY} ${tipX} ${tipY} Q ${midX - sideX * 0.6} ${midY - sideY * 0.6} ${x} ${y} Z`,
              fill, stroke: "#284826", "stroke-width": 0.85, opacity: 0.92
            }, body);
            svgEl("line", { x1: x, y1: y, x2: tipX * 0.92 + x * 0.08, y2: tipY * 0.92 + y * 0.08, stroke: "#94bf76", "stroke-width": 0.9, opacity: 0.78 }, body);
          }
          svgEl("circle", { cx: x, cy: y, r: Math.max(3.5, tr * 0.2), fill: "#6a4b28", stroke: "#402b14", "stroke-width": 0.9 }, body);
          return;
        }
        // Botanical cartographer's ink-and-watercolor layered crown (NW sunlit olive -> SE deep shaded pine)
        const lobes = [
          [0.3, 0.26, 0.54, "#314e35"],
          [-0.24, 0.3, 0.52, "#3a5b3c"],
          [0.36, -0.1, 0.55, "#426643"],
          [0.02, -0.36, 0.58, "#4b7248"],
          [-0.36, -0.02, 0.56, "#557d4f"],
          [0.06, 0.14, 0.52, "#5f8856"],
          [-0.18, -0.2, 0.48, "#779d66"]
        ];
        for (const [dx, dy, rf, fill] of lobes) {
          svgEl("circle", { cx: x + dx * tr, cy: y + dy * tr, r: tr * rf, fill, stroke: "rgba(28, 44, 26, .48)", "stroke-width": 0.95, opacity: 0.92 }, body);
        }
        // Sunlit NW botanical highlight + fine sepia ink crown branches radiating from trunk center
        svgEl("circle", { cx: x - tr * 0.22, cy: y - tr * 0.22, r: tr * 0.26, fill: "#a5be82", opacity: 0.56 }, body);
        for (const ang of [-2.4, -1.1, 0.3, 1.7, 2.8]) {
          svgEl("line", {
            x1: x, y1: y,
            x2: x + Math.cos(ang) * tr * 0.58,
            y2: y + Math.sin(ang) * tr * 0.58,
            stroke: "rgba(44, 34, 20, .38)", "stroke-width": 0.9, "stroke-linecap": "round"
          }, body);
        }
        svgEl("circle", { cx: x, cy: y, r: Math.max(3, tr * 0.16), fill: "#684b2a", stroke: "#3e2b16", "stroke-width": 0.75, opacity: 0.8 }, body);
      }
    },
    {
      test: (_, name) => /灌木|树丛|荆棘|草丛|藤蔓|树篱/.test(name),
      draw({ body, x, y, rad }) {
        const br = Math.max(12, Math.min(26, rad * 0.74));
        svgEl("ellipse", { cx: x + 2.4, cy: y + br * 0.4, rx: br * 1.06, ry: br * 0.64, fill: "rgba(22, 30, 18, .2)" }, body);
        const tufts = [
          [0.34, 0.18, 0.52, "#415e36"],
          [-0.4, 0.14, 0.58, "#517042"],
          [0.38, -0.08, 0.52, "#577846"],
          [-0.08, -0.24, 0.58, "#6f9156"],
          [0.06, 0.06, 0.46, "#65864e"]
        ];
        for (const [dx, dy, rf, fill] of tufts) {
          svgEl("circle", { cx: x + dx * br, cy: y + dy * br, r: br * rf, fill, stroke: "#334929", "stroke-width": 0.95, opacity: .92 }, body);
        }
        svgEl("circle", { cx: x - br * 0.16, cy: y - br * 0.28, r: br * 0.24, fill: "#a4be82", opacity: .58 }, body);
        // Tiny ink twig detail inside thicket
        svgEl("path", { d: `M ${x - br * 0.2} ${y + br * 0.08} L ${x} ${y - br * 0.08} L ${x + br * 0.22} ${y + br * 0.04}`, fill: "none", stroke: "rgba(44, 34, 20, .36)", "stroke-width": 0.85, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name) => /柱|石笋/.test(name),
      draw({ body, x, y, rad }) {
        const r = Math.max(8.5, Math.min(18, rad * 0.62));
        svgEl("ellipse", { cx: x + 2.2, cy: y + 2.8, rx: r, ry: r * 0.86, fill: SHADOW }, body);
        svgEl("circle", { cx: x, cy: y, r, fill: "#aba392", stroke: "#544d40", "stroke-width": 1.35 }, body);
        svgEl("circle", { cx: x, cy: y, r: r * 0.74, fill: "none", stroke: "rgba(84, 77, 64, .42)", "stroke-width": 0.8, "stroke-dasharray": "2.5 2" }, body);
        svgEl("circle", { cx: x - r * 0.18, cy: y - r * 0.18, r: r * 0.48, fill: "#d2cbb9", opacity: 0.75 }, body);
      }
    },
    {
      test: (_, name) => /礁|石|岩|碑|像/.test(name),
      draw({ body, name, x, y, rad }) {
        const r = Math.max(9.5, Math.min(24, rad * 0.72));
        const reef = /礁/.test(name);
        svgEl("ellipse", { cx: x + 2.4, cy: y + r * 0.45, rx: r * 0.98, ry: r * 0.52, fill: reef ? "rgba(22, 48, 56, .28)" : SHADOW }, body);
        svgEl("polygon", {
          points: `${x - r * 0.92},${y + r * 0.48} ${x - r * 0.72},${y - r * 0.64} ${x + r * 0.22},${y - r * 0.96} ${x + r},${y - r * 0.14} ${x + r * 0.66},${y + r * 0.8}`,
          fill: reef ? "#6b797a" : "#a69e8e", stroke: reef ? "#384648" : "#544d40", "stroke-width": 1.35
        }, body);
        svgEl("polygon", {
          points: `${x - r * 0.48},${y - r * 0.36} ${x + r * 0.18},${y - r * 0.72} ${x + r * 0.55},${y - r * 0.1} ${x - r * 0.1},${y + r * 0.16}`,
          fill: reef ? "rgba(182, 204, 202, .38)" : "rgba(246, 240, 224, .38)"
        }, body);
        svgEl("line", { x1: x - r * 0.1, y1: y + r * 0.16, x2: x + r * 0.62, y2: y + r * 0.68, stroke: reef ? "rgba(38, 54, 56, .45)" : "rgba(74, 66, 54, .42)", "stroke-width": 0.9 }, body);
      }
    },
    {
      test: (_, name) => /水池|水面|水流|水洼|水潭|溪|河|池|泉|浅滩|井|湖/.test(name),
      draw({ body, name, x, y, pw, ph, rad }) {
        if (/井/.test(name)) {
          const r = Math.max(9, Math.min(18, rad * 0.65));
          svgEl("ellipse", { cx: x + 2, cy: y + 2.5, rx: r, ry: r * 0.88, fill: SHADOW }, body);
          svgEl("circle", { cx: x, cy: y, r, fill: "#9e9686", stroke: "#504a3e", "stroke-width": 1.35 }, body);
          svgEl("circle", { cx: x, cy: y, r: r * 0.62, fill: "#36677a", stroke: "#234452", "stroke-width": 1 }, body);
          svgEl("path", { d: `M ${x - r * 0.3} ${y - r * 0.18} Q ${x} ${y - r * 0.32} ${x + r * 0.28} ${y - r * 0.14}`, fill: "none", stroke: "rgba(218, 244, 250, .55)", "stroke-width": 1 }, body);
          return;
        }
        const rx = Math.max(12, pw * 0.44), ry = Math.max(8, ph * 0.38);
        svgEl("ellipse", { cx: x, cy: y, rx, ry, fill: "rgba(78, 146, 168, .28)", stroke: "rgba(56, 112, 134, .54)", "stroke-width": 1.1 }, body);
        svgEl("ellipse", { cx: x, cy: y, rx: rx * 0.72, ry: ry * 0.68, fill: "rgba(58, 118, 142, .16)" }, body);
        svgEl("path", { d: `M ${x - rx * 0.55} ${y - 2} Q ${x - rx * 0.25} ${y - 5} ${x} ${y - 2} T ${x + rx * 0.55} ${y - 2}`, fill: "none", stroke: "#3e748e", "stroke-width": 1.2 }, body);
        svgEl("path", { d: `M ${x - rx * 0.45} ${y + 3} Q ${x - rx * 0.2} ${y} ${x + rx * 0.05} ${y + 3} T ${x + rx * 0.45} ${y + 3}`, fill: "none", stroke: "#3e748e", "stroke-width": 1.05 }, body);
      }
    }
  ];

  // Smart footprint-scaled generic renderer for ANY arbitrary AI-created entity (altars, ballistas, etc.)
  function drawGenericFootprint({ body, kind, x, y, pw, ph, accent, flipped }) {
    const style = KIND_STYLE[kind] || KIND_STYLE.prop;
    const w = Math.max(18, pw * 0.84), h = Math.max(14, ph * 0.82);
    const ch = Math.min(5, w * 0.18, h * 0.18);
    const gg = rotatedGroup(body, flipped, -12, x, y);
    const pts = (dx, dy, bw, bh, c) => [
      `${x - bw / 2 + c + dx},${y - bh / 2 + dy}`,
      `${x + bw / 2 - c + dx},${y - bh / 2 + dy}`,
      `${x + bw / 2 + dx},${y - bh / 2 + c + dy}`,
      `${x + bw / 2 + dx},${y + bh / 2 - c + dy}`,
      `${x + bw / 2 - c + dx},${y + bh / 2 + dy}`,
      `${x - bw / 2 + c + dx},${y + bh / 2 + dy}`,
      `${x - bw / 2 + dx},${y + bh / 2 - c + dy}`,
      `${x - bw / 2 + dx},${y - bh / 2 + c + dy}`
    ].join(" ");
    svgEl("polygon", { points: pts(2.2, 2.8, w, h, ch), fill: SHADOW }, gg);
    svgEl("polygon", { points: pts(0, 0, w, h, ch), fill: style.fill, stroke: style.stroke || accent, "stroke-width": 1.35 }, gg);
    svgEl("polygon", { points: pts(0, 0, Math.max(10, w - 6), Math.max(8, h - 6), Math.max(2, ch - 1)), fill: style.inner, stroke: "rgba(255, 250, 236, .42)", "stroke-width": 0.8 }, gg);
    svgEl("circle", { cx: x, cy: y, r: 2.3, fill: style.accent }, gg);
  }

  function draw(g, obj, x, y, accent, scale) {
    const name = String(obj.name || "");
    const kind = obj.kind || "";
    const destroyed = !!obj.destroyed;
    const flipped = obj.state === "翻倒";
    const opened = /开|破/.test(obj.state || "");
    const sz = Array.isArray(obj.size) && obj.size.length === 2 ? obj.size : [5, 5];
    const pw = Math.max(18, Math.min(126, sz[0] * scale));
    const ph = Math.max(14, Math.min(114, sz[1] * scale));
    const rad = Math.max(10, Math.min(48, Math.max(pw, ph) * 0.46));

    if (obj.difficult) {
      svgEl("rect", {
        x: x - pw / 2, y: y - ph / 2, width: pw, height: ph, rx: 3,
        fill: "rgba(126, 98, 52, .16)", stroke: "rgba(116, 88, 44, .48)",
        "stroke-width": 1.1, "stroke-dasharray": "4 3"
      }, g);
    }

    const body = svgEl("g", destroyed ? { opacity: .48 } : {}, g);
    const ctx = { body, obj, name, kind, x, y, pw, ph, rad, accent, flipped, opened, scale };
    const matched = PROP_RENDERERS.find(r => r.test(obj, name, kind));
    if (matched) matched.draw(ctx);
    else drawGenericFootprint(ctx);

    if (destroyed) {
      svgEl("line", { x1: x - 7, y1: y - 7, x2: x + 7, y2: y + 7, stroke: "#6c2a21", "stroke-width": 1.7 }, g);
      svgEl("line", { x1: x + 7, y1: y - 7, x2: x - 7, y2: y + 7, stroke: "#6c2a21", "stroke-width": 1.7 }, g);
    }
  }

  window.battleProps = { draw };
})();
