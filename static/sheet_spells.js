"use strict";

/* VIEW 3 · 法术书 (Clean 2-Column Grimoire Cards Grouped by Spell Ring) */
(function () {
  const {
    uiState,
    makePlate,
    groupSpellsByRank,
    rankLabel,
    buildSpellActions,
  } = window.sheetViews._shared;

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

  window.sheetViews.drawSpells = drawSpells;
})();
