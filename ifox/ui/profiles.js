// The Profiles page (its own tab). Python (ifox/sidebar.py) owns the profiles: this page
// shows what it pushes ("ifox-state" events) and sends what the person asks for
// over the agent pipe. The page is chrome://, so it may use the agent directly.
"use strict";

const { IfoxAgentFactory } = ChromeUtils.importESModule("resource://gre/modules/IfoxAgent.sys.mjs");
const agent = IfoxAgentFactory();
const send = data => agent.send({ event: "profiles", data });

let state = null;        // last state from Python
let selected = null;     // name of the profile shown below the list
let draft = {};          // field values the person typed, by field name
let wipe = false;
let confirming = false;
let deleting = false;    // asking "delete this profile?"
let creating = false;
const abouts = {};       // name -> what the profile has been used for (ifox/story.py), asked for on select
const asked = new Set(); // names asked for since the page opened

// Every profile setting, by group. An empty box = auto, or the device's value (shown greyed).
const GROUPS = [
  { title: "Connection", fields: [
    { key: "proxy", label: "Proxy", empty: "None, this computer's connection" },
    { key: "timezone", label: "Time zone", empty: "Auto, from the proxy" },
    { key: "langs", label: "Languages", empty: "Auto, from the proxy's country" },
  ] },
  { title: "Device", fields: [
    { key: "device", label: "Device", choices: "devices" },
    { key: "version", label: "Firefox version", choices: "versions" },
    { key: "cores", label: "CPU threads" },
    { key: "screen", label: "Screen, device pixels" },
    { key: "dpr", label: "Display scale" },
    { key: "touch", label: "Touch points" },
  ] },
  { title: "Graphics", fields: [
    { key: "gpu_mode", label: "Graphics card", choices: "gpu_modes" },
    { key: "gpu", label: "Claimed card: vendor | renderer", when: d => d.gpu_mode === "fake" },
    { key: "seed", label: "Canvas noise seed", empty: "Random, then kept" },
  ] },
  { title: "Advanced", fields: [
    { key: "prefs", label: "Extra Firefox prefs, one name = value a line", empty: "None", lines: 4 },
  ] },
];
const FIELDS = GROUPS.flatMap(g => g.fields);
const GPU_MODES = [
  { value: "real", label: "This computer's own" },
  { value: "fake", label: "Claim the device's card" },
];

function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) node[k] = v;
  }
  for (const kid of kids.flat()) {
    if (kid !== null && kid !== undefined && kid !== false) {
      node.append(kid);
    }
  }
  return node;
}

const profileNamed = name => state.profiles.find(p => p.name === name);

function changes(p) {
  const out = {};
  for (const f of FIELDS) {
    if (f.key in draft && draft[f.key] !== (p.settings[f.key] ?? "")) {
      out[f.key] = draft[f.key];
    }
  }
  return out;
}

function select(name) {
  if (selected !== name) {
    selected = name;
    draft = {};
    wipe = false;
    confirming = false;
    deleting = false;
  }
  ask(name);
  render();
}

function ask(name) {
  if (!name || asked.has(name)) return;
  asked.add(name);
  send({ do: "about", name });
}

/* THE PROFILE PICKER: one dropdown (owner, 2026-12-22: "make this a dropdown"), the chosen
   profile's one-line summary under it, and New profile beside it. */
function renderList() {
  const busy = !!state.busy;
  const pick = el("select", { class: "pick", disabled: busy, "aria-label": "Profile",
    onchange: e => select(e.target.value) },
    state.profiles.map(p => el("option", { value: p.name, selected: p.name === selected,
      textContent: p.title + (p.open ? "  (open)" : "") })));
  let tail;
  if (creating) {
    const input = el("input", { type: "text", placeholder: "Name: letters, digits, _ . -", disabled: busy });
    const create = () => {
      const name = input.value.trim();
      if (name) {
        send({ do: "new", name });
        creating = false;
      }
    };
    input.addEventListener("keydown", e => {
      if (e.key === "Enter") create();
      if (e.key === "Escape") { creating = false; render(); }
    });
    tail = el("div", { class: "new" }, input,
      el("button", { class: "btn primary", textContent: "Create", disabled: busy, onclick: create }),
      el("button", { class: "btn", textContent: "Cancel", disabled: busy,
        onclick: () => { creating = false; render(); } }));
    setTimeout(() => input.focus(), 0);
  } else {
    tail = el("button", { class: "btn", textContent: "New profile", disabled: busy,
      onclick: () => { creating = true; render(); } });
  }
  document.getElementById("list").replaceChildren(
    ...[el("div", { class: "picker" }, pick, creating ? null : tail), creating ? tail : null].filter(Boolean));
}

/* WHAT THIS PROFILE IS FOR: its runs, the sites it visits, its latest pages and open tabs. */
function renderAbout(p) {
  const a = abouts[p.name];
  const box = el("section", { class: "group story" }, el("h3", { textContent: "About this profile" }));
  if (!a) {
    box.append(el("p", { class: "soft", textContent: "Reading its history…" }));
    return box;
  }
  if (a.none) {
    box.append(el("p", { class: "soft", textContent: a.none }));
    return box;
  }
  const r = a.runs || {};
  const facts = [
    r.count ? `${r.count} run${r.count === 1 ? "" : "s"}${r.total ? `, ${r.total} in total` : ""}` : "Never run yet",
    r.last ? `last used ${r.last}` : "",
    a.cookie_sites != null ? `cookies from ${a.cookie_sites} site${a.cookie_sites === 1 ? "" : "s"}` : "",
  ].filter(Boolean);
  box.append(el("p", { class: "summary", textContent: facts.join(" · ") }));
  const list = (title, rows, draw) => rows && rows.length
    ? el("div", { class: "block" }, el("h4", { textContent: title }), el("ul", {}, rows.map(x => el("li", {}, draw(x))))) : null;
  const line = (main, sub) => [el("span", { class: "main", textContent: main, title: main }), el("span", { class: "sub", textContent: sub })];
  const parts = [
    a.sites && a.sites.length ? el("div", { class: "block" }, el("h4", { textContent: "Most visited, last 90 days" }),
      el("div", { class: "chips" }, a.sites.map(x => el("span", { class: "chip", textContent: x.host },
        el("b", { textContent: " " + x.visits }))))) : null,
    list("Open tabs", a.tabs, x => line(x.title, x.host)),
    list("Recent pages", a.pages, x => line(x.title, `${x.host} · ${x.when}`)),
    list("Recent runs", r.recent, x => line(x.when, [x.length, x.where].filter(Boolean).join(" · "))),
  ].filter(Boolean);
  box.append(...(parts.length ? parts : [el("p", { class: "soft", textContent: "No history yet." })]));
  return box;
}

function field(f, p, busy) {
  const saved = p.settings[f.key] ?? "";
  const value = f.key in draft ? draft[f.key] : saved;
  const changed = value !== saved;
  const update = e => {
    draft[f.key] = e.target.value;
    confirming = false;
    render();
  };
  let control;
  const empty = f.empty ?? p.shown?.[f.key] ?? "";
  if (f.choices) {
    const choices = f.choices === "gpu_modes" ? GPU_MODES : state[f.choices];
    control = el("select", { disabled: busy, onchange: update },
      choices.map(c => el("option", { value: c.value, textContent: c.label, selected: c.value === value })));
  } else if (f.lines) {
    control = el("textarea", { rows: f.lines, value, placeholder: empty, disabled: busy, spellcheck: false, onchange: update });
  } else {
    control = el("input", { type: "text", value, placeholder: empty, disabled: busy, spellcheck: false, onchange: update });
  }
  return el("label", { class: "field" + (changed ? " changed" : "") }, el("span", { textContent: f.label }), control);
}

function renderDetail() {
  const box = document.getElementById("detail");
  const p = profileNamed(selected);
  if (!p) {
    box.replaceChildren();
    return;
  }
  const busy = !!state.busy;
  const edits = changes(p);
  const nothingToDo = p.open && !Object.keys(edits).length && !wipe;
  // Delete sits by the name: saved profiles only, and not the one this window runs (its files are in use).
  const canDelete = p.editable && !p.open && !busy;
  const kids = [el("div", { class: "head" }, el("h2", { textContent: p.title }),
    canDelete && !deleting ? el("button", { class: "btn danger-text", textContent: "Delete profile",
      onclick: () => { deleting = true; confirming = false; render(); } }) : null)];
  if (canDelete && deleting) {
    kids.push(el("div", { class: "confirm danger" },
      el("p", { textContent: `Delete ${p.title}? Its settings, cookies, logins and history go for good.` }),
      el("div", { class: "buttons" },
        el("button", { class: "btn danger", textContent: "Delete",
          onclick: () => { deleting = false; send({ do: "delete", name: p.name }); } }),
        el("button", { class: "btn", textContent: "Cancel",
          onclick: () => { deleting = false; render(); } }))));
  }
  if (p.open && state.exit) {
    kids.push(el("p", { class: "exit", textContent: state.exit }));
  } else if (p.editable) {
    kids.push(el("p", { class: "exit", textContent: p.about }));
  }
  /* TWO COLUMNS (owner, 2026-12-22): what the profile has been used for, with Wipe, on the left;
     its settings on the right. One column when the tab is narrow. */
  const left = [renderAbout(p)], right = [];
  if (p.editable) {
    const now = Object.fromEntries(FIELDS.map(f => [f.key, f.key in draft ? draft[f.key] : (p.settings[f.key] ?? "")]));
    for (const g of GROUPS) {
      const shown = g.fields.filter(f => !f.when || f.when(now));
      right.push(el("section", { class: "group" }, el("h3", { textContent: g.title }), shown.map(f => field(f, p, busy))));
    }
    right.push(el("section", { class: "group sees" }, el("h3", { textContent: "What sites see" }),
      Object.entries(p.sees || {}).map(([k, v]) => el("div", { class: "seen" },
        el("span", { textContent: k[0].toUpperCase() + k.slice(1) }), el("span", { textContent: v })))));
    left.push(el("label", { class: "check wipe" },
      el("input", { type: "checkbox", checked: wipe, disabled: busy,
        onchange: e => { wipe = e.target.checked; confirming = false; render(); } }),
      el("span", { textContent: "Wipe history on the next run: cookies, logins and history go; settings and device stay" })));
  } else {
    left.push(el("p", { class: "exit", textContent: p.about }));
  }
  kids.push(el("div", { class: "cols" + (right.length ? "" : " one") },
    el("div", { class: "col" }, left), right.length ? el("div", { class: "col" }, right) : null));
  if (busy) {
    kids.push(el("button", { class: "btn primary wide", textContent: state.busy, disabled: true }));
  } else if (confirming) {
    const what = [`The window reloads with ${p.title}.`];
    if (wipe) what.push(`Its cookies, logins and history are wiped first.`);
    if (Object.keys(edits).length) what.push(`New settings: ${Object.keys(edits).map(k => FIELDS.find(f => f.key === k).label.toLowerCase()).join(", ")}.`);
    kids.push(el("div", { class: "confirm" },
      el("p", { textContent: what.join(" ") }),
      el("div", { class: "buttons" },
        el("button", { class: "btn primary", textContent: "Run now",
          onclick: () => send({ do: "run", name: p.name, changes: edits, wipe }) }),
        el("button", { class: "btn", textContent: "Cancel",
          onclick: () => { confirming = false; render(); } }))));
  } else {
    kids.push(el("button", {
      class: "btn primary wide",
      textContent: nothingToDo ? "Running now" : "Run this profile",
      disabled: nothingToDo,
      onclick: () => { confirming = true; deleting = false; render(); },
    }));
  }
  box.replaceChildren(...kids);
}

function render() {
  if (!state) return;
  renderList();
  renderDetail();
  const err = document.getElementById("error");
  err.hidden = !state.error;
  err.textContent = state.error || "";
}

window.addEventListener("ifox-state", e => {
  state = JSON.parse(e.detail);
  if (state.about) abouts[state.about.name] = state.about;
  if (state.select) {
    selected = state.select;
    draft = {};
    wipe = false;
    confirming = false;
    deleting = false;
  }
  if (!selected || !profileNamed(selected)) {
    selected = state.profiles.find(p => p.open)?.name ?? state.profiles[0]?.name;
  }
  ask(selected);
  render();
});

send({ do: "state" });
