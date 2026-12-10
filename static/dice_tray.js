"use strict";

/* Collector's Animated Polyhedral Tabletop Dice Tray Overlay (never misses ambush/initiative/combat rolls) */
(function () {
  let trayEl = null;
  let dismissTimer = null;
  let rafIds = [];
  let hovered = false;
  let lastPayload = null;

  function ensureTray() {
    if (trayEl) return trayEl;
    trayEl = document.createElement("aside");
    trayEl.id = "dice-tray";
    trayEl.className = "dice-tray";
    trayEl.setAttribute("role", "status");
    trayEl.setAttribute("aria-live", "polite");
    trayEl.hidden = true;
    trayEl.addEventListener("pointerenter", () => { hovered = true; clearTimer(); });
    trayEl.addEventListener("pointerleave", () => { hovered = false; scheduleDismiss(2200); });
    document.body.append(trayEl);
    return trayEl;
  }

  function clearTimer() {
    if (dismissTimer) { clearTimeout(dismissTimer); dismissTimer = null; }
  }

  function cancelFrames() {
    for (const id of rafIds) cancelAnimationFrame(id);
    rafIds = [];
  }

  function hide() {
    clearTimer();
    cancelFrames();
    if (!trayEl) return;
    trayEl.classList.remove("is-open");
    setTimeout(() => { if (trayEl && !trayEl.classList.contains("is-open")) trayEl.hidden = true; }, 220);
  }

  function scheduleDismiss(ms) {
    clearTimer();
    if (hovered) return;
    dismissTimer = setTimeout(hide, ms);
  }

  function parseRolls(msg) {
    if (!msg?.rolls?.length) return [];
    const items = [];
    for (const [index, receipt] of msg.rolls.entries()) {
      const raw = msg.rolls_raw ? (msg.rolls_raw[index] ?? receipt) : receipt;
      const faces = msg.faces_by_row ? msg.faces_by_row[index] : msg.dice_faces?.[raw] ?? msg.dice_faces?.[receipt];
      const bracketMatch = raw.match(/\[\s*(\d+(?:\s*[,，、]\s*\d+)*)\s*\]/);
      const parsedFaces = faces?.length
        ? faces
        : (bracketMatch ? bracketMatch[1].split(/[,，、]/).map(Number).filter(Number.isFinite) : []);
      const dieMatch = raw.match(/(\d*)d(100|20|12|10|8|6|4)/i);
      const isInit = /先攻|出手顺序/.test(raw);
      const isAttackOrCheck = /d20|先攻|出手顺序|豁免|生死判定|抗拒判定|检定|技能判定|攻击|命中判定|命中|隐匿|察觉|对抗|死亡豁免/i.test(raw);
      if (!parsedFaces.length && !dieMatch) continue;

      const sides = dieMatch ? Number(dieMatch[2]) : (isAttackOrCheck ? 20 : 6);
      const totalMatch = raw.match(/=\s*(-?\d+)/);
      const total = totalMatch ? Number(totalMatch[1]) : (parsedFaces.length ? parsedFaces.reduce((a, b) => a + b, 0) : null);
      const leadFace = parsedFaces.length
        ? (/劣势/.test(raw) ? Math.min(...parsedFaces) : Math.max(...parsedFaces))
        : (total ?? 0);

      const isNat20 = sides === 20 && parsedFaces.includes(20) && !/劣势/.test(raw);
      const isNat1 = sides === 20 && parsedFaces.length > 0 && parsedFaces.every(v => v === 1);

      let badge = "";
      let tone = "";
      if (isNat20) { badge = "★ 大成功"; tone = "crit"; }
      else if (isNat1) { badge = "✕ 大失败"; tone = "fumble"; }
      else if (/暴击|重击/.test(raw)) { badge = "★ 重击"; tone = "crit"; }
      else if (/未命中|落空|失败/.test(raw)) { badge = "未命中"; tone = "miss"; }
      else if (/命中|成功|通过|胜出/.test(raw)) { badge = "命中/成功"; tone = "hit"; }
      else if (isInit) { badge = "出手顺序"; tone = "init"; }
      else if (/伤害/.test(receipt)) { badge = "伤害"; tone = "dmg"; }
      else if (/治疗|恢复/.test(receipt)) { badge = "恢复"; tone = "heal"; }

      const parts = receipt.split(/[：:]/);
      const label = (parts[0] || "判定").trim().slice(0, 26);
      const detail = parts.length > 1 ? parts.slice(1).join("：").trim() : receipt;

      items.push({
        index, sides, faces: parsedFaces, leadFace, total,
        isNat20, isNat1, badge, tone, label, detail, receipt
      });
    }
    return items;
  }

  function dieSvg(sides) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 56 56");
    svg.setAttribute("class", "tray-die-svg");
    svg.setAttribute("aria-hidden", "true");
    const add = (tag, attrs) => {
      const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
      svg.append(n);
      return n;
    };
    if (sides === 6) {
      add("rect", { x: 8, y: 8, width: 40, height: 40, rx: 8, class: "die-shell" });
      add("rect", { x: 13, y: 13, width: 30, height: 30, rx: 5, class: "die-facet" });
    } else if (sides === 4) {
      add("polygon", { points: "28,5 52,47 4,47", class: "die-shell" });
      add("polygon", { points: "28,13 44,42 12,42", class: "die-facet" });
    } else if (sides === 8 || sides === 10) {
      add("polygon", { points: "28,4 50,28 28,52 6,28", class: "die-shell" });
      add("polygon", { points: "28,11 42,28 28,45 14,28", class: "die-facet" });
    } else {
      // Sculpted d20 / d12 faceted icosahedron crest
      add("polygon", { points: "28,3 49,15 49,41 28,53 7,41 7,15", class: "die-shell" });
      add("polygon", { points: "28,9 43,38 13,38", class: "die-facet" });
      add("line", { x1: 28, y1: 3, x2: 28, y2: 9, class: "die-edge" });
      add("line", { x1: 49, y1: 15, x2: 43, y2: 38, class: "die-edge" });
      add("line", { x1: 7, y1: 15, x2: 13, y2: 38, class: "die-edge" });
      add("line", { x1: 28, y1: 53, x2: 43, y2: 38, class: "die-edge" });
      add("line", { x1: 28, y1: 53, x2: 13, y2: 38, class: "die-edge" });
    }
    return svg;
  }

  function animateDieNumber(numEl, cardEl, item, delayMs, reducedMotion) {
    if (reducedMotion) {
      numEl.textContent = String(item.leadFace);
      cardEl.classList.add("is-settled");
      return;
    }
    const duration = 560;
    const startAt = performance.now() + delayMs;
    let lastSwap = 0;

    function tick(now) {
      if (now < startAt) {
        rafIds.push(requestAnimationFrame(tick));
        return;
      }
      if (!cardEl.classList.contains("is-rolling") && !cardEl.classList.contains("is-settled")) {
        cardEl.classList.add("is-rolling");
        window.tabletopFX?.play("dice");
      }
      const elapsed = now - startAt;
      if (elapsed < duration) {
        if (now - lastSwap > 46) {
          lastSwap = now;
          numEl.textContent = String(1 + Math.floor(Math.random() * item.sides));
        }
        rafIds.push(requestAnimationFrame(tick));
        return;
      }
      numEl.textContent = String(item.leadFace);
      cardEl.classList.remove("is-rolling");
      cardEl.classList.add("is-settled");
      if (item.isNat20) window.tabletopFX?.play("crit");
      else if (item.isNat1) window.tabletopFX?.play("fumble");
    }
    rafIds.push(requestAnimationFrame(tick));
  }

  function showTurnRolls(msg, { force = false } = {}) {
    const items = parseRolls(msg);
    if (!items.length) return false;
    lastPayload = msg;

    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    const tray = ensureTray();
    clearTimer();
    cancelFrames();
    tray.replaceChildren();

    const header = document.createElement("div");
    header.className = "dice-tray-head";
    const title = document.createElement("strong");
    const hasAmbush = items.some(i => i.tone === "init");
    title.textContent = hasAmbush ? "先攻与掷骰结算" : "本轮掷骰结算";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "dice-tray-close";
    closeBtn.textContent = "收起";
    closeBtn.onclick = hide;
    header.append(title, closeBtn);

    const grid = document.createElement("div");
    grid.className = "dice-tray-grid";

    // Display up to 4 most salient rolls without overflowing the viewport
    const shown = items.slice(0, 4);
    shown.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = "tray-card" + (item.tone ? " tone-" + item.tone : "");

      const dieWrap = document.createElement("div");
      dieWrap.className = "tray-die-wrap";
      const svg = dieSvg(item.sides);
      const num = document.createElement("span");
      num.className = "tray-die-num";
      num.textContent = reducedMotion ? String(item.leadFace) : "·";
      const sideTag = document.createElement("small");
      sideTag.className = "tray-die-sides";
      sideTag.textContent = "d" + item.sides;
      dieWrap.append(svg, num, sideTag);

      const info = document.createElement("div");
      info.className = "tray-info";
      const top = document.createElement("div");
      top.className = "tray-info-top";
      const lbl = document.createElement("strong");
      lbl.textContent = item.label;
      top.append(lbl);
      if (item.badge) {
        const b = document.createElement("em");
        b.className = "tray-badge " + (item.tone || "");
        b.textContent = item.badge;
        top.append(b);
      }
      const det = document.createElement("p");
      det.className = "tray-detail";
      det.textContent = item.detail;
      info.append(top, det);

      card.append(dieWrap, info);
      grid.append(card);
      animateDieNumber(num, card, item, idx * 230, reducedMotion);
    });

    tray.append(header, grid);
    if (items.length > shown.length) {
      const more = document.createElement("div");
      more.className = "dice-tray-more";
      more.textContent = `另有 ${items.length - shown.length} 条掷骰，详见对话与掷骰记录`;
      tray.append(more);
    }

    tray.hidden = false;
    requestAnimationFrame(() => tray.classList.add("is-open"));
    scheduleDismiss(Math.min(6800, 3900 + shown.length * 650));
    return true;
  }

  function replayLast(fallbackMsg) {
    const target = fallbackMsg || lastPayload;
    if (target) return showTurnRolls(target, { force: true });
    return false;
  }

  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && trayEl && !trayEl.hidden) hide();
  });

  window.diceTray = { showTurnRolls, replayLast, hide };
})();
