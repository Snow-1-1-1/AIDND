"use strict";

/* Living Day/Night World Atmosphere + Zero-Asset Procedural WebAudio Tabletop Foley */
(function () {
  const MUTE_KEY = "aidm.fx.muted";
  let ctx = null;
  let unlocked = false;
  let muted = false;
  let lastCombat = false;

  try { muted = localStorage.getItem(MUTE_KEY) === "1"; } catch {}

  function ensureContext() {
    if (muted || !unlocked) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      try { ctx = new AC(); } catch { return null; }
    }
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  }

  function unlock() {
    if (unlocked) return;
    unlocked = true;
    window.removeEventListener("pointerdown", unlock);
    window.removeEventListener("keydown", unlock);
  }
  window.addEventListener("pointerdown", unlock, { passive: true });
  window.addEventListener("keydown", unlock, { passive: true });

  function tone(ac, freq, start, dur, gainPeak, type = "sine", freqEnd = null) {
    const osc = ac.createOscillator();
    const g = ac.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, start);
    if (freqEnd) osc.frequency.exponentialRampToValueAtTime(freqEnd, start + dur);
    g.gain.setValueAtTime(0.0001, start);
    g.gain.linearRampToValueAtTime(gainPeak, start + Math.min(0.015, dur * 0.25));
    g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    osc.connect(g);
    g.connect(ac.destination);
    osc.start(start);
    osc.stop(start + dur + 0.02);
  }

  function noiseBurst(ac, start, dur, freq, q, gainPeak) {
    const len = Math.max(1, Math.floor(ac.sampleRate * dur));
    const buf = ac.createBuffer(1, len, ac.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.35));
    const src = ac.createBufferSource();
    src.buffer = buf;
    const filter = ac.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.setValueAtTime(freq, start);
    filter.Q.setValueAtTime(q, start);
    const g = ac.createGain();
    g.gain.setValueAtTime(gainPeak, start);
    g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    src.connect(filter);
    filter.connect(g);
    g.connect(ac.destination);
    src.start(start);
  }

  function play(kind) {
    const ac = ensureContext();
    if (!ac) return;
    const t = ac.currentTime + 0.005;
    if (kind === "dice") {
      // Wooden dice cup rattle: 3 staggered warm clicks
      noiseBurst(ac, t, 0.045, 1100, 2.2, 0.09);
      noiseBurst(ac, t + 0.055, 0.04, 1450, 2.6, 0.08);
      noiseBurst(ac, t + 0.115, 0.05, 950, 1.9, 0.11);
      tone(ac, 320, t + 0.115, 0.06, 0.045, "triangle", 180);
    } else if (kind === "crit") {
      // Antique brass triad flourish (Natural 20!)
      tone(ac, 523.25, t, 0.24, 0.075, "triangle");
      tone(ac, 659.25, t + 0.06, 0.28, 0.075, "triangle");
      tone(ac, 783.99, t + 0.12, 0.42, 0.085, "sine");
      tone(ac, 1046.5, t + 0.18, 0.46, 0.05, "sine");
    } else if (kind === "fumble") {
      // Muted low wood thud (Natural 1)
      tone(ac, 196, t, 0.18, 0.075, "triangle", 118);
      tone(ac, 138, t + 0.08, 0.24, 0.065, "sine", 86);
    } else if (kind === "page") {
      // Subtle parchment turn
      noiseBurst(ac, t, 0.07, 2400, 1.1, 0.032);
    } else if (kind === "send") {
      // Soft quill stroke
      noiseBurst(ac, t, 0.035, 1900, 1.8, 0.035);
      tone(ac, 440, t, 0.045, 0.025, "sine", 540);
    } else if (kind === "rewind") {
      // Gentle time-rewind shimmer
      tone(ac, 440, t, 0.14, 0.055, "sine", 330);
      tone(ac, 587.3, t + 0.05, 0.18, 0.045, "triangle", 440);
    } else if (kind === "combat") {
      // Deep warm brass fifth when battle begins
      tone(ac, 196, t, 0.36, 0.065, "triangle");
      tone(ac, 293.66, t + 0.05, 0.4, 0.055, "triangle");
    }
  }

  function timePhase(minutes) {
    const mins = Number.isFinite(minutes) ? Math.max(0, Math.floor(minutes)) : 0;
    const hour = ((mins + 360) % 1440) / 60;
    if (hour >= 5 && hour < 8) return "dawn";
    if (hour >= 8 && hour < 17) return "day";
    if (hour >= 17 && hour < 20) return "dusk";
    return "night";
  }

  function syncDaylight(minutes, inCombat) {
    document.body.dataset.time = timePhase(minutes);
    if (inCombat && !lastCombat) play("combat");
    lastCombat = !!inCombat;
  }

  function syncToggleButton() {
    const btn = document.querySelector("#fx-toggle");
    if (!btn) return;
    btn.setAttribute("aria-pressed", String(!muted));
    btn.textContent = muted ? "音效 · 静" : "音效 · 开";
    btn.title = muted ? "开启桌面掷骰与翻页音效" : "静音桌面音效";
  }

  function toggleMute() {
    unlocked = true;
    muted = !muted;
    try { localStorage.setItem(MUTE_KEY, muted ? "1" : "0"); } catch {}
    syncToggleButton();
    if (!muted) play("page");
  }

  window.addEventListener("DOMContentLoaded", () => {
    const btn = document.querySelector("#fx-toggle");
    if (btn) btn.addEventListener("click", toggleMute);
    syncToggleButton();
  });

  window.tabletopFX = { play, syncDaylight, toggleMute, isMuted: () => muted };
})();
