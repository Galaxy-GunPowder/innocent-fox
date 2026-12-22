<div align="center">

<img src="branding/fox-round-256.png" width="132" alt="Innocent Fox">

<h1>Innocent Fox</h1>

<p>Open-source, fully scriptable, anti-detect, anti-tracking, fingerprint perfect Firefox browser. Comes with Adorea, a built-in browser automation AI.</p>

<p>
  <img src="https://img.shields.io/badge/Firefox-158_%7C_159_%7C_160-2f7f99?logo=firefoxbrowser&logoColor=white" alt="Firefox 158, 159 and 160">
  <img src="https://img.shields.io/badge/Windows-10_%7C_11-2f7f99?logo=windows&logoColor=white" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Python-3.10+-2f7f99?logo=python&logoColor=white" alt="Python 3.10 or newer">
  <img src="https://img.shields.io/github/v/release/Galaxy-GunPowder/innocent-fox?color=1d4e74&label=release" alt="Latest release">
  <img src="https://img.shields.io/badge/license-MPL_2.0-1d4e74" alt="MPL 2.0 license">
</p>

<p>
  <a href="#introduction">Introduction</a> &nbsp;·&nbsp; <a href="#test-results">Test results</a> &nbsp;·&nbsp; <a href="#fingerprint-perfect">Fingerprint perfect</a><br>
  <a href="#major-changes">Major changes</a> &nbsp;·&nbsp; <a href="#quick-start">Quick start</a> &nbsp;·&nbsp; <a href="#how-to-use">How to use</a> &nbsp;·&nbsp; <a href="#scripting">Scripting</a><br>
  <a href="#build-it-yourself">Build it yourself</a> &nbsp;·&nbsp; <a href="#adorea-browser-automation-ai">Adorea</a> &nbsp;·&nbsp; <a href="#license">License</a> &nbsp;·&nbsp; <a href="#special-thanks">Special thanks</a>
</p>

<img src="docs/images/demo.gif" width="860" alt="Innocent Fox run by a Python script: it passes CreepJS and three bot checkers, shows no leak behind a proxy, then searches Wikipedia and fills in a form">

<sub>1. Bot checks &nbsp;·&nbsp; 2. Proxy leak test &nbsp;·&nbsp; 3. Search &nbsp;·&nbsp; 4. Fill in a form<br>
Loading waits are shortened.</sub>

</div>

<br>

## Introduction

Innocent Fox is an anti-detect, anti-tracking Firefox you drive from Python or use by hand.

| Area | What it does | |
|---|---|:---:|
| [Identity](#fingerprint-perfect) | Passes as official Firefox 158, 159 or 160 in 9 layers. | 0 differences |
| [Bot checks](#test-results) | Passes the public bot and fingerprint checkers. | 6/6 |
| [Profiles](#how-to-use) | Each keeps its own device, canvas noise, cookies and history. | 13 settings |
| [Scripting](#scripting) | Python drives it through a private channel that pages can't see. | 2 s to start |
| [Proxy](#major-changes) | WebRTC and DNS go through the proxy; pages stop if it drops. | 0 IP leaks |
| [Adorea](#adorea-browser-automation-ai) | Built-in AI that turns one command into browser actions. | |

### Design philosophy

1. Fingerprint perfect: match official Firefox in every layer a site can read.
2. Easy to automate: a few Python calls, sent over a channel the page can't see.
3. No leaks: traffic goes through the proxy, or nothing loads.
4. Proven: the results come from tests you can run yourself.

<br>

## Test results

### Public bot checkers

Run on 21 November 2026 with the built-in default profile (Firefox 160) through a US residential proxy.

| Checker | What it checks | Passed | |
|---|---|:---:|:---:|
| [BotD](https://fingerprintjs.github.io/BotD/main/) by Fingerprint | Bot detectors | 18/18 | ✅ |
| [Device and Browser Info](https://deviceandbrowserinfo.com/are_you_a_bot) | Automation signals | 22/22 | ✅ |
| [BrowserScan](https://www.browserscan.net/bot-detection) | Bot and automation checks | 17/17 | ✅ |
| [Sannysoft](https://bot.sannysoft.com/) | Classic bot checks | 23/24 ¹ | ✅ |
| [CreepJS](https://abrahamjuliot.github.io/creepjs/) | Headless and stealth score | 0% / 0% | ✅ |
| [Pixelscan](https://pixelscan.net/fingerprint-check) | Fingerprint consistency, proxy | Consistent, no proxy seen | ✅ |
| WebRTC leak test, in this repo | Real IP through WebRTC | 6/6 | ✅ |
| Real proxy test, in this repo | Exit IP, WebRTC, DNS, login | 10/11 ² | ⚠️ |

<sub>¹ The one miss is "Chrome object", a Chrome-only check that every Firefox fails.<br>
² DNS servers show Singapore next to a US exit; the proxy provider's entry server does the lookups.</sub>

<br>

## Fingerprint perfect

One build passes as Firefox 158, 159 or 160, with 0 differences from the official release.
A local lab runs official Firefox and Innocent Fox side by side and compares everything a site can read.

| Passes as | Values compared | Differences | Checked |
|---|:---:|:---:|---|
| Firefox 160 | 23,352 | 0 | 2 December 2026, 2 runs |
| Firefox 159 | 23,135 | 0 | 2 December 2026, 2 runs |
| Firefox 158 | 23,034 | 0 | 2 December 2026, 2 runs |

### The 9 layers

Counts are for Firefox 160. Firefox 158 and 159 show 0 differences in the same 9 layers.

| Layer | What a site reads | Values | Differences |
|---|---|:---:|:---:|
| Network | TLS hello (JA3, JA4), HTTP/2 frames, header order | 335 | 0 |
| JavaScript APIs | Every global, property and function signature | 21,968 | 0 |
| CSS | Every property and supported feature | 433 | 0 |
| Navigator and screen | User agent, platform, cores, languages, screen, time zone, permissions | 41 | 0 |
| Math, Intl and fonts | Math results, date and number formats, text widths | 61 | 0 |
| WebGL | WebGL 1 and 2 extensions and limits | 86 | 0 |
| Media | Codecs, audio, DRM, speech voices | 93 | 0 |
| Workers | The same checks inside a web worker | 299 | 0 |
| Bot signals | Webdriver, focus, plugins, automation traces | 36 | 0 |

<sub>Values that change between two runs of official Firefox itself, such as a request's random path, are left out: 1 to 4 per version.<br>
Run it yourself: `python tests/identity/compare.py 158.0.1 --assemble ours --runs 2`.</sub>

<br>

## Major changes

- Identity
  - One build passes as Firefox 158, 159 or 160: see [Fingerprint perfect](#fingerprint-perfect)
  - 15 device values set inside the engine, in pages and workers alike
  - Your real GPU by default, so WebGL pixels match the GPU name pages see
- Proxy
  - Time zone and languages follow the proxy's country
  - WebRTC and DNS go through the proxy: 0 local addresses leak
  - Kill switch: if the proxy drops, pages stop loading
- Scripting
  - Python drives the browser through a private pipe, so pages can't find it
  - Your scripts run in a sandbox the page can't see
  - Mouse, keys and scrolling move like a person's, through the real input path
  - One call types a whole paragraph, key by key, at each profile's own speed, typos optional
  - File uploads skip the file dialog, and the page still sees a normal choice
  - Selectors reach into other sites' frames and into shadow DOM
- Windows
  - A driven window never steals focus from your other programs, yet pages see it as in front
- Adorea
  - The Adorea button on the toolbar opens [Adorea](#adorea-browser-automation-ai), a browser automation AI
  - On a web page it opens as a small window that stays on top, beside the page
  - It comes with the browser: one copy serves every profile, and its data follows you between them
  - It runs only in windows you open by hand; scripted runs never load it

Every change, with how it was made: [full list](docs/build-list.md).

<br>

## Quick start

### Download it

**[Download Innocent Fox with Adorea for Windows](https://github.com/Galaxy-GunPowder/innocent-fox/releases/download/v0.2.11/InnocentFox-Setup-0.2.11.exe)** (108 MB, Windows 10 or 11, 64-bit)

1. Open the file. The browser installs and starts by itself, without Python or an admin prompt.
2. If Windows shows a blue warning, press More info, then Run anyway: the file is not code-signed yet.
3. Updates install by themselves when you close the window. Remove it in Settings, Apps.

### Script it with Python

You need a Windows 10 or 11 PC (64-bit) and Python. The browser itself installs on its own.

1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/). On the installer's first screen, tick "Add python.exe to PATH".
2. Open PowerShell and install Innocent Fox:

   ```
   pip install https://github.com/Galaxy-GunPowder/innocent-fox/releases/download/v0.2.11/innocent_fox-0.2.11-py3-none-any.whl
   ```

3. Save this as `start.py`:

   ```python
   from ifox import Browser

   with Browser() as b:                    # the default profile: a new identity every run
       b.open("https://example.com/")
       b.wait_closed()                     # keeps the window open until you close it
   ```

4. Run it in PowerShell, in the folder where you saved it:

   ```
   python start.py
   ```

The first run downloads the browser (130 MB) and checks it; after that it starts in about 2 seconds.
[Scripting](#scripting) shows what to put in your script.

<br>

## How to use

### Select browser profile: by code or in the browser

By code when a script drives the browser; in the browser when you use it by hand.

#### 1. By code: automating the browser

##### Select a profile

Pass the profile's name to `Browser`.

```python
from ifox import Browser

with Browser("myprofile") as b:             # a saved profile, by name
    b.open("https://example.com/")
    b.wait_closed()
```

##### Create a new profile

```python
from ifox import profile

p = profile.create(
    "myprofile",
    overwrite=False,             # True replaces a profile of the same name
    proxy="https://user:pass@host:port",   # None = this computer's own connection
    timezone="auto",             # the proxy exit's clock, every start; or "America/Chicago"
    langs="auto",                # the exit country's languages, fixed at first start; or ["en-US", "en"]
    version=None,                # None = 158, 159 or 160 at random, then kept; or "158"
    device=None,                 # None = a random real machine, then kept; or "i5-1135g7-laptop"
    cores=None,                  # None = the device's; set only to copy another real machine
    screen=None,                 # None = the device's; e.g. (1920, 1080), device pixels
    dpr=None,                    # None = the device's; e.g. 1.25
    gpu=None,                    # None = the device's; e.g. ("Google Inc. (Intel)", "ANGLE (Intel, ...)")
    touch=0,                     # touch points; 0 = no touch screen
    gpu_mode="real",             # "real" = this computer's GPU; "fake" = claim the device's, with WebGL noise
    seed=None,                   # canvas noise key; None = random once, then kept
    prefs={},                    # extra Firefox prefs, {"name": value}
)
print(p)                         # every setting, what pages see, and session history
```

##### Load, change, delete

```python
p = profile.load("myprofile")    # a saved one
p.update(langs=["en-US", "en"])  # change settings; cookies stay
p.wipe_history()                 # cookies, logins, history gone; settings stay
profile.delete("myprofile")      # the whole folder
print(profile.names())           # every profile; "default" is built in
```

##### Default profile

Built in and always there, no `create` needed. Every use is a new random identity: device, Firefox version and canvas seed.
It uses this computer's GPU, and nothing is kept after it closes.

```python
from ifox import Browser, profile

with Browser() as b: ...                                        # the default profile, this computer's connection
with Browser(proxy="https://user:pass@host:port") as b: ...     # clock and languages follow the proxy
with Browser(version="158", device="i5-1135g7-laptop") as b: ...   # fix any setting for this run
print(profile.default())                                        # what one use of it looks like
```

#### 2. In the browser: by hand, on the Profiles page

Open a window with `ifox-open`, then click the Profile button on the toolbar.

```
ifox-open --name myprofile
```

<img src="docs/images/profiles-page.png" width="720" alt="The Profiles page: saved profiles on the left, the chosen profile's settings on the right">

- Every saved profile is on the left. Click one to see and edit its 13 settings.
- Run this profile reloads the window with it, in the same place, with its own tabs.
- New profile and Delete profile are on the same page. The open profile can't be deleted.

##### Desktop shortcut

Run this once in PowerShell. An Innocent Fox icon appears on the desktop; double-click it to browse.

```
ifox-shortcut
```

- It opens the profile `main`, made on first use. For another one: `ifox-shortcut --name myprofile`.
- With a proxy: `ifox-shortcut --proxy-file C:\proxies\work.txt` (same file layout as `ifox-open`).
- The browser downloads first if it isn't there yet (130 MB), so the first double-click starts at once.

## Scripting

A script is a Python file. Each line does one thing a person would do: open a page, click, type, read.
Every example here runs as it is: save it as a `.py` file and run `python yourfile.py`.

### Your first script

Search Wikipedia and print the start of the article.

```python
"""Search Wikipedia and print the first paragraph of the article."""
from ifox import Browser

with Browser() as b:                                   # start the browser (a new identity each run)
    tab = b.open("https://en.wikipedia.org/")          # open a tab at this address

    tab.type("input[name=search]", "Red fox")          # click the search box and type, like a person
    tab.press("Enter")                                 # press the Enter key

    tab.wait("#firstHeading")                          # wait until the article title is on the page
    print(tab.text("#firstHeading"))                   # the title's text
    print(tab.text("#mw-content-text p:not(.mw-empty-elt)"))   # the first paragraph's text
```

It prints:

```
Red fox
The red fox (Vulpes vulpes) is the largest of the true foxes, ...
```

### Point at things on a page

Every call that touches the page takes a selector: words that say which thing on the page you mean.

| Selector | Means | Example |
|---|---|---|
| `#name` | the thing with this id | `tab.text("#firstHeading")` |
| `tag[attr=value]` | a tag with this attribute | `tab.type("input[name=search]", "Red fox")` |
| `text=Words` | the thing that shows these words | `tab.click("text=Submit order")` |
| `a >> b` | b inside a: a frame or a shadow root | `tab.click("iframe#pay >> text=Pay")` |

To find an id or name: right-click the thing in Firefox, choose Inspect, and read its line.

### Waiting

Pages load in pieces. `tab.wait(sel)` pauses until the thing is on the page, up to 10 seconds, then raises an error.
After a click that changes the page, wait for something only the next page has. Text you just typed also counts as on the page.

### Fill in a form

```python
"""Fill in a web form and send it. httpbin.org is a public test site that shows what it received."""
import json
from ifox import Browser

with Browser() as b:
    tab = b.open("https://httpbin.org/forms/post")

    tab.type("input[name=custname]", "Alex Doe")             # a text box
    tab.type("input[name=custtel]", "555-0100")
    tab.type("input[name=custemail]", "alex@example.com")
    tab.click("input[value=medium]")                          # a round option button: Medium
    tab.click("input[value=cheese]")                          # a tick box: Cheese
    tab.type("textarea[name=comments]", "Ring the bell twice.")
    tab.click("text=Submit order")                            # the button, found by its words

    tab.wait("text=Raw Data")              # wait for something only the next page has
    tab.click("text=Raw Data")             # Firefox shows the reply in its JSON viewer; this tab is plain text
    sent = json.loads(tab.text("pre"))
    print(sent["form"])                    # just the form part
```

It prints what the site received:

```
{'comments': 'Ring the bell twice.', 'custemail': 'alex@example.com', 'custname': 'Alex Doe', 'custtel': '555-0100', 'delivery': '', 'size': 'medium', 'topping': 'cheese'}
```

### Save data from a page

```python
"""Save the top 10 Hacker News stories to a spreadsheet file (CSV)."""
import csv
from ifox import Browser

with Browser() as b:
    tab = b.open("https://news.ycombinator.com/")
    tab.wait(".titleline")

    # Read many things at once with JavaScript. It runs out of the page's sight.
    stories = tab.js("""
        return [...document.querySelectorAll(".titleline > a")]
            .slice(0, 10)
            .map(a => [a.textContent, a.href]);
    """)

with open("stories.csv", "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([["title", "link"], *stories])
print(f"saved {len(stories)} stories to stories.csv")
```

`stories.csv` opens in Excel: one row per story, with its title and link.

### Stay signed in

A saved profile keeps cookies, so you sign in by hand once and every later run is signed in.

```python
"""Sign in to a site by hand once. Every later run starts already signed in."""
from ifox import Browser, profile

p = profile.get("github")                        # first run makes a saved profile, later runs load it

with Browser(p) as b:
    tab = b.open("https://github.com/login")
    if tab.exists("text=Sign in to GitHub"):     # the sign-in page: not signed in yet
        print("Sign in in the browser window, then close the window.")
        b.wait_closed()                           # cookies are saved when the window closes
    else:
        print("Already signed in.")               # the saved cookies did it
```

### Typing like a person

One call types a whole sentence or paragraph with real key presses. No JavaScript writes into the field, so the page sees a person typing.
Each saved profile has its own typing speed, between 30 and 85 words a minute, and keeps it every run. Words, commas and full stops get their own pauses.

```python
tab.type("textarea", "Hello.\nThis is a second line.")   # \n presses Enter
tab.type("input[name=q]", "new words", clear=True)        # empty the field first
tab.type(None, "more")                                     # type where the cursor already is
tab.type("#bio", text, speed=40)                           # 40 words a minute, this call only
tab.type("#bio", text, speed="instant")                    # no pauses, for long text
tab.type("#bio", text, mistakes=0.03)                      # 3% typos, each fixed with Backspace
tab.type("#bio", text, paste=True)                         # Control+V; your clipboard's text comes back after
```

### Every call

| Call | Does |
|---|---|
| `b.open(url)` | opens a tab at the address; gives back the tab |
| `tab.goto(url)`, `tab.back()`, `tab.reload()` | moves the tab like the address bar and buttons |
| `tab.click(sel)` | moves the mouse there like a hand, then clicks |
| `tab.type(sel, text)` | clicks the field, then types the text key by key; `speed=`, `mistakes=`, `paste=` |
| `tab.press("Enter")` | presses a key or keys together, such as `"Control+a"` |
| `tab.fill(sel, value)` | clicks in, clears, types; picks the matching suggestion when the field shows some; half a value works, "Hue" picks "Huế" |
| `tab.choose(sel, value)` | picks a value in a dropdown, native or custom; `"United States\|USA"` gives other words for it |
| `tab.value(sel)` | what a field holds now, as a person reads it |
| `tab.turn(acts)` | a whole list of actions in one call, run by the browser one after another |
| `tab.hover(sel)` | moves the mouse over it without clicking |
| `tab.upload(sel, "C:\cv.pdf")` | chooses a file for a file button, as a person picks one |
| `tab.wait(sel)` | waits until it is on the page |
| `tab.exists(sel)` | True or False, right away |
| `tab.text(sel)` | its words |
| `tab.title`, `tab.url` | the page title and address |
| `tab.js("return ...")` | runs JavaScript out of the page's sight, gives back the result |
| `tab.frame(sel)` | the same calls inside a frame |
| `tab.shot("page.png")` | saves a picture of the page |
| `tab.check()` | what the page sees about this browser, next to the profile |
| `b.wait_closed()` | keeps the script open until you close the window |

Every setting and call in detail: [docs/scripting.md](docs/scripting.md).

<br>

<br>

## Build it yourself

Only needed to change the browser itself. It takes about 90 minutes, in `D:\ifox`:

```
python scripts/fetch_source.py          # Firefox 160.0.1 source into D:\ifox\src
python scripts/patchtool.py apply       # patches/*.patch, in order
python scripts/build.py                 # build the browser
python scripts/build.py package         # make the release zip
```

<br>

## Adorea: browser automation AI

Adorea is a browser AI that fills job applications from your résumé and profile. Tested on 20 live job posts on Greenhouse, Lever and Ashby.

<a href="https://adorea.lientertainment.site/#autofill"><img src="docs/images/adorea-any-form.gif" width="860" alt="Browser AI for any form: a long form, a card-by-card form and a form inside an iframe fill side by side"></a>

<sub>One click, three forms, 31 answers. You press Submit. Separate runs shown side by side; real AI, made-up companies and applicant. [Watch it in full size (23 s)](https://adorea.lientertainment.site/static/adorea/any-form.mp4)</sub>

<a href="https://adorea.lientertainment.site/#letters"><img src="docs/images/adorea-letter.gif" width="860" alt="Adorea writes a cover letter from a job post and a résumé"></a>

<sub>Adorea writes a cover letter from your résumé and the job post. [Watch it in full size (6 s)](https://adorea.lientertainment.site/static/adorea/letter-generation.mp4)</sub>

| Feature | What it does | Number |
| --- | --- | --- |
| Autofill | Fills text boxes, dropdowns, uploads and written answers from your résumé and profile. | **31**<br>answers filled in the demo |
| Cover letters | Paste a job post, pick a résumé, edit the letter or email. | **13 s**<br>to write the demo's letter |
| Vs. by hand | Internal test, 38-field job application form (Dec 2026) | **100%**<br>faster than by hand¹ |
| Vs. Claude Opus 5 | Internal test, complex forms with custom dropdowns (Sep 2026) | **300%** faster<br>**80%** cheaper² |

<sub>¹ Internal test, Dec 2026: 38-field job application form, by hand vs. Adorea Instant typing (rounded down). ² Internal test, Sep 2026: complex forms with custom dropdowns vs. Claude Opus 5 (high); 300% and 80% rounded down from measured results.</sub>

- Click the <img src="ifox/ui/adorea/a.png" width="16" alt="Adorea"> Adorea button on the toolbar of a window you opened by hand. On a job page it opens beside the page.
- Sign in at [adorea.lientertainment.site](https://adorea.lientertainment.site/). Adorea is closed source, apart from the browser.

<br>

## License

<div align="center">

MPL 2.0 &nbsp;·&nbsp; Not made or endorsed by Mozilla &nbsp;·&nbsp; <a href="NOTICE.md">Notice</a>

<sub>Use it only on sites and accounts where you're allowed to.</sub>

</div>

<br>

## Special thanks

- My $50 and 50 hours of my life.
- Claude Opus 5.5 (High), for its reasonable price and coding that keeps getting better, alongside Jensen Huang's great GPUs and the electricity company that made this happen.
- The Mozilla team, for the bad business strategy of open-sourcing 28 years of work, ever since Netscape released its code on 31 March 1998.
- Everyone who pushed back on Google's Web Environment Integrity, so the web still lets unsigned browsers in, for the past 10 years and the next 0 to 12 months at best.
- And thank you for reading this. Don't forget to give me a thumbs up and spread the word. Here come the ads: feeling lonely? Try the AI companion at [Stagian.site](https://stagian.site). Need to block bots like this one? Try [Li-edge](https://lientertainment.site/li-edge), a TLS edge and firewall that spots them by their JA3 and JA4 fingerprints.
