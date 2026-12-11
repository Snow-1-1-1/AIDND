"use strict";

/* VIEW 1 · 角色卡 (Two-Column CRPG Character Folio Spread) */
(function () {
  const {
    uiState,
    cleanClassFeatureLine,
    makePlate,
    groupSpellsByRank,
    rankLabel,
    buildSpellActions,
  } = window.sheetViews._shared;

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


  window.sheetViews.drawSummary = drawSummary;
})();
