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

Each mention gets a role from the nearest cue word on either side of it, in the same sentence:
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
              "ofverfal", "ranad", "ranat",
              # past tense and common OCR misreadings: bortstals, bortsials, bortsulit, bortrappad
              "bortstal", "bortsial", "bortsul", "bortskul", "bortilal", "bortslal", "bortrap", "stals$", "stal$",
              "forlorde", "forlarad", "tapades", "upbitat", "uphitig"]
# Word stems that show the place is where to report, claim, ask or reply.
REPLY_CUES = ["underatel", "upgif", "uplisn", "besked", "anmal", "angif", "aterstal", "aterlem", "inlem",
              "lemnas", "lemnes", "aflem", "afhemt", "inlam", "aflam", "lamne", "lamna", "igenlos", "tilkan", "adres", "tilsand", "insand", "erhal", "vedergal",
              "hitelo", "belon", "efterfragas", "efterfrages"]


def _cue(word: str, cues: list[str]) -> bool:
    """A cue ending in "$" must match the whole word; others match as a stem."""
    return any(word == c[:-1] if c.endswith("$") else word.startswith(c) for c in cues)


# Sentence ends: the role cue must be in the same sentence as the place. A period after an
# abbreviation or a number ("kl.", "d.", "Hr.", "N:o 5.") and a colon inside a word ("N:o",
# "R:dal") are not sentence ends.
SENTENCE_END = re.compile(r"[.;:!?]")
ABBREVIATIONS = {"kl", "d", "hr", "st", "fr", "m", "fl", "n", "no", "sal", "dito", "ibm", "nb", "ca",
                 "eftermidd", "förmidd", "efterm", "form", "s", "t", "p", "e", "o", "r", "dal", "rdr", "sk", "skil"}
PREPOSITIONS = {spelling_key(w) for w in "wid vid på uti i til till ifrån från åt utur".split()}
CUE_WINDOW = 25  # words on each side of a place that may decide its role
# Words just before a place that make it a landmark: "midt emot Bredgränd", "i hörnet af
# Bredgränd", "snedt emot Sockerbruket". The thing itself is elsewhere (on the street named next
# to it), so a landmark ranks below the other places in the notice.
LANDMARK_WORDS = {spelling_key(w) for w in """
    emot emoth midtemot midtemoth mitemot midt mitt midtför midtöfwer snedt bredewid bredvid
    bredwid nära näst nästom hörnet hörne hörn bakom jämte jemte invid ofvanför öfwer""".split()}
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
    landmark: bool = False  # named only to say where something else is ("midt emot X")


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
        spans = []
        for i, j, pid in sorted(hits):
            start, end = pos[i], pos[j - 1] + 1
            # Stretch to the end of the original word.
            while end < len(text) and (text[end].isalpha()):
                end += 1
            spans.append((start, end, pid))
        words = _words(text, spans)
        return [self._mention(text, words, pid, start, end) for start, end, pid in spans]

    def _mention(self, text: str, words: list[tuple[int, int, str]], pid: str, start: int, end: int) -> Mention:
        """Role from the nearest cue word on either side of the place, within its sentence.
        words: (start, end, folded word) of every word in the text that is not part of a place
        name (so "brända" in Brända Tomten is not read as a fire), with sentence ends as "."."""
        before = [w for w in words if w[1] <= start]
        after = [w for w in words if w[0] >= end]
        before = _until_sentence_end(reversed(before))
        after = _until_sentence_end(after)
        role, cue = "mentioned", None
        # Nearest cue wins; at the same distance a word before the place wins.
        for d in range(CUE_WINDOW):
            for side in (before, after):
                if d < len(side):
                    w = side[d]
                    if _cue(w, REPLY_CUES):
                        role, cue = "reply", w
                    elif _cue(w, EVENT_CUES):
                        role, cue = "event", w
                if cue:
                    break
            if cue:
                break
        # Places that are reply addresses by nature (the paper's shop, the police chamber) keep
        # that role even next to an event word ("bortstulen … anmäles hos Police-Kammaren").
        default = self.places[pid].get("default_role")
        if default:
            role = default
        landmark = False
        for w in before[:3]:
            if w in PREPOSITIONS:  # "midt emot Bredgränd wid Österlånggatan": the street is not one
                break
            if w in LANDMARK_WORDS or w.endswith(("emot", "emoth")):  # also misreads: "midremot"
                landmark = True
                break
        # A house number just before or after the name ("Huset N:o 134 wid Lilla Nygatan").
        near = text[max(0, start - 40):start] + " " + text[end:end + 25]
        m = HOUSE_NO.search(near)
        return Mention(pid, start, end, int(m.group(1)) if m else None, role, cue, landmark)


def _words(text: str, spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Folded words outside place names, with "." marking a sentence end."""
    out = []
    tokens = re.finditer(r"[^\W\d_]+|\d+|[.;:!?]", text)
    prev = None
    for t in tokens:
        tok = t.group()
        if any(a <= t.start() < b for a, b, _ in spans):
            prev = None
            continue
        if SENTENCE_END.fullmatch(tok):
            nxt = text[t.end():t.end() + 1]
            inside_word = tok == ":" and nxt.isalpha()  # N:o, R:dal
            abbrev = prev is not None and (prev.isdigit() or spelling_key(prev) in ABBREVIATIONS
                                           or (len(prev) <= 2 and prev[:1].isupper()))
            if not inside_word and not abbrev:
                out.append((t.start(), t.end(), "."))
            prev = None
            continue
        prev = tok
        if not tok.isdigit():
            out.append((t.start(), t.end(), spelling_key(tok)))
    return out


def _until_sentence_end(words) -> list[str]:
    out = []
    for w in words:
        if w[2] == ".":
            break
        out.append(w[2])
    return out
