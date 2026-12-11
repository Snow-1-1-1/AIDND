"use strict";

/* VIEW 2 · 行囊与装备 (BG3-Style Paper-Doll + Square Vector-Icon Grid) */
(function () {
  const {
    uiState,
    classifyGearItem,
    cleanClassFeatureLine,
    makePlate,
  } = window.sheetViews._shared;

  /* ========================================================================
   * VIEW 2 · 行囊与装备 (BG3-Style Paper-Doll + Square Vector-Icon Grid)
   * ======================================================================== */
  function drawGear(root, card, h) {
    const gear = card.equipment_view || {};
    const slots = gear.slots || { "主手": card.hands?.main, "副手": card.hands?.off || (card.shield ? "盾牌" : ""), "身体": card.armor };
    const rawItems = (gear.items || Object.entries(card.inventory || {}).filter(([, q]) => q > 0).map(([name, quantity]) => ({ name, quantity, category: "随身物品", equipped: [] })))
      .filter(it => it.category !== "钱币");
    const weightMap = new Map((card.carrying?.rows || []).map(r => [r.name, r.lb]));

    if (!uiState.selectedItem || !rawItems.some(it => it.name === uiState.selectedItem)) {
      const preferred = rawItems.find(it => it.equipped?.length) || rawItems[0];
      uiState.selectedItem = preferred ? preferred.name : null;
    }

    const spread = h.element("div", "inv-spread");

    /* --- LEFT COLUMN: Paper-Doll Equipment Stage + Vitals --- */
    const dollCol = h.element("aside", "inv-doll-col");

    const heroStage = h.element("div", "inv-hero-stage");
    // Body Armor Slot
    const bodyItem = rawItems.find(it => it.name === slots["身体"]);
    const armorSlot = h.element("button", "inv-slot-card" + (!slots["身体"] ? " is-empty" : "") + (uiState.selectedItem && uiState.selectedItem === slots["身体"] ? " is-selected" : ""));
    armorSlot.type = "button";
    armorSlot.append(
      h.element("small", "", "护甲"),
      bodyItem ? window.sheetIcons.itemIcon(bodyItem) : window.sheetIcons.uiIcon("armor"),
      h.element("strong", "", slots["身体"] || "未着甲")
    );
    armorSlot.onclick = () => {
      if (bodyItem) { uiState.selectedItem = bodyItem.name; renderPackAndInspector(); syncDollSelection(); }
    };

    // Center Heraldic Arch Crest
    const arch = h.element("div", "inv-crest-arch");
    arch.append(window.sheetIcons.classCrest(card.class), h.element("span", "inv-crest-name", card.name));

    // Right AC Shield Emblem
    const acBtn = h.element("button", "inv-ac-emblem");
    acBtn.type = "button";
    acBtn.title = "点按展开护甲等级计算构成";
    acBtn.append(window.sheetIcons.uiIcon("shield"), h.element("strong", "", String(card.ac ?? "—")), h.element("small", "", "AC"));
    const acDetailHost = h.element("div");
    const renderAcDetail = () => {
      acDetailHost.replaceChildren();
      if (!uiState.showAc) return;
      const box = h.element("div", "inv-purse-drawer");
      const contribs = card.ac_explanation || [];
      if (contribs.length) {
        box.append(h.element("p", "small", "AC 构成：" + contribs.map((p, i) => (i === 0 ? p.value : h.signed(p.value)) + " " + p.name).join(" ")));
      }
      box.append(h.actionButton("护甲规则原文", () => h.openReference({ id: "phb:r14-1381" }), "ref-action"));
      acDetailHost.append(box);
    };
    acBtn.onclick = () => { uiState.showAc = !uiState.showAc; renderAcDetail(); };
    heroStage.append(armorSlot, arch, acBtn);
    dollCol.append(heroStage, acDetailHost);
    renderAcDetail();

    // XP Bar inside Paper-Doll
    const xpWrap = h.element("div", "cf-xp-inline");
    xpWrap.append(h.element("span", "", "Lv." + card.level + " 经验"));
    const xpTrack = h.element("div", "xp-track"), xpFill = h.element("span");
    const xpPct = card.next_level_xp ? Math.min(100, Math.max(0, 100 * (card.xp || 0) / card.next_level_xp)) : 100;
    xpFill.style.width = xpPct + "%";
    xpTrack.append(xpFill);
    xpWrap.append(xpTrack, h.element("strong", "", card.next_level_xp ? `${card.xp ?? 0}/${card.next_level_xp}` : String(card.xp ?? 0)));
    dollCol.append(xpWrap);

    // Main Hand & Off Hand Slots
    const handsPanel = h.element("div", "inv-hands-panel");
    handsPanel.append(h.element("div", "inv-hands-title", "近战 / 持握槽位"));
    const handsGrid = h.element("div", "inv-hands-grid");
    const handButtons = {};
    for (const [slotName, defaultIcon] of [["主手", "sword"], ["副手", "shield"]]) {
      const eqName = slots[slotName] || "";
      const eqObj = rawItems.find(it => it.name === eqName);
      const btn = h.element("button", "inv-slot-card" + (!eqName ? " is-empty" : "") + (uiState.selectedItem && uiState.selectedItem === eqName ? " is-selected" : ""));
      btn.type = "button";
      btn.append(
        h.element("small", "", slotName),
        eqObj ? window.sheetIcons.itemIcon(eqObj) : window.sheetIcons.uiIcon(defaultIcon),
        h.element("strong", "", eqName || "未装备")
      );
      btn.onclick = () => {
        if (eqObj) { uiState.selectedItem = eqObj.name; renderPackAndInspector(); syncDollSelection(); }
      };
      handButtons[slotName] = btn;
      handsGrid.append(btn);
    }
    handsPanel.append(handsGrid);
    dollCol.append(handsPanel);

    if (gear.dressing) {
      const d = gear.dressing, dBox = h.element("div", "inv-purse-drawer");
      dBox.append(h.element("p", "small", (d.don ? "正在穿上" : "正在脱下") + d.name + " · " + d.rounds + "/" + d.required + " 轮"));
      const dActs = h.element("div", "tags");
      dActs.append(
        h.chatAction("继续", "让" + h.querySubject(card) + "继续" + (d.don ? "穿上" : "脱下") + d.name + "。", "ref-action"),
        h.chatAction("停止", "让" + h.querySubject(card) + "停止穿脱甲。", "ref-action")
      );
      dBox.append(dActs);
      dollCol.append(dBox);
    }

    // Bottom Vitals: HP + Speed + Initiative
    const dollVitals = h.element("div", "inv-doll-vitals");
    const hpPct = Math.min(100, Math.max(0, 100 * (card.hp || 0) / (card.max_hp || 1)));
    const hpTone = hpPct <= 30 ? "low" : hpPct <= 60 ? "warn" : "ok";
    const hpBox = h.element("div", "hud-hp");
    const hpMeta = h.element("div", "hud-hp-meta");
    hpMeta.append(h.element("span", "", "生命值"), h.element("strong", "hud-hp-val " + hpTone, `${card.hp ?? 0} / ${card.max_hp ?? 0}`));
    const hpTr = h.element("div", "hp-track"), hpSp = h.element("span", hpTone);
    hpSp.style.width = hpPct + "%";
    hpTr.append(hpSp);
    hpBox.append(hpMeta, hpTr);
    dollVitals.append(hpBox);

    const miniRow = h.element("div", "inv-mini-row");
    const spd = gear.speed ?? card.effective_speed ?? card.speed;
    const mSpd = h.element("div", "inv-mini-stat");
    mSpd.append(h.element("span", "", "移速"), h.element("strong", "", spd != null ? spd + " 尺" : "—"));
    const mInit = h.element("div", "inv-mini-stat");
    mInit.append(h.element("span", "", "先攻"), h.element("strong", "", h.initiativeText(card)));
    miniRow.append(mSpd, mInit);
    dollVitals.append(miniRow);
    dollCol.append(dollVitals);

    /* --- RIGHT COLUMN: Category Filter + Gold Purse + Square Icon Grid + Bottom Inspector --- */
    const packCol = h.element("div", "inv-pack-col");
    const grouped = { combat: [], arcane: [], supply: [] };
    for (const it of rawItems) grouped[classifyGearItem(it)].push(it);
    if (uiState.gearFilter !== "all" && !grouped[uiState.gearFilter]?.length) uiState.gearFilter = "all";

    const topBar = h.element("div", "inv-top-bar");
    const filterRow = h.element("div", "inv-filter-row");
    const filterButtons = [];
    for (const [id, lbl, cnt] of [
      ["all", "全部", rawItems.length],
      ["combat", "装备", grouped.combat.length],
      ["arcane", "施法与关键", grouped.arcane.length],
      ["supply", "杂物补给", grouped.supply.length]
    ]) {
      if (id !== "all" && !cnt) continue;
      const b = h.element("button", "inv-filter-btn", `${lbl} ${cnt}`);
      b.type = "button";
      b.setAttribute("aria-pressed", String(uiState.gearFilter === id));
      b.onclick = () => {
        uiState.gearFilter = id;
        for (const [fid, fbtn] of filterButtons) fbtn.setAttribute("aria-pressed", String(fid === id));
        renderPackAndInspector();
      };
      filterButtons.push([id, b]);
      filterRow.append(b);
    }
    topBar.append(filterRow);

    const rightTools = h.element("div", "inv-right-tools");
    if (rawItems.length > 6) {
      const search = h.element("input", "inv-search");
      search.type = "search"; search.placeholder = "筛选物品…"; search.value = uiState.gearSearch;
      search.setAttribute("aria-label", "筛选行囊物品");
      search.oninput = () => { uiState.gearSearch = search.value; renderPackAndInspector(); };
      rightTools.append(search);
    }
    const gpText = ((gear.wallet_cp || 0) / 100).toLocaleString("zh-CN", { maximumFractionDigits: 2 }) + " GP";
    const purseBtn = h.element("button", "inv-purse-btn");
    purseBtn.type = "button";
    purseBtn.title = "点按展开钱币明细与近期收支";
    purseBtn.append(window.sheetIcons.uiIcon("coin"), document.createTextNode(gpText));
    const purseDrawerHost = h.element("div");
    const renderPurseDrawer = () => {
      purseDrawerHost.replaceChildren();
      if (!uiState.showPurse) return;
      const box = h.element("div", "inv-purse-drawer");
      const coins = (gear.items || []).filter(item => item.category === "钱币");
      if (coins.length) {
        const cWrap = h.element("div", "tags");
        for (const c of coins) cWrap.append(h.element("span", "coin-pill", c.name + " ×" + c.quantity));
        box.append(cWrap);
      } else {
        box.append(h.element("p", "small", "当前随身折合 " + gpText));
      }
      if (gear.history?.length) {
        for (const entry of gear.history.slice(0, 5)) {
          const cash = entry.cash_change_cp;
          const payment = Number.isFinite(cash) ? (cash < 0 ? "付 " : "收 ") + Math.abs(cash) + " 铜" : "";
          const row = h.element("div", "history-row");
          row.append(h.element("strong", "", entry.item + " " + (entry.quantity > 0 ? "+" : "") + entry.quantity),
            h.element("small", "", [entry.merchant, payment].filter(Boolean).join(" · ")));
          box.append(row);
        }
      }
      purseDrawerHost.append(box);
    };
    purseBtn.onclick = () => { uiState.showPurse = !uiState.showPurse; renderPurseDrawer(); };
    rightTools.append(purseBtn);
    topBar.append(rightTools);
    packCol.append(topBar, purseDrawerHost);
    renderPurseDrawer();

    const gridEl = h.element("div", "inv-grid");
    const inspectorEl = h.element("div", "inv-inspector");
    packCol.append(gridEl, inspectorEl);

    const syncDollSelection = () => {
      armorSlot.classList.toggle("is-selected", !!uiState.selectedItem && uiState.selectedItem === slots["身体"]);
      for (const [sName, btn] of Object.entries(handButtons)) {
        btn.classList.toggle("is-selected", !!uiState.selectedItem && uiState.selectedItem === slots[sName]);
      }
    };

    const buildItemRefs = (it) => {
      const btns = [];
      if (it.weapon_source) btns.push(h.actionButton("武器表", () => h.openReference({ id: it.weapon_source, quote: it.weapon_quote }), "ref-action"));
      if (it.wear_source) btns.push(h.actionButton("原文", () => h.openReference({ id: it.wear_source }), "ref-action"));
      if (it.item_source) btns.push(h.actionButton("原文", () => h.openReference({ id: it.item_source }), "ref-action"));
      if (it.supply_source && !btns.length) btns.push(h.actionButton("价格重量表", () => h.openReference({ id: it.supply_source, quote: it.supply_quote }), "ref-action"));
      if (it.potion_source) btns.push(h.actionButton("药水表", () => h.openReference({ id: it.potion_source }), "ref-action"));
      if (it.armor_rules) btns.push(h.actionButton("护甲表", () => h.openReference({ id: it.armor_source || "phb:p145", quote: it.armor_quote }), "ref-action"));
      return btns;
    };

    const buildItemActions = (it) => {
      const acts = [];
      if (it.potion_source) {
        acts.push(h.chatAction("饮用", (h.selectedActor === "companion" ? "同伴" : "我") + "喝下一瓶" + it.name + "。", "gear-act primary"));
      }
      if (["武器", "防具"].includes(it.category) || it.casting_gear) {
        const subject = "让" + h.querySubject(card);
        if (!it.equipped?.length && (it.category === "武器" || it.casting_gear)) {
          for (const slot of ["主手", "副手"]) acts.push(h.chatAction("装至" + slot, subject + "将" + it.name + "换至" + slot + "。", slot === "主手" ? "gear-act primary" : "gear-act"));
        } else if ((it.category === "武器" || it.casting_gear) && it.equipped?.length > 1) {
          for (const slot of it.equipped) acts.push(h.chatAction("卸下" + slot, subject + "收起" + slot + "的" + it.name + "。", "gear-act"));
        } else if (it.is_shield && !it.equipped?.length && slots["副手"]) {
          acts.push(h.chatAction("换至副手", subject + "将" + it.name + "换至副手。", "gear-act primary"));
        } else {
          const phrase = it.equipped?.length ? "卸下" + it.name : "装备" + it.name;
          acts.push(h.chatAction(it.equipped?.length ? "卸下" : "装备", subject + phrase + "。", "gear-act" + (it.equipped?.length ? "" : " primary")));
        }
      }
      return acts;
    };

    function renderInspector(item) {
      inspectorEl.replaceChildren();
      if (!item) {
        inspectorEl.append(h.element("p", "empty-note", "点击上方行囊格子查验物品详情或切换装备。"));
        return;
      }
      const main = h.element("div", "inv-insp-main");
      const titleRow = h.element("div", "inv-insp-title");
      titleRow.append(h.element("strong", "", item.name));
      if (item.equipped?.length) titleRow.append(h.element("span", "worn", "已装备 · " + item.equipped.join("/")));
      if (item.attunement) titleRow.append(h.element("span", "spell-note", item.attunement));
      main.append(titleRow);

      const tags = h.element("div", "inv-insp-tags");
      if (item.category) tags.append(h.element("span", "inv-insp-pill", item.category));
      if (item.detail) tags.append(h.element("span", "inv-insp-pill", item.detail));
      tags.append(h.element("span", "inv-insp-pill", "数量 ×" + (item.quantity ?? 1)));
      const lb = weightMap.get(item.name);
      if (lb != null) tags.append(h.element("span", "inv-insp-pill", Number(lb.toFixed(2)) + " 磅"));
      if (item.wear_bonus) tags.append(h.element("span", "inv-insp-pill", item.wear_bonus));
      main.append(tags);

      const extraNotes = [];
      if (item.properties) extraNotes.push("特性：" + item.properties);
      else if (item.weapon_traits) extraNotes.push("武器特性：" + item.weapon_traits.replace(/\s+/g, "、"));
      if (item.container_status) {
        const cd = [item.container_status];
        if (item.visible_liquid) cd.push(item.visible_liquid);
        if (item.visible_contents?.length) cd.push(item.visible_contents.map(v => v.name + " ×" + v.quantity).join("、"));
        extraNotes.push(cd.join(" · "));
      }
      if (extraNotes.length) main.append(h.element("p", "inv-insp-note", extraNotes.join(" · ")));

      const acts = h.element("div", "inv-insp-actions");
      for (const btn of buildItemActions(item)) acts.append(btn);
      for (const ref of buildItemRefs(item).slice(0, 2)) acts.append(ref);
      inspectorEl.append(main, acts);
    }

    function renderPackAndInspector() {
      gridEl.replaceChildren();
      const q = uiState.gearSearch.trim().toLowerCase();
      const sourceList = uiState.gearFilter === "all" ? rawItems : (grouped[uiState.gearFilter] || []);
      const filtered = sourceList.filter(it => !q || (it.name || "").toLowerCase().includes(q) || (it.detail || "").toLowerCase().includes(q));

      if (!filtered.length) {
        gridEl.append(h.element("p", "empty-note", q ? "没有匹配「" + uiState.gearSearch + "」的物品。" : "该分类下暂无物品。"));
        renderInspector(null);
        return;
      }

      if (!filtered.some(it => it.name === uiState.selectedItem)) {
        uiState.selectedItem = filtered[0].name;
      }

      for (const it of filtered) {
        const clsKey = classifyGearItem(it);
        const tile = h.element(
          "button",
          "inv-tile" +
            (it.equipped?.length ? " is-equipped" : "") +
            (clsKey === "arcane" ? " is-arcane" : "") +
            (it.name === uiState.selectedItem ? " is-selected" : "")
        );
        tile.type = "button";
        tile.title = it.name + (it.detail ? " · " + it.detail : "");
        tile.append(window.sheetIcons.itemIcon(it), h.element("span", "inv-tile-name", it.name));
        if (it.equipped?.length) {
          const seal = h.element("span", "inv-eq-seal");
          seal.append(window.sheetIcons.uiIcon("check"));
          tile.append(seal);
        }
        if ((it.quantity || 1) > 1) {
          tile.append(h.element("span", "inv-qty-tag", String(it.quantity)));
        }
        tile.onclick = () => {
          uiState.selectedItem = it.name;
          renderPackAndInspector();
          syncDollSelection();
        };
        gridEl.append(tile);
      }

      // Fill neatly to an even shelf grid (min 14 slots when unfiltered)
      const targetMin = uiState.gearFilter === "all" && !q ? Math.max(14, Math.ceil(filtered.length / 7) * 7) : 0;
      for (let i = filtered.length; i < targetMin; i++) {
        gridEl.append(h.element("div", "inv-tile is-empty"));
      }

      renderInspector(filtered.find(it => it.name === uiState.selectedItem) || filtered[0]);
    }

    renderPackAndInspector();

    // Bottom Encumbrance Footer
    const footer = h.element("div", "inv-footer");
    if (card.carrying) {
      const load = card.carrying;
      const pounds = v => Number(v.toFixed(2)) + " 磅";
      const loadWrap = h.element("div", "inv-load-wrap");
      loadWrap.append(window.sheetIcons.uiIcon("scale"));
      loadWrap.append(h.element("span", "", "负重"), h.element("strong", "", (load.exact ? "" : "≥ ") + pounds(load.known_lb) + (load.capacity_lb ? " / " + pounds(load.capacity_lb) : "")));
      if (load.capacity_lb) {
        const pct = Math.min(100, Math.round(100 * load.known_lb / load.capacity_lb));
        const bar = h.element("div", "hp-track"), fill = h.element("span", pct > 85 ? "low" : pct > 60 ? "warn" : "ok");
        fill.style.width = pct + "%";
        bar.append(fill);
        loadWrap.append(bar);
      }
      footer.append(loadWrap);
    }
    footer.append(h.element("span", "", `${rawItems.length} 种物品 · 点击格子查验详情或换装`));
    packCol.append(footer);

    spread.append(dollCol, packCol);
    root.append(spread);

    // Optional magic attunement / weapon bonds / item damage below the spread (only when present)
    const attuned = card.attuned || [], worn = card.worn_magic || {}, charges = card.item_charges || {};
    if (attuned.length || Object.keys(worn).length || Object.keys(charges).length) {
      const { plate: mPlate } = makePlate(h, "魔法物品与同调", "spark", `同调 ${attuned.length} / 3`);
      h.facts(mPlate, [["同调", attuned.join("、") || "无"], ["穿戴", Object.keys(worn).join("、") || "无"]]);
      for (const [name, res] of Object.entries(charges)) {
        const row = h.element("div", "feature-row");
        row.append(h.element("span", "", name), h.element("strong", "", "充能 " + res.remaining + " / " + res.max));
        mPlate.append(row);
      }
      root.append(mPlate);
    }
  }


  window.sheetViews.drawGear = drawGear;
})();
