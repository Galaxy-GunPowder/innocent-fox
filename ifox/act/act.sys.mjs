/* Innocent Fox actions: a person's mouse and keyboard, run inside the browser.

   One source for everything that drives a page by hand: Python scripts (ifox.Browser) and,
   later, extensions such as Adorea call the same actions, so every caller moves the mouse
   and types the same human way. Each action is real input through the browser's own input
   path (the Innocent Fox agent's mouse, wheel and key commands); pages see trusted events.

     act.run(verb, args)
       move    {tab, x, y, width}                     mouse along a human path to x, y (window CSS px)
       hover   {tab, sel, timeout}                    scroll sel into view, mouse onto it
       click   {tab, sel, timeout, button, clicks}    hover, then press and release
       press   {tab, combo}                           "Enter", "Control+a", "Shift+Tab"
       type    {tab, sel, text, clear, timeout,       click sel (null: whatever has focus), then type
                speed, mistakes, paste}               key by key at this profile's speed
       upload  {tab, sel, paths, timeout}             click sel; the file dialog answers with paths
       fill    {tab, target, value, suggest}          click in, clear, type; take the matching suggestion
                                                      when the field shows some (an address autocomplete)
       select  {tab, target, value}                   a dropdown, native or custom; "A|B" = other words
       value   {tab, target}                          what the control holds, as a person reads it
       turn    {tab, acts: [{verb, ...}], keep_going}  many actions in one call, one after another
       click   {tab, frame, ref}                      the control's own click, read back after

   sel: a CSS selector, "text=Words", and " >> " steps into frames and shadow roots.
   target: {sel} or {frame, ref}; frame = a BrowsingContext id or a frame selector, ref = a name
   the caller's own code resolves in that frame's private sandbox (window.__ifoxResolve).
   tab: the agent's tab id (a browserId).
   Timing and paths are a port of ifox/human.py; the typist (speed and rhythm) is the profile's
   own, set by the launcher in the pref ifox.typist so it is the same every run. Nothing here
   is visible to a website. */

import { setTimeout } from "resource://gre/modules/Timer.sys.mjs";

const { IfoxAgentFactory } = ChromeUtils.importESModule("resource://gre/modules/IfoxAgent.sys.mjs");
const agent = IfoxAgentFactory();
agent.actor?.();   // a browser started by hand has no pipe to register it (older builds: the pipe did)

const sleep = s => new Promise(r => setTimeout(r, Math.max(0, s * 1000)));

// ── randomness, as Python's random module ──────────────────────────────────────────────────────

const clip = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const uniform = (a, b) => a + (b - a) * Math.random();
const randint = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
const choice = list => list[Math.floor(Math.random() * list.length)];
function gauss(mu, sigma) {
  const u = 1 - Math.random(), v = Math.random();
  return mu + sigma * Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}
const lognorm = (mu, sigma) => Math.exp(gauss(mu, sigma));

// ── how a person moves and types (ifox/human.py) ───────────────────────────────────────────────

const SHIFTED = new Set('~!@#$%^&*()_+{}|:"<>?ABCDEFGHIJKLMNOPQRSTUVWXYZ');
const SPECIAL = { "\n": "Enter", "\t": "Tab" };

/** A point inside an element, near the middle but never exactly on it. */
export function pointIn(box) {
  const fx = clip(gauss(0.5, 0.13), 0.22, 0.78);
  const fy = clip(gauss(0.5, 0.13), 0.25, 0.75);
  return [box.x + box.w * fx, box.y + box.h * fy];
}

/** Mouse points from start to end on a curve, with a time gap (s) before each.
    Fitts's law sets the total time; minimum-jerk easing sets the speed along it. */
export function path([x0, y0], [x1, y1], width = 20) {
  const dist = Math.hypot(x1 - x0, y1 - y0);
  if (dist < 1) return [[x1, y1, 0.01]];
  const total = 0.12 + 0.13 * Math.log2(1 + dist / Math.max(width, 4)) + uniform(0, 0.08);
  const steps = Math.trunc(clip(dist / 14, 6, 70));
  // Two control points pushed off the straight line, same side most of the time.
  const nx = -(y1 - y0) / dist, ny = (x1 - x0) / dist;
  const bend = gauss(0, 0.12) * dist;
  const c1 = [x0 + (x1 - x0) * 0.3 + nx * bend, y0 + (y1 - y0) * 0.3 + ny * bend];
  const k1 = uniform(0.3, 1.0), k2 = uniform(0.3, 1.0);
  const c2 = [x0 + (x1 - x0) * 0.7 + nx * bend * k1, y0 + (y1 - y0) * 0.7 + ny * bend * k2];
  const out = [];
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const s = 10 * t ** 3 - 15 * t ** 4 + 6 * t ** 5;
    const u = 1 - s;
    let x = u ** 3 * x0 + 3 * u ** 2 * s * c1[0] + 3 * u * s ** 2 * c2[0] + s ** 3 * x1;
    let y = u ** 3 * y0 + 3 * u ** 2 * s * c1[1] + 3 * u * s ** 2 * c2[1] + s ** 3 * y1;
    if (i < steps) { x += gauss(0, 0.4); y += gauss(0, 0.4); }
    out.push([x, y, total / steps]);
  }
  return out;
}

/** How long a mouse button or key stays down. */
export const pressTime = () => clip(gauss(0.085, 0.025), 0.035, 0.18);

function keysFor(ch) {
  if (ch in SPECIAL) return [SPECIAL[ch], false];
  return [ch, SHIFTED.has(ch)];
}

// Letter pairs typed in one quick roll, from English text.
const QUICK_PAIRS = new Set(("th he in er an re on at en nd ti es or te of ed is it al ar st to nt ng se ha as ou io le " +
                             "ve co me de hi ri ro ic ne ea ra ce li ch ll be ma si om ur").split(" "));
// Keys next to each key on a US keyboard, for typos.
export const NEIGHBOURS = {};
{
  const rows = ["qwertyuiop", "asdfghjkl", "zxcvbnm"];
  rows.forEach((row, r) => [...row].forEach((k, c) => {
    const near = [c - 1, c + 1].filter(i => i >= 0 && i < row.length).map(i => row[i]);
    for (const dr of [-1, 1]) {
      const other = rows[r + dr];
      if (other) near.push(...[c - 1, c, c + 1].filter(i => i >= 0 && i < other.length).map(i => other[i]));
    }
    NEIGHBOURS[k] = near;
  }));
}

/** One person's typing (human.Typist): wpm, hold, roll, pause. */
class Typist {
  constructor({ wpm = 52, hold = 0.085, roll = 0.72, pause = 0.025 } = {}) {
    Object.assign(this, { wpm, hold, roll, pause });
  }
  holdTime() { return clip(gauss(this.hold, 0.02), 0.03, 0.2); }
  /** Pause after `prev` and before `ch`. */
  gap(prev, ch, wpm = null) {
    const perKey = 60 / ((wpm || this.wpm) * 5);
    const base = Math.max(perKey - this.hold, 0.02);
    let g = lognorm(Math.log(base), 0.35);
    if (".!?\n".includes(prev) && prev) g *= uniform(2.5, 5);
    else if (",;:".includes(prev) && prev) g *= uniform(1.8, 3);
    else if (prev === " ") {
      g *= uniform(1.0, 1.5);
      if (Math.random() < this.pause) g += uniform(0.3, 1.0);
    } else if (QUICK_PAIRS.has((prev + ch).toLowerCase())) g *= this.roll;
    return clip(g, 0.015, 3.0);
  }
}

/** The profile's typist, from the pref the launcher writes; a new person when there is none. */
function typist(given) {
  if (given) return new Typist(given);
  try {
    return new Typist(JSON.parse(Services.prefs.getStringPref("ifox.typist", "")));
  } catch {
    return new Typist({ wpm: Math.round(clip(gauss(52, 11), 30, 85)), hold: clip(gauss(0.085, 0.012), 0.06, 0.12),
                        roll: uniform(0.6, 0.85), pause: uniform(0.01, 0.04) });
  }
}

// ── the agent's input, one window at a time ────────────────────────────────────────────────────

const run = (verb, args) => agent.run(verb, args);
const mice = new WeakMap();          // window -> where the mouse is (window CSS px)

function windowOf(tab) {
  for (const w of Services.wm.getEnumerator("navigator:browser")) {
    for (const b of w.gBrowser.browsers) if (b.browserId === tab) return w;
  }
  if (tab == null) return Services.wm.getMostRecentWindow("navigator:browser");
  throw new Error(`no tab ${tab}`);
}

// ── actions ────────────────────────────────────────────────────────────────────────────────────

async function move({ tab, x, y, width = 20 }) {
  const w = windowOf(tab);
  let at = mice.get(w);
  if (!at) at = [x + uniform(-300, 300), y + uniform(-200, 200)];
  for (const [px, py, gap] of path(at, [x, y], width)) {
    await sleep(gap);
    await run("mouse", { tab, type: "move", x: px, y: py });
  }
  mice.set(w, [x, y]);
  return null;
}

/** A person switches to a tab before using it: visible and focused, then the mouse and keys. */
async function front({ tab }) {
  if (!(await run("front", { tab }))) return;
  const until = Date.now() + 3000;
  while (Date.now() < until && (await run("js", { tab, code: "return document.visibilityState" })) !== "visible") {
    await sleep(0.05);
  }
  await sleep(uniform(0.3, 0.7));
}

/** Finds the element and wheels it into view like a person would. */
async function ready({ tab, sel, timeout = 10 }) {
  await front({ tab });
  return scrollTo(tab, () => run("find", { tab, sel, timeout: Math.round(timeout * 1000) }), sel);
}

/** Wheels until find() reports the element in view, still and uncovered (or covered for good).
    top: a menu opens downward, so leave the control in the upper part of the view. */
async function scrollTo(tab, find, label, { top = false } = {}) {
  const w = windowOf(tab);
  let el = await find();
  let stuck = 0, uncover = 0, lift = 0;
  for (let i = 0; i < 400; i++) {
    const v = el.view;
    const below = el.y + el.h / 2 > v.y + v.h / 2;
    if (el.inView) {
      // Smooth scrolling or a layout shift may still be moving it.
      await sleep(uniform(0.08, 0.15));
      const again = await find();
      if (!(again.inView && Math.abs(again.x - el.x) < 0.5 && Math.abs(again.y - el.y) < 0.5)) { el = again; continue; }
      if (top && lift < 4 && again.y + again.h / 2 > v.y + v.h * 0.45) {
        // Room below for the menu: a tick or two more, unless the page no longer moves.
        lift++;
        const [mx, my] = mice.get(w) ?? [v.x + v.w / 2, v.y + v.h / 2];
        await run("wheel", { tab, x: mx, y: my, dy: 1 });
        await sleep(uniform(0.15, 0.3));
        el = await find();
        if (Math.abs(el.y - again.y) < 0.5) lift = 4;
        continue;
      }
      if (!again.covered || uncover >= 6) return again;
      // In view but under a sticky bar or banner: a person scrolls it clear, toward the middle.
      uncover++;
      const [mx, my] = mice.get(w) ?? [v.x + v.w / 2, v.y + v.h / 2];
      await run("wheel", { tab, x: mx, y: my, dy: below ? 1 : -1 });
      await sleep(uniform(0.15, 0.3));
      el = await find();
      continue;
    }
    const x = clip(el.x + el.w / 2, v.x + 20, v.x + v.w - 20);
    const y = v.y + v.h * uniform(0.35, 0.65);
    const at = mice.get(w);
    if (!at || Math.abs(at[0] - x) > 200) await move({ tab, x, y });
    const [mx, my] = mice.get(w);
    // Far away, a person flicks the wheel in long bursts; near, a tick or two.
    const far = Math.abs(el.y + el.h / 2 - (v.y + v.h / 2)) / Math.max(v.h, 1);
    const ticks = far > 3 ? randint(6, 10) : far > 1 ? randint(3, 5) : randint(1, 3);
    for (let t = 0; t < ticks; t++) {
      await run("wheel", { tab, x: mx, y: my, dy: below ? 1 : -1 });
      await sleep(far > 1 ? uniform(0.02, 0.06) : uniform(0.04, 0.12));
    }
    await sleep(uniform(0.1, 0.3));
    const before = el.y;
    el = await find();
    stuck = Math.abs(el.y - before) < 0.5 ? stuck + 1 : 0;
    if (stuck >= 8) break;              // the page no longer moves: the end, or a locked page
  }
  throw new Error(`could not scroll to ${label}`);
}

async function hover({ tab, sel, timeout = 10 }) {
  const el = await ready({ tab, sel, timeout });
  const [x, y] = pointIn(el);
  await move({ tab, x, y, width: Math.min(el.w, el.h) });
  return el;
}

async function click({ tab, sel, timeout = 10, button = 0, clicks = 1 }) {
  const el = await hover({ tab, sel, timeout });
  const [x, y] = mice.get(windowOf(tab));
  for (let n = 1; n <= clicks; n++) {
    await run("mouse", { tab, type: "down", x, y, button, clicks: n });
    await sleep(pressTime());
    await run("mouse", { tab, type: "up", x, y, button, clicks: n });
    if (n < clicks) await sleep(uniform(0.06, 0.12));
  }
  return el;
}

/** A key or chord: "Enter", "Tab", "Control+a", "Shift+Tab". */
async function press({ tab, combo, focus = true }) {
  const parts = combo.split("+");
  const key = parts.pop();
  if (focus) await front({ tab });
  for (const m of parts) {
    await run("key", { tab, key: m, type: "down" });
    await sleep(uniform(0.03, 0.08));
  }
  await run("key", { tab, key, type: "down" });
  await sleep(pressTime());
  await run("key", { tab, key, type: "up" });
  for (const m of parts.reverse()) {
    await sleep(uniform(0.02, 0.06));
    await run("key", { tab, key: m, type: "up" });
  }
  return null;
}

/** One character as key presses: Shift when needed, the key down, held, up. */
async function key(tab, ch, person, instant) {
  const [k, shift] = ch === "\b" ? ["Backspace", false] : keysFor(ch);
  if (shift) {
    await run("key", { tab, key: "Shift", type: "down" });
    await sleep(instant ? 0 : uniform(0.03, 0.09));
  }
  await run("key", { tab, key: k, type: "down" });
  await sleep(instant ? 0.005 : person.holdTime());
  await run("key", { tab, key: k, type: "up" });
  if (shift) {
    await sleep(instant ? 0 : uniform(0.01, 0.05));
    await run("key", { tab, key: "Shift", type: "up" });
  }
}

/** Clicks the field (sel null: whatever has focus), then types `text` like a person, key by key.
    speed: null = the profile's own, a number = words a minute, "instant" = no pauses.
    mistakes: share of letters typed wrong and fixed with Backspace. paste: Control+V instead. */
async function type({ tab, sel = null, text = "", clear = false, timeout = 10, speed = null, mistakes = 0,
                      paste = false, typist: given = null }) {
  if (sel != null) {
    await click({ tab, sel, timeout });
    await sleep(uniform(0.15, 0.4));
  } else {
    await front({ tab });
  }
  if (clear) {
    await press({ tab, combo: "Control+a", focus: false });
    await sleep(uniform(0.05, 0.15));
    await press({ tab, combo: "Backspace", focus: false });
  }
  if (paste) {
    const old = swapClipboard(text);
    try {
      await sleep(uniform(0.2, 0.5));
      await press({ tab, combo: "Control+v", focus: false });
      await sleep(0.3);
    } finally {
      swapClipboard(old);
    }
    return null;
  }
  const person = typist(given), instant = speed === "instant";
  const wpm = typeof speed === "number" ? speed : null;
  const chars = Array.from(text);
  for (let i = 0; i < chars.length; i++) {
    const ch = chars[i];
    if (mistakes && NEIGHBOURS[ch.toLowerCase()] && Math.random() < mistakes) {
      await key(tab, choice(NEIGHBOURS[ch.toLowerCase()]), person, instant);   // the wrong key
      await sleep(instant ? 0 : uniform(0.15, 0.45));                           // noticing it
      await key(tab, "\b", person, instant);
      await sleep(instant ? 0 : person.gap("", ch, wpm));
    }
    await key(tab, ch, person, instant);
    if (!instant && i + 1 < chars.length) await sleep(person.gap(ch, chars[i + 1], wpm));
  }
  return null;
}

// Paste: the system clipboard's text is swapped for ours, and swapped back after Control+V.
function swapClipboard(text) {
  const cb = Services.clipboard;
  let old = null;
  try {
    const t = Cc["@mozilla.org/widget/transferable;1"].createInstance(Ci.nsITransferable);
    t.init(null);
    t.addDataFlavor("text/plain");
    cb.getData(t, cb.kGlobalClipboard);
    const out = {};
    t.getTransferData("text/plain", out);
    old = out.value.QueryInterface(Ci.nsISupportsString).data;
  } catch {}
  if (text === null) cb.emptyClipboard(cb.kGlobalClipboard);
  else Cc["@mozilla.org/widget/clipboardhelper;1"].getService(Ci.nsIClipboardHelper).copyString(text);
  return old;
}

// Upload: for one file dialog, the browser's file picker answers with the given files at once,
// then the stock picker is back. It lives in the main process (the content process asks it for
// files), so pages never see it.
const CONTRACT = "@mozilla.org/filepicker;1";
let armed = null;

function armPicker(paths) {
  const reg = Components.manager.QueryInterface(Ci.nsIComponentRegistrar);
  armed?.restore();
  const stock = reg.contractIDToCID(CONTRACT);
  const mine = Components.ID(Services.uuid.generateUUID().toString());
  const files = paths.map(p => { const f = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
                                 f.initWithPath(p); return f; });
  const qi = names => function (iid) {
    for (const n of names) if (iid.equals(Ci[n])) return this;
    throw Components.Exception("", Cr.NS_ERROR_NO_INTERFACE);
  };
  const state = {
    restore() {
      try { reg.unregisterFactory(mine, factory); } catch {}
      reg.registerFactory(stock, "", CONTRACT, null);
      if (armed === state) armed = null;
    },
  };
  const picker = {
    QueryInterface: qi(["nsIFilePicker", "nsISupports"]),
    mode: 0, defaultString: "", defaultExtension: "", filterIndex: 0, displayDirectory: null,
    displaySpecialDirectory: "", addToRecentDocs: false, okButtonLabel: "", capture: 0,
    init(ctx, title, mode) { this.mode = mode; },
    appendFilter() {}, appendFilters() {}, appendRawFilter() {},
    isModeSupported() { return true; },
    get file() { return files[0]; },
    get fileURL() { return Services.io.newFileURI(files[0]); },
    get files() {
      let i = 0;
      return { QueryInterface: qi(["nsISimpleEnumerator", "nsISupports"]),
               hasMoreElements: () => i < files.length, getNext: () => files[i++],
               [Symbol.iterator]: function* () { yield* files; } };
    },
    get domFileOrDirectory() { return null; },
    get domFileOrDirectoryEnumerator() { return null; },
    open(cb) {
      state.restore();
      Services.tm.dispatchToMainThread(() => cb.done(Ci.nsIFilePicker.returnOK));
    },
    close() {},
  };
  const factory = { QueryInterface: qi(["nsIFactory", "nsISupports"]),
                    createInstance(iid) { return picker.QueryInterface(iid); } };
  reg.registerFactory(mine, "ifox upload", CONTRACT, factory);
  armed = state;
}

/** Chooses files the way a person does: clicks sel (the input, or the button that opens it),
    and the file dialog answers with paths at once. Throws if no file dialog opened. */
async function upload({ tab, sel, paths, timeout = 10 }) {
  armPicker(paths);
  try {
    await click({ tab, sel, timeout });
    const until = Date.now() + timeout * 1000;
    while (Date.now() < until) {
      if (!armed) return paths;
      await sleep(0.2);
    }
    throw new Error(`clicking ${sel} opened no file dialog`);
  } finally {
    armed?.restore();
  }
}

// ── controls: fill, select, and clicks on an element a caller names itself ─────────────────────
//
// These read the page through page.js (run in the agent's private sandbox of the frame) and act
// with the real mouse and keys above. A target is {tab, sel} or {tab, frame, ref}: frame is a
// BrowsingContext id or a frame selector, ref a name the caller's own code resolves in that
// frame's sandbox (window.__ifoxResolve). Results: {dispatched, matched, value_after, note,
// options, n_options, picked}.

const { NetUtil } = ChromeUtils.importESModule("resource://gre/modules/NetUtil.sys.mjs");
let PAGE_SRC = null;
function pageSource() {
  if (PAGE_SRC === null) {
    const ch = NetUtil.newChannel({ uri: new URL("page.js", import.meta.url).href, loadUsingSystemPrincipal: true });
    const s = ch.open();
    PAGE_SRC = NetUtil.readInputStreamToString(s, s.available(), { charset: "UTF-8" });
    s.close();
  }
  return PAGE_SRC;
}

/** page.js's `name(...args)` in one frame, putting page.js there first if it is not yet. */
async function inPage(bc, name, ...args) {
  for (let attempt = 0; attempt < 2; attempt++) {
    const actor = bc?.currentWindowGlobal?.getActor("Ifox");
    if (!actor) throw new Error("page not ready");
    const out = await actor.sendQuery("js", {
      code: "const P = window.__ifoxPage; if (!P) return { __missing: true };\n" +
            "return await P[arguments[0]](...arguments[1]);",
      args: [name, args],
    });
    if (!(out && out.__missing)) return out;
    await actor.sendQuery("js", { code: pageSource() + "\nreturn true;", args: [] });
  }
  throw new Error("page.js would not load in this frame");
}

/** Which frame a target lives in, and what names it there. */
async function target(a) {
  const browser = agent.browser(a.tab);
  const win = windowOf(a.tab);
  let bc = browser.browsingContext, sel = a.sel, frame = a.frame;
  if (typeof frame === "number") {
    bc = BrowsingContext.get(frame);
    if (!bc) throw new Error(`no frame ${frame}`);
  } else if (frame) {
    const r = await agent.resolve(browser, frame, true);
    if (!r.r.found || !r.r.frame) throw new Error(`no frame ${frame}`);
    bc = r.bc;
  }
  if (sel && a.ref == null && sel.includes(" >> ")) {
    // The longest start of the selector that is a frame: the rest is inside it.
    const parts = sel.split(" >> ");
    for (let i = parts.length - 1; i >= 1; i--) {
      const prefix = (frame && typeof frame === "string" ? frame + " >> " : "") + parts.slice(0, i).join(" >> ");
      try {
        const r = await agent.resolve(browser, prefix, true);
        if (r.r.found && r.r.frame) { bc = r.bc; sel = parts.slice(i).join(" >> "); break; }
      } catch {}
    }
  }
  const what = a.ref != null ? (a.world ? { ref: a.ref, world: a.world } : { ref: a.ref }) : { sel };
  return { tab: a.tab, browser, win, bc, what, label: a.ref != null ? `ref ${a.ref}` : sel };
}

/** page.js's box for a target, in this window's CSS px, as the agent's find reports elements. */
async function locate(T) {
  const b = await inPage(T.bc, "box", T.what);
  if (!b.found) return b;
  const ox = T.win.mozInnerScreenX, oy = T.win.mozInnerScreenY;
  const bv = T.browser.getBoundingClientRect();
  // What can be seen: the frame's own viewport, inside the tab's.
  const fx = b.view.x - ox, fy = b.view.y - oy;
  const vx = Math.max(fx, bv.left), vy = Math.max(fy, bv.top);
  const view = { x: vx, y: vy, w: Math.max(0, Math.min(fx + b.view.w, bv.right) - vx),
                 h: Math.max(0, Math.min(fy + b.view.h, bv.bottom) - vy) };
  const x = b.x - ox, y = b.y - oy, cx = x + b.w / 2, cy = y + b.h / 2;
  return { ...b, x, y, aim: { x: b.aim.x - ox, y: b.aim.y - oy }, view,
           inView: b.inView && cx >= view.x && cx < view.x + view.w && cy >= view.y && cy < view.y + view.h };
}

/** A target found (waiting up to timeout s), brought into view the way a person scrolls. */
async function bring(T, { timeout = 10, top = false } = {}) {
  await front({ tab: T.tab });
  const find = async () => {
    const until = Date.now() + timeout * 1000;
    for (;;) {
      const r = await locate(T);
      // A control drawn at opacity 0 behind a painted skin still has a box, and is clicked there.
      if (r.found && (r.visible || r.w > 0)) return r;
      if (Date.now() > until) throw new Error(`not found after ${Math.round(timeout * 1000)} ms: ${T.label}`);
      await sleep(0.1);
    }
  };
  return scrollTo(T.tab, find, T.label, { top });
}

const toWindow = (T, p) => [p.x - T.win.mozInnerScreenX, p.y - T.win.mozInnerScreenY];
const pause = () => sleep(uniform(0.12, 0.28));

async function clickAt(tab, x, y, width = 20) {
  await move({ tab, x, y, width });
  await run("mouse", { tab, type: "down", x, y, button: 0, clicks: 1 });
  await sleep(pressTime());
  await run("mouse", { tab, type: "up", x, y, button: 0, clicks: 1 });
}

/** A real click on the control: its own box for a field, the arrow for a combobox. A control no
    real click can reach (a transparent layer over it) gets the synthetic click, and says so. */
async function clickControl(T, el) {
  if (el.covered) {
    const r = await inPage(T.bc, "domClick", T.what);
    return r.ok ? "dom-click" : "dom-click-failed";
  }
  const [x, y] = el.isCombo ? [el.aim.x, el.aim.y] : pointIn(el);
  await clickAt(T.tab, x, y, Math.min(el.w, el.h) || 20);
  return "click";
}

// Which row answers a value (Adorea's matcher, without its answer vocabulary: a caller that knows
// other words for the same answer passes them as alternatives, "Man|Male").
const flat = s => String(s || "").split(/\s+/).filter(Boolean).join(" ");
const apos = s => String(s || "").replace(/[’ʼ]/g, "'");
// What a person compares: no case, no accents ("Hue" is "Huế", "Sao Paulo" is "São Paulo").
const fold = s => apos(s).normalize("NFD").replace(/[̀-ͯ]/g, "")
  .replace(/[đĐ]/g, "d").replace(/[øØ]/g, "o").replace(/[łŁ]/g, "l").replace(/ß/g, "ss")
  .trim().toLowerCase();
// English addresses say one thing several ways: "Street" and "St", "California" and "CA",
// "Fifth" and "5th", "United States" and "USA". canon() writes each the one short way, on both
// sides, so the value and the row compare by meaning.
const WORDS = {
  street: "st", avenue: "ave", av: "ave", road: "rd", boulevard: "blvd", drive: "dr", lane: "ln",
  court: "ct", place: "pl", square: "sq", terrace: "ter", parkway: "pkwy", highway: "hwy",
  circle: "cir", trail: "trl", crescent: "cres", close: "cl", suite: "ste", apartment: "apt",
  building: "bldg", floor: "fl", north: "n", south: "s", east: "e", west: "w", northeast: "ne",
  northwest: "nw", southeast: "se", southwest: "sw", mount: "mt", saint: "st", fort: "ft",
  centre: "ctr", center: "ctr", heights: "hts", junction: "jct", expressway: "expy",
  first: "1st", second: "2nd", third: "3rd", fourth: "4th", fifth: "5th", sixth: "6th",
  seventh: "7th", eighth: "8th", ninth: "9th", tenth: "10th",
  usa: "us", america: "us", uk: "gb", england: "gb", britain: "gb",
};
const STATES = {
  alabama: "al", alaska: "ak", arizona: "az", arkansas: "ar", california: "ca", colorado: "co",
  connecticut: "ct", delaware: "de", florida: "fl", georgia: "ga", hawaii: "hi", idaho: "id",
  illinois: "il", indiana: "in", iowa: "ia", kansas: "ks", kentucky: "ky", louisiana: "la",
  maine: "me", maryland: "md", massachusetts: "ma", michigan: "mi", minnesota: "mn",
  mississippi: "ms", missouri: "mo", montana: "mt", nebraska: "ne", nevada: "nv",
  "new hampshire": "nh", "new jersey": "nj", "new mexico": "nm", "new york": "ny",
  "north carolina": "nc", "north dakota": "nd", ohio: "oh", oklahoma: "ok", oregon: "or",
  pennsylvania: "pa", "rhode island": "ri", "south carolina": "sc", "south dakota": "sd",
  tennessee: "tn", texas: "tx", utah: "ut", vermont: "vt", virginia: "va", washington: "wa",
  "west virginia": "wv", wisconsin: "wi", wyoming: "wy", "district of columbia": "dc",
  "united states of america": "us", "united states": "us", "united kingdom": "gb",
  "great britain": "gb",
};
// Longest names first, so "west virginia" goes before "virginia".
const PHRASES = Object.keys(STATES).sort((a, b) => b.length - a.length);
const PHRASE_RE = new RegExp(`\\b(${PHRASES.join("|")})\\b`, "g");
const canon = s => fold(s).replace(/\./g, "").replace(PHRASE_RE, m => STATES[m])
  .replace(/[\p{L}\p{N}]+/gu, w => WORDS[w] ?? w);

function score(text, value) {
  return Math.max(scoreOf(text, value, fold), scoreOf(text, value, canon));
}
function scoreOf(text, value, fold) {
  const t = fold(flat(text)), v = fold(flat(value));
  if (!t || !v) return 0;
  if (t === v) return 1;
  if (String(text || "").split("\n").some(l => fold(l) === v)) return 1;
  if (t.startsWith(v) && !/[\p{L}\p{N}]/u.test(t[v.length])) return 0.9;   // "Hue" → "Huế, Vietnam", not "Huehuetenango"
  if (t.startsWith(v) || v.startsWith(t)) return 0.8;
  if (words(t, v)) return 0.7;   // "12 Le Loi Ha Noi" reads "12 Lê Lợi, Hoàn Kiếm, Hà Nội"
  if (t.includes(v)) return 0.6;
  if (t.length >= 3 && v.includes(t)) return 0.4;
  return 0;
}
/** Every word of the value starts a word of the text, in any order. */
function words(t, v) {
  const tw = t.split(/[^\p{L}\p{N}]+/u).filter(Boolean), vw = v.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  return vw.length > 1 && vw.every(w => tw.some(x => x.startsWith(w)));
}
function polarity(s) {
  const t = fold(s);
  if (/^(yes|y)\b/.test(t)) return "yes";
  if (/^(no|n)\b/.test(t) || /^i (do not|don't|am not|have not|haven't)/.test(t)) return "no";
  return "";
}
/** The one best row for a value. A tie is no answer in a menu (two rows equally good), but in a
    suggestion list the site has ranked its rows, so the higher one of a tie wins (ties: "first"). */
function bestOption(opts, value, ties = "refuse") {
  const pol = polarity(value);
  if (pol) opts = opts.filter(o => ["", pol].includes(polarity(o.text || "")));
  const scored = opts.map(o => [score(o.text || "", value), o]).sort((a, b) => b[0] - a[0]);   // stable: page order kept
  if (scored.length && scored[0][0] >= 0.4) {
    if (ties === "refuse" && scored.length > 1 && scored[1][0] === scored[0][0]) return [null, 0];
    return [scored[0][1], scored[0][0]];
  }
  return [null, 0];
}
function firstMatch(opts, wants, ties = "refuse") {
  for (const w of wants) {
    const [c, s] = bestOption(opts, w, ties);
    if (c) return [c, s];
  }
  return [null, 0];
}
function matches(cur, value, whole = false) {
  const c = fold(cur), v = fold(value);
  if (!c) return false;
  if (c === v || c.includes(v) || (!whole && v.includes(c))) return true;
  // Short forms by whole words only: "CA" is in "Los Angeles, CA", not in "Cancun".
  const w = s => ` ${canon(s).replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;
  const cw = w(cur), vw = w(value);
  return cw === vw || cw.includes(vw) || (!whole && vw.includes(cw));
}

/** Menu rows once they stop changing (rows that arrive from the server come in waves). */
async function rowsStable(T, cap = 2000, still = 150, old = null) {
  const t0 = Date.now();
  let last = null, since = t0, rows = [];
  while (Date.now() - t0 < cap) {
    await sleep(0.03);
    rows = (await inPage(T.bc, "rows")).filter(r => !old || !old.has(r.text));
    const sig = rows.map(r => r.text).join("\n");
    if (sig !== last) { last = sig; since = Date.now(); continue; }
    if (rows.length && Date.now() - since >= still) return rows;
  }
  return rows;
}

/** Clicks a row of an open list like a person; a row under something else gets the synthetic
    pick. Returns how. */
async function clickRow(T, text) {
  let pt = null;
  for (let i = 0; i < 8; i++) {          // a list still animating open moves its rows
    const first = await inPage(T.bc, "optionPoint", text);
    if (!first || first.miss) { pt = first; break; }
    await sleep(0.05);
    const second = await inPage(T.bc, "optionPoint", text);
    if (second && !second.miss && Math.abs(second.y - first.y) < 0.5) { pt = second; break; }
    pt = second || first;
  }
  if (!pt || pt.miss) return "gone";
  if (pt.covered) {
    const r = await inPage(T.bc, "pickOption", text);
    return r.ok ? "dom-pick" : "gone";
  }
  const [x, y] = toWindow(T, pt);
  await sleep(uniform(0.2, 0.5));        // reading the row before taking it
  await clickAt(T.tab, x, y, 24);
  return "click";
}

/** A field that shows suggestions as it is typed into (an address, a city, a school): wait for
    them, take the row that matches what was typed, and check it stuck. Fields that say nothing
    are watched briefly too, since many typeaheads declare nothing at all. */
async function suggestions(T, value, expects, before) {
  const old = new Set(before.map(r => r.text));
  await inPage(T.bc, "quiet", { quietMs: 250, deadlineMs: expects ? 2500 : 700 });
  const rows = await rowsStable(T, expects ? 3000 : 500, 300, old);
  if (!rows.length) return null;
  let [choice] = firstMatch(rows, [value], "first");   // a half value ("Hue") reads several rows
  const shown = rows.slice(0, 5).map(r => flat(r.text));
  if (!choice) return { shown: rows.length, options: shown, note: `${rows.length} suggestions showed, none reads '${value}'` };
  // The row took when the field holds it: not the typed text, and the row's first line or all of it.
  const stuck = async (row) => {
    const cur = fold(await inPage(T.bc, "value", T.what));
    const lines = String(row).split("\n").map(fold).filter(Boolean);
    return cur !== fold(value) && (cur.includes(lines[0]) || lines.every(l => cur.includes(l)));
  };
  let how = await clickRow(T, choice.text), took = false, again = false;
  await inPage(T.bc, "quiet", { quietMs: 250, deadlineMs: 2000 });
  took = await stuck(choice.text);
  if (!took) {
    // The list redrew under the click (a late answer from the site): read it again, click again.
    again = true;
    const rows2 = await rowsStable(T, 3000, 300, old);
    const [c2] = rows2.length ? firstMatch(rows2, [value], "first") : [null];
    if (c2) {
      how = await clickRow(T, c2.text);
      await inPage(T.bc, "quiet", { quietMs: 250, deadlineMs: 2000 });
      took = await stuck(c2.text);
      choice = c2;
    }
  }
  return { picked: flat(choice.text), how, took, again, shown: rows.length, options: shown };
}

/** Something put over the page mid-value (a consent wall, a session dialog): click empty page
    away from it, as a person puts a modal away. Never clicks inside it. */
async function clearOverlay(T) {
  const ov = await inPage(T.bc, "overlay");
  if (!ov) return [false, ""];
  const pt = await inPage(T.bc, "emptyPoint");
  if (!pt) return [false, ov.sel];
  const [x, y] = toWindow(T, pt);
  await clickAt(T.tab, x, y, 40);
  await pause();
  return [!(await inPage(T.bc, "overlay")), ov.sel];
}

/** Puts a value in a text field like a person: click in, clear, type at this profile's speed.
    Then, if the field shows suggestions (an address autocomplete and the like), waits for them and
    takes the matching row; a date field gets its digits in the order it paints them. */
async function fill(a) {
  const T = await target(a);
  const value = String(a.value ?? "");
  const el = await bring(T, a);
  if (el.isSelect) return select(a);
  const notes = [];
  const seg = await inPage(T.bc, "segmented", T.what, value);
  const before = a.suggest === false ? [] : await inPage(T.bc, "rows");
  const enter = async () => {
    if ((await locate(T)).focused) return true;
    const how = await clickControl(T, await locate(T));
    await sleep(uniform(0.15, 0.4));
    return how !== "dom-click-failed";
  };
  if (!(await enter())) return { dispatched: false, matched: null, note: `${el.coveredBy || "something"} covers the field` };
  const put = async () => {
    if (seg) {
      // A date field types into the part (month, day, year) the click landed on: go to the first.
      for (let i = 0; i < 2; i++) {
        await press({ tab: T.tab, combo: "ArrowLeft", focus: false });
        await sleep(uniform(0.04, 0.1));
      }
    }
    if ((await inPage(T.bc, "value", T.what)) && !seg) {
      await press({ tab: T.tab, combo: "Control+a", focus: false });
      await sleep(uniform(0.05, 0.15));
      await press({ tab: T.tab, combo: "Backspace", focus: false });
    }
    await type({ tab: T.tab, text: seg ? seg.keys : value, speed: a.speed ?? null, typist: a.typist ?? null,
                 mistakes: a.mistakes ?? 0 });
  };
  await put();
  if (seg) notes.push(`date field: typed ${seg.keys} in its ${seg.order} order`);
  let sug = null;
  if (a.suggest !== false && !seg) {
    sug = await suggestions(T, value, el.expects, before);
    if (sug?.picked && sug.took) notes.push(`picked the suggestion '${sug.picked}'${el.expects ? ` (${el.expects})` : ""}${sug.again ? "; the first click did not take, the second did" : ""}`);
    else if (sug?.picked) notes.push(`clicked the suggestion '${sug.picked}' twice and the field did not take it`);
    else if (sug?.note) notes.push(sug.note);
    else if (el.expects) notes.push(`no suggestions showed within 3 s (${el.expects}): the typed value stays`);
  }
  await pause();
  let cur = await inPage(T.bc, "value", T.what);
  if (!sug?.picked && !matches(cur, value, true)) {
    const [gone, was] = await clearOverlay(T);
    if (was && gone) {
      await enter();
      await put();
      await pause();
      cur = await inPage(T.bc, "value", T.what);
      notes.push(`${was} covered the page mid-value; put it away and typed again`);
    } else if (was) {
      notes.push(`${was} is covering the page and a click on empty page did not put it away`);
    }
  }
  const out = { dispatched: true, value_after: cur, matched: sug?.picked ? !!sug.took : matches(cur, value, true),
                note: notes.join(" · ") };
  if (sug?.picked) out.picked = sug.picked;
  if (sug?.options) out.options = sug.options;
  return out;
}

/** A native <select> the way a person uses one by keyboard: click it, arrow to the option,
    Enter while its list is open. The form's own API only when the keys did not get there. */
async function nativeSelect(T, el, wants) {
  const nat = await inPage(T.bc, "native", T.what);
  const usable = nat.options.map((o, i) => ({ ...o, i })).filter(o => !o.disabled && !o.hidden);
  let [choice] = firstMatch(usable, wants);
  if (!choice) [choice] = firstMatch(usable.map(o => ({ ...o, text: o.value })), wants);
  if (!choice) {
    return { dispatched: false, matched: false, value_after: el.value, n_options: usable.length,
             options: usable.slice(0, 5).map(o => o.text), note: `no option reads '${wants.join(" | ")}'` };
  }
  if (choice.i === nat.index) return { dispatched: true, matched: true, value_after: el.value, note: "already chosen" };
  await clickControl(T, el);
  await sleep(uniform(0.3, 0.6));
  const from = usable.findIndex(o => o.i === nat.index), to = usable.findIndex(o => o.i === choice.i);
  const steps = to - from;
  for (let s = 0; s < Math.abs(steps); s++) {
    await press({ tab: T.tab, combo: steps > 0 ? "ArrowDown" : "ArrowUp", focus: false });
    await sleep(uniform(0.04, 0.12));
  }
  const open = T.win.document.getElementById("ContentSelectDropdown")?.querySelector("menupopup")?.state === "open";
  if (open) {
    await sleep(uniform(0.1, 0.25));
    await press({ tab: T.tab, combo: "Enter", focus: false });   // only into the open list, never the form
  }
  await pause();
  let cur = await inPage(T.bc, "value", T.what), note = "";
  if (!matches(cur, choice.text)) {
    if (open && T.win.document.getElementById("ContentSelectDropdown")?.querySelector("menupopup")?.state === "open") {
      await press({ tab: T.tab, combo: "Escape", focus: false });
    }
    cur = (await inPage(T.bc, "setNative", T.what, choice.i)).value;
    note = "set through the form's own API: the keys did not reach the option";
  }
  return { dispatched: true, matched: matches(cur, choice.text), value_after: cur, note };
}

/** Picks a value in a dropdown: a native <select> by keyboard; a custom one (react-select and the
    like) by opening it, typing a filter when the list is long or empty, and clicking the row.
    value may list other words for the same answer: "United States|USA". */
async function select(a) {
  const T = await target(a);
  const wants = String(a.value ?? "").split("|").map(w => w.trim()).filter(Boolean);
  if (!wants.length) wants.push("");
  const value = wants[0];
  const el = await bring(T, { ...a, top: true });
  if (el.isSelect) return nativeSelect(T, el, wants);
  if (!el.isCombo && (el.tag === "button" || el.tag === "a")) {
    const how = await clickControl(T, el);
    return { dispatched: how !== "dom-click-failed", matched: null, note: how === "dom-click" ? "covered: synthetic click" : "" };
  }
  const how = await clickControl(T, el);
  if (how === "dom-click-failed") return { dispatched: false, matched: null, note: `control is covered by ${el.coveredBy}` };
  await pause();
  const typeFilter = async (text) => {
    await press({ tab: T.tab, combo: "Control+a", focus: false });
    await press({ tab: T.tab, combo: "Backspace", focus: false });
    if (text) await type({ tab: T.tab, text, speed: a.speed ?? null, typist: a.typist ?? null });
    await pause();
  };
  let opts = await rowsStable(T);
  if ((!opts.length || opts.length > 25) && value && !el.readOnly) {
    await typeFilter(opts.length ? value.slice(0, 4) : value);
    opts = await rowsStable(T, 6000);
  }
  let [choice] = firstMatch(opts, wants);
  if (!choice && opts.length && value && !el.readOnly) {
    await typeFilter("");
    opts = (await rowsStable(T)) || opts;
    [choice] = firstMatch(opts, wants);
  }
  const shown = opts.slice(0, 5).map(o => flat(o.text)), n = opts.length;
  if (!choice) {
    await press({ tab: T.tab, combo: "Escape", focus: false });
    return { dispatched: true, matched: false, value_after: await inPage(T.bc, "value", T.what), options: shown,
             n_options: n, note: `no row reads '${wants.join(" | ")}'; ${n} rows showed` };
  }
  const picked = flat(choice.text);
  const committed = cur => !!cur && (matches(cur, picked) || wants.some(w => matches(cur, w)));
  const holdsRow = cur => !!picked && fold(cur).includes(fold(picked));
  const rowHow = await clickRow(T, choice.text);
  for (let i = 0; i < 8; i++) {
    await pause();
    const still = await inPage(T.bc, "rows");
    const cur = await inPage(T.bc, "value", T.what);
    if (!still.length && committed(cur)) return { dispatched: true, matched: true, value_after: cur, picked, options: shown, n_options: n, note: rowHow === "dom-pick" ? "row covered: synthetic pick" : "" };
    if (still.length && holdsRow(cur)) {
      await press({ tab: T.tab, combo: "Escape", focus: false });   // a multi-select stays open
      return { dispatched: true, matched: true, value_after: cur, picked, options: shown, n_options: n };
    }
  }
  const fb = (await inPage(T.bc, "pickOption", choice.text)) || {};
  await pause();
  let cur = await inPage(T.bc, "value", T.what);
  if (committed(cur)) return { dispatched: true, matched: true, value_after: cur, picked, options: shown, n_options: n, note: "via the synthetic pick" };
  await press({ tab: T.tab, combo: "ArrowDown", focus: false });
  await pause();
  await press({ tab: T.tab, combo: "Enter", focus: false });
  await pause();
  cur = await inPage(T.bc, "value", T.what);
  const hit = committed(cur);
  return { dispatched: true, matched: hit, value_after: cur, picked, options: shown, n_options: n,
           note: hit ? "" : (fb.reason || "the row did not commit") };
}

/** click with {frame, ref}: the control's own click (an arrow for a combobox), read back after. */
async function clickTarget(a) {
  const T = await target(a);
  const el = await bring(T, a);
  const how = await clickControl(T, el);
  if (how === "dom-click-failed") return { dispatched: false, matched: null, note: `control is covered by ${el.coveredBy}` };
  await pause();
  return { dispatched: true, matched: null, value_after: await inPage(T.bc, "value", T.what),
           note: how === "dom-click" ? `covered by ${el.coveredBy}: synthetic click, which many widgets ignore` : "" };
}

/** The value a control holds now, as a person reads it. */
async function value(a) {
  const T = await target(a);
  return inPage(T.bc, "value", T.what);
}

/** A whole turn of actions in one call: each runs here, one after another (a page has one focus
    and one mouse), with nothing going back to the caller in between. Shared arguments (tab, frame,
    typist, speed) come once and each act may override them. One act failing stops the rest
    unless keep_going; the rest then read "skipped". */
async function turn(a) {
  const { acts = [], keep_going = false, ...shared } = a;
  const out = [];
  let stopped = false;
  for (const [i, one] of acts.entries()) {
    const { verb, ...args } = one;
    if (stopped) { out.push({ i, verb, ok: false, skipped: true }); continue; }
    const t0 = Date.now();
    let r;
    try {
      if (verb === "turn" || !VERBS[verb]) throw new Error(`unknown action ${verb}`);
      const fn = verb === "click" ? clickTarget : VERBS[verb];   // the control's own click, frames and refs included
      r = (await fn({ ...shared, ...args })) || {};
    } catch (e) {
      r = { error: String(e?.message || e) };
    }
    const ok = !r.error && r.dispatched !== false && r.matched !== false;
    out.push({ i, verb, ok, ms: Date.now() - t0, ...r });
    if (!ok && !keep_going) stopped = true;
    else await pause();                         // a person's beat between one field and the next
  }
  return { done: out.every(r => r.ok), results: out };
}

const VERBS = { move, hover, click: a => (a.ref != null ? clickTarget(a) : click(a)), press, type, upload,
                fill, select, value, turn };

export const act = {
  /** One action by name, with its arguments as one object. */
  run(verb, args = {}) {
    const fn = VERBS[verb];
    if (!fn) throw new Error(`unknown action ${verb}`);
    return fn(args);
  },
};
