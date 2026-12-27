"""What the map writes for a 1790 household: only words that can be read.

The line reader gets many words nearly right ("Skredd.", "Laqväijen", "Caivalisa", "Hosen"). readable()
takes a household's first lines and keeps
  - the surname that the two readings agree on (or that is known from other households, see below);
  - first names and initials right before it, when they are known first names;
  - titles found in TITLES, a hand-made list, with small reading errors corrected.
Every other word is left out of the line on the map. It stays in "text", as the machine read it.

A surname that only the line reader has is shown, marked unsure, when the same name is sure in some other
household and a known first name or title stands before it. Otherwise the household has no name on the map.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter
from functools import lru_cache

from mantal_combine import HEAD_LINES, NOT_SURNAME, SAME_NAME, like, surname, words
from mantal_normalize import FIRST_NAMES, GIVEN, SURNAME_LIKE

# Titles, trades and family words as the clerks spelled them. "Skräddare" also covers Skräddaren and Skräddarens.
TITLES = """
Skräddare Skomakare Grosshandlare Kramhandlare Kryddkrämare Linkrämare Sidenkrämare Läderhandlare Tobakshandlare
Victualiehandlare Vinhandlare Klädeshandlare Järnkrämare Handlande Handelsman Bokhandlare Handelsbokhållare Wacktmästare Källarmästare
Hofmästare Stallmästare Ryttmästare Borgmästare Språkmästare Glasmästare Styckmästare Stämpelmästare Slottsmästare
Byggmästare Murmästare Skolmästare Hofslagare Kopparslagare Guldsmed Silfversmed Klensmed Smed Kopparsmed Urmakare Peruquemakare Hattmakare
Handskmakare Sadelmakare Knappmakare Snörmakare Gjördelmakare Nålmakare Spegelmakare Kakelugnsmakare Instrumentmakare Hjulmakare
Stolmakare Garfvare Bagare Sockerbagare Slagtare Bryggare Snickare Murare Målare Förgyllare Färgare Tunnbindare Bokbindare
Boktryckare Swärdfäjare Skorstensfejare Skeppare Styrman Sjöman Båtsman Timmerman Fiskare Drabant Soldat Corporal Sergeant
Fältskär Chirurg Barberare Badare Apothecare Doctor Medicus Professor Magister Studiosus Student Informator Rector Collega Comminister
Kyrkoherde Capellan Pastor Prost Klockare Organist Cantor Kyrkodräng Kyrkovaktare Dödgräfvare Notarie Secreterare Cancellist Copist Assessor
Registrator Actuarie Commissarie Referendarie Revisor Kammererare Kamrer Kammarherre Kammarjunkare Kammarskrifvare Kammardräng Kammarjungfru
Kammartjenare Kammarmusicus Contorist Contoirskrifvare Bokhållare Casseur Controlleur Inspector Directeur Intendent Fiscal Advocat Ombudsman
Rådman Rådet Hofrådet Riksrådet Cancellierådet Commercerådet Lagman Häradshöfding Landshöfding Ståthållare Capitaine Major Lieutenant Fändrik Cornett
Öfverste General Amiral Baron Grefve Grefvinna Friherrinna Fröken Mamsell Madame Jungfru Fru Enkefru Hustru Änka Pigan Hushållerska Städerska
Barnmorska Dräng Stalldräng Gosse Gesäll Lärling Mästare Kock Kokerska Kusk Laquaij Betjent Hingstridare Ridknekt
Postiljon Jägare Vaktkarl Besökare Mätare Mäklare Stadsmäklare Skeppsklarerare Vågskrifvare Tullskrifvare Tullnär Uppbördsman
Tracteur Krögare Vinskänk Kypare Caffekokare Fabriqueur Juvelerare Brukspatron Patron Idkare Borgare Arbetskarl Bärare
Dragare Vedbärare Stadstjenare Rättstjenare Tjenare Skrifvare Musicus Hautboist Sångare Actris Acteur Dansör Frisör
Gravör Conducteur Architect Bildhuggare Lagerkällare Sillpackare Myntarbetare Trumpetare Pukslagare Kongl Extra Afskedade
Stads Slotts Hof Krono Skepps Bergs Tobaks Siden Post Tull Kyrko Kammar Stall Expeditions Banco Öfver Under Räntmästare
Son Dotter Svärmoder Syster Broder Modren Arfvingar Pastorskan Swärdfejare Consul Contoirsbetjent Handelsbetjent
Trägårdsmästare Bonde Vicarie Landtmätare Sockerbruks Garnhandlare Strumpväfvare Klädmäklare Bleckslagare Tenngjutare Gelbgjutare Klädstånd
""".split()
# Abbreviations and spellings too far from the title for the likeness test. Lower case, without ":" or ".".
SHORT = {
    "skrädd": "Skräddare", "skredd": "Skräddare", "skräd": "Skräddare", "skräddd": "Skräddare", "skomak": "Skomakare",
    "groshandl": "Grosshandlare", "grosshandl": "Grosshandlare", "groshandln": "Grosshandlaren", "kramhandl": "Kramhandlare",
    "kranhandl": "Kramhandlare", "kramhandln": "Kramhandlaren", "kryddkräm": "Kryddkrämare", "kryddkrämn": "Kryddkrämaren",
    "linkräm": "Linkrämare", "linkrämn": "Linkrämaren", "linkr": "Linkrämare", "läderhandl": "Läderhandlare",
    "läderhandln": "Läderhandlaren", "järnkräm": "Järnkrämare", "järnkrämn": "Järnkrämaren", "tobakshandl": "Tobakshandlare",
    "victualiehandl": "Victualiehandlare", "handl": "Handlande", "handelsm": "Handelsman", "wacktmäst": "Wacktmästare",
    "vacktmäst": "Wacktmästare", "waktmäst": "Wacktmästare", "hofmäst": "Hofmästare", "stallmäst": "Stallmästare",
    "ryttmäst": "Ryttmästare", "språkmäst": "Språkmästare", "glasmäst": "Glasmästare", "styckmäst": "Styckmästare",
    "källarmäst": "Källarmästare", "mäst": "Mästare", "uhrmak": "Urmakare", "uhrmakaren": "Urmakaren", "gjördelmak": "Gjördelmakare",
    "bokbind": "Bokbindare", "boktryck": "Boktryckare", "bokhål": "Bokhållare", "bokhåll": "Bokhållare", "skepp": "Skeppare",
    "ext": "Extra ordinarie", "kongl": "Kongl.", "kong": "Kongl.", "kungl": "Kongl.", "hust": "Hustru", "änk": "Änka", "ank": "Änka", "enk": "Änka",
    "änkt": "Änka", "änkl": "Änka", "ankl": "Änka", "änke": "Änka", "anke": "Änka", "anka": "Änka", "enka": "Änka", "enkan": "Änkan",
    "ankan": "Änkan", "ankefru": "Enkefru", "ankefrun": "Enkefru", "gesäl": "Gesäll", "gesel": "Gesäll", "gesäln": "Gesällen", "gess": "Gesäll", "secreter": "Secreterare",
    "secret": "Secreterare", "afsked": "Afskedade", "afsk": "Afskedade", "sjöms": "Sjömans", "sold": "Soldat", "solds": "Soldats",
    "kammarskrifn": "Kammarskrifvare", "kammarskrif": "Kammarskrifvare", "laquaij": "Laquaij", "laqueij": "Laquaij",
    "laquagen": "Laquaijen", "laquay": "Laquaij", "laquayen": "Laquaijen", "hushål": "Hushållerska", "jungfr": "Jungfru", "madm": "Madame",
    "stalldreng": "Stalldräng", "stalldrengen": "Stalldrängen", "kyrkodreng": "Kyrkodräng", "kyrkodrengen": "Kyrkodrängen", "dreng": "Dräng", "drengen": "Drängen", "cancell": "Cancellist", "besök": "Besökare", "capit": "Capitaine",
    "capitain": "Capitaine", "fabriq": "Fabriqueur", "vedbär": "Vedbärare", "snickar": "Snickare", "sillpack": "Sillpackare", "coopv": "Coopvaerdie", "coll": None, "gros": "Gros",
}
NO_ENDINGS = {"Extra", "Stads", "Slotts", "Skepps", "Bergs", "Tobaks", "Expeditions", "Sockerbruks", "Hustru", "Jungfru", "Pigan"}
TITLE_FORMS = {form.lower(): form for t in TITLES for form in (
    t, *(() if t in NO_ENDINGS else (t + "n", t + "ns") if t.endswith("e") or t.endswith("a") else (t + "en", t + "ens", t + "s") if len(t) > 4 else ()))}
TITLES_V = {k.replace("w", "v"): t for k, t in TITLE_FORMS.items()}
TITLE_FORMS["hustrun"], TITLE_FORMS["jungfrun"] = "Hustrun", "Jungfrun"
POSSESSIVE = {f for t in TITLES if t not in NO_ENDINGS for f in (t + "ns", t + "ens", t + "s")}   # "Sjömans Hustru"
IN_SERVICE = {"Son", "Dotter", "Dräng", "Drängen", "Broder", "Broderen", "Syster", "Systeren", "Pigan", "Gosse", "Gossen"}
KNOWN_GIVEN = {g.capitalize() for g in GIVEN} | set(FIRST_NAMES.values())
CONNECT = {"wid", "vid", "hos", "uti", "på", "til", "till", "för", "ses", "i", "under", "med", "från"}
# "Mr" is Mäster in front of a man's name and Maria or Margareta in a woman's, so it is read past.
KEEP = {"von": "von", "de": "de", "herr": "Herr", "la": "la", "le": "le"}
# Only the first half of a title: left out when the word after it cannot be read.
HALF = set("""Extra ordinarie Hof Slotts Stads Kongl. Krono Kammar Afskedade Skepps Expeditions Stall Tobaks General Post
Under Öfver Siden Bergs Tull Kyrko Banco Gros Sockerbruks Rådet Son Dotter""".split()) | {"Extra ordinarie", "Coopvaerdie"}
EMPLOYER = {"hos", "ses", "för", "med", "i", "wid", "vid", "sos"}
# Here the rest of the household begins, or its goods: no name after this is the head's.
MEMBER = re.compile(r"(pig|dr[eä]ng|son\b|s[oö]n|dott?r|dotter|syst|gos|goß|apsäl|hushål|frun|hust|uh|modr|barn|sr\b)|\d+:?$")
DITTO = {"do", "dito", "ditto", "d:o"}
AFTER = {"arfs": "arfs", "arfvingar": "arfs", "arfwingar": "arfs"}
WIDOW = {"änka", "änkan"}
WIDOW_TITLES = {"Änka", "Änkan", "Hustru", "Hustrun"}


# First names that mantal_normalize does not expand. "Fr:" is Fredric or Fru, so it stays an abbreviation.
MORE_GIVEN = {"fr": "Fr.", "gotf": "Gotf.", "dav": "David", "ludv": "Ludvig", "wilh": "Wilhelm", "magn": "Magnus", "magd": "Magdalena",
              "joach": "Joachim", "lor": "Lorentz", "aug": "August", "dor": "Dorothea", "ands": "Anders", "maja": "Maja", "caisa": "Caisa"}


def bare(token: str) -> str:
    return re.sub(r"[^a-zåäöéü]", "", token.lower())


@lru_cache(maxsize=None)
def as_title(token: str) -> str | None:
    w = bare(token)
    if w in SHORT:
        return SHORT[w]
    if w in TITLE_FORMS:
        return TITLE_FORMS[w]
    if w.replace("w", "v") in TITLES_V:      # the clerks write v and w for the same sound
        return TITLES_V[w.replace("w", "v")]
    if len(w) < 6:
        return None
    hit = difflib.get_close_matches(w.replace("w", "v"), TITLES_V, 1, 0.86 if len(w) > 8 else 0.88)
    return TITLES_V[hit[0]] if hit else None


@lru_cache(maxsize=None)
def as_given(token: str) -> str | None:
    if not token[:1].isupper():
        return None
    w = bare(token)
    if w in FIRST_NAMES or w in MORE_GIVEN:
        return FIRST_NAMES.get(w) or MORE_GIVEN[w]
    if w.capitalize() in KNOWN_GIVEN:
        return w.capitalize()
    if re.fullmatch(r"[A-ZÅÄÖ][:.]", token):
        return token[0] + "."
    if len(w) >= 5 and (hit := difflib.get_close_matches(w.capitalize(), KNOWN_GIVEN, 1, 0.86)):
        return hit[0]
    return None


def looks_like_surname(token: str) -> bool:
    w = bare(token)
    return len(w) >= 5 and bool(SURNAME_LIKE.search(w))


def tokens(text: str) -> list[str]:
    """The words of the first lines, with words broken over a line put together."""
    joined = re.sub(r"[¬]\s*\n\s*", "", "\n".join(text.split("\n")[:HEAD_LINES]))
    joined = re.sub(r"(?<=[a-zåäö])(?=[A-ZÅÄÖ])", " ", joined)              # "HofLaquaijen"
    joined = re.sub(r"(?<=[A-Za-zåäöÅÄÖ][:.])(?=[A-ZÅÄÖ])", " ", joined)      # "J:B:"
    return joined.split()


class Surnames:
    """How each surname is spelled, counted over both readings of all households."""

    def __init__(self, households: list[dict]):
        self.sure: Counter = Counter()
        self.count: Counter = Counter()
        for h in households:
            for t in tokens(h["text"]):
                self.count[bare(t)] += 1
            if h["name_sure"]:
                self.sure[surname_word(h["head_name"])] += 1
                self.count[surname_word((h.get("reading2") or h)["name" if "reading2" in h else "head_name"])] += 1

    def known(self, word: str) -> bool:
        return self.sure[word] > 0


def surname_word(name: str | None) -> str:
    key = surname(name)
    return next((bare(t) for t in reversed((name or "").replace("¬", "").split()) if key and key in words(t)), "")


def readable(h: dict, names: Surnames, above: str | None) -> dict:
    """{"display", "kind", "title", "name", "sure"} for one household. above: the title of the household
    before it, for "Do". kind: person, house (a building the clerk listed), role (a title only) or none."""
    toks = tokens(h["text"])
    old = surname_word(h["head_name"])
    new = surname_word((h.get("reading2") or {}).get("name")) if h["name_sure"] else ""
    at = None
    if old or new:
        scored = [(max(like("".join(words(t)), "".join(words(x))) for x in (old, new) if x), -i) for i, t in enumerate(toks) if len(bare(t)) >= 4]
        if scored and max(scored)[0] >= SAME_NAME:
            at = -max(scored)[1]
    if at is None:
        # Reading 1 found no head here, but a known first name and a known surname stand in the first lines.
        reach = next((i for i, t in enumerate(toks[:7]) if i and MEMBER.match(t)), 7)
        at = next((i for i, t in enumerate(toks[:reach]) if i and t[:1].isupper() and not as_given(t) and not as_title(t)
                   and (names.known(bare(t)) or looks_like_surname(t)) and len(as_given(toks[i - 1]) or "") > 2), None)
    before = toks[:at] if at is not None else tokens(h["text"].split("\n")[0])
    given: list[str] = []
    if at is not None:
        while before and (bare(before[-1]) == "mr" or as_given(before[-1]) or bare(before[-1]) in KEEP):
            if bare(before[-1]) != "mr":
                given.insert(0, as_given(before[-1]) or KEEP[bare(before[-1])])
            before = before[:-1]
        if before and bare(before[-1]) in EMPLOYER:   # "hos Holmberg": whom they work for or live with
            at, before = None, []
    joined: list[str] = []
    for t in before:                             # "Gros Handl:", "Kyrko dreng", "Tobaks Handl:" are one word
        pair = joined[-1].rstrip(".:") + bare(t) if joined else ""
        if pair and len(bare(joined[-1])) > 3 and len(bare(t)) > 3 and (
                bare(pair) in SHORT or bare(pair).replace("w", "v") in TITLES_V) and bare(pair) not in POSSESSIVE:
            joined[-1] = pair
        else:
            joined.append(t)
    before = joined
    titles: list[str] = []
    ditto = skipping = False
    follows = [as_title(t) for t in before[1:]] + [None]
    for t, following in zip(before, follows):
        w = bare(t)
        if t.lower().rstrip(".") in DITTO:
            ditto, skipping, titles = True, False, []
        elif w in CONNECT:
            skipping = True          # what follows is where they work or live
        elif (title := as_title(t)) and (not skipping or title.lower() in WIDOW or title == "Hustru"):
            if title in POSSESSIVE and following not in WIDOW_TITLES:
                continue
            if title in HALF and (not following or following in WIDOW_TITLES):
                continue
            if title not in titles:
                titles.append(title)
    if ditto and not titles and above:
        titles = [above]
    title = " ".join(titles) or None
    if at is None:
        return {"title": title, "name": None, "display": title, "kind": "role" if title else "none", "sure": False}
    # Where the readings spell the name differently, take the spelling that is commoner in the roll.
    family = max((x for x in (bare(toks[at]), old, new) if x and like("".join(words(x)), "".join(words(toks[at]))) >= SAME_NAME),
                 key=lambda x: names.count[x])
    after = [bare(t) for t in toks[at + 1:at + 3]]
    kind, tail = "person", ""
    if after and after[0] in {"hus", "huset"} or len(after) > 1 and after[1] == "hus":
        kind, tail = "house", " hus"
    elif after and after[0] in AFTER:
        tail = " arfs"
    elif after and (as_title(toks[at + 1]) or "").lower() in WIDOW and family.endswith("s"):
        tail = " änka"
    sure = h["name_sure"]
    if family in NOT_SURNAME or as_title(family) or family.capitalize() in KNOWN_GIVEN and not given:
        sure = False
    elif not sure and titles and titles[0] in IN_SERVICE:
        titles, title = [], None     # someone in the household, not its head
    elif not sure and not (names.known(family) and (given or title)
                           or looks_like_surname(family) and any(len(g) > 2 for g in given)):
        pass
    else:
        name = " ".join([*given, family.capitalize()]) + tail
        return {"title": title, "name": name, "display": " ".join(x for x in (title, name) if x), "kind": kind, "sure": sure}
    return {"title": title, "name": None, "display": title, "kind": "role" if title else "none", "sure": False}
