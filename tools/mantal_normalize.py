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
    joined = re.sub(r"\bCom[:.]?\s+(?=Råd)", "Commerce ", joined)   # "Com: Rådet": Commerce, not Comminister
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
    display, kind = clean_display(" ".join(x for x in (title, name) if x) or None)
    return {"title": title, "name": name, "display": display, "kind": kind, "ditto": ditto}


# Words that say what someone is, not who: titles, trades, family and household roles. Matched on the
# lower-case word without its full stop, by prefix (so "skräddare", "skräddaren" and "skrädd" all hit).
ROLE_STEMS = (
    "hustru", "hust", "jungfru", "jungf", "änk", "ank", "enk", "frun", "fru", "fröken", "mad", "mamsell",
    "pig", "dräng", "dreng", "son", "dott", "modr", "madr", "swärmodr", "svärmodr", "swärfadr", "fadr",
    "brodr", "syst", "slägt", "mågen", "gesäll", "gesäl", "gesel", "lärgoss", "goss", "lärling", "piga",
    "makar", "makare", "mak", "mästar", "mäst", "handl", "kräm", "skrädd", "skomak", "bagar", "slagt",
    "smed", "snick", "murar", "måhlar", "målar", "tunnbind", "bokbind", "bokhål", "bokhåll", "bokbinda",
    "boktryck", "förgyll", "guldsmed", "garf", "sadel", "sadet", "kutsk", "laquai", "laqvai", "laquay",
    "lakej", "cancell", "secret", "commiss", "director", "directeur", "notari", "assessor", "rådman",
    "borgmäst", "kamrer", "kamerer", "kammar", "kam", "major", "capitain", "kapten", "löjtn", "lieut",
    "fändr", "corporal", "soldat", "ryttmäst", "cornett", "general", "öfwerst", "öfverst", "auditeur",
    "intendent", "inspector", "commerce", "commersse", "kongl", "hof", "extra", "ordinarie", "ext",
    "tracteur", "krögar", "vinskjänk", "winskjänk", "venskjänk", "källarmäst", "kock", "uhrmak",
    "urmak", "peruque", "fabriq", "wacktmäst", "vacktmäst", "wagt", "post", "skeppar", "skepp", "skeps",
    "sjöm", "coopv", "coupv", "clarer", "clarin", "badar", "barber", "fältsk", "fäldtsk", "chirurg",
    "apothek", "doctor", "medic", "prest", "präst", "comminist", "kyrkoh", "kapellan", "capellan",
    "organist", "klockar", "kyrkodr", "dödgräf", "informat", "informatr", "student", "collega", "rector",
    "advocat", "fiscal", "krigsfisc", "ombudsman", "contoir", "contor", "amanuens", "arbet", "arbets",
    "dragar", "bärar", "hamnbärar", "hantverk", "idkar", "bodbetjent", "betjent", "tjenstf", "tjenare",
    "sökar", "bisökar", "besök", "frisör", "friseur", "jägar", "ridar", "stalldr", "postillon", "cavail",
    "cavael", "kammarjung", "hofjung", "pensionär", "afsked", "afsk", "kamrat", "compagnon", "comp",
    "klädmäkl", "mäklar", "mäkl", "victual", "sillpack", "thenn", "knapp", "handsk", "instrum", "schattell",
    "silfwer", "silfver", "gjördel", "gjöriel", "swärdf", "nålmak", "spegel", "sokerbr", "socker", "linkr",
    "kryddkr", "grosh", "groshandl", "kramh", "slotts", "slottsmäst", "skrifn", "skrifvar", "skrifwar",
    "wågskrifn", "tullskrifv", "uppbörd", "ståndes", "klädstånd", "wicturen", "hingst", "bonde", "borgare",
    "änkan", "gubb", "hushål", "fattig", "sjuk", "ogift", "inhyses", "inhys", "kusk", "lakaij", "laquaij",
    "handelsm", "handelsman", "stram", "lärft", "mätar", "kneckt", "knekt", "jändrick", "snickman", "krog",
    "kyrkan", "storkyrk", "kram", "handtl", "academ", "staden", "inrättning", "hr", "herr", "grefw", "grefv",
    "gosar", "gossar", "husgeråd", "baron", "drabant", "lifdrab", "hertig", "prins", "konung", "drottning",
)
PLACE_PARTICLES = {"wid", "vid", "hos", "i", "uti", "på", "til", "till"}
# Short stems also start real surnames ("Hof" / Hoffman, "Ank" / Ankarcrona), so for these only the
# stem itself or a grammatical ending counts.
SHORT_STEM_ENDINGS = {"", "e", "a", "s", "t", "n", "en", "an", "ar", "are", "aren", "ens", "ns", "ru", "iga",
                      "igan", "or", "orna", "ne", "na", "et", "ska", "skan", "ren"}
PARTICLES = {"wid", "vid", "hos", "och", "i", "af", "på", "för", "detta", "samt", "til", "till", "uti",
             "med", "the", "de", "von", "der", "la", "le", "född", "mr", "m.r", "sr", "s:r", "monsieur"}
# Entries that are things the clerk listed (houses, watches, rent, taverns), not people.
THING = re.compile(r"\b(hus|huset|uhr|gulduhr|silf\w*|krog\w*|hyra|fenst\w*|transport|summa|kyrkans|"
                   r"församl\w*|theatr\w*|contoir|archiv\w*|academ\w*|regt|regemente\w*)\b", re.I)
NOISE_WORDS = {"do", "d:o", "dito", "ditto", "no", "n", "nr", "ibm", "årl", "hyra", "transport", "summa",
               "anno", "attest", "sklb", "arl", "hyrn", "hyr"}
# A column note the OCR keeps reading into names ("Apehål", "Anhål", "Ahnstäl", "Aphul", "Apsäl")
NOISE_PREFIX = ("apeh", "apehå", "anhål", "ahnst", "aphul", "apsäl", "apbur")


def _stem(tok: str) -> str:
    return re.sub(r"[^a-zåäöæéü]", "", tok.lower())


def is_role(tok: str) -> bool:
    s = _stem(tok)
    return bool(s) and (s in PARTICLES or any(
        s.startswith(r) and (len(r) > 4 or s[len(r):] in SHORT_STEM_ENDINGS) for r in ROLE_STEMS)
                        or re.search(r"(aren|eren|euren|ören|arn|isten|ijen|aijen|ien|mäst|mästare|makare|handl|handlare|"
                     r"skrifn|skrifvare|bagare|bagaren)$", s) is not None)


# Common given names in the roll (beyond the abbreviations above), lower-case.
GIVEN = {
    "johan", "carl", "anders", "eric", "petter", "anna", "lars", "gustaf", "olof", "catharina", "jonas",
    "jacob", "maria", "greta", "pehr", "per", "nils", "christian", "lisa", "stina", "sven", "jan", "abraham",
    "hans", "brita", "ulrica", "lovisa", "hindric", "daniel", "lena", "gabriel", "sara", "isac", "adolph",
    "lotta", "eva", "magnus", "elias", "sophia", "hedvig", "claes", "mathias", "georg", "peter", "adam",
    "jöns", "arfvid", "ingrid", "jöran", "samuel", "joseph", "martin", "axel", "israel", "christina",
    "erland", "bengt", "zacharias", "wilhelm", "engel", "fredric", "inga", "moses", "august", "karin",
    "ludvig", "birger", "beata", "jean", "susanna", "lorentz", "henning", "paul", "elisabeth", "margareta",
    "helena", "johanna", "charlotta", "henric", "michel", "mickel", "thomas", "matts", "mårten", "simon",
    "david", "isaac", "jöns", "ebba", "kerstin", "malin", "gertrud", "elsa", "dorothea", "juliana",
}
# How surnames of the time end: "-berg", "-ström", "-ius", "-stedt", "-son", "-man", …
SURNAME_LIKE = re.compile(r"(berg|ström|strom|sten|gren|qvist|qwist|lund|blad|bom|ell|ius|in|son|sson|ing|"
                          r"ck|man|mann|holm|dahl|dal|stedt|stad|fors|mark|ander|elius|ér|én|ert|ett|"
                          r"wall|vall|felt|feldt|hielm|hjelm|stierna|crona|creutz|"
                          r"rot|roth|ek|eck|lin|lén|ros|gard|eus|aeus|tz|isch|ich|ow|off|ff|eau)$")


def is_given(tok: str) -> bool:
    s = _stem(tok)
    return s in GIVEN or (tok.rstrip(".:") .lower() in FIRST_NAMES and tok.rstrip(".:")[:1].isupper())


def is_name(tok: str) -> bool:
    """A word that could be part of someone's name: capitalised, no digits, not a title or role word."""
    core = tok.rstrip(".,:;")
    if not core or not core[0].isupper() or re.search(r"\d", core):
        return False
    if core.lower() in FIRST_NAMES or core in FIRST_NAMES.values():
        return True
    if tok.endswith(".") and len(core) <= 4:   # "J.", "Fr.", "Dav." — an initial, not a name on its own
        return False
    return len(core) >= 3 and not is_role(core)


def clean_display(display: str | None) -> tuple[str | None, str]:
    """Tidies a display string and says what it is: "person" (has a readable name), "role" (only a title
    or role, e.g. "Hustru", "Skräddare Gesäll") or "none" (empty, or a thing such as a house or a watch).
    Drops the roll's own numbers and column notes that the OCR mixed in ("Ibm 1655", "Otter1", "årl. Hyra")."""
    if not display:
        return None, "none"
    s = display.replace("¬", " ")
    # A number column read into the start: "Ibm 1655 Cornetten", "Allm 930 Handelsman", "22 stram Handl."
    s = re.sub(r"^\s*(?:[A-Za-zÅÄÖåäö]{1,5}[.:]?\s+)?\d+[.:]?\s+", "", s)
    s = re.sub(r"(?<=[A-Za-zåäöÅÄÖ])\d+[.:]?", "", s)                  # "Otter1:" -> "Otter"
    s = re.sub(r"\b(?:N[:.]?o?|No|Nr|N:r)\s*\d+[.:]?", " ", s)          # "No 42", "N. 237"
    s = re.sub(r"\b\d+(?:[/.:,]\d+)*[.:]?", " ", s)                      # any other number
    toks = [t for t in s.split() if _stem(t) not in NOISE_WORDS and not _stem(t).startswith(NOISE_PREFIX)]
    # Lower-case fragments before the entry proper ("unthyrde rän Carl Hultman"): titles start with a capital
    while len(toks) > 1 and toks[0][:1].islower():
        toks.pop(0)
    # The same name written twice ("Lars Stock Lars Stock", "Chr. Thun Christian Thun"): keep the second
    if len(toks) >= 2:
        last = toks[-1].rstrip(".,:")
        first_at = next((i for i, t in enumerate(toks[:-1]) if t.rstrip(".,:") == last), None)
        if first_at is not None:
            tail = {t.rstrip(".,:") for t in toks[first_at + 1:]}
            head = [t for t in toks[:first_at + 1] if is_role(t) and _stem(t) not in PARTICLES
                    and t.rstrip(".,:") not in tail]
            toks = head + toks[first_at + 1:]
    toks = [t.rstrip(",;:") for t in toks]
    while toks and _stem(toks[-1]) in PARTICLES:
        toks.pop()
    while toks and _stem(toks[0]) in PARTICLES - {"mr", "m.r", "sr", "s:r", "monsieur", "von", "de", "af"}:
        toks.pop(0)
    out = " ".join(toks).strip(" .,")
    if not out:
        return None, "none"
    # The word right after "wid"/"hos"/"i" names a place or an employer ("Cornetten wid Nylands"), not them
    names = [t for i, t in enumerate(toks) if is_name(t) and not (i and _stem(toks[i - 1]) in PLACE_PARTICLES)]
    # A capitalised word is a name only if it is a given name, ends like a surname of the time, or stands
    # next to a given name or an initial ("Skredd. WärkGesäll", "Läder Handlande" are trades, not people).
    def anchored(t: str) -> bool:
        i = toks.index(t)
        near = toks[max(0, i - 1):i] + toks[i + 1:i + 2]
        # the last word of an entry, after its title, is the surname ("Hofmästaren Holst", "Fischer")
        return is_given(t) or i == len(toks) - 1 or bool(SURNAME_LIKE.search(_stem(t))) or any(
            is_given(n) or re.fullmatch(r"[A-ZÅÄÖ][a-zåäö]{0,3}\.", n) for n in near)
    names = [t for t in names if anchored(t)]
    # A widow or heirs named by the husband: "Hallboms Änka", "Lindbergs änka", "Sellbecks arfs"
    for i, tk in enumerate(toks[:-1]):
        nxt = _stem(toks[i + 1])
        base = _stem(tk)[:-1]
        if tk[:1].isupper() and _stem(tk).endswith("s") and nxt.startswith(("änk", "ank", "enk", "arf")) \
                and not is_role(base) and not base.endswith(("båtsman", "sjöman", "handelsman", "soldat")) \
                and (SURNAME_LIKE.search(base) or base in GIVEN or base.endswith(("berg", "bom", "beck", "man"))):
            names.append(tk)
    if toks and _stem(toks[-1]) in {"hus", "huset", "uhr", "krog", "krogen", "bod", "boden"}:
        return out, "none"
    if names:
        return out, "person"
    if THING.search(out):
        return out, "none"
    return out, "role"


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
