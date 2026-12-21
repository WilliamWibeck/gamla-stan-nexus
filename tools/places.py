"""Places: the register of historical Stockholm places (tools/places_register.json) and matching
place mentions in record text to it.

    from places import Register
    reg = Register.load()
    for m in reg.find(text):   # each mention: place id, where in the text, house number, role
        ...

Matching works in folded spelling (tools/build_obsidian_vault.py spelling_key: w/v, c/k, doubled
letters, accents …) with spaces and hyphens ignored, so "Stora Ny-gatan", "Stora Nygatan" and
"Stora Nygatans" all match Stora Nygatan. A name must start at a word boundary and may carry a
short inflection ending ("Stortorgets", "Norrbron"). Longer names win where names overlap
("Lilla Nygatan" over "Nygatan").

Each mention gets a role from the words before it in its clause:
  event      where something happened: stolen, lost, found, broken into, a fire ("bortstulen
             uti Köpmangatan", "tappat på Norrbro")
  reply      where to report, claim or ask: "närmare underrättelse uti Boden …", "anmäles hos
             Police-Kammaren", "återställes emot vedergällning …"
  mentioned  anything else (a residence, a shop, where goods are sold)
Some places are reply addresses by nature (the paper's own shop, the police chamber when
something is to be reported); the register marks them with "default_role".
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from build_obsidian_vault import spelling_key

REGISTER = Path(__file__).resolve().parent / "places_register.json"

# Word stems (folded spelling) that show the place is where something happened.
EVENT_CUES = ["stulen", "stulit", "stulna", "bortstul", "borttag", "tapad", "tapat", "tapade", "bortapa",
              "forlor", "bortkom", "funen", "funit", "funet", "upfun", "uphit", "hitad", "hitat",
              "inbrot", "inbrut", "upbrut", "upbrit", "brand$", "bran$", "eldsvad", "afbran", "forkom", "bortsnap", "mord", "slagsmal",
              "ofverfal", "ranad", "ranat"]
# Word stems that show the place is where to report, claim, ask or reply.
REPLY_CUES = ["underatel", "upgif", "uplisn", "besked", "anmal", "angif", "aterstal", "aterlem", "inlem",
              "lemnas", "lemnes", "aflem", "afhemt", "inlam", "aflam", "lamne", "lamna", "igenlos", "tilkan", "adres", "tilsand", "insand", "erhal", "vedergal",
              "hitelo", "belon", "efterfragas", "efterfrages"]


def _cue(word: str, cues: list[str]) -> bool:
    """A cue ending in "$" must match the whole word; others match as a stem."""
    return any(word == c[:-1] if c.endswith("$") else word.startswith(c) for c in cues)


# Clause boundaries: the role cue must be in the same clause as the place.
CLAUSE = re.compile(r"[.;:!?]|\b(?:och|samt|men)\b", re.I)
HOUSE_NO = re.compile(r"\b(?:N:?o|N\.?o|Nummer|N:r|Nr)\.?\s*(\d{1,4})\b", re.I)
MAX_ENDING = 3  # letters an inflected name may add ("ens", "ets")


@dataclass
class Mention:
    place: str          # place id
    start: int          # character span in the text
    end: int
    house_no: int | None
    role: str           # event | reply | mentioned
    cue: str | None     # the word that decided the role


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """Folded text without spaces, and for each of its characters the index in the original text.
    Word starts are kept in a set by the caller via the returned boundaries."""
    out, pos = [], []
    for m in re.finditer(r"[^\W\d_]+", text):
        f = spelling_key(m.group())
        if not f:
            continue
        # spelling_key may change length (doubled letters, "ph"): spread the word's positions.
        for i, ch in enumerate(f.replace(" ", "")):
            out.append(ch)
            pos.append(m.start() + min(i, len(m.group()) - 1))
    return "".join(out), pos


def _word_starts(text: str, folded: str, pos: list[int]) -> set[int]:
    starts = {m.start() for m in re.finditer(r"[^\W\d_]+", text)}
    return {i for i, p in enumerate(pos) if p in starts and (i == 0 or pos[i - 1] != p)}


class Register:
    def __init__(self, places: list[dict]):
        self.places = {p["id"]: p for p in places}
        names = []  # (folded compact name, place id)
        for p in places:
            for n in [p["name"], *p.get("aliases", [])]:
                key = spelling_key(n).replace(" ", "")
                if len(key) >= 4:
                    names.append((key, p["id"]))
        # Longest first, so "lillanigatan" is tried before "nigatan".
        self.names = sorted(set(names), key=lambda t: -len(t[0]))
        # Places too often misread for aliases ("Boden där deßa Blad utgifwas"): regular
        # expressions on the original text, tried first.
        self.patterns = [(re.compile(pat, re.I), p["id"]) for p in places for pat in p.get("patterns", [])]

    @classmethod
    def load(cls, path: Path = REGISTER) -> "Register":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def find(self, text: str) -> list[Mention]:
        """Every place mention in the text, in order, longest names winning overlaps."""
        if not text:
            return []
        folded, pos = _fold_with_map(text)
        starts = _word_starts(text, folded, pos)
        taken = [False] * len(folded)
        hits = []
        for rx, pid in self.patterns:
            for m in rx.finditer(text):
                idx = [i for i, p in enumerate(pos) if m.start() <= p < m.end()]
                if idx and not any(taken[i] for i in idx):
                    for i in idx:
                        taken[i] = True
                    hits.append((idx[0], idx[-1] + 1, pid))
        for key, pid in self.names:
            i = folded.find(key)
            while i >= 0:
                end = i + len(key)
                if i in starts and not any(taken[i:end]):
                    # The word must end within a short inflection ending.
                    j = end
                    # Short names take no ending ("Söder" must not match "Söderman").
                    ending = MAX_ENDING if len(key) > 5 else 0
                    while j < len(folded) and j not in starts and j - end <= ending:
                        j += 1
                    if j == len(folded) or j in starts:
                        for k in range(i, j):
                            taken[k] = True
                        hits.append((i, j, pid))
                i = folded.find(key, i + 1)
        out = []
        for i, j, pid in sorted(hits):
            start, end = pos[i], pos[j - 1] + 1
            # Stretch to the end of the original word.
            while end < len(text) and (text[end].isalpha()):
                end += 1
            out.append(self._mention(text, pid, start, end))
        return out

    def _mention(self, text: str, pid: str, start: int, end: int) -> Mention:
        # The clause before the place: back to the last clause boundary.
        before = text[max(0, start - 160):start]
        cut = [m.end() for m in CLAUSE.finditer(before)]
        clause = before[cut[-1]:] if cut else before
        role, cue = "mentioned", None
        words = [spelling_key(w) for w in re.findall(r"[^\W\d_]+", clause)]
        # The cue nearest the place decides.
        for w in reversed(words):
            if _cue(w, REPLY_CUES):
                role, cue = "reply", w
                break
            if _cue(w, EVENT_CUES):
                role, cue = "event", w
                break
        if role == "mentioned":
            # Reply words right after the place in the same clause ("… wid Lilla Nygatan emot
            # wedergällning", "… Huset N:o 12, der närmare underrättelse gifwes").
            after = text[end:end + 80]
            cut = CLAUSE.search(after)
            for w in re.findall(r"[^\W\d_]+", after[:cut.start()] if cut else after):
                w = spelling_key(w)
                if _cue(w, REPLY_CUES):
                    role, cue = "reply", w
                    break
        default = self.places[pid].get("default_role")
        if role == "mentioned" and default:
            role = default
        # A house number just before or after the name ("Huset N:o 134 wid Lilla Nygatan").
        near = text[max(0, start - 40):start] + " " + text[end:end + 25]
        m = HOUSE_NO.search(near)
        return Mention(pid, start, end, int(m.group(1)) if m else None, role, cue)
