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

  /* ========================================================================
   * VIEW 1 · 角色卡 (Two-Column CRPG Character Folio Spread)
   * ======================================================================== */
  function drawSummary(root, card, h) {
    const spread = h.element("div", "cf-spread");
    const left = h.element("div", "cf-col-left");
    const right = h.element("div", "cf-col-right");

    /* --- LEFT 1: 3x2 Attributes + Integrated Saving Throws --- */
    const { plate: attrPlate } = makePlate(h, "属性与豁免", "shield", "黄铜标为豁免熟练");
    const attrGrid = h.element("div", "cf-attr-grid");
    const saveSet = new Set(card.saves || []);
    const saveMods = card.base_save_modifiers || {};
    for (const [key, label] of Object.entries(h.attrNames)) {
      const score = card.abilities?.[key];
      const mod = score == null ? null : Math.floor((score - 10) / 2);
      const saveVal = saveMods[key] != null ? saveMods[key] : mod;
      const prof = saveSet.has(key);
      const tile = h.element("div", "cf-attr-tile" + (prof ? " is-prof" : ""));
      if (prof) tile.title = label + "豁免熟练";
      tile.append(
        h.element("span", "cf-attr-name", label),
        h.element("strong", "cf-attr-mod", mod == null ? "—" : h.signed(mod)),
        h.element("span", "cf-attr-score", score == null ? "—" : String(score)),
        h.element("span", "cf-attr-save", "豁免 " + (saveVal == null ? "—" : h.signed(saveVal)))
      );
      attrGrid.append(tile);
    }
    attrPlate.append(attrGrid);
    left.append(attrPlate);

    /* --- LEFT 2: Front-and-Center Languages, Senses & Proficiencies! --- */
    const langs = card.racial_profile?.languages || card.languages || [];
    const langProfileMap = new Map((card.language_profile || []).map(entry => [entry.name, entry]));
    const { plate: keyPlate, head: keyHead } = makePlate(h, "语言、感官与熟练", "lang");
    if (langs.length) {
      keyHead.append(h.actionButton("语言表", () => h.openReference({ id: "phb:r123-324" }), "ref-action"));
    }
    const keyRows = h.element("div", "cf-key-rows");

    // 1) Languages right at the top!
    const langRow = h.element("div", "cf-key-row");
    langRow.append(h.element("span", "cf-key-label", "通晓语言"));
    const langChips = h.element("div", "cf-chip-row");
    if (langs.length) {
      for (const name of langs) {
        const entry = langProfileMap.get(name);
        const chip = h.element("span", "cf-lang-chip");
        chip.append(document.createTextNode(name));
        if (entry) {
          const prov = (entry.grants || []).map(g => g.label).join("、");
          const script = entry.script && entry.script !== "—" ? entry.script + "文字" : "";
          chip.title = [entry.category, prov, script].filter(Boolean).join(" · ");
        }
        langChips.append(chip);
      }
    } else {
      langChips.append(h.element("span", "cf-prof-chip", "未登记"));
    }
    langRow.append(langChips);
    keyRows.append(langRow);

    // 2) Senses & Passive Perception
    const senses = [];
    if (card.darkvision) senses.push("黑暗视觉 " + card.darkvision + " 尺");
    const percMod = card.base_skill_modifiers?.["察觉"];
    if (percMod != null) senses.push("被动察觉 " + (10 + percMod));
    if (card.size) senses.push("体型 · " + card.size);
    if (senses.length) {
      const sRow = h.element("div", "cf-key-row");
      sRow.append(h.element("span", "cf-key-label", "感官特性"));
      const sChips = h.element("div", "cf-chip-row");
      for (const txt of senses) sChips.append(h.element("span", "cf-prof-chip", txt));
      sRow.append(sChips);
      keyRows.append(sRow);
    }

    // 3) Armor & Tool Training (shown cleanly when present)
    const toolTraining = card.tool_training_bonuses
      ? Object.entries(card.tool_training_bonuses).map(([name, bonus]) => name + " " + h.signed(bonus))
      : (card.tools || []);
    const training = [...(card.armor_training || []).map(a => "护甲·" + a), ...toolTraining];
    if (training.length) {
      const tRow = h.element("div", "cf-key-row");
      tRow.append(h.element("span", "cf-key-label", "护甲工具"));
      const tChips = h.element("div", "cf-chip-row");
      for (const txt of training) tChips.append(h.element("span", "cf-prof-chip", txt));
      tRow.append(tChips);
      keyRows.append(tRow);
    }
    keyPlate.append(keyRows);
    left.append(keyPlate);

    /* --- LEFT 3: 18-Skill 2-Column Ledger (Proficient & Expertise Sorted FIRST!) --- */
    const skillMods = card.base_skill_modifiers || {};
    const profSet = new Set(card.skills || []);
    const expSet = new Set(card.expertise || []);
    const allSkillNames = Object.keys(skillMods).length ? Object.keys(skillMods) : [...profSet];
    const sortedSkills = [...allSkillNames].sort((a, b) => {
      const ra = expSet.has(a) ? 0 : profSet.has(a) ? 1 : 2;
      const rb = expSet.has(b) ? 0 : profSet.has(b) ? 1 : 2;
      if (ra !== rb) return ra - rb;
      return 0;
    });
    const { plate: skPlate } = makePlate(h, "技能判定", "spark", "熟练 " + profSet.size + " 项已置顶");
    const skGrid = h.element("div", "cf-skill-grid");
    for (const sk of sortedSkills) {
      const isExp = expSet.has(sk);
      const isProf = profSet.has(sk);
      const mod = skillMods[sk];
      const row = h.element("div", "cf-skill-row" + (isExp ? " is-exp" : isProf ? " is-prof" : ""));
      if (isExp) row.title = sk + "（专精双倍熟练）";
      else if (isProf) row.title = sk + "（熟练）";
      const skLeft = h.element("span", "cf-skill-left");
      skLeft.append(h.element("i", "cf-skill-dot"), h.element("span", "", sk));
      row.append(skLeft, h.element("span", "cf-skill-mod", mod == null ? "—" : h.signed(mod)));
      skGrid.append(row);
    }
    skPlate.append(skGrid);
    left.append(skPlate);

    /* --- RIGHT 1: Compact Vitals, XP Bar & Active Resources --- */
    const { plate: vitPlate } = makePlate(h, "战备与资源", "heart", h.memberStatus(card));
    const vitGrid = h.element("div", "cf-vitals-grid");
    const spd = card.effective_speed ?? card.speed;
    const initStr = h.initiativeText(card);
    const hpText = (card.hp ?? 0) + " / " + (card.max_hp ?? 0) + (card.temp_hp > 0 ? " +" + card.temp_hp : "");
    const hpLow = (card.hp || 0) * 3 <= (card.max_hp || 1);
    const vitalRows = [
      ["生命值", hpText, hpLow ? "hp-low" : "", ""],
      ["护甲 AC", card.ac ?? "—", "", "is-ac"],
      ["移速", spd != null ? spd + " 尺" : "—", "", ""],
      ["先攻", initStr, "", ""]
    ];
    for (const [lbl, val, valCls, cellCls] of vitalRows) {
      const cell = h.element("div", "cf-vital-cell" + (cellCls ? " " + cellCls : ""));
      cell.append(h.element("small", "", lbl), h.element("strong", valCls, val));
      vitGrid.append(cell);
    }
    vitPlate.append(vitGrid);

    // XP Bar right inside vitals
    const canLevelUp = !!(card.next_level_xp && (card.xp || 0) >= card.next_level_xp);
    const xpInline = h.element("div", "cf-xp-inline");
    xpInline.append(h.element("span", "", "经验值"));
    const xpTrack = h.element("div", "xp-track"), xpFill = h.element("span");
    const xpPct = card.next_level_xp ? Math.min(100, Math.max(0, 100 * (card.xp || 0) / card.next_level_xp)) : 100;
    xpFill.style.width = xpPct + "%";
    xpTrack.append(xpFill);
    xpInline.append(xpTrack, h.element("strong", "", card.next_level_xp ? `${card.xp ?? 0} / ${card.next_level_xp}` : `${card.xp ?? 0} EXP`));
    if (canLevelUp) {
      const lvBtn = h.element("button", "hud-levelup-btn", "前往升级");
      lvBtn.type = "button";
      lvBtn.onclick = () => h.switchTab("growth");
      xpInline.append(lvBtn);
    }
    vitPlate.append(xpInline);

    // Compact slots + class resources + hit dice + active concentration
    const resStrip = h.element("div", "cf-res-strip");
    const cap = card.slot_max || card.slots || [];
    if (cap.length && !card.pact?.standalone) {
      (card.slots || cap).forEach((rem, idx) => {
        const total = Math.max(cap[idx] || 0, rem || 0);
        if (!total) return;
        const tag = h.element("span", "cf-res-tag");
        tag.append(h.element("span", "", (idx + 1) + " 环"));
        const orbs = h.element("span", "slot-orbs");
        for (let i = 0; i < total; i++) orbs.append(h.element("i", "slot-orb" + (i < rem ? " lit" : " empty")));
        tag.append(orbs, h.element("b", "", rem + "/" + total));
        resStrip.append(tag);
      });
    }
    if (card.pact) {
      const p = card.pact;
      resStrip.append(h.element("span", "cf-res-tag", `契约 ${p.rank} 环 ${p.remaining}/${p.max}`));
    }
    for (const [rName, rVal] of Object.entries(card.resources || {})) {
      const txt = rVal.unlimited || (rName === "荒野形态" && card.class_levels?.["德鲁伊"] >= 20) ? "不限" : `${rVal.remaining}/${rVal.max}`;
      resStrip.append(h.element("span", "cf-res-tag", `${rName} ${txt}`));
    }
    const hdText = card.hit_pool
      ? Object.entries(card.hit_pool).map(([die, r]) => `d${die} ${r.remaining}/${r.max}`).join("、")
      : (card.hit_die ? `${card.hit_dice}d${card.hit_die}` : "");
    if (hdText) resStrip.append(h.element("span", "cf-res-tag", "生命骰 " + hdText));
    const slots = card.equipment_view?.slots;
    if (slots?.["主手"]) resStrip.append(h.element("span", "cf-res-tag", "主手 · " + slots["主手"]));
    if (card.concentration) {
      resStrip.append(h.element("span", "cf-res-tag", "专注 · " + card.concentration));
      resStrip.append(h.chatAction("结束专注", card.thoughts ? (h.selectedActor === "hero" ? "我" : "让同伴") + "结束侦测思想的专注。" : "让" + h.querySubject(card) + "主动结束对「" + card.concentration + "」的专注。", "ref-action"));
    }
    if (card.shield_policy) {
      resStrip.append(h.chatAction("取消护盾术预设", "取消" + h.querySubject(card) + "的护盾术反应安排。", "ref-action"));
    }
    if (card.short_rest_recovery) {
      for (const [die, pool] of Object.entries(card.hit_pool || {})) {
        if (pool.remaining > 0) resStrip.append(h.chatAction("用一粒 d" + die, (h.selectedActor === "hero" ? "我" : "同伴") + "用一粒 d" + die + " 生命骰", "ref-action"));
      }
    }
    if (resStrip.childElementCount) vitPlate.append(resStrip);
    right.append(vitPlate);

    /* --- RIGHT 2: Grouped Clickable Spellbook Overview (Image 4 Style!) --- */
    const spells = card.spellbook || (card.spells || []).map(name => ({
      name, rank: null, origins: [card.class], available: (card.prepared || []).includes(name),
      readiness: (card.prepared || []).includes(name) ? "已准备" : "已习得"
    }));
    if (spells.length) {
      const formatComponents = (raw) => {
        if (!raw) return "";
        return raw
          .replace(/\bV\b/g, "言语(V)")
          .replace(/\bS\b/g, "手势(S)")
          .replace(/\bM\b/g, "材料(M)");
      };
      if (!uiState.summarySpell || !spells.some(item => item.name === uiState.summarySpell)) {
        uiState.summarySpell = spells[0].name;
      }
      const { plate: spPlate, head: spHead } = makePlate(h, "已学法术", "book", "点按查看效果");
      spHead.append(h.actionButton("全部法术详情 ›", () => h.switchTab("spell"), "ref-action"));
      const groupsWrap = h.element("div", "cf-spell-groups");
      const inspectorHost = h.element("div");

      const renderSummarySpellInspector = () => {
        inspectorHost.replaceChildren();
        const sp = spells.find(item => item.name === uiState.summarySpell);
        if (!sp) return;
        const box = h.element("div", "cf-spell-inspector");
        const top = h.element("div", "cf-spell-insp-head");
        const nameWrap = h.element("div", "cf-spell-insp-title");
        nameWrap.append(h.element("strong", "", sp.name));
        if (sp.school) nameWrap.append(h.element("span", "cf-spell-insp-school", sp.school));
        top.append(
          nameWrap,
          h.element("span", sp.available ? "worn" : "spell-note", sp.readiness || (sp.available ? "可施放" : "尚未准备"))
        );
        box.append(top);
        const coreDesc = sp.summary || sp.effect || "";
        if (coreDesc) {
          const eff = h.element("div", "cf-spell-insp-effect");
          eff.append(h.element("p", "", coreDesc));
          if (sp.effect && sp.effect.length > coreDesc.length + 8) {
            const extraParas = sp.effect.split("\n").filter(Boolean);
            const rest = extraParas.length > 1 ? extraParas.slice(1) : [sp.effect];
            const more = h.element("details", "cf-spell-more");
            more.append(h.element("summary", "", "展开完整效果与升环说明"));
            for (const para of rest) more.append(h.element("p", "", para));
            eff.append(more);
          }
          box.append(eff);
        }
        const metaBits = [
          sp.time && ("施法时间 " + sp.time),
          sp.distance && ("距离 " + sp.distance),
          sp.duration && ("持续 " + sp.duration),
          sp.components && ("成分 " + formatComponents(sp.components))
        ].filter(Boolean);
        for (const c of (sp.casting || [])) {
          metaBits.push(`${c.origin || ""} 命中 ${h.signed(c.attack)} · 豁免难度 ${c.dc}`.trim());
        }
        if (metaBits.length) {
          const meta = h.element("div", "cf-spell-insp-meta");
          for (const bit of metaBits) meta.append(h.element("span", "", bit));
          box.append(meta);
        }
        const acts = h.element("div", "cf-spell-insp-actions");
        acts.append(h.spellSourceActions(sp.name, sp.source_id, sp.grant_sources));
        acts.append(h.actionButton("在法术书中展开", () => { uiState.openSpell = sp.name; h.switchTab("spell"); }, "ref-action"));
        box.append(acts);
        inspectorHost.append(box);
      };

      const renderTiers = () => {
        groupsWrap.replaceChildren();
        for (const [rank, list] of groupSpellsByRank(spells)) {
          const tier = h.element("div", "cf-spell-tier");
          const tHead = h.element("div", "cf-spell-tier-head");
          tHead.append(h.element("span", "", rankLabel(rank)), h.element("span", "", String(list.length)));
          tier.append(tHead);
          const chipRow = h.element("div", "cf-spell-chips");
          for (const sp of list) {
            const isSel = uiState.summarySpell === sp.name;
            const chip = h.element("button", "cf-spell-chip" + (!sp.available ? " is-unprep" : "") + (isSel ? " is-selected" : ""));
            chip.type = "button";
            chip.append(document.createTextNode(sp.name));
            if (sp.ritual_minutes != null || (sp.labels || []).includes("仪式")) chip.append(h.element("em", "", "仪"));
            chip.title = (sp.summary ? sp.summary + "\n" : "") + (sp.readiness || "") + (sp.time ? " · " + sp.time : "");
            chip.onclick = () => {
              uiState.summarySpell = uiState.summarySpell === sp.name ? null : sp.name;
              renderTiers();
              renderSummarySpellInspector();
            };
            chipRow.append(chip);
          }
          tier.append(chipRow);
          groupsWrap.append(tier);
        }
      };

      renderTiers();
      renderSummarySpellInspector();
      spPlate.append(groupsWrap, inspectorHost);
      right.append(spPlate);
    }

    /* --- RIGHT 3: Unified Character Features (Background + Feats + Race + Cleaned Class Features) --- */
    const { plate: featPlate } = makePlate(h, "人物特性与专长", "spark");
    const featList = h.element("div", "cf-feat-list");

    if (card.background_feature) {
      const row = h.element("div", "cf-feat-static");
      const title = h.element("span", "cf-feat-title");
      title.append(h.element("strong", "", card.background_feature), h.element("span", "cf-feat-sub", (card.background || "") + "背景"));
      row.append(title, h.element("span", "cf-feat-badge", "背景"));
      featList.append(row);
    }

    const featSet = new Set(card.feats || []);
    for (const name of featSet) {
      const choiceObj = card.choices?.["专长·" + name];
      const hasDetail = !!card.feat_sources?.[name] || (choiceObj && typeof choiceObj === "object");
      if (hasDetail) {
        const det = h.element("details", "cf-feat-item");
        const sum = h.element("summary");
        const title = h.element("span", "cf-feat-title");
        title.append(h.element("strong", "", name));
        sum.append(title, h.element("span", "cf-feat-badge feat", "专长"));
        det.append(sum);
        const body = h.element("div", "cf-feat-body");
        if (choiceObj && typeof choiceObj === "object" && !Array.isArray(choiceObj)) {
          const pairs = Object.entries(choiceObj).map(([k, v]) => `${k}：${Array.isArray(v) ? v.join("、") : (h.attrNames[v] || v)}`);
          if (pairs.length) body.append(h.element("p", "small", pairs.join(" · ")));
        }
        if (card.feat_sources?.[name]) body.append(h.ruleAction(name, card.feat_sources[name]));
        det.append(body);
        featList.append(det);
      } else {
        const row = h.element("div", "cf-feat-static");
        row.append(h.element("strong", "", name), h.element("span", "cf-feat-badge feat", "专长"));
        featList.append(row);
      }
    }

    for (const trait of (card.racial_profile?.traits || [])) {
      // Skip bare "专长" row if that exact feat is already promoted right above
      if (trait.name === "专长" && trait.selection && featSet.has(trait.selection)) continue;
      if (trait.name === "额外语言" && langs.length) continue;
      const det = h.element("details", "cf-feat-item");
      const sum = h.element("summary");
      const title = h.element("span", "cf-feat-title");
      title.append(h.element("strong", "", trait.name));
      if (trait.selection) title.append(h.element("span", "cf-feat-sub", trait.selection));
      sum.append(title, h.element("span", "cf-feat-badge race", card.race || "种族"));
      det.append(sum);
      const body = h.element("div", "cf-feat-body");
      if (trait.origin) body.append(h.element("p", "small", trait.origin));
      if (trait.source?.quote) body.append(h.element("blockquote", "racial-quote", trait.source.quote));
      if (trait.source?.id) body.append(h.ruleAction(trait.name, trait.source.id));
      det.append(body);
      featList.append(det);
    }

    const cleanedClassFeats = (card.features || []).map(cleanClassFeatureLine).filter(Boolean);
    for (const cf of cleanedClassFeats) {
      const row = h.element("div", "cf-feat-static");
      const title = h.element("span", "cf-feat-title");
      title.append(h.element("strong", "", cf.text));
      if (cf.level) title.append(h.element("span", "cf-feat-sub", (card.class || "职业") + " " + cf.level));
      row.append(title, h.element("span", "cf-feat-badge", card.class || "职业"));
      featList.append(row);
    }

    if (card.fighting_style || card.style) {
      const row = h.element("div", "cf-feat-static");
      row.append(h.element("strong", "", "战斗风格 · " + (card.fighting_style || card.style)), h.element("span", "cf-feat-badge", "职业"));
      featList.append(row);
    }

    if (!featList.childElementCount) {
      featList.append(h.element("p", "empty-note", "暂无已登记的特性。"));
    }
    featPlate.append(featList);
    right.append(featPlate);

    /* --- RIGHT 4: Conditional Active Effects, Conditions & Companions --- */
    const rulesMinutes = h.getRulesMinutes();
    if (card.effective_conditions?.length || card.exhaustion || card.active_effects?.length || card.resistances?.length) {
      const { plate: fxPlate } = makePlate(h, "当前生效状态与抗性", "eye");
      if (card.effective_conditions?.length || card.exhaustion) {
        const cWrap = h.element("div", "tags");
        for (const v of (card.effective_conditions || [])) {
          cWrap.append(h.chatAction(v.name + " · PHB " + v.page, "查规则：" + v.name + "状态如何影响行动？", "ref-action"));
        }
        if (card.exhaustion) {
          cWrap.append(h.chatAction("力竭 " + card.exhaustion + " 级", "查规则：力竭怎样恢复？", "ref-action"));
        }
        fxPlate.append(cWrap);
      }
      if (card.active_effects?.length) {
        for (const effect of card.active_effects) {
          const row = h.element("div", "effect-record");
          const seconds = Math.max(0, Math.round((effect.until - rulesMinutes) * 60));
          const duration = effect.suspended ? "石化中暂停" : effect.turn_limit ? effect.turn_limit : effect.next_turn_start ? "至下回合开始" : effect.end_turns ? "至下回合结束" : seconds < 60 ? "剩余 " + seconds + " 秒" : "剩余 " + Math.ceil(seconds / 60) + " 分钟";
          row.append(h.element("strong", "", effect.name), h.element("small", "", duration));
          if (effect.summary) row.append(h.element("p", "small", effect.summary));
          if (effect.rule_source) row.append(h.iconRefButton(effect.name + "原文", { id: effect.rule_source, query: effect.name }));
          fxPlate.append(row);
        }
      }
      if (card.resistances?.length) h.badges(fxPlate, "伤害抗性", card.resistances);
      right.append(fxPlate);
    }

    if (card.familiar) {
      const pet = card.familiar, { plate: petPlate } = makePlate(h, "魔宠 · " + pet.form, "spark");
      h.facts(petPlate, [["形态", pet.form + " · " + pet.creature_type], ["生命", pet.hp + " / " + pet.max_hp], ["AC", pet.ac], ["移动", pet.movement]]);
      petPlate.append(h.ruleAction("获得魔宠", pet.source));
      right.append(petPlate);
    }

    if (card.beast_companion) {
      const beast = card.beast_companion, { plate: bPlate } = makePlate(h, "野兽伴侣 · " + beast.name, "spark");
      h.facts(bPlate, [["种类", beast.species + " · CR " + beast.cr], ["生命", beast.hp + " / " + beast.max_hp], ["AC", beast.ac], ["移动", beast.movement]]);
      right.append(bPlate);
    }

    /* --- RIGHT 5: Quiet Collapsible Archive (Roleplay, Height/Weight, Creation Origin) --- */
    const archive = h.element("details", "archive-drawer");
    archive.append(h.element("summary", "", "人物档案、体貌与建卡记录"));
    const archiveBody = h.element("div", "archive-body");
    if (card.physical_profile) {
      const appRow = h.element("div", "archive-block");
      appRow.append(h.element("strong", "", "身高与体重"), h.element("p", "small", card.physical_profile.description));
      archiveBody.append(appRow);
    }
    const profile = card.roleplay || {};
    const rpRows = [
      ["个性特点", Array.isArray(profile.traits) ? profile.traits.join("；") : null],
      ["理想", profile.ideal], ["牵绊", profile.bond], ["缺点", profile.flaw],
      ["激励", card.inspiration ? "已持有" : null]
    ];
    if (rpRows.some(([, v]) => v != null && v !== "")) {
      const rpBlock = h.element("div", "archive-block");
      rpBlock.append(h.element("strong", "", "扮演与激励"));
      h.facts(rpBlock, rpRows);
      archiveBody.append(rpBlock);
    }
    if (card.ability_generation) {
      const origin = card.ability_generation;
      const method = { array: "标准数组", point_buy: "27 点购点", rolled: "掷骰" }[origin.method] || origin.method;
      const abBlock = h.element("div", "archive-block");
      abBlock.append(h.element("strong", "", "建卡属性来源 · " + method));
      const parts = Object.entries(h.attrNames).map(([key, label]) => label + " " + origin.base[key] + (origin.racial[key] ? h.signed(origin.racial[key]) : "")).join(" · ");
      abBlock.append(h.element("p", "small", parts));
      archiveBody.append(abBlock);
    }
    if (archiveBody.childElementCount) {
      archive.append(archiveBody);
      right.append(archive);
    }

    spread.append(left, right);
    root.append(spread);
  }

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

  /* ========================================================================
   * VIEW 3 · 法术书 (Clean 2-Column Grimoire Cards Grouped by Spell Ring)
   * ======================================================================== */
  function drawSpells(root, card, h) {
    const wrap = h.element("div", "grim-wrap");
    const spells = card.spellbook || (card.spells || []).map(name => ({
      name, rank: null, origins: [card.class], available: (card.prepared || []).includes(name),
      readiness: (card.prepared || []).includes(name) ? "已准备" : "已习得"
    }));

    // Top bar: Slot Orbs + Preparation Summary + Filters + Full PHB Catalog Link
    const top = h.element("div", "grim-top");
    const topLeft = h.element("div", "grim-top-left");
    const cap = card.slot_max || card.slots || [];
    if (cap.length && !card.pact?.standalone) {
      (card.slots || cap).forEach((rem, idx) => {
        const total = Math.max(cap[idx] || 0, rem || 0);
        if (!total) return;
        const tag = h.element("span", "cf-res-tag");
        tag.append(h.element("span", "", (idx + 1) + " 环"));
        const orbs = h.element("span", "slot-orbs");
        for (let i = 0; i < total; i++) orbs.append(h.element("i", "slot-orb" + (i < rem ? " lit" : " empty")));
        tag.append(orbs, h.element("b", "", rem + "/" + total));
        topLeft.append(tag);
      });
    }
    if (card.pact) {
      const p = card.pact;
      topLeft.append(h.element("span", "cf-res-tag", `契约 ${p.rank} 环 ${p.remaining}/${p.max} · 短休恢复`));
    }
    for (const p of (card.preparation_limits || []).filter(x => x.limit)) {
      const txt = `${p.class}今日准备 ${p.selected}/${p.limit}` + (p.automatic ? `（另始终准备 ${p.automatic}）` : "");
      topLeft.append(h.element("span", "cf-plate-meta", txt));
    }
    if (!topLeft.childElementCount) {
      topLeft.append(h.element("span", "cf-plate-meta", "共记录 " + spells.length + " 项法术"));
    }

    const topRight = h.element("div", "grim-top-right");
    const readyCount = spells.filter(s => s.available || s.ritual).length;
    const unprepCount = spells.length - readyCount;
    const fBtns = [];
    for (const [id, lbl] of [["all", `全部 ${spells.length}`], ["ready", `可施放 ${readyCount}`], ...(unprepCount ? [["unprep", `未准备 ${unprepCount}`]] : [])]) {
      const b = h.element("button", "inv-filter-btn", lbl);
      b.type = "button";
      b.setAttribute("aria-pressed", String(uiState.spellFilter === id));
      b.onclick = () => {
        uiState.spellFilter = id;
        for (const [fid, btn] of fBtns) btn.setAttribute("aria-pressed", String(fid === id));
        renderGrimoireBody();
      };
      fBtns.push([id, b]);
      topRight.append(b);
    }
    topRight.append(h.actionButton("规则全法术目录", () => h.openSpellCatalog(), "ref-action"));
    top.append(topLeft, topRight);
    wrap.append(top);

    // Active ongoing spell panels (Blade Barrier / Prayer / Knight / Transcriptions)
    if (card.blade_barrier) {
      const wall = card.blade_barrier, box = h.section(wrap, "正在维持剑刃护壁");
      h.facts(box, [["地点", wall.place], ["墙形", wall.shape], ["敏捷豁免 DC", wall.dc], ["专注剩余", wall.remaining_seconds + " 秒"]]);
      box.append(h.ruleAction("剑刃护壁原文", wall.source));
    }
    if (card.prayer_progress) {
      const pr = card.prayer_progress, box = h.section(wrap, "正在施展治疗祷言");
      h.facts(box, [["已投入动作", pr.actions + " / " + pr.required], ["受术者", pr.targets.join("、")]]);
      if (pr.can_continue) box.append(h.chatAction("继续祷告", "我继续祷告。", "ref-action"));
    }

    if (!spells.length) {
      wrap.append(h.element("p", "empty-note", "角色卡尚未记录法术。你可以点击右上角查阅规则全法术目录。"));
      root.append(wrap);
      return;
    }

    const bodyHost = h.element("div", "grim-wrap");
    wrap.append(bodyHost);

    function renderGrimoireBody() {
      bodyHost.replaceChildren();
      const filtered = spells.filter(sp => {
        if (uiState.spellFilter === "ready") return !!(sp.available || sp.ritual);
        if (uiState.spellFilter === "unprep") return !(sp.available || sp.ritual);
        return true;
      });
      if (!filtered.length) {
        bodyHost.append(h.element("p", "empty-note", "当前筛选条件下没有法术。"));
        return;
      }

      for (const [rank, list] of groupSpellsByRank(filtered)) {
        const tier = h.element("section", "grim-tier-block");
        tier.append(h.element("div", "grim-tier-label", `${rankLabel(rank)} · ${list.length}`));
        const grid = h.element("div", "grim-grid");

        for (const sp of list) {
          const isOpen = uiState.openSpell === sp.name;
          const cardEl = h.element("article", "grim-card" + (!sp.available ? " is-unprep" : "") + (isOpen ? " is-open" : ""));
          const headBtn = h.element("button", "grim-card-head");
          headBtn.type = "button";
          headBtn.setAttribute("aria-expanded", String(isOpen));
          const titleBox = h.element("div", "grim-card-title");
          const sources = sp.origins?.length > 1 && sp.labels_by_origin
            ? Object.entries(sp.labels_by_origin).map(([o, tags]) => o + "·" + tags.join("/"))
            : [...(sp.origins || []), ...(sp.labels || []).filter(t => t !== "戏法")];
          const brief = [sp.time, sp.distance, ...sources].filter(Boolean).slice(0, 3).join(" · ");
          titleBox.append(h.element("strong", "", sp.name), h.element("small", "", brief || rankLabel(rank)));
          headBtn.title = sp.summary || "";
          headBtn.append(titleBox, h.element("span", sp.available ? "worn" : "spell-note", sp.readiness || (sp.available ? "可施放" : "尚未准备")));
          headBtn.onclick = () => {
            uiState.openSpell = isOpen ? null : sp.name;
            renderGrimoireBody();
          };
          cardEl.append(headBtn);

          if (isOpen) {
            const body = h.element("div", "grim-card-body");
            const fullDesc = sp.effect || sp.summary || "";
            if (fullDesc) {
              const eff = h.element("div", "cf-spell-insp-effect");
              for (const para of fullDesc.split("\n").filter(Boolean)) eff.append(h.element("p", "", para));
              body.append(eff);
            }
            const compTxt = sp.components
              ? sp.components.replace(/\bV\b/g, "言语(V)").replace(/\bS\b/g, "手势(S)").replace(/\bM\b/g, "材料(M)")
              : "";
            h.facts(body, [
              ["施法时间", sp.time], ["施法距离", sp.distance],
              ["持续时间", sp.duration], ["成分", compTxt],
              ...(sp.casting || []).map(c => [[c.origin, c.ability].filter(Boolean).join(" · "), "命中 " + h.signed(c.attack) + " / 豁免难度 " + c.dc]),
              ["出处", sp.source]
            ]);

            const materials = { ...sp.usable_materials };
            let recipient, alterChoice, wardType, energyType;
            if (["法师护甲", "树肤术", "防护能量伤害", "疗伤术", "治愈真言"].includes(sp.name) && sp.available) {
              const lbl = h.element("label", "small", "受术者");
              recipient = h.element("select", "wide-field");
              recipient.append(new Option("在对话中指定", ""), new Option("自己", "自己"));
              for (const member of h.cardEntries()) {
                if (member.key !== h.selectedActor && member.card?.name) recipient.append(new Option(member.card.name, member.label + "「" + member.card.name + "」"));
              }
              lbl.append(recipient); body.append(lbl);
            }
            if (sp.name === "变身术" && sp.available) {
              const lbl = h.element("label", "small", "变身术选项");
              alterChoice = h.element("select", "wide-field");
              for (const [t, v] of [["在对话中指定", ""], ["水生适应", "水生适应"], ["改变外貌", "改变外貌，"], ...["钝击", "挥砍", "穿刺"].map(tp => ["天生武器（" + tp + "）", "天生武器，造成" + tp + "伤害"])]) {
                alterChoice.append(new Option(t, v));
              }
              lbl.append(alterChoice); body.append(lbl);
            }
            if (sp.name === "防护能量伤害" && sp.available) {
              const lbl = h.element("label", "small", "抵抗的伤害类型");
              energyType = h.element("select", "wide-field");
              energyType.append(new Option("在对话中指定", ""));
              for (const tp of ["强酸", "冷冻", "火焰", "闪电", "雷鸣"]) energyType.append(new Option(tp, tp));
              lbl.append(energyType); body.append(lbl);
            }
            if (sp.name === "防护善恶" && sp.available) {
              const lbl = h.element("label", "small", "防护的生物类型");
              wardType = h.element("select", "wide-field");
              wardType.append(new Option("待选择", ""));
              for (const tp of ["异怪", "天界生物", "元素生物", "精类生物", "邪魔", "不死生物"]) wardType.append(new Option(tp, tp));
              lbl.append(wardType); body.append(lbl);
            }
            for (const [origin, item] of Object.entries(materials)) {
              const options = sp.material_choices?.[origin] || [item];
              if (options.length === 1) continue;
              const lbl = h.element("label", "small", origin + "施法材料"), sel = h.element("select", "wide-field");
              for (const nm of options) sel.append(new Option(nm, nm));
              sel.onchange = () => { materials[origin] = sel.value; };
              lbl.append(sel); body.append(lbl);
            }
            if (sp.ritual_minutes != null) {
              h.facts(body, [["仪式施法时间", h.durationText(sp.ritual_minutes)], ["所缺书籍", sp.missing_ritual_books?.join(" 或 ")]]);
            }
            body.append(buildSpellActions(sp, card, h, { materials, recipient, alterChoice, wardType, energyType }));
            cardEl.append(body);
          }
          grid.append(cardEl);
        }
        tier.append(grid);
        bodyHost.append(tier);
      }
    }

    renderGrimoireBody();
    root.append(wrap);
  }

  window.sheetViews = { drawSummary, drawGear, drawSpells, cleanClassFeatureLine };
})();
