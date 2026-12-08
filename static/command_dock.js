"use strict";

/* Context-Aware Tactical & Exploration Command Dock (always safe pre-fill, never auto-sends) */
(function () {
  const COLLAPSE_KEY = "aidm.dock.collapsed";
  const SELF_BUFF_SPELLS = new Set([
    "法师护甲", "护盾术", "树肤术", "镜像术", "迷踪步", "隐形术", "加速术",
    "飞行术", "虚假生命", "大步奔行", "跳跃术", "闪现术", "石肤术", "防护能量伤害", "羽落术"
  ]);
  const UTILITY_SPELLS = new Set([
    "光亮术", "侦测魔法", "法师之手", "舞光术", "警报术", "鉴定术", "修复术",
    "魔法伎俩", "传讯术", "通晓语言", "寻找魔宠", "获得魔宠", "神莓术", "动物交谈", "隐形仆役"
  ]);
  let collapsed = false;
  try { collapsed = localStorage.getItem(COLLAPSE_KEY) === "1"; } catch {}

  function fillComposer(text) {
    const input = document.querySelector("#input");
    if (!input || input.disabled) return;
    const prev = input.value.trimEnd();
    input.value = prev ? prev + "\n" + text : text;
    input.dispatchEvent(new Event("input"));
    window.tabletopFX?.play("page");
    input.focus();
  }

  function makeChip(label, text, { tone = "", dim = false, title = "" } = {}) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "dock-chip" + (tone ? " " + tone : "") + (dim ? " is-dim" : "");
    btn.textContent = label;
    if (title) btn.title = title;
    btn.onclick = () => fillComposer(text);
    return btn;
  }

  function pickSpells(hero, inCombat) {
    const book = hero?.spellbook || [];
    const ready = book.filter(sp => sp.available || (!inCombat && sp.ritual));
    if (!ready.length) return [];
    if (inCombat) {
      const scored = ready.map(sp => {
        let score = 10;
        if (sp.rank === 0) score += 25;
        if (!UTILITY_SPELLS.has(sp.name)) score += 15;
        if (/火|冷|雷|箭|弹|光|斩|爆|手|爪|刃|雾|网|睡|恐|定|护甲|疗|治/.test(sp.name)) score += 10;
        return { sp, score };
      });
      scored.sort((a, b) => b.score - a.score);
      return scored.slice(0, 3).map(x => x.sp);
    }
    return ready.filter(sp => UTILITY_SPELLS.has(sp.name) || sp.ritual).slice(0, 3);
  }

  function renderCombatChips(bar, snapshot, hero) {
    const combat = snapshot.combat || {};
    const budget = combat.budget || {};
    const isHeroTurn = combat.active_slot === "hero";
    const noAction = isHeroTurn && budget.action === 0 && !(budget.haste > 0);
    const isRogue2 = (hero.class === "游荡者" && (hero.level || 1) >= 2) || (hero.class_levels?.["游荡者"] || 0) >= 2;
    const sel = window.tacticsSelection?.() || {};
    const foe = sel.unit && !sel.unit.ally ? sel.unit : null;
    const obj = sel.object || null;
    const foeName = foe ? foe.name : "";
    const mainHand = hero.equipment_view?.slots?.["主手"] || "";

    if (mainHand) {
      const atkPrompt = foeName ? `我用${mainHand}攻击${foeName}。` : `我用${mainHand}攻击最近的敌人。`;
      bar.append(makeChip("⚔ " + mainHand, atkPrompt, { tone: "combat", dim: noAction, title: "预填武器攻击指令" }));
    }

    for (const sp of pickSpells(hero, true)) {
      const isSelf = SELF_BUFF_SPELLS.has(sp.name);
      const castPrompt = isSelf
        ? `我为自己施放${sp.name}。`
        : foeName
          ? `我对${foeName}施放${sp.name}。`
          : `我施放${sp.name}。`;
      const icon = sp.rank === 0 ? "✧ " : "✦ ";
      bar.append(makeChip(icon + sp.name, castPrompt, {
        tone: "arcane",
        dim: noAction && sp.time !== "1 附赠动作" && sp.time !== "1 反应",
        title: (sp.rank === 0 ? "戏法" : sp.rank + "环法术") + (sp.time ? " · " + sp.time : "")
      }));
    }

    bar.append(makeChip("🛡 闪避", "我采取闪避动作，戒备来袭攻击。", { dim: noAction }));
    bar.append(makeChip("💨 疾走", "我使用疾走加快移动。", { dim: noAction && !isRogue2 }));
    bar.append(makeChip("↩ 撤离", "我使用撤离动作安全拉开距离。", { dim: noAction && !isRogue2 }));
    bar.append(makeChip("👁 躲藏", obj ? `我借${obj.name}作为掩体尝试躲藏。` : "我借身边的掩体尝试躲藏。", { dim: noAction && !isRogue2 }));

    if (foe && Number.isFinite(foe.distance) && foe.distance <= 5) {
      bar.append(makeChip("🤸 擒抱", `我尝试擒抱${foeName}。`, { dim: noAction, title: "力量(运动)对抗，成功使目标速度归零" }));
      bar.append(makeChip("💥 推倒", `我尝试将${foeName}推倒在地。`, { dim: noAction, title: "力量(运动)对抗，倒地使近战攻击获得优势" }));
      bar.append(makeChip("👉 推开", `我尝试将${foeName}推开 5 尺。`, { dim: noAction, title: "推入火焰或悬崖将触发环境伤害" }));
    } else {
      bar.append(makeChip("⏳ 预备", "我预备动作：当敌人靠近或探头时，我立刻攻击。", { dim: noAction, title: "消耗动作设定触发条件，以反应执行" }));
    }

    if (budget.free_interact) {
      const interactPrompt = obj ? `我与${obj.name}互动：` : "我利用身边的场景物体（如掩体、门或火源）：";
      bar.append(makeChip("✋ 场景互动", interactPrompt, { tone: "scene", title: "本回合免费物件互动尚未消耗" }));
    }

    if (isHeroTurn) {
      bar.append(makeChip("⏭ 结束回合", "我结束本回合。", { tone: "subtle" }));
    }
  }

  function renderExplorationChips(bar, snapshot, hero) {
    bar.append(makeChip("👁 观察四周", "我仔细观察四周环境、地形与动静。"));
    bar.append(makeChip("👂 侧耳倾听", "我放慢脚步，侧耳倾听周围的声音。"));
    bar.append(makeChip("🔍 搜查线索", "我仔细搜查现场，寻找遗留线索、暗门或可用物件。"));
    bar.append(makeChip("💬 交谈打听", "我上前礼貌交谈，打听近况与消息。"));
    for (const sp of pickSpells(hero, false)) {
      bar.append(makeChip("✦ " + sp.name, `我施放${sp.name}。`, { tone: "arcane" }));
    }
    bar.append(makeChip("🏕 短休", "我们找一处安全的地方短休一小时。", { tone: "rest" }));
    bar.append(makeChip("🌙 长休", "我们安营扎寨，安排守夜并长休恢复。", { tone: "rest" }));
  }

  function render(snapshot) {
    const dock = document.querySelector("#command-dock");
    if (!dock) return;
    const hero = snapshot?.party?.hero;
    if (!hero?.name) {
      dock.hidden = true;
      dock.replaceChildren();
      return;
    }
    dock.hidden = false;
    dock.classList.toggle("is-collapsed", collapsed);
    dock.replaceChildren();

    const inCombat = !!snapshot.combat?.round;
    const sel = inCombat ? (window.tacticsSelection?.() || {}) : {};
    const head = document.createElement("div");
    head.className = "dock-head";

    const titleWrap = document.createElement("div");
    titleWrap.className = "dock-title-wrap";
    const title = document.createElement("span");
    title.className = "dock-title";
    title.textContent = inCombat ? "⚔ 战斗指令台" : "🧭 探索快捷指令";
    titleWrap.append(title);

    if (inCombat && (sel.unit || sel.object)) {
      const targetTag = document.createElement("span");
      targetTag.className = "dock-target-tag";
      targetTag.textContent = sel.unit ? "目标：" + sel.unit.name : "物体：" + sel.object.name;
      titleWrap.append(targetTag);
    }

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "dock-toggle";
    toggle.textContent = collapsed ? "展开" : "收起";
    toggle.setAttribute("aria-expanded", String(!collapsed));
    toggle.onclick = () => {
      collapsed = !collapsed;
      try { localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0"); } catch {}
      render(snapshot);
    };
    head.append(titleWrap, toggle);
    dock.append(head);

    if (!collapsed) {
      const bar = document.createElement("div");
      bar.className = "dock-chips";
      if (inCombat) renderCombatChips(bar, snapshot, hero);
      else renderExplorationChips(bar, snapshot, hero);
      dock.append(bar);
    }
  }

  window.commandDock = { render };
})();
