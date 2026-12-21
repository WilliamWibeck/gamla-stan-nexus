"""Readable names and titles for the 1790 mantalslängd households.

The clerks abbreviated almost everything ("Skrädd: And: Norström", "Groshandl:", "Joh:", "Hust:") and
wrote "Do" (dito) for "the same title as above". The OCR pipeline keeps that as written, which is right
for the record but hard to read. normalize() expands the common abbreviations with hand-made lists,
resolves "Do" to the title above, and drops a name repeated in both title and name.

Only expands; it never modernises spelling (Skomakaren stays Skomakaren, not "skomakaren" or "skomakare").
Ambiguous abbreviations (Fr: = Fredric or Fru, single initials like "J:") are left as written, with the
colon turned into a full stop. The verbatim text is always kept alongside.
"""
from __future__ import annotations

import re

# First names (abbreviation without its ":" or ".") -> full form, as the clerks would have written it.
FIRST_NAMES = {
    "joh": "Johan", "and": "Anders", "ands": "Anders", "pet": "Petter", "an": "Anna", "er": "Eric",
    "cath": "Catharina", "ol": "Olof", "jon": "Jonas", "jac": "Jacob", "st": "Stina", "gr": "Greta",
    "sv": "Sven", "gust": "Gustaf", "ulr": "Ulrica", "br": "Brita", "lov": "Lovisa", "abr": "Abraham",
    "soph": "Sophia", "math": "Mathias", "hedv": "Hedvig", "hindr": "Hindric", "dan": "Daniel",
    "gabr": "Gabriel", "ad": "Adolph", "mag": "Magnus", "sam": "Samuel", "ma": "Maria", "jan": "Jan",
    "chr": "Christian", "carl": "Carl", "christ": "Christina", "el": "Elisabeth", "marg": "Margareta",
    "fredr": "Fredric", "hel": "Helena", "jöns": "Jöns", "zach": "Zacharias", "isr": "Israel",
}
# Title words -> full form. Keys are lower-case, without the trailing ":" or ".".
TITLES = {
    "skrädd": "Skräddare", "skräddd": "Skräddare", "skomak": "Skomakare", "groshandl": "Grosshandlare",
    "groshandln": "Grosshandlaren", "handl": "Handlande", "handln": "Handlanden", "kramhandl": "Kramhandlare",
    "kramhandln": "Kramhandlaren", "wacktmäst": "Wacktmästare", "vacktmäst": "Wacktmästare",
    "mäst": "Mästare", "ext": "Extra ordinarie", "kongl": "Kongl.", "kong": "Kongl.", "hust": "Hustru",
    "änk": "Änka", "ank": "Änka", "änkt": "Änka", "uhrmak": "Urmakare", "gesäl": "Gesäll", "gesel": "Gesäll",
    "gesäln": "Gesällen", "secreter": "Secreterare", "com": "Comminister", "coll": "Collega",
    "afsked": "Afskedade", "afsk": "Afskedade", "sjöms": "Sjömans", "kammarskrifn": "Kammarskrifvare",
    "cont": "Contoirist", "magaz": "Magasins", "krono": "Krono", "peruque": "Peruque", "mak": "makare",
    "victualiehandl": "Victualiehandlare", "tracteurs": "Tracteurs", "ibm": "Ibm", "laquaij": "Laquaijen",
    "laqueij": "Laquaijen", "laquagen": "Laquaijen", "skepp": "Skeppare", "hushål": "Hushållerska",
    "linkräm": "Linkrämare", "linkrämn": "Linkrämaren", "linkr": "Linkrämare", "bokbind": "Bokbindare",
    "kryddkräm": "Kryddkrämare", "coopv": "Coopvaerdie", "skeppar": "Skeppare", "fäldtschär": "Fältskär",
}
DITTO = {"do", "d:o", "dito", "ditto", "d.o", "d:", "do."}


def _word(tok: str, table: dict) -> str:
    key = re.sub(r"[:.,;¬]+$", "", tok).lower()
    if key in table:
        return table[key]
    # Leave ambiguous abbreviations as written, but with a full stop: "Fr:" -> "Fr.", "J:" -> "J."
    return re.sub(r":+$", ".", tok.rstrip("¬"))


SURNAME_END = re.compile(r"(man|berg|ström|sten|gren|qvist|lund|blad|bom|ell|ius|in|er|son|ing|ck)$")


def expand_name(name: str | None) -> str | None:
    if not name:
        return None
    toks = name.split()
    out = []
    for i, tok in enumerate(toks):
        key = re.sub(r"[:.,;¬]+$", "", tok).lower()
        if i < len(toks) - 1 and key in TITLES and key not in FIRST_NAMES:
            out.append(TITLES[key].lower() if tok[0].islower() else TITLES[key])   # "hust." -> "hustru"
        elif i < len(toks) - 1:
            out.append(_word(tok, FIRST_NAMES))
        else:
            out.append(tok.rstrip(":.,¬"))
    return " ".join(out)


def expand_title(title: str | None) -> str | None:
    if not title:
        return None
    joined = re.sub(r"\s+", " ", title.replace("¬", ""))
    joined = re.sub(r"(?<=[a-zåäö])(?=[A-ZÅÄÖ])", " ", joined)   # "SjömansHust." -> "Sjömans Hust."
    # "Peruque Mak." / "Peruque Makare" -> one word, as in the roll's own unabbreviated entries
    joined = re.sub(r"\bPeruque\s+Mak\w*[.:]?", "Peruquemakare", joined, flags=re.I)
    joined = re.sub(r"\bGros\s+Handl\w*[.:]?", "Grosshandlare", joined, flags=re.I)
    return " ".join(_word(t, TITLES) for t in joined.split())


def normalize(h: dict, previous_title: str | None) -> dict:
    """Returns {"title", "name", "display", "ditto"} for one household. previous_title: the expanded title
    of the household above it in the roll, used when this one says "Do"."""
    raw_title = (h.get("head_title") or "").strip()
    raw_name = (h.get("head_name") or "").strip()
    ditto = False
    first = raw_title.split()[0].lower() if raw_title else ""
    if first in DITTO:
        raw_title = raw_title.split(None, 1)[1] if len(raw_title.split()) > 1 else ""
        ditto = True
    if raw_name.split() and raw_name.split()[0].lower() in DITTO:
        raw_name = raw_name.split(None, 1)[1] if len(raw_name.split()) > 1 else ""
        ditto = True
    # The household step sometimes puts the name in both fields ("Hust: An: Hindtsberg" | "An: Hindtsberg").
    if raw_name and raw_title.endswith(raw_name):
        raw_title = raw_title[: -len(raw_name)].strip()
    if raw_name and raw_title == raw_name:
        raw_title = ""
    # A lone surname written where the title goes ("Hultman", "Fahlsten"): treat it as the name.
    if raw_title and not raw_name and " " not in raw_title and raw_title[0].isupper() \
            and raw_title.lower().rstrip(":.") not in TITLES and SURNAME_END.search(raw_title.lower()) \
            and not re.search(r"(aren|eren|ören|en)$", raw_title.lower()):
        raw_name, raw_title = raw_title, ""
    title = expand_title(raw_title) or None
    if ditto:
        title = " ".join(x for x in (previous_title, title) if x) or None
    name = expand_name(raw_name)
    display = " ".join(x for x in (title, name) if x) or None
    return {"title": title, "name": name, "display": display, "ditto": ditto}


if __name__ == "__main__":
    tests = [
        ({"head_title": "Skrädd", "head_name": "And: Norström"}, None),
        ({"head_title": "Hust: An: Hindtsberg", "head_name": "An: Hindtsberg"}, None),
        ({"head_title": "Groshandl:", "head_name": "Joh: Pet: Wahlberg"}, None),
        ({"head_title": "Do", "head_name": "Gust: Backman"}, "Skräddare"),
        ({"head_title": "Peruque Mak.", "head_name": "Fr: Söderman"}, None),
        ({"head_title": "Jungfru", "head_name": "Cath: Björckman"}, None),
    ]
    for h, prev in tests:
        print(h, "->", normalize(h, prev)["display"])
