"""Each profile's own typist: speed and rhythm, the same every run.

How a person moves the mouse and types (paths, timings, typos) is in ifox/act/act.sys.mjs,
run inside the browser; this file only picks the person, from the profile's seed.
"""
import random


def clip(v, lo, hi):
    return max(lo, min(hi, v))


class Typist:
    """One person's typing: speed and rhythm. A key (a profile's seed) gives the same person every
    run; no key gives a new one."""

    def __init__(self, key=None):
        r = random.Random(None if key is None else f"typist:{key}")
        self.wpm = round(clip(r.gauss(52, 11), 30, 85))     # words a minute, a word being 5 letters
        self.hold = clip(r.gauss(0.085, 0.012), 0.06, 0.12)   # how long a key stays down
        self.roll = r.uniform(0.6, 0.85)                      # common pairs, this much quicker
        self.pause = r.uniform(0.01, 0.04)                    # chance of a short think before a word

    def __repr__(self):
        return f"<Typist {self.wpm} wpm>"

    def spec(self):
        """What the browser's typing action needs to type as this person."""
        return {"wpm": self.wpm, "hold": self.hold, "roll": self.roll, "pause": self.pause}
