"use strict";

/* Declarative Footprint-Scaled Scene Entity Renderer
 * Renders real battlefield objects (indoor, coastal, dungeon, wilds & arbitrary AI props)
 * on propLayer strictly beneath unit tokens, using true [length, width] grid proportions.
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
    cover: { fill: "#b6aa94", stroke: "#5c5343", inner: "#cbc1ad", accent: "#6e634f" },
    container: { fill: "#b88f56", stroke: "#5d4120", inner: "#caa46d", accent: "#78562b" },
    hazard: { fill: "#a84a32", stroke: "#5c2014", inner: "#c7684a", accent: "#f2a438" },
    light: { fill: "#c99646", stroke: "#694818", inner: "#e0b363", accent: "#fff0b3" },
    mechanism: { fill: "#c2a567", stroke: "#5b4822", inner: "#d6bd84", accent: "#4d3c19" },
    terrain: { fill: "#9e9882", stroke: "#575445", inner: "#b4ae98", accent: "#6c6856" },
    door: { fill: "#8f6132", stroke: "#4a3016", inner: "#a87743", accent: "#ecc978" },
    prop: { fill: "#c5b595", stroke: "#645740", inner: "#d7c9ae", accent: "#78694e" }
  };

  function rotatedGroup(body, flipped, deg, x, y) {
    return svgEl("g", flipped ? { transform: `rotate(${deg} ${x} ${y})` } : {}, body);
  }

  // Ordered declarative prop renderers — add new prop families without touching tactical.js
  const PROP_RENDERERS = [
    {
      test: (_, name) => /响动/.test(name),
      draw({ body, x, y }) {
        for (const r of [5, 10, 15]) {
          svgEl("circle", { cx: x, cy: y, r, fill: "none", stroke: "#9c6d2c", "stroke-width": r === 5 ? 1.5 : 1, opacity: r === 5 ? .85 : r === 10 ? .5 : .28, "stroke-dasharray": r > 5 ? "3 2" : null }, body);
        }
        svgEl("circle", { cx: x, cy: y, r: 2.5, fill: "#9c6d2c" }, body);
      }
    },
    {
      test: (obj, _, kind) => kind === "loot" || !!obj.loot,
      draw({ body, x, y }) {
        svgEl("ellipse", { cx: x + 1, cy: y + 4.5, rx: 7, ry: 3.5, fill: "rgba(20, 24, 18, .22)" }, body);
        svgEl("circle", { cx: x, cy: y, r: 6.5, fill: "#d9a944", stroke: "#694a12", "stroke-width": 1.3 }, body);
        svgEl("polygon", { points: `${x},${y - 4} ${x + 1.4},${y - 1.2} ${x + 4},${y} ${x + 1.4},${y + 1.2} ${x},${y + 4} ${x - 1.4},${y + 1.2} ${x - 4},${y} ${x - 1.4},${y - 1.2}`, fill: "#fff7d6" }, body);
      }
    },
    {
      test: (_, name, kind) => kind === "door" || /门|闸/.test(name),
      draw({ body, x, y, pw, ph, opened }) {
        const dw = Math.max(18, pw * 0.85), dh = Math.max(7, Math.min(12, ph));
        if (opened) {
          svgEl("rect", { x: x - dw / 2, y: y - 7, width: dw, height: 14, rx: 1.5, fill: "none", stroke: "#7a5b35", "stroke-width": 1.2, "stroke-dasharray": "3 2" }, body);
          svgEl("line", { x1: x - dw / 2 + 1, y1: y + 6, x2: x + dw * 0.25, y2: y - 6, stroke: "#8a5f2f", "stroke-width": 2.6, "stroke-linecap": "round" }, body);
        } else {
          svgEl("rect", { x: x - dw / 2, y: y - dh / 2, width: dw, height: dh, rx: 1.5, fill: "#8c5f30", stroke: "#4a3016", "stroke-width": 1.4 }, body);
          svgEl("circle", { cx: x + dw * 0.25, cy: y, r: 1.6, fill: "#ecc978" }, body);
        }
      }
    },
    {
      test: (_, name) => /窗/.test(name),
      draw({ body, x, y, pw, ph, opened }) {
        const w = Math.max(18, pw * 0.86), h = Math.max(6, Math.min(11, ph));
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.2, fill: opened ? "rgba(182, 220, 232, .32)" : "#b7d8e2", stroke: "#5c462c", "stroke-width": 1.4, "stroke-dasharray": opened ? "3 2" : null }, body);
        svgEl("line", { x1: x, y1: y - h / 2, x2: x, y2: y + h / 2, stroke: "#5c462c", "stroke-width": 1.1 }, body);
      }
    },
    {
      test: (_, name) => /梯|阶/.test(name),
      draw({ body, x, y, pw, ph }) {
        const w = Math.max(22, pw * 0.88), h = Math.max(14, ph * 0.84);
        svgEl("rect", { x: x - w / 2 + 1.5, y: y - h / 2 + 2, width: w, height: h, rx: 2, fill: "rgba(22, 20, 14, .18)" }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#b8a789", stroke: "#5e513e", "stroke-width": 1.3 }, body);
        const steps = Math.max(4, Math.min(7, Math.round(w / 6)));
        for (let i = 1; i < steps; i++) {
          const sx = x - w / 2 + (w * i) / steps;
          svgEl("line", { x1: sx, y1: y - h / 2 + 1, x2: sx, y2: y + h / 2 - 1, stroke: "#6f614b", "stroke-width": 1.1 }, body);
        }
        svgEl("path", { d: `M ${x - w * 0.25} ${y} L ${x + w * 0.26} ${y} M ${x + w * 0.14} ${y - 3} L ${x + w * 0.26} ${y} L ${x + w * 0.14} ${y + 3}`, fill: "none", stroke: "#4a3e2c", "stroke-width": 1.2, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name, kind) => kind === "mechanism" || /绞盘|船锚|铁锚|拉杆|机关|吊钟|警钟|滑轮/.test(name),
      draw({ body, x, y }) {
        svgEl("circle", { cx: x, cy: y, r: 8, fill: "#c6a664", stroke: "#5e4921", "stroke-width": 1.35 }, body);
        svgEl("circle", { cx: x, cy: y, r: 3.2, fill: "#7a5e2a" }, body);
        svgEl("line", { x1: x, y1: y, x2: x + 7.5, y2: y - 7.5, stroke: "#4a3818", "stroke-width": 2.1, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name) => /船舷|矮墙|石墙|木墙|围墙|栅栏|栏杆/.test(name),
      draw({ body, name, x, y, pw, ph }) {
        const w = Math.max(20, pw * 0.92), h = Math.max(8, Math.min(16, ph * 0.8));
        const wood = /栅|栏|船舷|木/.test(name);
        svgEl("rect", { x: x - w / 2 + 1.5, y: y - h / 2 + 2, width: w, height: h, rx: 1.5, fill: "rgba(24, 24, 20, .2)" }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: wood ? "#9b7242" : "#9c9484", stroke: wood ? "#4f361a" : "#504a3e", "stroke-width": 1.35 }, body);
        if (wood) {
          for (const f of [-0.3, 0, 0.3]) {
            svgEl("line", { x1: x + w * f, y1: y - h / 2, x2: x + w * f, y2: y + h / 2, stroke: "#5d3f1d", "stroke-width": 1.1 }, body);
          }
        }
      }
    },
    {
      test: (obj, name, kind) => kind === "light" || kind === "hazard" || /壁炉|火炉|火盆|篝火|火堆|吊灯|油灯|灯柱|火把|油洼|酸池|毒雾|熔岩/.test(name),
      draw({ body, obj, name, x, y, pw, ph, rad }) {
        if (/壁炉|火炉/.test(name)) {
          const w = Math.max(20, pw * 0.86), h = Math.max(14, ph * 0.74);
          svgEl("rect", { x: x - w / 2 + 1.5, y: y - h / 2 + 2, width: w, height: h, rx: 2, fill: "rgba(22, 18, 12, .24)" }, body);
          svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#8c6654", stroke: "#473026", "stroke-width": 1.4 }, body);
          svgEl("rect", { x: x - w * 0.32, y: y - h * 0.28, width: w * 0.64, height: h * 0.56, rx: 1.5, fill: "#382218" }, body);
          svgEl("ellipse", { cx: x, cy: y, rx: w * 0.22, ry: h * 0.22, fill: "#f2a438", stroke: "#d95620", "stroke-width": 1 }, body);
          svgEl("circle", { cx: x, cy: y, r: Math.min(w, h) * 0.12, fill: "#fff2b2" }, body);
          return;
        }
        const br = Math.max(8, Math.min(15, rad * 0.62));
        const isAcid = /酸|毒/.test(name);
        svgEl("ellipse", { cx: x + 1.5, cy: y + br * 0.55, rx: br * 0.95, ry: br * 0.45, fill: "rgba(22, 18, 12, .24)" }, body);
        svgEl("circle", { cx: x, cy: y, r: br, fill: isAcid ? "#496d38" : obj.hazard ? "#8f381b" : "#6f604e", stroke: "#3b2c1d", "stroke-width": 1.4 }, body);
        if (isAcid) {
          svgEl("circle", { cx: x - br * 0.28, cy: y - br * 0.18, r: br * 0.24, fill: "#a4d464", opacity: 0.85 }, body);
          svgEl("circle", { cx: x + br * 0.26, cy: y + br * 0.16, r: br * 0.18, fill: "#c6ec86", opacity: 0.85 }, body);
        } else if (obj.hazard || /燃|亮|火/.test((obj.state || "") + name)) {
          svgEl("path", { d: `M ${x} ${y - br * 0.8} C ${x + br * 0.55} ${y - 1} ${x + br * 0.45} ${y + br * 0.5} ${x} ${y + br * 0.6} C ${x - br * 0.45} ${y + br * 0.5} ${x - br * 0.55} ${y - 1} ${x} ${y - br * 0.8} Z`, fill: "#f2a438", stroke: "#d95620", "stroke-width": .9 }, body);
        }
      }
    },
    {
      test: (_, name) => /(?:渔|帆|小|木|划|渡|驳)?[船舟艇筏](?!舷|锚|舱|板)/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(30, pw * 0.92), h = Math.max(16, ph * 0.86);
        const bg = rotatedGroup(body, flipped, -16, x, y);
        const hull = `M ${x + w * 0.52} ${y} Q ${x + w * 0.26} ${y - h * 0.52} ${x - w * 0.34} ${y - h * 0.44} L ${x - w * 0.48} ${y - h * 0.28} L ${x - w * 0.48} ${y + h * 0.28} L ${x - w * 0.34} ${y + h * 0.44} Q ${x + w * 0.26} ${y + h * 0.52} ${x + w * 0.52} ${y} Z`;
        svgEl("path", { d: hull, transform: "translate(2 3)", fill: "rgba(18, 28, 34, .24)" }, bg);
        svgEl("path", { d: hull, fill: "#9e7342", stroke: "#4c3216", "stroke-width": 1.5 }, bg);
        const inner = `M ${x + w * 0.38} ${y} Q ${x + w * 0.18} ${y - h * 0.36} ${x - w * 0.3} ${y - h * 0.3} L ${x - w * 0.38} ${y - h * 0.18} L ${x - w * 0.38} ${y + h * 0.18} L ${x - w * 0.3} ${y + h * 0.3} Q ${x + w * 0.18} ${y + h * 0.36} ${x + w * 0.38} ${y} Z`;
        svgEl("path", { d: inner, fill: "#c6a06e", stroke: "#6d4c26", "stroke-width": 0.9 }, bg);
        for (const f of [-0.18, 0.12]) {
          svgEl("rect", { x: x + w * f - 2, y: y - h * 0.34, width: 4, height: h * 0.68, rx: 1, fill: "#8c6234", stroke: "#4f361a", "stroke-width": 0.8 }, bg);
        }
      }
    },
    {
      test: (_, name) => /码头|栈桥|木桥|石桥|绳桥|桥/.test(name),
      draw({ body, name, x, y, pw, ph }) {
        const w = Math.max(26, pw * 0.92), h = Math.max(15, ph * 0.86);
        const stone = /石桥/.test(name);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 2, fill: "rgba(20, 24, 22, .2)" }, body);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: stone ? "#b3aa98" : "#b5905c", stroke: stone ? "#5c5548" : "#5c4220", "stroke-width": 1.35 }, body);
        const planks = Math.max(4, Math.min(8, Math.round(w / 8)));
        for (let i = 1; i < planks; i++) {
          const px = x - w / 2 + (w * i) / planks;
          svgEl("line", { x1: px, y1: y - h / 2 + 1, x2: px, y2: y + h / 2 - 1, stroke: stone ? "#787061" : "#74542b", "stroke-width": 1 }, body);
        }
        if (!stone) {
          for (const [px, py] of [[-w * 0.42, -h * 0.42], [w * 0.42, -h * 0.42], [-w * 0.42, h * 0.42], [w * 0.42, h * 0.42]]) {
            svgEl("circle", { cx: x + px, cy: y + py, r: 2.2, fill: "#5a3d1c" }, body);
          }
        }
      }
    },
    {
      test: (_, name) => /货车|马车|牛车|车/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(30, pw * 0.92), h = Math.max(16, ph * 0.86);
        const wg = rotatedGroup(body, flipped, -18, x, y);
        svgEl("rect", { x: x - w / 2 + 2.5, y: y - h / 2 + 3.5, width: w, height: h, rx: 3.5, fill: "rgba(22, 20, 14, .24)" }, wg);
        svgEl("line", { x1: x + w / 2 - 1, y1: y - h * 0.28, x2: x + w / 2 + 8, y2: y - h * 0.22, stroke: "#6d4e29", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
        svgEl("line", { x1: x + w / 2 - 1, y1: y + h * 0.28, x2: x + w / 2 + 8, y2: y + h * 0.22, stroke: "#6d4e29", "stroke-width": 1.8, "stroke-linecap": "round" }, wg);
        for (const [wx, wy] of [[-w * 0.3, -h / 2 - 1.5], [w * 0.28, -h / 2 - 1.5], [-w * 0.3, h / 2 - 0.5], [w * 0.28, h / 2 - 0.5]]) {
          svgEl("rect", { x: x + wx - 4, y: y + wy, width: 8, height: 2.2, rx: 1, fill: "#4a3319" }, wg);
        }
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2.8, fill: "#b08852", stroke: "#543a1c", "stroke-width": 1.5 }, wg);
        svgEl("rect", { x: x - w / 2 + 2.5, y: y - h / 2 + 2.5, width: w - 5, height: h - 5, rx: 1.5, fill: "#c6a36e", stroke: "#7a582e", "stroke-width": .9 }, wg);
        svgEl("rect", { x: x - w * 0.36, y: y - h * 0.3, width: w * 0.44, height: h * 0.6, rx: 2, fill: "#e6dbc0", stroke: "#8f7b56", "stroke-width": .9 }, wg);
        svgEl("rect", { x: x + w * 0.14, y: y - h * 0.28, width: w * 0.22, height: h * 0.56, rx: 1.2, fill: "#9e703b", stroke: "#593b1a", "stroke-width": .9 }, wg);
      }
    },
    {
      test: (_, name) => /床|榻/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(22, pw * 0.88), h = Math.max(16, ph * 0.84);
        const bg = rotatedGroup(body, flipped, -12, x, y);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 2.5, fill: "rgba(22, 18, 12, .2)" }, bg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2.5, fill: "#8e6236", stroke: "#4c3116", "stroke-width": 1.4 }, bg);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2, width: w - 4, height: h - 4, rx: 1.5, fill: "#f0e7d4" }, bg);
        // Pillow on left + folded blanket on right
        svgEl("rect", { x: x - w / 2 + 3.5, y: y - h * 0.3, width: w * 0.22, height: h * 0.6, rx: 2, fill: "#fffdf6", stroke: "#c7ba9d", "stroke-width": 0.9 }, bg);
        svgEl("rect", { x: x - w * 0.14, y: y - h / 2 + 2, width: w * 0.62 - 2, height: h - 4, rx: 1.5, fill: "#994537", stroke: "#6c2c21", "stroke-width": 0.9 }, bg);
      }
    },
    {
      test: (_, name) => /吧台|柜台|长桌|餐桌|圆桌|桌/.test(name),
      draw({ body, name, x, y, pw, ph, flipped }) {
        const tg = rotatedGroup(body, flipped, -15, x, y);
        if (/圆桌/.test(name)) {
          const r = Math.max(10, Math.min(24, Math.min(pw, ph) * 0.44));
          svgEl("circle", { cx: x + 2, cy: y + 2.5, r, fill: "rgba(22, 18, 12, .2)" }, tg);
          svgEl("circle", { cx: x, cy: y, r, fill: "#b5854b", stroke: "#583c1c", "stroke-width": 1.4 }, tg);
          svgEl("circle", { cx: x, cy: y, r: r * 0.72, fill: "none", stroke: "rgba(92, 62, 28, .35)", "stroke-width": 0.9 }, tg);
          return;
        }
        const w = Math.max(20, pw * 0.88), h = Math.max(11, ph * 0.8);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 2, fill: "rgba(22, 18, 12, .22)" }, tg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#b5864c", stroke: "#593b1a", "stroke-width": 1.4 }, tg);
        svgEl("line", { x1: x - w / 2 + 2, y1: y, x2: x + w / 2 - 2, y2: y, stroke: "rgba(90, 58, 24, .38)", "stroke-width": 0.9 }, tg);
      }
    },
    {
      test: (_, name) => /书架|书柜|货架|衣柜|柜/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(18, pw * 0.86), h = Math.max(10, ph * 0.76);
        const sg = rotatedGroup(body, flipped, -14, x, y);
        svgEl("rect", { x: x - w / 2 + 1.5, y: y - h / 2 + 2, width: w, height: h, rx: 1.5, fill: "rgba(22, 18, 12, .22)" }, sg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 1.5, fill: "#8c5f32", stroke: "#492e14", "stroke-width": 1.35 }, sg);
        const colors = ["#9e3e2f", "#3a614a", "#c99f4d", "#455e7a"];
        const slots = Math.max(3, Math.min(6, Math.round(w / 5)));
        for (let i = 0; i < slots; i++) {
          svgEl("rect", { x: x - w / 2 + 2 + i * ((w - 4) / slots), y: y - h / 2 + 2, width: Math.max(2, (w - 4) / slots - 1), height: h - 4, fill: colors[i % colors.length], opacity: 0.78 }, sg);
        }
      }
    },
    {
      test: (_, name) => /椅|凳|沙发/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const s = Math.max(10, Math.min(18, Math.min(pw, ph) * 0.7));
        const cg = rotatedGroup(body, flipped, -25, x, y);
        svgEl("rect", { x: x - s / 2 + 1.5, y: y - s / 2 + 2, width: s, height: s, rx: 2, fill: "rgba(22, 18, 12, .18)" }, cg);
        svgEl("rect", { x: x - s / 2, y: y - s / 2, width: s, height: s, rx: 2, fill: "#b88a50", stroke: "#5c3f1d", "stroke-width": 1.2 }, cg);
        svgEl("rect", { x: x - s / 2, y: y - s / 2, width: s, height: s * 0.3, rx: 1, fill: "#7d5428" }, cg);
      }
    },
    {
      test: (_, name) => /帐|棚/.test(name),
      draw({ body, x, y, pw, ph }) {
        const w = Math.max(24, pw * 0.88), h = Math.max(20, ph * 0.86);
        svgEl("rect", { x: x - w / 2 + 2.5, y: y - h / 2 + 3, width: w, height: h, rx: 3, fill: "rgba(20, 24, 18, .2)" }, body);
        svgEl("polygon", { points: `${x - w / 2},${y - h / 2} ${x + w / 2},${y - h / 2} ${x + w / 2},${y + h / 2} ${x - w / 2},${y + h / 2}`, fill: "#e6dac0", stroke: "#756548", "stroke-width": 1.4 }, body);
        svgEl("polygon", { points: `${x - w / 2},${y - h / 2} ${x + w / 2},${y - h / 2} ${x},${y}`, fill: "rgba(255, 252, 242, .4)" }, body);
        svgEl("polygon", { points: `${x - w / 2},${y + h / 2} ${x + w / 2},${y + h / 2} ${x},${y}`, fill: "rgba(116, 98, 68, .18)" }, body);
        svgEl("line", { x1: x - w * 0.34, y1: y, x2: x + w * 0.34, y2: y, stroke: "#6c5b3e", "stroke-width": 1.6, "stroke-linecap": "round" }, body);
      }
    },
    {
      test: (_, name) => /桶/.test(name),
      draw({ body, x, y, rad, flipped }) {
        const r = Math.max(7.5, Math.min(14, rad * 0.6));
        const bg = rotatedGroup(body, flipped, -22, x, y);
        svgEl("ellipse", { cx: x + 1.5, cy: y + 2, rx: r, ry: flipped ? r * 0.72 : r, fill: "rgba(22, 18, 12, .22)" }, bg);
        svgEl("circle", { cx: x, cy: y, r, fill: "#a87842", stroke: "#4c3218", "stroke-width": 1.4 }, bg);
        svgEl("circle", { cx: x, cy: y, r: r * 0.72, fill: "none", stroke: "#5c4a3c", "stroke-width": 1.1 }, bg);
      }
    },
    {
      test: (_, name, kind) => kind === "container" || /箱|筐|袋/.test(name),
      draw({ body, x, y, pw, ph, flipped }) {
        const w = Math.max(16, pw * 0.78), h = Math.max(13, ph * 0.76);
        const cg = rotatedGroup(body, flipped, -15, x, y);
        svgEl("rect", { x: x - w / 2 + 2, y: y - h / 2 + 2.5, width: w, height: h, rx: 2, fill: "rgba(22, 20, 14, .2)" }, cg);
        svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 2, fill: "#b58b52", stroke: "#5c4020", "stroke-width": 1.35 }, cg);
        svgEl("line", { x1: x - w / 2 + 1, y1: y, x2: x + w / 2 - 1, y2: y, stroke: "#715129", "stroke-width": 1 }, cg);
      }
    },
    {
      test: (_, name) => /大树|古树|松树|橡树|椰树|棕榈|树冠|树/.test(name) && !/树丛|树篱/.test(name),
      draw({ body, name, x, y, rad }) {
        const tr = Math.max(15, Math.min(34, rad * 0.85));
        svgEl("ellipse", { cx: x + tr * 0.22, cy: y + tr * 0.32, rx: tr * 1.05, ry: tr * 0.74, fill: "rgba(18, 30, 20, .2)" }, body);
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
            const fill = i % 2 ? "#4a7a44" : "#5e914e";
            svgEl("path", {
              d: `M ${x} ${y} Q ${midX + sideX} ${midY + sideY} ${tipX} ${tipY} Q ${midX - sideX * 0.6} ${midY - sideY * 0.6} ${x} ${y} Z`,
              fill, stroke: "#2b4d2a", "stroke-width": 0.85, opacity: 0.9
            }, body);
            svgEl("line", { x1: x, y1: y, x2: tipX * 0.92 + x * 0.08, y2: tipY * 0.92 + y * 0.08, stroke: "#8ab86c", "stroke-width": 0.9, opacity: 0.75 }, body);
          }
          svgEl("circle", { cx: x, cy: y, r: Math.max(3.5, tr * 0.2), fill: "#6e4e2a", stroke: "#442f16", "stroke-width": 0.9 }, body);
          return;
        }
        const lobes = [[0, -0.32, 0.62, "#395a3d"], [0.36, 0.1, 0.58, "#476c48"], [-0.36, 0.14, 0.58, "#4d744d"], [0.05, 0.34, 0.54, "#5d8457"], [-0.14, -0.14, 0.52, "#739864"]];
        for (const [dx, dy, rf, fill] of lobes) {
          svgEl("circle", { cx: x + dx * tr, cy: y + dy * tr, r: tr * rf, fill, stroke: "rgba(26, 42, 26, .45)", "stroke-width": 1, opacity: 0.88 }, body);
        }
        svgEl("circle", { cx: x - tr * 0.16, cy: y - tr * 0.18, r: tr * 0.25, fill: "#9eb87e", opacity: 0.52 }, body);
        svgEl("circle", { cx: x, cy: y, r: Math.max(3, tr * 0.16), fill: "#694d2c", opacity: 0.65 }, body);
      }
    },
    {
      test: (_, name) => /灌木|树丛|荆棘|草丛|藤蔓|树篱/.test(name),
      draw({ body, x, y, rad }) {
        const br = Math.max(11, Math.min(26, rad * 0.72));
        svgEl("ellipse", { cx: x + 2, cy: y + br * 0.38, rx: br * 1.05, ry: br * 0.62, fill: "rgba(22, 32, 20, .18)" }, body);
        svgEl("circle", { cx: x - br * 0.42, cy: y + br * 0.12, r: br * 0.62, fill: "#5a7a48", stroke: "#3a522e", "stroke-width": 1, opacity: .88 }, body);
        svgEl("circle", { cx: x + br * 0.42, cy: y + br * 0.06, r: br * 0.58, fill: "#4d6d3f", stroke: "#344a2a", "stroke-width": 1, opacity: .88 }, body);
        svgEl("circle", { cx: x, cy: y - br * 0.22, r: br * 0.62, fill: "#75965c", stroke: "#3f5832", "stroke-width": 1, opacity: .9 }, body);
        svgEl("circle", { cx: x - br * 0.12, cy: y - br * 0.28, r: br * 0.24, fill: "#9db87c", opacity: .55 }, body);
      }
    },
    {
      test: (_, name) => /柱|石笋/.test(name),
      draw({ body, x, y, rad }) {
        const r = Math.max(8.5, Math.min(18, rad * 0.62));
        svgEl("ellipse", { cx: x + 2, cy: y + 2.5, rx: r, ry: r * 0.85, fill: "rgba(24, 28, 24, .24)" }, body);
        svgEl("circle", { cx: x, cy: y, r, fill: "#aba392", stroke: "#585144", "stroke-width": 1.4 }, body);
        svgEl("circle", { cx: x - r * 0.18, cy: y - r * 0.18, r: r * 0.56, fill: "#cbc4b4", opacity: 0.7 }, body);
      }
    },
    {
      test: (_, name) => /礁|石|岩|碑|像/.test(name),
      draw({ body, name, x, y, rad }) {
        const r = Math.max(9.5, Math.min(24, rad * 0.72));
        const reef = /礁/.test(name);
        svgEl("ellipse", { cx: x + 2, cy: y + r * 0.45, rx: r * 0.98, ry: r * 0.52, fill: reef ? "rgba(22, 48, 56, .26)" : "rgba(24, 30, 24, .2)" }, body);
        svgEl("polygon", {
          points: `${x - r * 0.92},${y + r * 0.48} ${x - r * 0.72},${y - r * 0.64} ${x + r * 0.22},${y - r * 0.96} ${x + r},${y - r * 0.14} ${x + r * 0.66},${y + r * 0.8}`,
          fill: reef ? "#6b797a" : "#a69e8e", stroke: reef ? "#384648" : "#585144", "stroke-width": 1.35
        }, body);
        svgEl("polygon", {
          points: `${x - r * 0.48},${y - r * 0.36} ${x + r * 0.18},${y - r * 0.72} ${x + r * 0.55},${y - r * 0.1} ${x - r * 0.1},${y + r * 0.16}`,
          fill: reef ? "rgba(182, 204, 202, .35)" : "rgba(242, 236, 222, .32)"
        }, body);
      }
    },
    {
      test: (_, name) => /水池|水面|水流|水洼|水潭|溪|河|池|泉|浅滩|井|湖/.test(name),
      draw({ body, name, x, y, pw, ph, rad }) {
        if (/井/.test(name)) {
          const r = Math.max(9, Math.min(18, rad * 0.65));
          svgEl("circle", { cx: x, cy: y, r, fill: "#9e9686", stroke: "#504a3e", "stroke-width": 1.4 }, body);
          svgEl("circle", { cx: x, cy: y, r: r * 0.62, fill: "#3e7084", stroke: "#264856", "stroke-width": 1 }, body);
          return;
        }
        const rx = Math.max(12, pw * 0.44), ry = Math.max(8, ph * 0.38);
        svgEl("ellipse", { cx: x, cy: y, rx, ry, fill: "rgba(86, 152, 174, .28)", stroke: "rgba(62, 118, 140, .5)", "stroke-width": 1.1 }, body);
        svgEl("path", { d: `M ${x - rx * 0.55} ${y - 2} Q ${x - rx * 0.25} ${y - 5} ${x} ${y - 2} T ${x + rx * 0.55} ${y - 2}`, fill: "none", stroke: "#427892", "stroke-width": 1.3 }, body);
        svgEl("path", { d: `M ${x - rx * 0.45} ${y + 3} Q ${x - rx * 0.2} ${y} ${x + rx * 0.05} ${y + 3} T ${x + rx * 0.45} ${y + 3}`, fill: "none", stroke: "#427892", "stroke-width": 1.15 }, body);
      }
    }
  ];

  // Smart footprint-scaled generic renderer for ANY arbitrary AI-created entity (altars, skeletons, ballistas, etc.)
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
    svgEl("polygon", { points: pts(2, 2.5, w, h, ch), fill: "rgba(22, 20, 14, .2)" }, gg);
    svgEl("polygon", { points: pts(0, 0, w, h, ch), fill: style.fill, stroke: style.stroke || accent, "stroke-width": 1.35 }, gg);
    svgEl("polygon", { points: pts(0, 0, Math.max(10, w - 6), Math.max(8, h - 6), Math.max(2, ch - 1)), fill: style.inner, stroke: "rgba(255, 250, 236, .35)", "stroke-width": 0.8 }, gg);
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
        x: x - pw / 2, y: y - ph / 2, width: pw, height: ph, rx: 5,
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
