# Scripting Innocent Fox

Start with the examples in the README: [Scripting](../README.md#scripting). This page lists every setting.

Python drives the browser over a private pipe. Pages can't see it.

## Start

The first `Browser()` downloads the built browser (130 MB) once into `%LOCALAPPDATA%\InnocentFox`.
`ifox-install` does the same ahead of time. `IFOX_HOME` moves that folder.

```python
from ifox import Browser, LoadError

PROXY = "https://user:pass@us.decodo.com:10001"   # or socks5h://..., http://..., host:port:user:pass

with Browser("alice", proxy=PROXY) as b:          # "alice": saved profile, same device every run
    tab = b.open("https://example.com/login")
    tab.type("#email", "a@example.com")           # human-like typing
    tab.click("text=Sign in")                      # human-like mouse path, real click
    tab.wait("#dashboard")
    print(tab.title, tab.url)
```

`Browser()` with no name uses the built-in `default` profile, covered below.

## Profiles

A profile is a folder of cookies and logins, plus `ifox-profile.json` with its settings.
Full tour of every setting and call: [examples/profiles.py](../examples/profiles.py).

```python
from ifox import Browser, profile

p = profile.create("myprofile", proxy=PROXY, device="i5-1135g7-laptop")   # saved
p.update(langs=["pt-BR", "pt", "en"])        # change saved settings; cookies stay
p.wipe_history()                             # cookies, logins, history, cache gone; settings stay
profile.delete("myprofile")                      # the whole folder

with Browser("myprofile") as b: ...              # a saved profile
with Browser("myprofile", timezone="Asia/Tokyo") as b: ...   # other settings for this run only
with Browser(proxy=PROXY) as b: ...          # the built-in default: random every run, nothing saved
with Browser(proxy=PROXY, device="i7-12700-gtx1660") as b: ...   # the default with one setting fixed
```

The `default` profile is always there and needs no `create`. Every use gets a new random device, screen, scale, canvas seed and Firefox version. It uses this computer's real GPU, and its folder is deleted on close. `Browser()`, `Browser("default")` and `profile.load("default")` all give it; `wipe_history`, `delete` and `create` refuse it.

| Setting | Default | Does |
|---|---|---|
| `proxy` | none | IP and country; also `--proxy-file` style files via `ifox.desktop.proxy_from_file` |
| `timezone` | `"auto"` | the exit's clock, every start (no proxy: this computer's); or `"America/Chicago"` |
| `langs` | `"auto"` | the exit country's languages, fixed at first start; or `["en-US", "en"]` |
| `device` | random | one real machine from `profile.DEVICES`: cores, screen, scale, GPU together |
| `cores`, `screen`, `dpr`, `gpu` | the device's | override one value; only copy another real machine |
| `touch` | 0 | touch points |
| `gpu_mode` | `"real"` | this computer's GPU, which WebGL pixels always come from; `"fake"` = claim the device's GPU, with WebGL noise |
| `seed` | random, kept | canvas noise key |
| `version` | random, kept | Firefox version websites see: `"160"`, `"159"` or `"158"` (`profile.VERSIONS`) |
| `prefs` | `{}` | extra Firefox prefs |

Also: `profile.load(name)`, `profile.get(name)` (load or create), `profile.names()`, `profile.exists(name)`.
Every call returns the profile; `print(p)` shows its full detail (settings, what pages see, history size),
`p.details()` gives the same as a dict. `delete` returns what it deleted.
With history it also shows sessions, countries and proxies used, sites visited and sites with cookies.
Full lists: `p.sessions()` (every run: proxy, exit ip, country, city, clock), `p.visits()`, `p.sites()`, `p.cookie_sites()`.
`wipe_history()` empties all of these and keeps every setting, device and seed included.
The proxy login is never shown. Wipe and delete refuse while the profile is open.
The proxy login is stored in plain text in `ifox-profile.json`; the browser never reads that file.
Folders: `D:\ifox\profiles` on the build machine, else `%LOCALAPPDATA%\InnocentFox\profiles`.

## Closing

The browser ends with your script, however it ends: finished, error, Ctrl+C, window closed, killed.
`with` (or `b.close()`) quits it cleanly so cookies are saved first.

## What you can call

| Call | Does |
|---|---|
| `b.open(url)` | page in a new tab (first call reuses the blank start tab) |
| `tab.goto(url)`, `back()`, `reload()` | navigate; `LoadError` if the page fails (host not found, refused) |
| `tab.find(sel)`, `wait(sel)`, `exists(sel)`, `text(sel)` | elements (`text` is the whole text); `wait` raises after `timeout` seconds if it never appears |
| `tab.click(sel)`, `hover(sel)`, `type(sel, text)`, `press("Control+a")` | input like a person, through the OS input path |
| `tab.upload(sel, paths)` | picks files for a file input, or the button that opens one; the file dialog answers at once and the page sees a normal choice |
| `tab.fill(sel, value, speed=None, suggest=True)` | clicks in, clears, types at the profile's speed. When suggestions show as it types (an address, a city, a school), takes the row that matches and checks it stuck. Half a value works and accents don't matter: "Hue" picks "Huế, Vietnam"; of rows that match equally, the site's top one; a date field gets its digits in the order it paints them. Gives back `matched`, `value_after`, `picked`, `options`, `note` |
| `tab.choose(sel, value)` | a native `<select>` by keyboard; a custom dropdown by opening it, typing a filter when the list is long, and clicking the row. Other words for the same answer after a `\|`. Same answer as `fill` |
| `tab.value(sel)` | the value as a person reads it: a select's option text, a radio group's label, a custom dropdown's choice |
| `tab.turn(acts, keep_going=False)` | many actions in one call: `[{"verb": "fill", "sel": "#city", "value": "Hue"}, {"verb": "click", "sel": "#next"}]`. The browser runs them one after another with no round trip between; a failed one stops the rest. Gives back `done` and one result per action |
| `tab.frame("iframe#pay")` | the same calls inside an iframe, cross-site too |
| `tab.js("return document.title")` | run JS in a private sandbox the page can't see |
| `tab.check()` | what the page sees next to the profile, value by value; `.ok` is False on any difference |
| `tab.seen()` | what the page sees, as a dict (clock, langs, cores, screen, dpr, touch, gpu, user agent) |
| `tab.shot("page.png")` | screenshot |
| `b.set_prefs(**{"ifox.timezone": "America/Chicago"})` | change a fingerprint value live |
| `b.wait_closed()` | block until a person closes the window |

Selectors: CSS, `text=Sign in`, `text="exact"`, and `a >> b` to step into shadow roots and frames.

## Several at once

Each `Browser` is its own process, profile, fingerprint and proxy:

```python
a = Browser("myprofile", proxy="https://user-NAME-country-us:pass@gate.decodo.com:10301")
b = Browser("shop2", proxy="https://user-NAME-country-br:pass@gate.decodo.com:10302")   # Brazil: pt-BR, São Paulo clock
```

## By hand

`ifox-open --name main --proxy-file decodo_proxy.txt` opens profile `main` for a person to use,
clock set to the exit's timezone. `ifox-shortcut` (same options) puts an icon on the desktop that runs it.

## From an add-on

The same actions are open to add-ons as `browser.ifox.act(tabId, verb, args)`: one call per action,
or `"turn"` with a list. Elements are named by `sel`, or by a `ref` the add-on's content script
resolves itself:

```js
// content script: the add-on's own names, in its own world; the page never sees them
const refs = new Map();
globalThis.__ifoxResolve = ref => refs.get(ref) ?? null;

// background
await browser.ifox.act(tabId, "fill", { ref: "city", value: "Hue", frameId });
```

Two more calls cover what Firefox keeps from add-ons:

- `browser.ifox.store(op, area, arg)`: the add-on's data outside the profile, the same in every
  profile. `local` lasts on disk, `session` lives in memory until Innocent Fox closes. Windows
  opened by hand only; elsewhere it rejects and the add-on keeps its own storage.
- `browser.ifox.headers(id, url, headers)`: headers on requests the add-on starts itself, such as
  its own WebSocket. Firefox keeps those requests out of every add-on's request rules. Without
  `headers` the slot is removed.

Only add-ons Innocent Fox trusts as privileged get `browser.ifox`, because the actions are real input
and can upload files. Innocent Fox checks add-on signatures against two roots: Mozilla's, so every
add-on from addons.mozilla.org installs as in Firefox, and ours, for add-ons stamped with
`scripts/sign_addon.py`. Unsigned add-ons are refused, as in Firefox.
