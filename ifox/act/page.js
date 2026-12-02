/* Innocent Fox actions, the page side: what the actions read in a page before and after they act.

   Run by act.sys.mjs in the agent's private sandbox of one frame (the page can't see it or
   anything it defines), as `window.__ifoxPage` on the sandbox's own view of the window.
   It never acts on its own: it measures where things are, reads values back, finds menu rows
   and suggestion lists, and waits for the page to go still. All clicks and keys are real input,
   sent by act.sys.mjs. Two fallbacks are synthetic and say so: domClick and pickOption, for a
   control no real click can reach.

   Targets: {sel} a CSS selector ("a >> b" steps into shadow roots, "text=Words" by visible text),
   or {ref} a name a caller gave an element itself, resolved by window.__ifoxResolve(ref) that the
   caller's own code defines in this same sandbox.

   Points are screen CSS px (mozInnerScreenX/Y + the element's box), the same in every frame;
   act.sys.mjs subtracts the browser window's own screen position.

   Much of this is the page side of Adorea's driver, moved here so every caller shares it. */
(() => {
  const V = 1;
  if (window.__ifoxPage && window.__ifoxPage.v === V) return;
  const P = { v: V };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const now = () => performance.now();

  // ── finding elements ───────────────────────────────────────────────────────────────────────

  // Shadow-piercing query: web-component forms mount inside shadow roots.
  function deepQueryAll(selector, root) {
    root = root || document;
    const out = [];
    const walk = (node) => {
      let m; try { m = node.querySelectorAll(selector); } catch (_) { m = []; }
      for (const el of m) out.push(el);
      let hosts; try { hosts = node.querySelectorAll("*"); } catch (_) { hosts = []; }
      for (const el of hosts) if (el.shadowRoot) walk(el.shadowRoot);
    };
    walk(root);
    return out;
  }

  // elementFromPoint stops at a shadow host; step inside, but only into something a click
  // can land on (pointer-events: none lets a click pass through).
  function deepElementFromPoint(x, y) {
    let el = document.elementFromPoint(x, y);
    for (let hops = 0; el && el.shadowRoot && hops < 12; hops++) {
      const inner = el.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === el) break;
      let pe = "";
      try { pe = getComputedStyle(inner).pointerEvents; } catch (_) {}
      if (pe === "none") break;
      el = inner;
    }
    return el;
  }

  // a.contains(b) through shadow roots.
  function deepContains(a, b) {
    if (!a || !b) return false;
    for (let n = b, hops = 0; n && hops < 400; hops++) {
      if (n === a) return true;
      n = n.parentNode || n.host || null;
    }
    return false;
  }

  function deepActive() {
    let a = document.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    return a;
  }

  function isVisible(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none" && s.opacity !== "0";
  }

  // No case, no accents: "Hue" reads "Huế".
  const norm = (s) => String(s == null ? "" : s).normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[đĐ]/g, "d").replace(/[øØ]/g, "o").replace(/[łŁ]/g, "l").replace(/ß/g, "ss")
    .toLowerCase().replace(/\s+/g, " ").trim();
  const pick = (s) => (s || "").replace(/\s+/g, " ").trim();
  // A menu row's text with its line breaks kept: a row's lines are its fields (a name, then its
  // region), and the matcher can then ask whether one line IS the value.
  const pickRow = (s) => String(s == null ? "" : s)
    .split("\n").map((l) => l.replace(/[^\S\n]+/g, " ").trim())
    .filter(Boolean).join("\n");
  // A row built of glued parts (Google's "<span>Huế</span><span>Thừa Thiên Huế, Vietnam</span>"
  // reads "HuếThừa Thiên Huế…") gets its parts as lines, so "Huế" is a field of its own.
  function rowText(o) {
    const t = pickRow(o.innerText || o.textContent);
    const kids = [...o.children].map((c) => pick(c.innerText || c.textContent)).filter(Boolean);
    if (kids.length > 1 && kids.join("") === t.replace(/\n/g, "")) return kids.join("\n");
    return t;
  }

  function byText(words) {
    const want = norm(words);
    let best = null;
    for (const el of deepQueryAll("body *")) {
      if (!isVisible(el)) continue;
      const t = norm(el.innerText || el.textContent);
      if (t === want || (t.includes(want) && (!best || t.length < norm(best.innerText).length))) {
        if (t === want) return el;
        best = el;
      }
    }
    return best;
  }

  function query(sel) {
    let roots = [document];
    const parts = String(sel).split(" >> ");
    let el = null;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i].trim();
      el = null;
      for (const root of roots) {
        if (part.startsWith("text=")) {
          el = byText(part.slice(5));
        } else {
          try { el = root.querySelector(part); } catch (e) { throw new Error(`bad selector ${part}`); }
          if (!el && root === document) el = deepQueryAll(part)[0] || null;
        }
        if (el) break;
      }
      if (!el) return null;
      if (i + 1 < parts.length) roots = el.shadowRoot ? [el.shadowRoot] : [el];
    }
    return el;
  }

  function elOf(t) {
    if (!t) return null;
    if (t.ref != null) {
      // An add-on's ref lives in its own content-script world (browser.ifox.act); a caller's
      // own code defines __ifoxResolve in this sandbox.
      // __ifoxWorld is on this sandbox's own global (the browser puts it there), not on window.
      const world = typeof __ifoxWorld === "function" ? __ifoxWorld : null;
      const f = t.world ? (r) => (world ? world(t.world, r) : null) : window.__ifoxResolve;
      const el = typeof f === "function" ? f(t.ref) : null;
      return el && el.isConnected ? el : null;
    }
    if (t.sel) return query(t.sel);
    return deepActive();
  }

  // ── geometry ───────────────────────────────────────────────────────────────────────────────

  const vw = () => window.innerWidth || document.documentElement.clientWidth;
  const vh = () => window.innerHeight || document.documentElement.clientHeight;
  const screen = (x, y) => [window.mozInnerScreenX + x, window.mozInnerScreenY + y];
  const rectOut = (r) => { const [x, y] = screen(r.left, r.top); return { x, y, w: r.width, h: r.height }; };
  function view() {
    const [x, y] = screen(0, 0);
    return { x, y, w: vw(), h: vh() };
  }

  // Where a click on el should aim, and whether a real click there reaches it. A react-select's
  // inner input is a few px wide and only takes focus: aim at its arrow instead.
  function probeReach(el) {
    const control = el.closest('[class*="select__control"],[class*="-control"]');
    const r = el.getBoundingClientRect();
    let px = r.left + r.width / 2, py = r.top + r.height / 2;
    if (control) {
      const arrow = control.querySelector('button[aria-label*="flyout" i],[class*="dropdown-indicator"],' +
                                          '[class*="dropdownIndicator"],[class*="indicatorContainer"]');
      if (arrow) {
        const ar = arrow.getBoundingClientRect();
        if (ar.width > 0 && ar.height > 0) { px = ar.left + ar.width / 2; py = ar.top + ar.height / 2; }
      } else {
        const cr = control.getBoundingClientRect();
        px = cr.right - 16; py = cr.top + cr.height / 2;
      }
    }
    const reaches = (x, y) => {
      const hit = deepElementFromPoint(x, y);
      if (!hit) return false;
      if (hit === el || deepContains(el, hit) || deepContains(hit, el)) return true;
      if (control && deepContains(control, hit)) return true;
      // A label painted over its own input is the control's own skin: it forwards the click.
      const lab = hit.closest ? hit.closest("label") : null;
      return !!(lab && (lab.control === el || deepContains(lab, el)));
    };
    const coverer = (x, y) => {
      const hit = deepElementFromPoint(x, y);
      return hit ? describe(hit) : "";
    };
    const W = vw(), H = vh();
    let cx = Math.max(1, Math.min(W - 1, px)), cy = Math.max(1, Math.min(H - 1, py));
    let covered = !reaches(cx, cy);
    const pr = control ? control.getBoundingClientRect() : r;
    if (covered && pr.width > 4 && pr.height > 4) {
      const cand = [[pr.left + 6, pr.top + pr.height / 2], [pr.right - 6, pr.top + pr.height / 2],
                    [pr.left + pr.width / 2, pr.top + 4], [pr.left + pr.width / 2, pr.bottom - 4]];
      for (const [tx, ty] of cand) {
        const qx = Math.max(1, Math.min(W - 1, tx)), qy = Math.max(1, Math.min(H - 1, ty));
        if (reaches(qx, qy)) { cx = qx; cy = qy; covered = false; break; }
      }
    }
    return { x: cx, y: cy, r, control, covered, coveredBy: covered ? coverer(cx, cy) : "" };
  }

  function describe(el) {
    if (!el || !el.tagName) return "";
    const cls = String(el.className && el.className.baseVal !== undefined
                       ? el.className.baseVal : (el.className || "")).trim();
    return el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (cls ? "." + cls.split(/\s+/)[0] : "");
  }

  // ── what a field expects ───────────────────────────────────────────────────────────────────

  // Suggestion containers that carry no ARIA: matched by what the container calls itself.
  const ROWS = '[role="option"],[class*="select__option"],[class*="dropdown-results"] > *,' +
               '[class*="autocomplete-results"] > *,[class*="typeahead-results"] > *,' +
               '[class*="suggestions"] > *,.pac-item';
  const ADDRESS = /(street|address|postal|zip|city|locality|location|country-name)/i;

  /** Why this field will show a list of suggestions as it is typed into, or "" when nothing says so. */
  function expects(el) {
    if (!el || !el.getAttribute) return "";
    const a = (n) => (el.getAttribute(n) || "").toLowerCase();
    if (a("role") === "combobox") return "combobox";
    if (/^(list|both)$/.test(a("aria-autocomplete"))) return "aria-autocomplete";
    if (/listbox|true/.test(a("aria-haspopup"))) return "popup";
    if (el.getAttribute("list")) return "datalist";
    if ((el.className || "").toString().includes("pac-target-input")) return "address autocomplete";
    if (el.closest && el.closest('[class*="autocomplete"],[class*="typeahead"],[class*="location-input"]')) return "autocomplete widget";
    if (ADDRESS.test(a("autocomplete")) || ADDRESS.test(a("name")) || ADDRESS.test(a("id"))) return "address field";
    return "";
  }

  // ── reading back ───────────────────────────────────────────────────────────────────────────

  /** The value a control holds now, as a person reads it (a select's option text, a radio's label,
      a combobox's committed choice, never its filter text). */
  function valueOf(el) {
    if (!el) return null;
    const tag = el.tagName.toLowerCase();
    const type = (el.type || "").toLowerCase();
    if (tag === "a") return "";
    if (tag === "input" && type === "radio") {
      const grp = el.name ? deepQueryAll(`input[type="radio"][name="${CSS.escape(el.name)}"]`) : [el];
      const chk = grp.find((r) => r.checked);
      return chk ? ((chk.labels && chk.labels[0] && chk.labels[0].textContent) || chk.value || "").trim() : "";
    }
    if (tag === "input" && type === "checkbox") return el.checked ? "checked" : "";
    if (tag === "select") {
      const o = el.options[el.selectedIndex];
      return o ? (o.textContent || o.value || "").trim() : "";
    }
    if (tag === "button" || el.getAttribute("role") === "button") {
      const on = el.getAttribute("aria-pressed") === "true" || el.getAttribute("aria-checked") === "true" ||
                 el.getAttribute("data-state") === "checked" ||
                 /(^|[\s_-])(sel|selected|active|checked|chosen)([\s_-]|$)/.test(el.className || "");
      return on ? pick(el.textContent) : "";
    }
    const role = (el.getAttribute("role") || "").toLowerCase();
    if (role === "radio" || role === "checkbox" || role === "switch") {
      const ac = el.getAttribute("aria-checked");
      if (ac === "true") {
        const t = pick(el.textContent);
        return t && !/svgs? not supported/i.test(t) ? t : "checked";
      }
      if (ac === "false" || ac === "mixed") return "";
    }
    if (el.getAttribute("contenteditable") === "true") return (el.textContent || "").trim();
    const ownRows = tag !== "input" && tag !== "select"
      ? [...el.querySelectorAll('input[type="checkbox"],input[type="radio"],[role="option"]')] : [];
    if (ownRows.length >= 2) {
      const rowText = (n) => pick((n.closest("label") || n.parentElement || n).textContent);
      return ownRows.filter((n) => n.checked === true || n.getAttribute("aria-selected") === "true" ||
                                   n.getAttribute("aria-checked") === "true")
                    .map(rowText).filter(Boolean).join(", ");
    }
    const control = el.closest('[class*="select__control"],[class*="-control"]');
    if (role === "combobox" || control) {
      const shell = control || el.closest('[class*="select"]') || el.parentElement;
      const chips = shell ? [...shell.querySelectorAll('[class*="multi-value__label"]')] : [];
      if (chips.length) {
        const t = chips.map((c) => pick(c.textContent)).filter(Boolean).join(", ");
        if (t) return t;
      }
      const sv = shell && shell.querySelector('[class*="single-value"],[class*="singleValue"],[class*="multi-value"]');
      if (sv && sv.textContent.trim()) return sv.textContent.trim();
      const isInput = tag === "input";
      if (isInput && (el.readOnly || el.getAttribute("aria-expanded") !== "true")) {
        const own = pick(el.value || "");
        if (own) return own;
      }
      if (!isInput) {
        const ph = shell && shell.querySelector('[class*="placeholder"]');
        const own = pick(el.innerText || el.textContent || "");
        if (own && own !== pick(ph ? ph.textContent : "")) return own;
      }
      const hid = shell && shell.querySelector('input[aria-hidden="true"],input[class*="requiredInput"]');
      if (hid && hid.value && hid.value.trim()) return hid.value.trim();
      return "";
    }
    return (el.value != null ? el.value : el.textContent || "").trim();
  }

  // A date input paints its segments in the locale's order and takes digits one segment at a
  // time: typing ISO "2026-08-14" into an en-US one gives 02/02/60814. Type what a person types.
  function segmentedEntry(el, value) {
    if (!el || el.tagName !== "INPUT" || (el.type || "").toLowerCase() !== "date") return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value == null ? "" : value).trim());
    if (!m) return null;
    const seg = { year: m[1], month: m[2], day: m[3] };
    const want = ["year", "month", "day"];
    let order = null;
    try {
      order = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "2-digit", day: "2-digit" })
        .formatToParts(new Date(2000, 0, 2)).filter((p) => want.includes(p.type)).map((p) => p.type);
    } catch (_) {}
    if (!order || order.length !== 3) order = ["month", "day", "year"];
    return { keys: order.map((k) => seg[k]).join(""), order: order.join("/") };
  }

  // ── menus and suggestion lists ─────────────────────────────────────────────────────────────

  /** Visible rows of any open menu or suggestion list, each with its text and screen point. */
  function rows() {
    const seen = new Set();
    const out = [];
    for (const o of deepQueryAll(ROWS)) {
      if (seen.has(o) || !isVisible(o)) continue;
      seen.add(o);
      const r = o.getBoundingClientRect();
      const [x, y] = screen(r.left + r.width / 2, r.top + r.height / 2);
      out.push({ text: rowText(o), x, y });
    }
    return out;
  }

  function scoreMatch(text, value) {
    const t = norm(text), v = norm(value);
    if (!t || !v) return 0;
    if (t === v) return 100;
    if (String(text || "").split("\n").some((l) => norm(l) === v)) return 100;
    if (t.startsWith(v) && !/[\p{L}\p{N}]/u.test(t[v.length])) return 90;
    if (t.startsWith(v) || v.startsWith(t)) return 80;
    const tw = t.split(/[^\p{L}\p{N}]+/u).filter(Boolean), vw = v.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    if (vw.length > 1 && vw.every((w) => tw.some((x) => x.startsWith(w)))) return 70;
    if (t.includes(v)) return 60;
    if (t.length >= 3 && v.includes(t)) return 40;
    return 0;
  }

  function rowFor(text) {
    const opts = deepQueryAll(ROWS).filter(isVisible);
    let choice = null, best = 0;
    for (const o of opts) {
      const s = scoreMatch(rowText(o), text);
      if (s > best) { best = s; choice = o; }
    }
    return { choice, opts };
  }

  /** Where to click a row, after scrolling the menu's OWN list to it (never the page: a menu
      closes when an ancestor scrolls), and whether a click there reaches it. */
  function optionPoint(text) {
    const { choice, opts } = rowFor(text);
    if (!choice) return { miss: true, nRows: opts.length };
    try {
      let box = choice.parentElement;
      while (box && box !== document.body) {
        const st = getComputedStyle(box);
        if (/(auto|scroll)/.test(st.overflowY) && box.scrollHeight > box.clientHeight + 1) break;
        box = box.parentElement;
      }
      if (box && box !== document.body) {
        const br = box.getBoundingClientRect(), cr = choice.getBoundingClientRect();
        if (cr.bottom > br.bottom) box.scrollTop += cr.bottom - br.bottom;
        else if (cr.top < br.top) box.scrollTop -= br.top - cr.top;
      }
    } catch (_) {}
    const p = probeReach(choice);
    const [x, y] = screen(p.x, p.y);
    return { x, y, covered: p.covered, coveredBy: p.coveredBy, text: rowText(choice) };
  }

  /** FALLBACK, synthetic: the pointer sequence dispatched on the row itself. */
  function pickOption(text) {
    const { choice, opts } = rowFor(text);
    if (!choice) return { ok: false, reason: "no-option", options: opts.map((o) => rowText(o)) };
    const o = { bubbles: true, cancelable: true, view: window, button: 0 };
    for (const ev of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) {
      choice.dispatchEvent(ev.startsWith("pointer") ? new PointerEvent(ev, o) : new MouseEvent(ev, o));
    }
    return { ok: true, picked: rowText(choice) };
  }

  // ── overlays ───────────────────────────────────────────────────────────────────────────────

  // A floating layer over the middle of the page (a consent wall, a session dialog): what is
  // painted at the centre, walked up to something fixed, high and big.
  function overlayNow() {
    const W = vw(), H = vh(), area = Math.max(1, W * H);
    let el = deepElementFromPoint(Math.round(W / 2), Math.round(H / 2));
    for (let hops = 0; el && el !== document.body && hops < 20; hops++, el = el.parentElement) {
      let st;
      try { st = getComputedStyle(el); } catch (_) { continue; }
      if (st.position !== "fixed" && st.position !== "absolute") continue;
      if ((parseInt(st.zIndex, 10) || 0) < 50) continue;
      const r = el.getBoundingClientRect();
      const w = Math.min(r.right, W) - Math.max(r.left, 0);
      const h = Math.min(r.bottom, H) - Math.max(r.top, 0);
      if (w <= 0 || h <= 0 || (w * h) / area < 0.10) continue;
      return { sel: describe(el), rect: r };
    }
    return null;
  }

  const INTERACTIVE = 'input,textarea,select,button,a[href],[role="button"],[role="combobox"],[role="listbox"],' +
                      '[role="option"],[role="checkbox"],[role="radio"],[role="textbox"],[contenteditable="true"]';

  // A point that is page and nothing else, furthest from the overlay: where a person clicks to
  // put a modal away. It never clicks inside the overlay.
  function emptyPoint() {
    const W = vw(), H = vh();
    const ov = overlayNow();
    const b = ov ? ov.rect : null;
    const inside = (x, y) => b && x >= b.left && x <= b.right && y >= b.top && y <= b.bottom;
    const cx = b ? b.left + b.width / 2 : W / 2, cy = b ? b.top + b.height / 2 : H / 2;
    let far = null;
    for (let i = 1; i < 10; i++) {
      for (let j = 1; j < 8; j++) {
        const x = Math.round(W * i / 10), y = Math.round(H * j / 8);
        if (inside(x, y)) continue;
        let hit = null;
        try { hit = deepElementFromPoint(x, y); } catch (_) { continue; }
        if (!hit || !hit.closest) continue;
        if (hit.closest(INTERACTIVE) || hit.closest("label") || hit.matches(ROWS)) continue;
        if (/^(iframe|img|svg|canvas)$/.test(hit.tagName.toLowerCase())) continue;
        const d = Math.hypot(x - cx, y - cy);
        if (!far || d > far.d) far = { x, y, d };
      }
    }
    if (!far) return null;
    const [x, y] = screen(far.x, far.y);
    return { x, y };
  }

  // ── waiting for the page ───────────────────────────────────────────────────────────────────

  // Every structural change re-arms the timer: the page is still once the timer runs out.
  const ACT = { last: now(), observer: null, waiters: [] };
  try {
    ACT.observer = new MutationObserver((records) => {
      ACT.last = now();
      for (const w of ACT.waiters.slice()) { try { w(records); } catch (_) {} }
    });
    ACT.observer.observe(document, { childList: true, subtree: true, characterData: true, attributes: true,
                                     attributeFilter: ["value", "checked", "selected", "hidden", "open", "style",
                                                       "aria-expanded", "aria-selected", "aria-hidden", "aria-busy"] });
  } catch (_) { ACT.observer = null; }

  /** Resolves when nothing in the page changed for quietMs ("quiet"), or at deadlineMs ("deadline"). */
  function quiet({ quietMs = 200, deadlineMs = 3000 } = {}) {
    const t0 = now();
    return new Promise((resolve) => {
      if (!ACT.observer) return resolve({ why: "unobserved", waited: 0 });
      let timer = null, done = false;
      const finish = (why) => {
        if (done) return;
        done = true;
        clearTimeout(timer); clearTimeout(cap);
        const i = ACT.waiters.indexOf(bump);
        if (i >= 0) ACT.waiters.splice(i, 1);
        resolve({ why, waited: Math.round(now() - t0) });
      };
      const arm = () => { clearTimeout(timer); timer = setTimeout(() => finish("quiet"), quietMs); };
      const bump = () => arm();
      const cap = setTimeout(() => finish("deadline"), Math.max(quietMs, deadlineMs));
      ACT.waiters.push(bump);
      arm();
    });
  }

  // ── what act.sys.mjs calls ─────────────────────────────────────────────────────────────────

  /** Everything an action needs to know about a control before it acts. */
  P.box = (t) => {
    const el = elOf(t);
    if (!el) return { found: false };
    const r = el.getBoundingClientRect();
    const p = probeReach(el);
    const [ax, ay] = screen(p.x, p.y);
    const W = vw(), H = vh();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const tag = el.tagName.toLowerCase();
    return {
      found: true, visible: isVisible(el), ...rectOut(r), aim: { x: ax, y: ay },
      inView: r.width > 0 && r.height > 0 && cx >= 0 && cx < W && cy >= 0 && cy < H,
      covered: p.covered, coveredBy: p.coveredBy, view: view(),
      tag, type: (el.type || "").toLowerCase(), role: el.getAttribute("role") || "",
      isSelect: tag === "select", isCombo: el.getAttribute("role") === "combobox" || !!p.control,
      readOnly: !!el.readOnly, editable: el.getAttribute("contenteditable") === "true",
      focused: deepActive() === el || deepContains(el, deepActive()),
      value: valueOf(el), expects: expects(el),
    };
  };
  P.value = (t) => valueOf(elOf(t)) ?? "";
  P.segmented = (t, value) => segmentedEntry(elOf(t), value);
  P.rows = () => rows();
  P.optionPoint = (text) => optionPoint(text);
  P.pickOption = (text) => pickOption(text);
  P.overlay = () => { const o = overlayNow(); return o ? { sel: o.sel } : null; };
  P.emptyPoint = () => emptyPoint();
  P.quiet = (o) => quiet(o);
  P.domClick = (t) => {
    const el = elOf(t);
    if (!el) return { ok: false, reason: "not found" };
    try { el.focus({ preventScroll: true }); } catch (_) {}
    try { el.click(); } catch (e) { return { ok: false, reason: String(e).slice(0, 80) }; }
    return { ok: true };
  };
  /** A native <select>'s options, for choosing one with the keyboard. */
  P.native = (t) => {
    const el = elOf(t);
    if (!el || el.tagName !== "SELECT") return null;
    return { index: el.selectedIndex,
             options: [...el.options].map((o) => ({ text: pick(o.textContent), value: o.value,
                                                     disabled: o.disabled || !!(o.parentElement && o.parentElement.disabled),
                                                     hidden: o.hidden })) };
  };
  /** FALLBACK: the form's own API, when the keyboard did not get there. */
  P.setNative = (t, index) => {
    const el = elOf(t);
    if (!el || el.tagName !== "SELECT") return { ok: false };
    el.selectedIndex = index;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return { ok: true, value: valueOf(el) };
  };

  window.__ifoxPage = P;
})();
