// The "A" button's panel when Adorea is not in yet.
// Install asks Python to download the Adorea add-on only (not a browser);
// Load sends an add-on file (.xpi) the person has. Either way Python (ifox/sidebar.py)
// checks the stamp, installs it and reloads the window with Adorea in its own tab.
"use strict";

const { IfoxAgentFactory } = ChromeUtils.importESModule("resource://gre/modules/IfoxAgent.sys.mjs");
const agent = IfoxAgentFactory();

const status = document.getElementById("status");
const file = document.getElementById("file");

document.getElementById("install").addEventListener("click", () => {
  agent.send({ event: "adorea", data: { do: "install" } });
});
document.getElementById("load").addEventListener("click", () => file.click());
file.addEventListener("change", () => {
  const f = file.files[0];
  if (f) {
    agent.send({ event: "adorea", data: { do: "load", path: f.mozFullPath } });
  }
});

window.addEventListener("ifox-state", e => {
  const s = JSON.parse(e.detail);
  status.hidden = !(s.busy || s.error);
  status.textContent = s.error || s.busy || "";
  status.className = s.error ? "error" : "";
  for (const b of document.querySelectorAll("button")) {
    b.disabled = !!s.busy;
  }
});
