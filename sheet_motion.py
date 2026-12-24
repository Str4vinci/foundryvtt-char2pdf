"""What a sheet does on screen: hit point buttons, long rest, and optional animations.

Everything here is limited to ``@media screen``: a printed sheet or PDF must
never depend on the chosen style. Marks are animated with the separate
``translate``, ``rotate`` and ``scale`` properties, because the sheet layouts
already use ``transform`` to draw them as diamonds.
"""

from __future__ import annotations

import json
from typing import Any

from dnd5e_formulas import to_int
from version import APP_STORAGE_VERSION

STYLES = {
    "off": "Off",
    "quiet": "Quiet",
    "arcane": "Arcane",
    "tabletop": "Tabletop",
    "ember": "Ember",
    "runes": "Runes",
    "clockwork": "Clockwork",
}
DEFAULT_STYLE = "quiet"

MOTION_CSS = """
    /* Hit point tools and animations: screen only */
    .sheet-hp-tools { margin-top: 8px; }
    .sheet-hp-bar { height: 4px; background: var(--rule-soft); overflow: hidden; }
    .sheet-hp-bar i { display: block; height: 100%; background: var(--accent); transform-origin: left; }
    .sheet-hp-actions { display: flex; gap: 4px; margin-top: 6px; }
    .sheet-hp-actions input,
    .sheet-hp-actions button {
      min-width: 0;
      padding: 4px 2px;
      border: 1px solid var(--rule-soft);
      background: transparent;
      color: var(--ink);
      font: 600 0.66rem var(--sans);
      letter-spacing: 0.02em;
      text-align: center;
      text-transform: none;
    }
    .sheet-hp-actions input { flex: 0 0 2.4rem; }
    .sheet-hp-actions button { flex: 1 1 auto; cursor: pointer; }
    .sheet-hp-actions button:hover { border-color: var(--accent); color: var(--accent); }
    .sheet-hp-actions :focus-visible,
    .sheet-toolbar select:focus-visible { outline: 2px solid var(--accent-strong); outline-offset: 1px; }
    .sheet-motion-pick { display: inline-flex; align-items: center; gap: 6px; font: 600 0.72rem var(--sans); color: var(--ink-soft); }
    .sheet-toolbar select { padding: 8px; border: 1px solid var(--rule-soft); background: var(--paper); color: var(--ink); font: inherit; }

    @media screen {
      body { --fx-hot: #ffb52e; --fx-flame: #ff7a1a; --fx-coal: #d4481c; --fx-danger: #d8332a; }
      body[data-theme="mono"] { --fx-hot: #bbbbbb; --fx-flame: #777777; --fx-coal: #333333; --fx-danger: #000000; }
      .sheet-health-field { position: relative; }
      .fx-hide { color: transparent !important; }
      .fx-number { position: absolute; box-sizing: border-box; overflow: hidden; pointer-events: none; white-space: nowrap; }
      .fx-number > span { position: absolute; inset: 0; padding: inherit; }
      .fx-tick { position: relative; }
      .fx-tick::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: 0; }

      [data-motion="quiet"] .fx-tick { animation: fx-settle 0.18s ease-out; }
      [data-motion="quiet"] .sheet-hp-bar i { transition: transform 0.3s ease-out; }
      [data-motion="quiet"] :is(.fx-hurt, .fx-heal) { animation: fx-appear 0.5s ease-out; }

      [data-motion="arcane"] .fx-tick { animation: fx-settle 0.25s cubic-bezier(0.3, 1.6, 0.5, 1); }
      [data-motion="arcane"] .fx-tick::before { animation: fx-ring 0.6s ease-out; }
      [data-motion="arcane"] .sheet-hp-bar i { transition: transform 0.5s ease-out; }
      [data-motion="arcane"] :is(.fx-hurt, .fx-heal) { animation: fx-glow 0.8s ease-out; }
      [data-motion="arcane"] .is-low .sheet-health-field:first-child input:not(.fx-hurt, .fx-heal) { animation: fx-pulse 1.9s ease-in-out infinite; }

      [data-motion="tabletop"] .fx-tick { animation: fx-drop 0.38s cubic-bezier(0.3, 1.5, 0.5, 1); }
      [data-motion="tabletop"] .sheet-hp-bar i { transition: transform 0.45s ease-out; }
      [data-motion="tabletop"] .fx-shake { animation: fx-shake 0.34s linear; }
      [data-motion="tabletop"] .fx-heal { animation: fx-lift 0.45s cubic-bezier(0.3, 1.6, 0.5, 1); }

      [data-motion="ember"] .fx-tick { animation: fx-flare 0.9s ease-out; }
      [data-motion="ember"] .fx-tick::before { inset: 40%; animation: fx-sparks 0.9s ease-out; }
      [data-motion="ember"] .sheet-hp-bar i { transition: transform 0.7s ease-out; }
      [data-motion="ember"] .fx-hurt { animation: fx-burn 0.95s ease-out; }
      [data-motion="ember"] .fx-heal { animation: fx-glow 0.9s ease-out; }

      [data-motion="runes"] .fx-tick { animation: fx-ink 0.75s ease-in; }
      [data-motion="runes"] .fx-tick::before {
        inset: -6px;
        padding: 2px;
        background: conic-gradient(var(--accent) var(--fx-turn), transparent 0);
        mask: linear-gradient(#000 0 0) content-box exclude, linear-gradient(#000 0 0);
        animation: fx-trace 0.75s ease-in-out;
      }
      [data-motion="runes"] .sheet-hp-bar i { transition: transform 0.5s ease-in-out; }
      [data-motion="runes"] :is(.fx-hurt, .fx-heal) { animation: fx-glow 0.8s ease-out; }

      [data-motion="clockwork"] .fx-tick { animation: fx-cog 0.55s cubic-bezier(0.3, 1.45, 0.5, 1); }
      [data-motion="clockwork"] .sheet-hp-bar i { transition: transform 0.6s cubic-bezier(0.35, 1.3, 0.5, 1); }
    }
    @property --fx-turn { syntax: "<angle>"; inherits: false; initial-value: 0deg; }
    @keyframes fx-settle { from { scale: 0.6; } }
    @keyframes fx-appear { from { opacity: 0.25; } }
    @keyframes fx-ring {
      from { opacity: 0.9; box-shadow: 0 0 0 0 var(--accent); }
      to { opacity: 0; box-shadow: 0 0 0 11px var(--accent), 0 0 20px 12px var(--accent); }
    }
    @keyframes fx-glow { from { text-shadow: 0 0 16px var(--accent), 0 0 6px var(--accent); } }
    @keyframes fx-pulse { 50% { color: var(--fx-danger); text-shadow: 0 0 12px var(--fx-danger); } }
    @keyframes fx-drop { from { translate: 0 -18px; scale: 1.5; opacity: 0; } 65% { translate: 0 0; scale: 0.85; opacity: 1; } }
    @keyframes fx-shake { 20%, 60% { translate: -4px 0; } 40%, 80% { translate: 4px 0; } }
    @keyframes fx-lift { 40% { translate: 0 -5px; } }
    @keyframes fx-flare {
      from { scale: 0.4; background: var(--fx-hot); box-shadow: 0 0 6px 3px var(--fx-hot); }
      35% { scale: 1.25; background: var(--fx-flame); box-shadow: 0 0 16px 6px var(--fx-flame); }
      70% { scale: 1; background: var(--fx-coal); box-shadow: 0 0 8px 2px var(--fx-coal); }
    }
    @keyframes fx-sparks {
      from { opacity: 1; box-shadow: 0 0 0 1px var(--fx-hot), 0 0 0 1px var(--fx-flame), 0 0 0 1px var(--fx-hot); }
      to { opacity: 0; box-shadow: -22px -12px 0 0 var(--fx-hot), -13px -25px 0 0 var(--fx-flame), -28px -27px 0 0 var(--fx-hot); }
    }
    @keyframes fx-burn {
      from { color: var(--fx-hot); text-shadow: 0 0 14px var(--fx-flame), 0 -4px 18px var(--fx-hot); }
      50% { color: var(--fx-coal); text-shadow: 0 -6px 16px var(--fx-flame); }
    }
    @keyframes fx-ink { from, 45% { background: transparent; } }
    @keyframes fx-trace { from { --fx-turn: 0deg; opacity: 1; } 70% { --fx-turn: 360deg; opacity: 1; } to { --fx-turn: 360deg; opacity: 0; } }
    @keyframes fx-cog { from { rotate: -180deg; scale: 0.5; } }

    /* Color mode switch. The browser animates pictures of the old and new page. */
    ::view-transition-old(root), ::view-transition-new(root) { animation: none; mix-blend-mode: normal; }
    ::view-transition-old(root) { z-index: 1; }
    [data-motion="quiet"]::view-transition-old(root) { animation: fx-fade 0.3s ease-out both; }
    [data-motion="arcane"]::view-transition-old(root) { z-index: 0; }
    [data-motion="arcane"]::view-transition-new(root) { z-index: 1; animation: fx-spread 0.7s ease-in both; }
    [data-motion="tabletop"]::view-transition-old(root) { animation: fx-slide 0.45s ease-in both; }
    [data-motion="ember"]::view-transition-old(root) { animation: fx-consume 0.9s ease-in-out both; }
    [data-motion="ember"]::view-transition-group(fx-edge) { z-index: 2; animation: fx-rise 0.9s ease-in-out both; }
    [data-motion="runes"]::view-transition-old(root) { animation: fx-dissolve 0.6s ease-in-out both; }
    [data-motion="clockwork"]::view-transition-old(root) { animation: fx-turn-out 0.28s ease-in both; }
    [data-motion="clockwork"]::view-transition-new(root) { animation: fx-turn-in 0.42s 0.28s cubic-bezier(0.3, 1.3, 0.5, 1) both; }
    .fx-edge {
      position: fixed; left: 0; right: 0; bottom: 0; height: 3px; view-transition-name: fx-edge;
      background: var(--fx-hot); box-shadow: 0 0 18px 7px var(--fx-flame); pointer-events: none;
    }
    @keyframes fx-fade { to { opacity: 0; } }
    @keyframes fx-spread { from { clip-path: circle(0 at var(--fx-x) var(--fx-y)); } to { clip-path: circle(150vmax at var(--fx-x) var(--fx-y)); } }
    @keyframes fx-slide { to { translate: 102% 0; rotate: 2deg; } }
    @keyframes fx-consume { from { clip-path: inset(0); } to { clip-path: inset(0 0 100% 0); } }
    /* Moved with top, not translate: that runs on another thread, ahead of the clipped page. */
    @keyframes fx-rise { from { top: 0; } to { top: -100vh; } }
    @keyframes fx-dissolve { to { opacity: 0; filter: blur(8px); } }
    @keyframes fx-turn-out { to { transform: perspective(1600px) rotateY(90deg); } }
    @keyframes fx-turn-in { from { transform: perspective(1600px) rotateY(-90deg); } }
"""

_SCRIPT = """
    (() => {
      const key = __KEY__, styles = __STYLES__, fallback = __DEFAULT__;
      const root = document.documentElement;
      const pick = document.getElementById("motion-sheet");
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      let saved = null;
      try { saved = localStorage.getItem(key); } catch (error) { /* storage blocked: use the default */ }
      const use = (style) => { root.dataset.motion = style; pick.value = style; };
      use(styles.includes(saved) ? saved : calm ? "off" : fallback);
      pick.addEventListener("change", () => {
        use(pick.value);
        try { localStorage.setItem(key, pick.value); } catch (error) { /* not remembered */ }
      });

      const play = (node, name) => {
        node.classList.remove(name);
        void node.offsetWidth;  // restart an animation that is still running
        node.classList.add(name);
        clearTimeout(node["_" + name]);
        node["_" + name] = setTimeout(() => node.classList.remove(name), 1000);
      };
      document.addEventListener("change", (event) => {
        const mark = event.target.matches(".slot-pip input, .sheet-inspiration input") && event.target.nextElementSibling;
        if (mark && event.target.checked) play(mark, "fx-tick");
        else if (mark) mark.classList.remove("fx-tick");
      });

      const field = (name) => document.querySelector(`[data-persist="sheet-hp-${name}"]`);
      const current = field("current"), temp = field("temp"), max = field("max");
      const panel = current.closest(".sheet-health-panel"), bar = panel.querySelector(".sheet-hp-bar i");
      const read = (node, other) => { const value = parseInt(node.value, 10); return Number.isNaN(value) ? other : value; };
      const showBar = () => {
        const most = read(max, 0), now = read(current, most);
        bar.style.transform = `scaleX(${most > 0 ? Math.min(1, Math.max(0, now / most)) : 0})`;
        panel.classList.toggle("is-low", most > 0 && now < most / 4);
      };

      // Moving numbers are drawn over the field. The field itself holds the
      // final value from the start, so saving and printing never see a half step.
      let endNumber = () => {};
      const overNumber = (milliseconds, draw) => {
        const look = getComputedStyle(current), layer = document.createElement("span");
        layer.className = "fx-number";
        layer.setAttribute("aria-hidden", "true");
        for (const name of ["fontFamily", "fontSize", "fontWeight", "fontStyle", "fontVariantNumeric", "fontFeatureSettings",
                            "letterSpacing", "color", "textAlign"]) layer.style[name] = look[name];
        const space = parseFloat(look.paddingTop) + parseFloat(look.paddingBottom);
        layer.style.padding = look.padding;
        layer.style.lineHeight = `${current.clientHeight - space}px`;
        Object.assign(layer.style, {
          left: `${current.offsetLeft}px`, top: `${current.offsetTop}px`,
          width: `${current.offsetWidth}px`, height: `${current.offsetHeight}px`,
        });
        current.parentElement.append(layer);
        current.classList.add("fx-hide");
        const started = performance.now();
        let running = true;
        endNumber = () => { running = false; layer.remove(); current.classList.remove("fx-hide"); endNumber = () => {}; };
        const step = (time) => {
          if (!running) return;
          const part = Math.min(1, Math.max(0, (time - started) / milliseconds));
          if (part >= 1) { endNumber(); return; }
          draw(layer, part);
          requestAnimationFrame(step);
        };
        draw(layer, 0);
        requestAnimationFrame(step);
      };
      const numbers = {
        tabletop: (from, to) => overNumber(Math.min(700, 250 + 25 * Math.abs(to - from)), (layer, part) => {
          layer.textContent = Math.round(from + (to - from) * part);
        }),
        runes: (from, to) => {
          const letters = "ᚠᚢᚦᚨᚱᚲᚷᚹᚺᚾᛁᛃᛇᛈ", any = () => letters[Math.floor(Math.random() * letters.length)];
          let shown = -1;
          overNumber(450, (layer, part) => {
            if (Math.floor(part * 8) === shown) return;
            shown = Math.floor(part * 8);
            layer.textContent = Array.from(String(to), any).join("");
          });
        },
        clockwork: (from, to) => overNumber(520, (layer, part) => {
          if (!layer.childElementCount) {
            const way = to > from ? 1 : -1, timing = { duration: 500, easing: "cubic-bezier(.35,1.25,.5,1)", fill: "both" };
            for (const [value, start, end] of [[from, 0, -100 * way], [to, 100 * way, 0]]) {
              const row = document.createElement("span");
              row.textContent = value;
              layer.append(row);
              row.animate([{ transform: `translateY(${start}%)` }, { transform: `translateY(${end}%)` }], timing);
            }
          }
        }),
      };

      let last = read(current, read(max, 0));
      const moved = () => {
        const now = read(current, read(max, 0)), from = last;
        last = now;
        showBar();
        if (now === from || root.dataset.motion === "off") return;
        endNumber();
        numbers[root.dataset.motion]?.(from, now);
        play(current, now < from ? "fx-hurt" : "fx-heal");
        if (now < from) play(panel, "fx-shake");
      };
      const write = (node, value) => {
        node.value = value;
        node.dispatchEvent(new Event("input", { bubbles: true }));  // saves it like a typed value
      };
      const amount = panel.querySelector(".sheet-hp-actions input");
      const change = (sign) => {
        let points = Math.abs(read(amount, 0));
        if (!points) { amount.focus(); return; }
        const most = read(max, 0);
        if (sign < 0) {
          const shield = Math.max(0, read(temp, 0)), absorbed = Math.min(shield, points);
          if (absorbed) write(temp, shield - absorbed || "");
          points -= absorbed;
        }
        const now = read(current, most), next = now + sign * points;
        // Healing stops at the maximum, but never lowers a value above it.
        write(current, sign < 0 ? Math.max(0, next) : most > 0 ? Math.max(now, Math.min(most, next)) : next);
        moved();
      };
      panel.querySelector("[data-hp=max]").addEventListener("click", () => {
        if (read(max, 0) > 0) { write(current, max.value); moved(); }
      });

      const rest = document.getElementById("long-rest"), restLabel = rest.textContent;
      let undo = null, undoTimer;
      const forget = () => { undo = null; rest.textContent = restLabel; clearTimeout(undoTimer); };
      const set = (node, value) => {
        const mark = node.type === "checkbox", before = mark ? node.checked : node.value;
        if (String(before) === String(value)) return;
        undo.push([node, before]);
        put(node, value);
      };
      const put = (node, value) => {
        if (node.type !== "checkbox") { write(node, value); return; }
        node.checked = value;
        node.dispatchEvent(new Event("change", { bubbles: true }));
      };
      rest.addEventListener("click", () => {
        if (undo) {
          const steps = undo;
          forget();
          for (const [node, before] of steps) put(node, before);
          moved();
          return;
        }
        undo = [];
        if (read(max, 0) > 0) set(current, max.value);
        set(temp, "");
        const spent = document.querySelector("[data-persist='sheet-hitdice-spent']"), used = read(spent, 0);
        if (used > 0) set(spent, Math.max(0, used - Number(rest.dataset.hitDice)) || "");
        const marks = "[data-persist*='-sheet-slot-'], [data-persist*='-sheet-death-'], [data-long-rest] input[type=checkbox]";
        document.querySelectorAll(marks).forEach((node) => set(node, false));
        document.querySelectorAll("[data-long-rest] .feature-pool-input").forEach((node) => set(node, node.max));
        moved();
        if (!undo.length) { forget(); return; }
        rest.textContent = "Undo Rest";
        undoTimer = setTimeout(forget, 30000);
      });
      // Once play goes on, undoing would also throw away what came after.
      document.addEventListener("input", (event) => { if (undo && event.isTrusted) forget(); });
      panel.querySelector(".sheet-hp-actions").addEventListener("click", (event) => {
        if (undo && event.target.dataset.hp) forget();
      });

      panel.querySelector("[data-hp=damage]").addEventListener("click", () => change(-1));
      panel.querySelector("[data-hp=heal]").addEventListener("click", () => change(1));
      current.addEventListener("change", moved);
      max.addEventListener("input", showBar);
      showBar();
      window.addEventListener("beforeprint", () => endNumber());

      window.sheetSwitch = (apply, button) => {
        if (root.dataset.motion === "off" || !document.startViewTransition) { apply(); return; }
        const box = button.getBoundingClientRect(), edge = document.createElement("div");
        root.style.setProperty("--fx-x", `${box.left + box.width / 2}px`);
        root.style.setProperty("--fx-y", `${box.top + box.height / 2}px`);
        edge.className = "fx-edge";
        const change = document.startViewTransition(() => {
          apply();
          if (root.dataset.motion === "ember") document.body.append(edge);
        });
        const done = () => edge.remove();
        change.finished.then(done, done);
      };
    })();
"""


def motion_control() -> str:
    """The toolbar menu that picks a style."""
    options = "".join(f'<option value="{key}">{label}</option>' for key, label in STYLES.items())
    return f'<label class="sheet-motion-pick">Animations <select id="motion-sheet">{options}</select></label>'


def long_rest_button(data: dict[str, Any]) -> str:
    """Restores what a long rest does. In the 2014 rules only half of the hit dice return."""
    level = to_int(data["level"])
    dice = max(1, level // 2) if data.get("rules_2014") else level
    title = "Restores hit points, hit dice, spell slots, and features that return on a rest"
    return f'<button type="button" id="long-rest" class="secondary" data-hit-dice="{dice}" title="{title}">Long Rest</button>'


def motion_script(sheet_id: str) -> str:
    key = f"foundry-sheet-v{APP_STORAGE_VERSION}-motion:{sheet_id}"
    script = _SCRIPT.replace("__KEY__", json.dumps(key)).replace("__STYLES__", json.dumps(list(STYLES)))
    return script.replace("__DEFAULT__", json.dumps(DEFAULT_STYLE))
