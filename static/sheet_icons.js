"use strict";

/* Bespoke Monochrome Copperplate SVG Icons for Edition B Character Folio & Inventory Grid
 * Zero OS emoji clutter: crisp 24x24 architectural single-stroke glyphs for items & D&D classes.
 */
(function () {
  const NS = "http://www.w3.org/2000/svg";

  function makeSvg(paths, viewBox = "0 0 24 24", cls = "folio-ico") {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", viewBox);
    svg.setAttribute("class", cls);
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.65");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    for (const d of paths) {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("d", d);
      svg.append(p);
    }
    return svg;
  }

  const ITEM_PATHS = {
    staff: ["M5 20L19 4", "M16 4c1.5-1 3.5-.5 4 1s-.5 3-2 3.5", "M8 15l2 2"],
    sword: ["M14.5 4.5L20 4l-.5 5.5-8.5 8.5-5-5 8.5-8.5z", "M6 13l5 5", "M4 20l3-3"],
    dagger: ["M15 5l4-1-1 4-6.5 6.5-3-3L15 5z", "M7.5 13.5l3 3", "M5 19l3.5-3.5"],
    axe: ["M6 19L17 8", "M12 5c3-1 6 1 7 4-2.5 1-4.5 1-6.5-.5L12 5z", "M5 18l2 2"],
    bow: ["M6 19C4 13 11 4 19 5", "M6 19L19 5", "M14 5h5v5"],
    hammer: ["M5 19l8-8", "M11 6l5-2 4 4-2 5-7-7z"],
    shield: ["M12 3l7.5 3.2V12c0 4.8-3.3 7.8-7.5 9.2-4.2-1.4-7.5-4.4-7.5-9.2V6.2L12 3z", "M12 7v10", "M8 11h8"],
    armor: ["M8 4l4 2 4-2 3 3-2 4v9H7v-9L5 7l3-3z", "M12 6v14", "M7 12h10"],
    focus: ["M12 3l2.2 5.3L20 10.5l-5.8 2.2L12 18l-2.2-5.3L4 10.5l5.8-2.2L12 3z", "M12 18v3"],
    book: ["M5 4h11a2 2 0 0 1 2 2v13a1 1 0 0 1-1 1H6a2 2 0 0 1-2-2V5a1 1 0 0 1 1-1z", "M8 4v15", "M11 9h4", "M11 13h3"],
    scroll: ["M6 5h11a2 2 0 0 1 0 4H7v10h11a2 2 0 0 0 2-2V7", "M6 5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h1", "M10 12h5", "M10 15h4"],
    quill: ["M20 4c-5 0-9.5 3.5-11.5 9L5 20l7-3.5c5.5-2 8-6.5 8-12.5z", "M9 15l5-5"],
    potion: ["M10 3h4", "M11 3v4l-5 7.5A3 3 0 0 0 8.5 19h7a3 3 0 0 0 2.5-4.5L13 7V3", "M7.5 14.5h9"],
    bag: ["M8 7V6a4 4 0 0 1 8 0v1", "M5 9a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2l1 9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2l1-9z", "M9 12h6", "M12 12v3"],
    pouch: ["M9 5l3 2 3-2", "M8 7h8c2.5 2.5 3.5 6 2.5 9.5-.8 2.2-2.6 3.5-6.5 3.5s-5.7-1.3-6.5-3.5C4.5 13 5.5 9.5 8 7z", "M9 11h6"],
    torch: ["M12 3c2 2.2 2.5 4.2 1.2 6-.7 1-2.2 1-2.8 0C9.4 7.5 10.2 5 12 3z", "M9.5 10h5l-1 3.5h-3L9.5 10z", "M11 13.5l-.6 7.5h3.2l-.6-7.5"],
    rope: ["M7 7a5 5 0 1 0 10 0a5 5 0 1 0-10 0", "M9 7a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M7 11v7a2 2 0 0 0 4 0v-3"],
    ration: ["M4 10l8-5 8 5v7l-8 4-8-4v-7z", "M4 10l8 4 8-4", "M12 14v7"],
    waterskin: ["M10 3h4v3l3 3.5c1.5 2 1.2 6.5-1 8.5-1.5 1.3-6.5 1.3-8 0-2.2-2-2.5-6.5-1-8.5L10 6V3z"],
    clothes: ["M9 4l3 2 3-2 4 3-2 4-2-1v10H9V10l-2 1-2-4 4-3z"],
    tool: ["M14.7 6.3a4 4 0 0 0-5.4 5.4L4 17l3 3 5.3-5.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2-2 2.5-2.5z"],
    ring: ["M12 7a6 6 0 1 0 0 12a6 6 0 1 0 0-12z", "M10 6l2-2 2 2"],
    instrument: ["M15 4l5 5-8 8-5-5 8-8z", "M7 14l-3 6 6-3", "M13 8l3 3"],
    coin: ["M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16z", "M12 8v8", "M10 10h4", "M10 14h4"],
    crate: ["M5 6h14v12H5z", "M5 10h14", "M12 6v12"]
  };

  const ITEM_MATCHERS = [
    [/法杖|长棍|木棍|拐杖|手杖|短棍/, "staff"],
    [/匕首|小刀|短刀|飞刀|刻刀/, "dagger"],
    [/斧|手斧|战斧|巨斧/, "axe"],
    [/锤|战锤|撬棍|钉锤|铁锤|岩钉/, "hammer"],
    [/弓|弩|箭|矢|标枪|矛|戟/, "bow"],
    [/剑|刀|刃|镰|鞭/, "sword"],
    [/盾/, "shield"],
    [/甲|铠|胸甲|锁子|鳞甲|皮甲/, "armor"],
    [/法术书|典籍|学科书|书|手记|笔记|卷册/, "book"],
    [/卷轴|羊皮纸|信|地图|契约|清单|纸/, "scroll"],
    [/羽毛笔|鹅毛笔|墨水笔|炭笔|笔/, "quill"],
    [/墨水|药水|药剂|瓶|毒药|圣水|油/, "potion"],
    [/法器|魔杖|水晶|圣徽|符文|奥术/, "focus"],
    [/材料包|腰包|小袋|钱袋|沙|囊/, "pouch"],
    [/背包|行囊|包|袋/, "bag"],
    [/火把|油灯|提灯|火绒|蜡烛|灯/, "torch"],
    [/绳|索|钩|链/, "rope"],
    [/水袋|水壶|酒/, "waterskin"],
    [/口粮|干粮|食物|补给|炊具/, "ration"],
    [/服装|长袍|斗篷|靴|帽|衣|袍/, "clothes"],
    [/戒指|护符|项链|徽章|宝石/, "ring"],
    [/笛|琴|鼓|号|乐器/, "instrument"],
    [/金币|银币|铜币|铂金币|钱/, "coin"],
    [/工具|盗贼|铁匠|草药|炼金|医/, "tool"]
  ];

  function itemIcon(item) {
    const name = String(item?.name || item || "");
    const cat = String(item?.category || "");
    if (item?.is_shield) return makeSvg(ITEM_PATHS.shield, "0 0 24 24", "inv-ico");
    for (const [re, key] of ITEM_MATCHERS) {
      if (re.test(name)) return makeSvg(ITEM_PATHS[key], "0 0 24 24", "inv-ico");
    }
    if (cat === "武器") return makeSvg(ITEM_PATHS.sword, "0 0 24 24", "inv-ico");
    if (cat === "防具") return makeSvg(ITEM_PATHS.armor, "0 0 24 24", "inv-ico");
    if (cat === "钱币") return makeSvg(ITEM_PATHS.coin, "0 0 24 24", "inv-ico");
    return makeSvg(ITEM_PATHS.crate, "0 0 24 24", "inv-ico");
  }

  // Heraldic single-stroke crests for all 13 D&D 5e classes (48x48 viewBox)
  const CLASS_CRESTS = {
    "法师": ["M24 6l4 10 10 4-10 4-4 10-4-10-10-4 10-4 4-10z", "M24 34v8", "M18 42h12", "M12 10l2 3", "M36 10l-2 3"],
    "战士": ["M12 36L36 12", "M36 36L12 12", "M24 7l11 5v11c0 8-5 13-11 16-6-3-11-8-11-16V12l11-5z"],
    "游荡者": ["M32 8l6-2-2 6-14 14-4-4L32 8z", "M14 26l4 4", "M10 38l6-6", "M12 12c4-3 10-3 14 0"],
    "牧师": ["M24 7v34", "M13 18h22", "M24 12a6 6 0 1 0 0 12a6 6 0 1 0 0-12z"],
    "游侠": ["M11 37C8 24 20 8 37 11", "M11 37L37 11", "M29 11h8v8", "M17 31l-4 4"],
    "圣武士": ["M24 6l13 5.5V23c0 8.5-5.5 14-13 17.5C16.5 37 11 31.5 11 23V11.5L24 6z", "M24 13v19", "M17 21h14"],
    "野蛮人": ["M24 8v32", "M13 13c5-3 9 0 11 4 2-4 6-7 11-4-1 7-4 11-11 11s-10-4-11-11z"],
    "吟游诗人": ["M18 35a5 5 0 1 1 0-10 5 5 0 0 1 0 10z", "M23 30V11l12-3v17", "M30 30a4 4 0 1 1 0-8 4 4 0 0 1 0 8z"],
    "德鲁伊": ["M24 39V22", "M24 24c-9 0-14-7-12-16 8 1 13 6 12 16z", "M24 28c8 0 13-6 12-14-7 1-12 5-12 14z"],
    "武僧": ["M24 9a15 15 0 1 0 0 30a15 15 0 1 0 0-30z", "M24 9a7.5 7.5 0 0 1 0 15a7.5 7.5 0 0 0 0 15", "M24 15.5h.1", "M24 32.5h.1"],
    "术士": ["M24 7c5 6 8 10 8 16a8 8 0 1 1-16 0c0-6 3-10 8-16z", "M24 19c2.5 3 4 5 4 8a4 4 0 1 1-8 0c0-3 1.5-5 4-8z"],
    "邪术师": ["M24 8c8 0 15 7 15 16s-7 16-15 16S9 33 9 24 16 8 24 8z", "M13 24c3-5 7-7 11-7s8 2 11 7c-3 5-7 7-11 7s-8-2-11-7z", "M24 20a4 4 0 1 0 0 8a4 4 0 1 0 0-8z"],
    "奇械师": ["M24 16a8 8 0 1 0 0 16a8 8 0 1 0 0-16z", "M24 8v5", "M24 35v5", "M8 24h5", "M35 24h5", "M13 13l3.5 3.5", "M31.5 31.5L35 35", "M35 13l-3.5 3.5", "M16.5 31.5L13 35"]
  };

  function classCrest(className, cls = "class-crest-svg") {
    const paths = CLASS_CRESTS[className] || CLASS_CRESTS["战士"];
    return makeSvg(paths, "0 0 48 48", cls);
  }

  const UI_PATHS = {
    shield: ITEM_PATHS.shield,
    armor: ITEM_PATHS.armor,
    sword: ITEM_PATHS.sword,
    coin: ITEM_PATHS.coin,
    scale: ["M12 4v16", "M6 8h12", "M6 8l-2.5 6h5L6 8z", "M18 8l-2.5 6h5L18 8z", "M8 20h8"],
    lang: ["M4 6h10", "M9 4v2", "M6 6c0 5 3 9 7 11", "M12 6c-1 4-4 8-7 10", "M14 19l3-8 3 8", "M15 16h4"],
    eye: ["M2.5 12S6.5 6 12 6s9.5 6 9.5 6-4 6-9.5 6S2.5 12 2.5 12z", "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6z"],
    heart: ["M12 20s-7.5-4.7-7.5-10.2A4.3 4.3 0 0 1 12 6.8a4.3 4.3 0 0 1 7.5 3C19.5 15.3 12 20 12 20z"],
    boot: ["M7 4v9l-2 4v3h14v-3l-4-2-2-2V4H7z"],
    spark: ["M13 3L5 14h6l-1 7 8-11h-6l1-7z"],
    book: ITEM_PATHS.book,
    check: ["M5 12.5l4.5 4.5L19 7.5"]
  };

  function uiIcon(name, cls = "folio-ui-ico") {
    return makeSvg(UI_PATHS[name] || UI_PATHS.book, "0 0 24 24", cls);
  }

  window.sheetIcons = { itemIcon, classCrest, uiIcon };
})();
