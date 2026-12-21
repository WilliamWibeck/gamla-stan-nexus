#!/usr/bin/env python3
"""Build an Obsidian vault from an HTR records.json so its Graph View shows
the connections between records, people, places and issue dates.

    python3 tools/build_obsidian_vault.py \
        data_sources/pilot_1792_03/htr/records.json obsidian_vault

Several sources go into one vault by listing more record files before the vault folder, e.g.
newspapers and court protocols (stage2_court.py entries.json has the same record shape):

    python3 tools/build_obsidian_vault.py data_sources/da_1792/htr/records.json \
        data_sources/court/svea-hovratt-AId11/htr/entries.json \
        data_sources/court/svea-hovratt-AId12/htr/entries.json obsidian_vault_1792

Records and people are tagged source/<paper or court>, and the run reports the people found in
more than one source.

People are matched on a normalised name, so spelling variants and leading titles meet in one note:
"Öfwerste Lieutenanten Lilljehorn" and "Liljehorn", "Grefwe Ribbing" and "Grefve Ribbing" (w/v,
c/k, ph/f, doubled letters, hyphens and accents are ignored; titles such as Herr, Baron, Grefwe,
Borgmästaren are dropped from the front). A woman's title keeps a surname apart from a man's.
A bare surname is never merged into a full name automatically ("Ankarström" and "Jacob Johan
Ankarström" might be different people in the advertisements); such pairs are written to
tools/obsidian_merge_suggestions.txt in alias format, to copy into the alias file if right.

The source JSON is only read, never changed. Each run regenerates the folders
Records/ (one subfolder per month), People/, Places/ and Issues/ inside the vault, so make corrections
in the alias file (see below) or the source data, not in those notes. Your
own notes elsewhere in the vault and its .obsidian/ settings are kept.

Alias file (default: tools/obsidian_aliases.txt), one rule per line:
    Klädståndet wid Rosenbad -> Rosenbad     merge a variant into one name
    Citron ->                                drop it (not a real place/person)
Matching ignores case and extra whitespace. Lines starting with # are comments.
"""

import argparse
import json
import re
import shutil
import unicodedata
import sys
from collections import Counter, defaultdict
from pathlib import Path

GENERATED = ["Records", "People", "Places", "Issues"]
BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')
# Labels copied from the stage 2 prompt's example rather than the notice itself
# (see ocr_pipeline/stage2_structure.py). Records with them get #check/prompt-example.
SUSPECT_LABELS = {"förlorad: plånbok vid munkbron"}


def key(name):
    return re.sub(r"\s+", " ", name).strip().casefold()


SPELLING = [("w", "v"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("z", "s"), ("th", "t"),
            ("ß", "ss"), ("y", "i"), ("j", "i"), ("æ", "a"), ("ø", "o")]


def spelling_key(name):
    """Lower case, no accents, 1700s spelling variants folded, doubled letters single, no punctuation."""
    n = unicodedata.normalize("NFKD", name.casefold())
    n = "".join(c for c in n if not unicodedata.combining(c))
    for a, b in SPELLING:
        n = n.replace(a, b)
    n = re.sub(r"[^a-z ]+", " ", re.sub(r"(.)\1+", r"\1", n))
    return " ".join(n.split())


# Titles, ranks and forms of address that may stand before a name (in spelling_key form).
TITLES_F = {spelling_key(t) for t in """fru fr mamsell mams madame madme mad madm jungfru jungf jfr
    grefvinnan grefwinnan grefwinnan baronessan friherrinnan enkan änkan enkefru enkefrun enkiefru
    pigan hustru hust jungfruerne jungfrurna mamsellerna""".split()}
TITLES = TITLES_F | {spelling_key(t) for t in """herr hr h:r mr m:r monsieur mons mäster mäst
    grefve grefwe greve grefwen grefven baron baronen friherre friherren riddaren riddare
    general generalen generalmajoren majoren major öfverste öfwerste öfversten öfwersten
    lieutenant lieutenanten löjtnant löjtnanten capitain capitainen kapten kaptenen ryttmästaren
    borgmästaren borgmästare secreteraren secreterare sekreteraren cancellie cancellierådet
    canzlie rådet rådman rådmannen häradshöfdingen häradshöfding hofrättsrådet hofrätts
    assessor assessoren assessorn lagmannen lagman notarien fiskalen fiscalen actor
    handelsman handlanden doctor doctorn doct professor kongl kongliga excellence excellens
    kammarherre kammarherren kammarherrn hofjunkaren hofjunkare sergeant sergeanten korporal
    corporalen soldat soldaten gardes gardessoldaten adjutanten adjutant commissarien
    kommissarien inspectoren inspector politie politiemästaren pastor kyrkoherden prosten
    vice presidenten president riksdrotten tjenaren drängen sal salig s:l framl
    capitaine kapitaine kaptain kapitain kavitginen konungamördaren konungamordaren
    herrar herrarne assessorerna assessorer hofrättsrådet hofrättsrådern chevalier""".split()}


# Roles that stand for an unnamed person ("Actor" = the prosecutor, "pigan"). A name made only of
# these and titles is not a person node: it would link every record that mentions such a role.
ROLES = {spelling_key(t) for t in """piga pigor pigan dräng drängen gosse gossen lärgossen gesäll
    gesällen betjänt betjänten betienten lakej lakejen kusk kusken läkare amma vaktmästare vaktmästaren
    och af
    ägaren ägarinnan egaren undertecknad underteknad undertecknade åklagaren klaganden käranden
    svaranden vittnet vittnen vittnena fången fångarne arrestanten mördaren gerningsmannen
    gärningsmannen brottslingen tjufven tjuven kunden köparen säljaren hyresgästen värden värdinnan
    konungen konung kungen drottningen kronprinsen prinsen prinsessan hertigen hertiginnan
    herrn herren frun fruen hustrun mannen man qvinnan kvinnan karl karlen gubben gumman
    sonen son dottern dotter fadren fadern modren modern brodren brodern systern barnet barnen
    flickan pojken ynglingen enkan änkan fruentimret fruntimret personen officer officeren
    huspiga barnpiga kammarpiga jungfrun mamsellen sal salig okänd okände ung unga gamla gamle
    blinda blinde fattig fattiga officeraren officerare officerarne notarier notarierne notarie
    excellence excellens majestät maj""".split()}

# Pronouns, articles and small words: a "name" containing one is a phrase ("min hustru",
# "en Huspiga", "Herrn i Huset") or a misread line ("horn sig jemwäl instält").
FUNCTION_WORDS = {spelling_key(t) for t in """min mitt mina din ditt hennes dess deras sin sitt sina
    vår vårt hon han den det de en ett som sig i på til till med vid utan efter före om ock och
    eller at att är var hade har ej icke ingen intet""".split()}

# Name particles that look like small words ("de" = they): "Chevalier de Florian", "von Essen".
PARTICLES = {spelling_key(t) for t in "de du la le von van af di da del della des".split()}


def split_names(name):
    """"Assessorerna Sebenius och Levin" -> ["Assessorerna Sebenius", "Levin"]: one string naming
    two people. Parts that are only titles ("Herr Baron och General Majoren") drop out later."""
    if not isinstance(name, str):
        return [name]
    parts = [p.strip() for p in re.split(r"\s+(?:och|&)\s+", name) if p.strip()]
    return parts or [name]


# Words after a possessive name that make it someone else: relatives, heirs, an estate.
KIN_WORDS = {spelling_key(t) for t in """barn barnen hustru hustrun moder modern fader fadern son sonen
    dotter dottern broder brodern syster systern enka enkan änka änkan borgenärer arfvingar
    arvingar sterbhus sterbhuset stärbhus stärbhuset tjenare tjänare folk betjening notarier notarierne
    ledamöter ledamöterne""".split()}


# Given names that also appear alone ("Carl", "Anna"); alone they would merge different people.
GIVEN_NAMES = {spelling_key(t) for t in """carl karl johan jan jean anders andreas pehr per peter petter
    nils lars lorens olof olaf erik eric gustaf gustav jacob jakob magnus fredrik adolf axel hans
    henrik mathias mats isak abraham daniel samuel david christian kristian christopher michael
    casten carsten karsten
    mikael jonas sven bengt göran jöran georg niclas claes klas måns ludvig wilhelm abraham
    anna maria brita brigitta christina kristina catharina katarina stina greta margareta sara
    lisa elisabeth elsa kerstin ingrid hedvig ulrika ulrica lovisa sofia sophia charlotta
    johanna helena lena karin cajsa kajsa beata eva magdalena juliana gertrud märta""".split()}

# "Konungen" and "Drottningen" name real people: whoever reigned on the record's date. Matched
# after leading titles are stripped, so "Hans Maj:t Konungen" and "Vice Konungen" are covered too.
KING_WORDS = {spelling_key(t) for t in "konungen konung kungen".split()}
QUEEN_WORDS = {spelling_key(t) for t in "drottningen drottning".split()}
KINGS = [("1751-03-25", "Adolf Fredrik"), ("1771-02-12", "Gustav III"),
         ("1792-03-29", "Gustav IV Adolf"), ("1809-03-29", "Karl XIII"), ("1818-02-05", "Karl XIV Johan")]
QUEENS = [("1751-03-25", "Lovisa Ulrika"), ("1771-02-12", "Sofia Magdalena"),
          ("1797-10-31", "Fredrika av Baden"), ("1809-03-29", "Hedvig Elisabet Charlotta")]
# The 1792 court volumes are the trial over Gustav III's murder: "Konungen" there is the late
# king even after he died on 29 March.
TRIAL_OF_GUSTAV_III = ("1792-03-16", "1792-12-31")


def royal(word, date=None, court=False):
    """The king or queen a bare "Konungen"/"Drottningen" refers to on that date (default 1792)."""
    date = date or "1792-03-01"
    if word in KING_WORDS:
        if court and TRIAL_OF_GUSTAV_III[0] <= date <= TRIAL_OF_GUSTAV_III[1]:
            return "Gustav III"
        table = KINGS
    elif word in QUEEN_WORDS:
        table = QUEENS
    else:
        return None
    current = None
    for start, who in table:
        if date >= start:
            current = who
    return current


# Office holders named only by their office in the 1792 sources.
OFFICES = {spelling_key("riksdrotset"): "Carl Axel Wachtmeister",
           spelling_key("riksdrotsen"): "Carl Axel Wachtmeister"}

# Institutions named where a person would be ("Kongl. Ordens-Tryckeriet", "Stads-Kontoret").
INSTITUTION_ENDINGS = tuple(spelling_key(t) for t in """tryckeriet kontoret collegium kollegium
    rätten magistraten banken societeten akademien academien bolaget compagniet kompaniet verket
    kammaren kansliet cancelliet hospitalet huset församlingen""".split())


MAJESTY = {spelling_key(t) for t in "maj:t maj:ts majt majts majestät majestäts majestet konung kung".split()}


# More titles, honorifics and occupations written before names, including English ones the
# structuring model sometimes uses ("Count Ribbing", "Lord Hood").
MORE_TITLES = {spelling_key(t) for t in """count countess lord lady sir king queen prince princess duke
    captain colonel lieutenant mr mrs miss
    högvälborne högwälborne välborne wälborne välbördig ädle hederlige hedervärde förnäme
    mademoiselle magister mag prins prinsen furst fursten hertig hertigen höghet biskop biskopen
    ministern ministre marskalken commendeuren kommendören commendören cornetten kornetten
    fändricken fänriken skepparen studenten copisten kopisten cancellisten kancellisten
    kammereraren handelsmannen handelsmännen sadelmakaren boktryckaren tracteuren fabriqueuren
    victualiehandlaren advocat advokat advocaten bruks patron patron patronen hof grefvarne
    gr grfw gref grefw grefwarne broder brodren mästaren mäster revisions landshöfdingen landshöfding höfdingen
    öfverståthållaren öfwerståthållaren ståthållaren befälhafvande befälhafwande smeden smed pistolsmeden guldsmeden""".split()}
ALL_TITLES = TITLES | MORE_TITLES

# Typical endings of occupations in the definite form: Sadelmakaren, Tracteuren, Cancellisten,
# Handelsmannen. Surnames rarely end this way, and a title is only stripped before another word.
OCCUPATION_ENDINGS = tuple(spelling_key(t) for t in "aren euren ören isten mannen männen anten".split())

# Church service words written after a preacher's name ("Waldius Aftonsången", "Broström Högmäßan").
SERVICE_WORDS = {spelling_key(t) for t in """aftonsången aftonsangen högmässan högmäßan ottesången
    middagspredikan dito ditto dites dttes""".split()}


def edit_distance(a, b, limit=2):
    """Levenshtein distance, stopping early once it is over the limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


# Long titles, for catching misread ones ("Brefwen" for Grefwen, "Sapitainen" for Capitainen).
_LONG_TITLES = sorted(t for t in ALL_TITLES if len(t) >= 6 and " " not in t)


def is_title(word):
    """A word that is a title, honorific or occupation (folded spelling), also when misread by a
    letter or two, or a compound ending in one ("General-Majoren", "Öfwerste=Lieutenanten")."""
    k = spelling_key(word)
    if not k:
        return False
    # Written together: "ÖfwersteLieutenant", "LandsHöfdingen", "KammarJunkaren".
    parts = re.split(r"(?<=[a-zåäöß])(?=[A-ZÅÄÖ])", word)
    if len(parts) > 1 and is_title(parts[-1]):
        return True
    if " " in k:  # "General-Majoren" folds to "general maioren"
        return is_title(k.split()[-1]) or all(p in ALL_TITLES for p in k.split())
    if k in ALL_TITLES or k in MAJESTY:
        return True
    if k in GIVEN_NAMES:
        return False
    if len(k) >= 7 and k.endswith(OCCUPATION_ENDINGS):
        return True
    if len(k) > 6 and k.endswith("inan"):  # women's titles: Biskopinnan, Borgmästarinnan
        return True
    if len(k) >= 6:
        limit = 2 if len(k) >= 8 else 1
        return any(edit_distance(k, t, limit) <= limit for t in _LONG_TITLES if abs(len(t) - len(k)) <= limit)
    return False


def strip_titles(name):
    """Split leading titles off a name, keeping the original spelling: ("Herr Borgmästaren",
    "Fagerström"). "Hans" counts as a title only before another title (it is also a first name).
    Church service words after the name are dropped too."""
    tokens = name.split()
    while len(tokens) > 1 and spelling_key(tokens[-1]) in SERVICE_WORDS:
        tokens = tokens[:-1]
    i = 0
    while len(tokens) - i > 1:
        k = spelling_key(tokens[i])
        nxt = tokens[i + 1]
        role_word = k in ROLES and k not in {"och", "af"} and k not in GIVEN_NAMES  # "Carl Axel ..."
        # Right after a title, a 5-letter word one letter from a title is a misread one too
        # ("Cancellie Sådet" for Cancellie Rådet).
        after_title = i > 0 and len(k) == 5 and any(
            edit_distance(k, t, 1) <= 1 for t in ALL_TITLES if 4 <= len(t) <= 6 and " " not in t)
        if is_title(tokens[i]) or role_word or after_title or \
                (k == "hans" and (is_title(nxt) or spelling_key(nxt) in ROLES)):
            i += 1
        else:
            break
    return " ".join(tokens[:i]), " ".join(tokens[i:])


def person_key(name):
    """Key for matching people: spelling folded, leading titles dropped. A bare surname after a
    woman's title is kept apart. None for what is not a person's name: titles or roles alone,
    phrases with pronouns or articles, a lone given name, or nothing written with a capital."""
    # List numbering before a name ("17. Elegren", "1o Cancellie Rådet Engström") is dropped;
    # a count ("200 Qminnor", "2:ne Waldthorn", "6 Franska Officerare") is a group, not a person.
    m = re.match(r"\s*\d+\s*(?:\.|o\b|:o\b|\))\s*(?=\S)", name)
    if m:
        name = name[m.end():]
    if re.search(r"\d|\bN:o\b", name):  # counts, house numbers ("Huset N:o 12"), ordinals
        return None
    prefix, rest = strip_titles(name)
    # A title further in means what precedes it is title or noise too ("Habsadjutanten
    # Lieutenanten Baron Ehrensvärd", "Kammare Junkaren Grefve Klaes Horn").
    toks = rest.split()
    inner = [i for i, t in enumerate(toks[:-1]) if i > 0 and len(spelling_key(t)) >= 3 and is_title(t)]
    if inner:
        prefix, rest = f"{prefix} {' '.join(toks[:inner[-1] + 1])}".strip(), " ".join(toks[inner[-1] + 1:])
    female = any(spelling_key(t) in TITLES_F for t in prefix.split())
    # Roman numerals stay as written ("Gustav III"; spelling_key would fold "III" to "i").
    # Women's titles ending in -innan: Biskopinnan, Borgmästarinnan, Grefvinnan.
    female = female or any(spelling_key(t).endswith("inan") and len(spelling_key(t)) > 6 for t in prefix.split())
    words = [w for t in rest.split()
             for w in ([t.lower()] if re.fullmatch(r"[IVXL]+", t) else spelling_key(t).split())]
    if spelling_key(rest) in MAJESTY:  # "Kongl. Maj:t": the Crown, not a person
        return None
    if not words or all(w in TITLES or w in ROLES for w in words):
        return None
    toks = rest.split()
    for i, t in enumerate(toks):
        k = spelling_key(t)
        if k not in FUNCTION_WORDS or k in PARTICLES or re.fullmatch(r"[A-ZÅÄÖ]\.?", t):
            continue  # "I. P. Lundell", "de Florian"
        if t[:1].islower() or i == 0:  # "min hustru", "Min hustru"; a capital mid-name is a name
            return None
    if len(words) == 1 and words[0] in GIVEN_NAMES:
        return None
    if len(words) > 1 and words[-1] in KIN_WORDS:  # "Ankarströms barn", "Liljehorns Borgenärer"
        return None
    # A real name has a word with a capital that is not a title ("von Engeström" has "Engeström").
    if not any(t[:1].isupper() and spelling_key(t) not in TITLES and spelling_key(t) not in ROLES
               for t in rest.split()):
        return None
    if all(len(w) == 1 for w in words):  # initials only: "A. B." signing an advertisement
        return None
    if words[-1].endswith(INSTITUTION_ENDINGS) or (words[-1].endswith("s") and words[-1][:-1].endswith(INSTITUTION_ENDINGS)):
        return None  # "Kongl. HofRätten", "Höglofl: Kongl: HofRättens"
    core = " ".join(words)
    return ("f:" + core) if (female and len(words) == 1) else core


def person_label(name, key):
    """Name shown for a person: leading titles dropped ("Borgmästaren Fagerström" -> "Fagerström"),
    except a woman's title before a bare surname, which is what keeps "Fru Falk" apart from Falk."""
    name = re.sub(r"^\s*\d+\s*(?:\.|o\b|:o\b|\))\s*(?=\S)", "", name)
    if key and key.startswith("f:"):
        return name
    return strip_titles(name)[1] or name


def record_context(rec):
    """(date, is a court record) of a record, for names that depend on them ("Konungen")."""
    meta = rec.get("metadata") or {}
    return (meta.get("session_date") or meta.get("issue_date") or rec.get("date"),
            meta.get("record_type") == "Court Protocol")


def clean(name):
    if not isinstance(name, str):
        return None
    name = re.sub(r"¬\s*", "", name)  # line-break hyphen inside a word ("Thu¬re")
    name = re.sub(r"\s+", " ", name).strip(" ,.;:-—=")
    return name or None


def safe_filename(name, limit=90):
    name = BAD_CHARS.sub("", name).strip(" .")
    return (name[:limit].rstrip(" .") or "untitled")


def load_aliases(path):
    aliases = {}
    if not path.exists():
        return aliases
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "->" not in line:
            print(f"{path}:{n}: ignored, no '->': {line}", file=sys.stderr)
            continue
        variant, canonical = (s.strip() for s in line.split("->", 1))
        aliases[key(variant)] = canonical or None
    return aliases


def _given_ok(x, y):
    """Two first-name words that can be the same name: equal, an initial ("k" for Karl), an
    abbreviation ("fred" for Fredrik, at least 3 letters) or one letter apart ("klaes"/"klas")."""
    if x == y:
        return True
    if len(x) == 1 or len(y) == 1:
        return x[0] == y[0]
    if min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x)):
        return True
    return min(len(x), len(y)) >= 4 and edit_distance(x, y, 1) <= 1


def _names_ok(a, b):
    """First names of two people with the same surname can be one person: the shorter list agrees,
    word by word and in order, with words of the longer ("Clas" / "Claes Fredrik", "Pontus" /
    "C. P.", a person often going by a later first name)."""
    short, long_ = sorted((a, b), key=len)
    if not short:
        return False
    j = 0
    for x in short:
        while j < len(long_) and not _given_ok(x, long_[j]):
            j += 1
        if j == len(long_):
            return False
        j += 1
    # The first names must agree at the start unless the shorter is one name ("Pontus").
    return len(short) == 1 or _given_ok(short[0], long_[0])


def _names_ok_loose(a, b):
    """As _names_ok, but once the first names agree, later ones only need the same initial:
    "Carl Fried: Pechlin" and "Carl Fredric Pechlin" (misread or abbreviated middle names)."""
    if _names_ok(a, b):
        return True
    if len(a) != len(b) or len(a) < 2 or not _given_ok(a[0], b[0]):
        return False
    return all(x[0] == y[0] for x, y in zip(a[1:], b[1:]))


COURT_SHARE = 0.6


def merge_plan(counts, court_count, variants, chosen=()):
    """Which person keys to merge (people keys come from person_key; female "f:" keys stay apart).

    1. Full names with the same surname whose first names agree (_names_ok) become one person,
       labelled with the fullest spelling. Names are taken fullest first, each joining the one
       group whose first name agrees; a name agreeing with two groups ("C. Horn" with Carl Horn
       and Clas Horn) stays apart.
    2. In court records, a bare surname is the person with that surname who has at least
       COURT_SHARE of the full-name mentions in court records (the trial names the accused by
       surname; a stray misread full name should not block it). Elsewhere it stays apart.
    """
    merge, court_merge, preferred, log = {}, {}, {}, []
    by_surname = defaultdict(list)
    for k in counts:
        if not k.startswith("f:"):
            by_surname[k.split()[-1]].append(k)

    def given(k):
        # First names only: a particle is part of the surname ("von Engeström" has none).
        return [w for w in k.split()[:-1] if w not in PARTICLES]

    def rank(k):
        # Most mentioned first: a misread name ("Thurerstens son Bjelke") is rare but looks "full".
        return (counts[k], sum(len(w) > 1 for w in given(k)))

    for surname, keys in by_surname.items():
        full = sorted((k for k in keys if given(k)), key=rank, reverse=True)
        bare = [k for k in keys if not given(k)]  # "Engeström", "von Engeström"
        groups = []  # [head key, [member keys]]
        for k in full:
            # Must agree with every member, so "J. Pettersson" does not join Jonas and Jacob.
            fits = [g for g in groups if all(_names_ok_loose(given(k), given(m)) for m in g[1])]
            if len(fits) == 1:
                fits[0][1].append(k)
            elif not fits:
                groups.append([k, [k]])
            # agreeing with two groups: ambiguous, stays unmerged
        for head, members in groups:
            if len(members) > 1:
                spellings = Counter()  # by the name without titles, so "Baron X" and "Herr X" add up
                for m in members:
                    for n, c in variants[m].items():
                        spellings[strip_titles(n)[1] or n] += c
                    if m != head:
                        merge[m] = head
                # Show the fullest spelling seen more than once (most whole first names, then most
                # common); a one-off is often a misreading.
                # A name the alias file or the king/queen mapping gave wins ("Gustav III").
                preferred[head] = max(spellings, key=lambda n: (
                    n in chosen,
                    spellings[n] >= 2,
                    sum(len(w) > 2 and not w.endswith((".", ":")) for w in strip_titles(n)[1].split()),
                    spellings[n]))
                log.append(("variants", sorted(m for m in members if m != head), head))
        # 2. bare surname in court records
        in_court = Counter()
        for k in full:
            in_court[merge.get(k, k)] += court_count[k]
        in_court = +in_court
        if in_court:
            target, n = in_court.most_common(1)[0]
            if n >= 2 and n / sum(in_court.values()) >= COURT_SHARE:
                for b in bare:
                    if court_count[b]:
                        court_merge[b] = target
                        log.append(("court surname", [b], target))
    return merge, court_merge, preferred, log


class Registry:
    """Canonical names for one kind of entity (people or places)."""

    def __init__(self, folder, aliases, keyfn=key, labelfn=None, people=False):
        self.folder = folder
        self.aliases = aliases
        self.keyfn = keyfn
        self.labelfn = labelfn or (lambda name, k: name)
        self.people = people  # strip titles before alias lookup, map kings, queens and offices
        # People aliases also match in folded spelling, so one line covers "Anckarström"/"Ankarström".
        self.folded_aliases = {spelling_key(k): v for k, v in aliases.items()} if people else {}
        self.variants = defaultdict(Counter)  # key -> spellings seen (observe), most common is shown
        self.sources = defaultdict(set)       # key -> source/... tags of linked records
        self.display = {}            # key -> spelling shown
        self.court_count = Counter()  # key -> mentions in court records (observe)
        self.merge = {}               # key -> key it is merged into (merge_people), in every source
        self.court_merge = {}         # bare surname key -> full-name key, for court records only
        self.preferred = {}           # merged key -> spelling to show (the fullest form)
        self.merge_log = []           # (rule, merged spellings, into)
        self.files = {}              # key -> unique file name
        self.used = set()
        self.records = defaultdict(list)
        self.roles = defaultdict(set)
        self.coords = {}
        self.where = defaultdict(set)  # key -> where/... tags of linked records

    def canonical(self, raw, date=None, court=False):
        name = clean(raw)
        if not name:
            return None
        if key(name) in self.aliases:
            return self.aliases[key(name)] or None
        if self.people:
            rest = strip_titles(name)[1]
            if key(rest) in self.aliases:
                return self.aliases[key(rest)] or None
            word = spelling_key(rest)
            if word in self.folded_aliases:
                return self.folded_aliases[word] or None
            who = royal(word, date, court) or OFFICES.get(word)
            if who:
                return who
        return name

    def observe(self, raw, date=None, court=False):
        """First pass: count spellings, so the note is named after the most common one."""
        name = self.canonical(raw, date, court)
        if name and self.keyfn(name):
            k = self.keyfn(name)
            self.variants[k][name] += 1
            if court:
                self.court_count[k] += 1

    def merge_people(self):
        """After observing, before resolving: merge spelling variants of full names, and in court
        records a bare surname into the only full name with that surname there (see merge_plan)."""
        chosen = {v for v in self.aliases.values() if v} | {who for _, who in KINGS + QUEENS} | set(OFFICES.values())
        self.merge, self.court_merge, self.preferred, self.merge_log = merge_plan(
            {k: sum(v.values()) for k, v in self.variants.items()}, self.court_count, self.variants, chosen)

    def resolve(self, raw, date=None, court=False):
        name = self.canonical(raw, date, court)
        if not name:
            return None
        k = self.keyfn(name)
        if not k:
            return None
        k = self.merge.get(k, k)
        if court:
            k = self.court_merge.get(k, k)
        if k not in self.display:
            if k in self.preferred:
                name = self.preferred[k]
            elif self.variants[k]:
                name = self.variants[k].most_common(1)[0][0]
            name = self.labelfn(name, k)
            self.display[k] = name
            base = fname = safe_filename(name)
            i = 2
            while fname.casefold() in self.used:
                fname = f"{base} ({i})"
                i += 1
            self.used.add(fname.casefold())
            self.files[k] = fname
        return k

    def link(self, k):
        return f"[[{self.folder}/{self.files[k]}|{self.display[k]}]]"


def yaml_value(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(yaml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def frontmatter(fields):
    lines = ["---"]
    lines += [f"{k}: {yaml_value(v)}" for k, v in fields.items()]
    lines.append("---")
    return "\n".join(lines)


def tag(prefix, value):
    slug = re.sub(r"[^\w/-]+", "-", value.strip().lower()).strip("-")
    return f"{prefix}/{slug}" if slug else None


def write_merge_log(people, path):
    """The merges merge_plan made, for review; undo one with a line in the alias file."""
    lines = ["# People merged automatically (tools/build_obsidian_vault.py merge_plan), regenerated on",
             "# every build. A wrong merge: give the person their own name in tools/obsidian_aliases.txt,",
             "# e.g.  Clas Horn -> Clas Horn (Kammarjunkaren)", ""]
    for rule, merged, into in sorted(people.merge_log, key=lambda t: (t[0], t[2])):
        shown = people.preferred.get(into) or people.variants[into].most_common(1)[0][0]
        lines.append(f"{rule:14} {shown}  <-  " + " | ".join(
            people.variants[m].most_common(1)[0][0] if people.variants[m] else m for m in merged))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  {len(people.merge_log)} automatic people merges -> {path}")


def write_graph_settings(vault, search=""):
    """Colour nodes by folder; only written if the vault has no graph settings."""
    settings = vault / ".obsidian" / "graph.json"
    if settings.exists():
        return
    settings.parent.mkdir(parents=True, exist_ok=True)
    groups = [("path:Records", 0x4E79A7), ("path:People", 0xE15759),
              ("path:Places", 0x59A14F), ("path:Issues", 0xBAB0AC)]
    settings.write_text(json.dumps({
        "colorGroups": [{"query": q, "color": {"a": 1, "rgb": c}} for q, c in groups],
        "showTags": False,
        "showOrphans": True,
        "search": search,
    }, indent=2), encoding="utf-8")


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", type=Path, nargs="+", metavar="RECORDS ... VAULT",
                    help="one or more records.json / entries.json files, then the vault folder")
    ap.add_argument("--aliases", type=Path, default=here / "obsidian_aliases.txt")
    ap.add_argument("--graph-filter", default="",
                    help='initial Graph View search for a new vault, e.g. "tag:#where/gamla_stan"')
    ap.add_argument("--suggestions", type=Path, default=here / "obsidian_merge_suggestions.txt",
                    help="where to write surname -> full name merge suggestions")
    args = ap.parse_args()
    if len(args.inputs) < 2:
        ap.error("give at least one records file and the vault folder")
    *record_files, vault = args.inputs

    records = []
    for f in record_files:
        records += json.loads(f.read_text(encoding="utf-8"))
    aliases = load_aliases(args.aliases)
    people = Registry("People", aliases, keyfn=person_key, labelfn=person_label, people=True)
    places = Registry("Places", aliases)
    issues = defaultdict(list)
    for rec in records:
        ctx = record_context(rec)
        for p in rec.get("metadata", {}).get("people") or []:
            for name in split_names(p.get("name") if isinstance(p, dict) else p):
                people.observe(name, *ctx)
        people.observe(rec.get("resident"), *ctx)

    people.merge_people()
    write_merge_log(people, here / "people_merges.txt")

    for folder in GENERATED:
        shutil.rmtree(vault / folder, ignore_errors=True)
        (vault / folder).mkdir(parents=True)

    used_names = set()
    for rec in records:
        meta = rec.get("metadata", {})
        issue = meta.get("issue_date") or rec.get("date") or "undated"
        date = rec.get("date") or issue
        label = clean(rec.get("label")) or rec["id"]

        base = fname = safe_filename(f"{issue} {label}")
        i = 2
        while fname.casefold() in used_names:
            fname = f"{base} ({i})"
            i += 1
        used_names.add(fname.casefold())
        month = issue[:7] if re.match(r"\d{4}-\d{2}", issue) else "undated"
        (vault / "Records" / month).mkdir(exist_ok=True)
        rec_link = f"[[Records/{month}/{fname}|{label}]]"

        person_keys, roles = [], {}
        for p in meta.get("people") or []:
            raw, role = (p.get("name"), p.get("role")) if isinstance(p, dict) else (p, None)
            for name in split_names(raw):
                k = people.resolve(name, *record_context(rec))
                if k and k not in person_keys:
                    person_keys.append(k)
                    if role:
                        roles[k] = role
                        people.roles[k].add(role)
        k = people.resolve(rec.get("resident"), *record_context(rec))
        if k and k not in person_keys:
            person_keys.append(k)

        place_keys = []
        for raw in [rec.get("address"), meta.get("matched_place"), *(meta.get("locations") or [])]:
            k = places.resolve(raw)
            if k and k not in place_keys:
                place_keys.append(k)
        main_place = places.resolve(meta.get("matched_place") or rec.get("address"))
        if main_place and meta.get("geocode_status") == "matched" and rec.get("lat") is not None:
            places.coords.setdefault(main_place, (rec["lat"], rec["lng"]))

        source = tag("source", meta.get("source_paper") or "unknown")
        court = meta.get("record_type") == "Court Protocol"
        for k in person_keys:
            people.records[k].append(rec_link)
            people.sources[k].add(source)
            if meta.get("where"):
                people.where[k].add(tag("where", meta["where"]))
        for k in place_keys:
            places.records[k].append(rec_link)
            if meta.get("where"):
                places.where[k].add(tag("where", meta["where"]))
        issues[issue].append(rec_link)

        tags = ["record", source]
        if meta.get("category"):
            tags.append(tag("category", meta["category"]))
        tags += [tag("theme", t) for t in meta.get("themes") or []]
        if meta.get("where"):
            tags.append(tag("where", meta["where"]))
        if meta.get("crime"):
            tags.append("crime")
        if key(label) in SUSPECT_LABELS:
            tags.append("check/prompt-example")

        fm = frontmatter({
            "id": rec["id"],
            "issue_date": issue,
            "date": date,
            "category": meta.get("category"),
            "themes": meta.get("themes") or [],
            "where": meta.get("where"),
            "address": rec.get("address"),
            "lat": rec.get("lat"),
            "lng": rec.get("lng"),
            "geocode_status": meta.get("geocode_status"),
            "location_approximate": meta.get("location_approximate"),
            "source_paper": meta.get("source_paper"),
            "page": meta.get("page"),
            "archive_ref": meta.get("archive_ref"),
            "crime": meta.get("crime"),
            "fire_cause": meta.get("fire_cause"),
            "parish_event": meta.get("parish_event"),
            "tags": [t for t in tags if t],
        })

        body = [fm, f"# {label}", "",
                f"**{'Session' if court else 'Issue'}:** [[Issues/{issue}|{issue}]] · "
                f"{meta.get('source_paper') or ''}, page {meta.get('page') or '?'}", ""]
        if rec.get("description"):
            body += [rec["description"], ""]
        if person_keys:
            body.append("## People")
            body += [f"- {people.link(k)}" + (f" — {roles[k]}" if k in roles else "")
                     for k in person_keys]
            body.append("")
        if place_keys:
            body.append("## Places")
            body += [f"- {places.link(k)}" for k in place_keys]
            body.append("")
        original = (meta.get("original_spelling") or "").strip()
        if original:
            body.append("> [!quote]- Original text")
            body += [f"> {line}" if line else ">" for line in original.splitlines()]
            body.append("")
        (vault / "Records" / month / f"{fname}.md").write_text("\n".join(body), encoding="utf-8")

    for reg, kind in ((people, "person"), (places, "place")):
        for k, fname in reg.files.items():
            fields = {"type": kind, "name": reg.display[k], "mentions": len(reg.records[k])}
            if reg.roles[k]:
                fields["roles"] = sorted(reg.roles[k])
            if k in reg.coords:
                fields["lat"], fields["lng"] = reg.coords[k]
            # where/ tags let a Graph View filter such as tag:#where/gamla_stan
            # keep the people and places linked to the matching records.
            fields["tags"] = [kind] + sorted(reg.where[k]) + sorted(reg.sources[k])
            body = [frontmatter(fields), f"# {reg.display[k]}", ""]
            if reg.roles[k]:
                body += ["**Roles:** " + "; ".join(sorted(reg.roles[k])), ""]
            body += ["## Mentioned in"] + [f"- {r}" for r in reg.records[k]] + [""]
            (vault / reg.folder / f"{fname}.md").write_text("\n".join(body), encoding="utf-8")

    for date, links in issues.items():
        body = [frontmatter({"type": "issue", "date": date, "records": len(links),
                             "tags": ["issue"]}),
                f"# Issue {date}", ""] + [f"- {r}" for r in links] + [""]
        (vault / "Issues" / f"{safe_filename(date)}.md").write_text("\n".join(body), encoding="utf-8")

    write_graph_settings(vault, args.graph_filter)

    shared = lambda reg: sum(1 for v in reg.records.values() if len(v) > 1)
    print(f"Vault: {vault.resolve()}")
    print(f"  {len(records)} records, {len(issues)} issues")
    print(f"  {len(people.files)} people ({shared(people)} in more than one record)")
    print(f"  {len(places.files)} places ({shared(places)} in more than one record)")
    print(f"  aliases: {len(aliases)} rules from {args.aliases}")

    multi = sorted((k for k, v in people.sources.items() if len(v) > 1), key=lambda k: -len(people.records[k]))
    index = vault / "Connections across sources.md"
    if len(record_files) > 1:
        print(f"  {len(multi)} people in more than one source, listed in {index.name}; most mentioned:")
        for k in multi[:40]:
            print(f"    {people.display[k]} ({len(people.records[k])}: {', '.join(sorted(people.sources[k]))})")
        body = [frontmatter({"type": "index", "people": len(multi), "tags": ["index"]}),
                "# Connections across sources", "",
                "People named in more than one source (generated by tools/build_obsidian_vault.py; "
                "rebuilt on every run). Open a person and use the local graph to see both sides.", "",
                "| Person | Mentions | Sources |", "|---|---|---|"]
        body += [f"| {people.link(k).replace('|', chr(92) + '|')} | {len(people.records[k])} | "
                 f"{', '.join(t.split('/', 1)[1] for t in sorted(people.sources[k]))} |" for k in multi]
        index.write_text("\n".join(body) + "\n", encoding="utf-8")

    # Surname-only names that match the last word of exactly one full name: suggest, don't merge.
    by_last = defaultdict(list)
    for k in people.files:
        words = k.split()
        if len(words) > 1 and not k.startswith("f:"):
            by_last[words[-1]].append(k)
    lines = []
    for k in people.files:
        if " " in k or k.startswith("f:") or len(by_last.get(k, [])) != 1:
            continue
        full = by_last[k][0]
        if any(w in TITLES or w in ROLES for w in full.split()[1:]):  # "X Borgmästaren", "Baron och General"
            continue
        cross = people.sources[k] != people.sources[full]
        lines.append((cross, len(people.records[k]) + len(people.records[full]),
                      f"{people.display[k]} -> {people.display[full]}"))
    lines.sort(key=lambda t: (not t[0], -t[1]))
    args.suggestions.write_text(
        "# Suggested merges: a bare surname and the only full name ending in it.\n"
        "# Copy the lines that are right into tools/obsidian_aliases.txt and re-run the build.\n"
        "# Lines from different sources first (those make new connections), most mentioned first.\n"
        + "".join(f"{line}\n" for _, _, line in lines), encoding="utf-8")
    print(f"  {len(lines)} surname merge suggestions in {args.suggestions}")


if __name__ == "__main__":
    main()
