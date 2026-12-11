"use strict";

/* Modular Edition B CRPG Character Folio, BG3-Style Paper-Doll & Grid Inventory,
 * and 2-Column Grimoire Spellbook Renderer.
 * Decoupled from sheet.js (which retains builder, growth, downtime & tab orchestration).
 */
(function () {
  const uiState = {
    summarySpell: null,
    gearFilter: "all",
    gearSearch: "",
    selectedItem: null,
    showPurse: false,
    showAc: false,
    showWeightRows: false,
    spellFilter: "all",
    openSpell: null
  };

  function classifyGearItem(it) {
    if (it.category === "武器" || it.category === "防具" || it.is_shield) return "combat";
    if (it.casting_gear || it.potion_source || it.attunement || it.wear_bonus || it.wear_source ||
        /法术书|材料包|法器|法杖|魔杖|圣徽|药水|药剂|卷轴|戒指|护符|斗篷|魔导|符文|钥匙|地图|密信/.test(it.name || "")) return "arcane";
    return "supply";
  }

  // Convert raw PHB progression rows like "1st +2 施法，奥术回想 3 2 － － －" into clean player-friendly labels
  function cleanClassFeatureLine(raw) {
    const str = String(typeof raw === "string" ? raw : (raw?.name || raw?.text || "")).trim();
    if (!str) return null;
    const m = str.match(/^(\d+)(?:st|nd|rd|th)\s+[+\-−]?\d+\s+(.+)$/i);
    if (!m) return { level: "", text: str };
    const lv = m[1] + " 级";
    let body = m[2].replace(/(?:\s+(?:\d+|－|-|—|不限|无))+$/g, "").trim();
    body = body.replace(/[，,]/g, "、");
    if (!body || /^[－\-—\s]+$/.test(body)) return null;
    return { level: lv, text: body };
  }

  function makePlate(h, title, iconName, metaText = "") {
    const plate = h.element("section", "cf-plate");
    const head = h.element("div", "cf-plate-head");
    const h4 = h.element("h4");
    if (iconName && window.sheetIcons) h4.append(window.sheetIcons.uiIcon(iconName));
    h4.append(document.createTextNode(title));
    head.append(h4);
    if (metaText) head.append(h.element("span", "cf-plate-meta", metaText));
    plate.append(head);
    return { plate, head };
  }

  function groupSpellsByRank(spells) {
    const groups = new Map();
    for (const sp of spells) {
      const rank = sp.rank == null ? 99 : Number(sp.rank);
      if (!groups.has(rank)) groups.set(rank, []);
      groups.get(rank).push(sp);
    }
    return [...groups.entries()].sort((a, b) => a[0] - b[0]);
  }

  function rankLabel(rank) {
    if (rank === 0) return "戏法";
    if (rank === 99) return "其他法术";
    return rank + " 环法术";
  }

  function buildSpellActions(sp, card, h, extras = {}) {
    const actions = h.spellSourceActions(sp.name, sp.source_id, sp.grant_sources);
    if (sp.available && sp.name === "护盾术") {
      actions.append(h.chatAction("预设反应", "如果" + h.querySubject(card) + "被攻击命中或成为魔法飞弹目标，则立即用反应施放护盾术。", "ref-action"));
    } else if (sp.available && Array.isArray(sp.methods)) {
      for (const origin of sp.methods) {
        const multi = (sp.origins || []).length > 1;
        const draft = () => "让" + h.querySubject(card) + (multi ? "使用" + origin + "来源" : "") + "施放「" + sp.name + "」，" +
          (extras.materials?.[origin] ? "使用材料「" + extras.materials[origin] + "」，" : "") +
          (extras.wardType?.value ? "防护" + extras.wardType.value + "，" : "") +
          (extras.energyType?.value ? "抵抗" + extras.energyType.value + "，" : "") +
          (extras.alterChoice?.value ? "选择" + extras.alterChoice.value : "") +
          (extras.recipient?.value ? "目标是" + extras.recipient.value + "。" : "");
        actions.append(h.chatAction(multi ? "用" + origin + "施放" : "施放", draft, "gear-act primary"));
      }
    }
    for (const [origin, scopes] of Object.entries(sp.scopes_by_origin || {})) {
      if (!scopes.includes("ritual")) continue;
      actions.append(h.chatAction("用" + origin + "举行仪式", () => "让" + h.querySubject(card) + "使用" + origin + "来源以仪式施放「" + sp.name + "」" +
        (extras.materials?.[origin] ? "，使用材料「" + extras.materials[origin] + "」" : "") + "。", "ref-action"));
    }
    if (sp.ritual_minutes != null) {
      actions.append(h.chatAction("询问仪式施法", "查规则：" + h.querySubject(card) + "以仪式施放「" + sp.name + "」需要多久，有哪些条件？", "ref-action"));
    }
    return actions;
  }


  window.sheetViews = {
    cleanClassFeatureLine,
    _shared: {
      uiState,
      classifyGearItem,
      cleanClassFeatureLine,
      makePlate,
      groupSpellsByRank,
      rankLabel,
      buildSpellActions,
    },
  };
})();
