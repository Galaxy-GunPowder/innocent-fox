// The welcome page's two buttons press the toolbar buttons they describe, so each opens
// exactly as it does from the toolbar. The page is chrome://, so it may reach the window.
"use strict";

const win = window.browsingContext.topChromeWindow;
const button = id => win?.document.getElementById(id);

for (const [mine, theirs] of [["profiles", "ifox-profiles-button"], ["adorea", "adorea-button"]]) {
  document.getElementById(mine).addEventListener("click", () => button(theirs)?.click());
}

// The A icon is the toolbar's own: the Adorea pack's when it is installed.
const a = button("adorea-button")?.style.listStyleImage.match(/url\("?(.*?)"?\)/);
const img = document.getElementById("a-icon");
if (a) img.src = a[1];
else img.hidden = true;
