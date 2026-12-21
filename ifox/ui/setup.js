// Adds toolbar buttons that open panels in the browser's own sidebar.
// Run by ifox/sidebar.py through the agent's "chrome" command, in the parent
// process (win = a browser window, args = [panels, id to show now or "",
// a page of ours to open in a tab now or "", e.g. the welcome page]).
// Each panel: {id, label (button), heading (sidebar), tooltip, folder (file URL ending in /), page, icon,
// tab (true: the page opens in its own tab, not the sidebar), bare (true: the page draws its own header),
// url (optional: the tab shows this address instead, e.g. an add-on's own page),
// float (optional: on a web page the button opens this address in a small window that stays on top)}.
// Its folder is registered as chrome://<id>/content/ for this run only: websites
// can't load or see it, and nothing is written to the profile but the buttons' place.
// Innocent Fox ships one panel, Profiles; add-on packs bring their own.
const ChromeUtils = win.ChromeUtils;
const Cc = Components.classes, Ci = Components.interfaces;
const [PANELS, SHOW, OPEN] = args;
const { CustomizableUI } = ChromeUtils.importESModule(
  "moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs"
);
const aom = Cc["@mozilla.org/addons/addon-manager-startup;1"].getService(Ci.amIAddonManagerStartup);
// Imported, not read off the window: window globals like SessionStore are undefined through this sandbox.
const { SessionStore } = (() => {
  for (const url of ["moz-src:///browser/components/sessionstore/SessionStore.sys.mjs",
                     "resource:///modules/sessionstore/SessionStore.sys.mjs"]) {
    try { return ChromeUtils.importESModule(url); } catch {}
  }
  return {};
})();

// A bare panel's page has its own header, so Firefox's goes while it is shown; its button closes it.
const BARE = PANELS.filter(p => p.bare && !p.tab)
  .map(p => `#sidebar-box[sidebarcommand="${p.id}"] :is(#sidebar-header, #sidebar-panel-header) { display: none !important; }`).join(" ");

function addSidebars(w) {
  if (BARE && !w.__ifoxBare) {
    w.windowUtils.loadSheetUsingURIString("data:text/css," + encodeURIComponent(BARE), w.windowUtils.AUTHOR_SHEET);
    w.__ifoxBare = true;
  }
  const SC = w.SidebarController;
  for (const p of PANELS) {
    if (SC && !p.tab && !SC.sidebars.has(p.id)) {
      SC.sidebars.set(p.id, {
        title: p.heading, label: p.heading, name: p.id,
        url: `chrome://${p.id}/content/${p.page}`,
        iconUrl: `chrome://${p.id}/content/${p.icon}`,
      });
    }
  }
}

// A tab's address, also for a restored tab not loaded yet, or one of ours being reloaded below:
// both say about:blank for a moment.
const reloading = new WeakMap();       // browser -> its address while it reloads
function tabUrlIn(w, tab) {
  const spec = tab.linkedBrowser.currentURI?.spec ?? "";
  if (spec && spec !== "about:blank") return spec;
  if (reloading.has(tab.linkedBrowser)) return reloading.get(tab.linkedBrowser);
  try { return SessionStore?.getLazyTabValue(tab, "url") || spec; } catch { return spec; }
}

const pageOf = p => p.url || `chrome://${p.id}/content/${p.page}`;

/** One of our pages in a tab: the tab already showing it, else a new one. */
function openOurs(w, url) {
  const have = w.gBrowser.tabs.find(t => tabUrlIn(w, t) === url);
  w.gBrowser.selectedTab = have ?? w.gBrowser.addTab(url, {
    triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
  });
}

// The agent lives as long as the browser: what must outlast this script is kept on it.
const agent = ChromeUtils.importESModule("resource://gre/modules/IfoxAgent.sys.mjs").IfoxAgentFactory();

// The floating window: beside the browser window where the screen has room, else over the page's
// right edge. It stays on top of every window and can be moved, resized and minimized.
const FLOAT_W = 396, FLOAT_H = 720;

function floatPlace(w) {
  const s = w.screen, page = w.gBrowser.selectedBrowser.getBoundingClientRect();
  const left = w.screenX, right = w.screenX + w.outerWidth;
  const end = s.availLeft + s.availWidth;
  let x = right;
  if (end - right < FLOAT_W) x = left - s.availLeft >= FLOAT_W ? left - FLOAT_W : Math.min(right, end) - FLOAT_W - 24;
  const y = Math.max(s.availTop, w.mozInnerScreenY + page.top + 12);
  const h = Math.max(420, Math.min(FLOAT_H, s.availTop + s.availHeight - y - 12));
  return `left=${Math.round(x)},top=${Math.round(y)},outerWidth=${FLOAT_W},outerHeight=${Math.round(h)}`;
}

function openFloat(w, url) {
  const had = agent.ifoxFloat;
  if (had && !had.closed) {
    if (had.windowState === had.STATE_MINIMIZED) had.restore();
    had.focus();
    return;
  }
  const make = (id, iface) => Cc[id].createInstance(Ci[iface]);
  const str = make("@mozilla.org/supports-string;1", "nsISupportsString");
  str.data = url;
  const popup = make("@mozilla.org/hash-property-bag;1", "nsIWritablePropertyBag2");
  popup.setPropertyAsBool("web-extension-popup-window", true);
  // browser.xhtml's arguments, as Firefox's own windows.create passes them for an add-on's popup.
  const list = make("@mozilla.org/array;1", "nsIMutableArray");
  for (const a of [str, popup, null, null, null, null, null, null,
                   Services.scriptSecurityManager.getSystemPrincipal(),
                   make("@mozilla.org/supports-PRBool;1", "nsISupportsPRBool"), null]) list.appendElement(a);
  const f = Services.ww.openWindow(null, "chrome://browser/content/browser.xhtml", "_blank",
    "chrome,alwaysontop,dialog,resizable,minimizable,titlebar,close,suppressinitialfullscreen," + floatPlace(w), list);
  agent.ifoxFloat = f;
  f.addEventListener("DOMContentLoaded", () => {
    const root = f.document.documentElement;
    // Not a browser window to anything that looks for one: the launcher, tabs an add-on lists.
    root.setAttribute("windowtype", "ifox:float");
    root.removeAttribute("persist");             // its place never becomes the browser window's
  }, { once: true });
  f.addEventListener("load", () => f.setTimeout(() => {
    try { SessionStore.maybeDontRestoreTabs(f); } catch {}     // a crash doesn't bring it back
    f.focus();
  }, 0), { once: true });
}

// It goes with the last browser window: it would keep the browser running alone.
const closeFloat = () => { const f = agent.ifoxFloat; if (f && !f.closed) f.close(); };
for (const topic of ["browser-lastwindow-close-granted", "quit-application-granted"]) Services.obs.addObserver(closeFloat, topic);
Services.obs.addObserver(w => {
  if (w !== agent.ifoxFloat && ![...Services.wm.getEnumerator("navigator:browser")].some(x => x !== w && !x.closed)) closeFloat();
}, "domwindowclosed");
// Closed, it is no "recently closed window" to reopen: that would be a plain window, not on top.
const FLOATS = PANELS.map(p => p.float).filter(Boolean);
if (FLOATS.length) Services.obs.addObserver(() => {
  const at = SessionStore.getClosedWindowData().findIndex(c =>
    c.tabs?.some(t => t.entries?.some(e => FLOATS.includes(e.url))));
  if (at >= 0) SessionStore.forgetClosedWindow(at);
}, "sessionstore-closed-objects-changed");

// A registration lasts only while its handle lives: kept on the agent, which lives as long as the browser.
agent.ifoxChrome ??= new Map();
for (const p of PANELS) {
  if (!agent.ifoxChrome.has(p.id)) {
    agent.ifoxChrome.set(p.id, aom.registerChrome(Services.io.newURI(p.folder + "manifest.json"), [["content", p.id, p.folder]]));
  }
  const icon = `chrome://${p.id}/content/${p.icon}`;
  CustomizableUI.createWidget({
    id: `${p.id}-button`,
    type: "button",
    label: p.label,
    tooltiptext: p.tooltip,
    defaultArea: CustomizableUI.AREA_NAVBAR,
    onCreated(node) {
      node.style.listStyleImage = `url("${icon}")`;
    },
    onCommand(e) {
      // ownerGlobal is undefined through this sandbox's wrapper; defaultView works.
      const w = e.target.ownerDocument.defaultView;
      if (p.float && /^https?:/.test(w.gBrowser.selectedBrowser.currentURI?.spec ?? "")) {
        openFloat(w, p.float);
      } else if (p.tab) {
        // Its own tab: the page beside it keeps its full width.
        openOurs(w, pageOf(p));
      } else {
        w.SidebarController.toggle(p.id);
      }
    },
  });
  // Left of the extensions button, where add-on buttons sit, in the order given.
  const ext = CustomizableUI.getPlacementOfWidget("unified-extensions-button");
  const own = CustomizableUI.getPlacementOfWidget(`${p.id}-button`);
  if (ext && own && ext.area === own.area && own.position !== ext.position - 1) {
    CustomizableUI.moveWidgetWithinArea(
      `${p.id}-button`, own.position < ext.position ? ext.position - 1 : ext.position
    );
  }
}
// One welcome page per launch (a profile switch is a launch too): a copy saved with the profile's
// tabs is closed when it comes back, so the launch opens its own fresh one.
const ONCE = /^chrome:\/\/ifox-profiles\/content\/welcome\.html/;
const dropOnce = w => {
  for (const tab of [...w.gBrowser.tabs]) {
    if (ONCE.test(tabUrlIn(w, tab)) && w.gBrowser.tabs.length > 1) w.gBrowser.removeTab(tab, { animate: false });
  }
};
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  addSidebars(w);
  dropOnce(w);
  // A tab page restored from last time loaded before its folder was registered here.
  for (const br of w.gBrowser.browsers) {
    if (PANELS.some(p => p.tab && br.currentURI?.spec.startsWith(`chrome://${p.id}/`))) {
      reloading.set(br, br.currentURI.spec);
      br.reload();
    }
  }
}
Services.obs.addObserver(w => addSidebars(w), "browser-delayed-startup-finished");

// A profile's last tabs come back after the window opens, and the restore selects its own tab:
// a page shown before it ends is left behind. So showing waits for it (at most 10 s). Tabs it
// brings after this script started were not reloaded above, so their addresses read true here.
const restored = Promise.race([
  SessionStore?.promiseAllWindowsRestored,
  new Promise(r => win.setTimeout(r, 10000)),
]).catch(() => {}).then(() => dropOnce(win));
if (SHOW || OPEN) await restored;
const shown = PANELS.find(p => p.id === SHOW);
if (shown?.tab) {
  openOurs(win, pageOf(shown));
} else if (shown) {
  await win.SidebarController.show(SHOW);
}
// The welcome page last, so it is in front; a page asked for (shown) waits in the tab behind it.
if (OPEN) openOurs(win, OPEN);
return PANELS.map(p => CustomizableUI.getPlacementOfWidget(`${p.id}-button`));
