// Adds toolbar buttons that open panels in the browser's own sidebar.
// Run by ifox/sidebar.py through the agent's "chrome" command, in the parent
// process (win = a browser window, args = [panels, id to show now or ""]).
// Each panel: {id, label (button), heading (sidebar), tooltip, folder (file URL ending in /), page, icon,
// tab (true: the page opens in its own tab, not the sidebar), bare (true: the page draws its own header)}.
// Its folder is registered as chrome://<id>/content/ for this run only: websites
// can't load or see it, and nothing is written to the profile but the buttons' place.
// Innocent Fox ships one panel, Profiles; add-on packs bring their own.
const ChromeUtils = win.ChromeUtils;
const Cc = Components.classes, Ci = Components.interfaces;
const [PANELS, SHOW] = args;
const { CustomizableUI } = ChromeUtils.importESModule(
  "moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs"
);
const aom = Cc["@mozilla.org/addons/addon-manager-startup;1"].getService(Ci.amIAddonManagerStartup);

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

// A registration lasts only while its handle lives: kept on the agent, which lives as long as the browser.
const agent = ChromeUtils.importESModule("resource://gre/modules/IfoxAgent.sys.mjs").IfoxAgentFactory();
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
      if (p.tab) {
        // Its own tab: the page beside it keeps its full width.
        w.switchToTabHavingURI(`chrome://${p.id}/content/${p.page}`, true, {
          triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
        });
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
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  addSidebars(w);
  // A tab page restored from last time loaded before its folder was registered here.
  for (const br of w.gBrowser.browsers) {
    if (PANELS.some(p => p.tab && br.currentURI?.spec.startsWith(`chrome://${p.id}/`))) {
      br.reload();
    }
  }
}
Services.obs.addObserver(w => addSidebars(w), "browser-delayed-startup-finished");

const shown = PANELS.find(p => p.id === SHOW);
if (shown?.tab) {
  win.switchToTabHavingURI(`chrome://${shown.id}/content/${shown.page}`, true, {
    triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
  });
} else if (shown) {
  await win.SidebarController.show(SHOW);
}
return PANELS.map(p => CustomizableUI.getPlacementOfWidget(`${p.id}-button`));
