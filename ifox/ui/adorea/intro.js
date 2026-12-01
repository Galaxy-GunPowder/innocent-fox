// The "A" button's panel when the Adorea pack is not installed.
// Install asks Python to download the pack only (not a browser) and install it;
// Load sends a pack file the person has. Either way Python (ifox/sidebar.py)
// installs it and reloads the window with Adorea in the sidebar.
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
