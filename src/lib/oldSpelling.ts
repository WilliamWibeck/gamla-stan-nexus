/**
 * Modern spelling for the 1792 notices, by fixed rules only: "hwit" → "vit", "adreß" → "adress".
 *
 * No word is swapped for another, added or removed, so the rules cannot invent anything. Words they
 * do not know, OCR mistakes included, stay as printed. Names of people are left alone.
 */

/** Whole words the letter rules below do not reach. Old spelling (lower case) → modern spelling. */
const WORDS = new Map(
  `at:att et:ett til:till up:upp sit:sitt alt:allt af:av utaf:utav wil:vill skal:skall
  innom:inom innan:innan straxt:strax aldeles:alldeles eljest:eljest hälst:helst mäst:mest mäste:mesta
  des:dess mera:mera flere:flera twänne:tvenne twenne:tvenne altid:alltid altså:alltså nu:nu
  blef:blev lif:liv half:halv tjuf:tjuv sjelf:själv sjelfwa:själva sjelfwe:själve bref:brev gref:grev skref:skrev
  gaf:gav stuf:stuv halft:halvt häraf:härav däraf:därav hwaraf:varav
  derom:därom deruti:däruti derefter:därefter dertil:därtill härtil:härtill därtil:därtill hwartil:vartill
  januarii:januari februarii:februari martii:mars maji:maj junii:juni julii:juli october:oktober
  wärkelig:verklig wärkeligen:verkligen afwen:afwen afwan:afwan
  ängelsk:engelsk ängelska:engelska ängelskt:engelskt fransysk:fransk fransyska:franska fransyskt:franskt
  contoir:kontor contoiret:kontoret contor:kontor contoret:kontoret auction:auktion auctionen:auktionen auctioner:auktioner
  auctions:auktions condition:kondition conditionen:konditionen comedie:komedi concert:konsert concerten:konserten
  capitain:kapten capitainen:kaptenen doctor:doktor doctorn:doktorn act:akt acter:akter actör:aktör
  recommenderad:rekommenderad recommenderade:rekommenderade accordera:ackordera accorderas:ackorderas
  publique:publik fabrique:fabrik fabriquen:fabriken musique:musik musiquen:musiken
  meubler:möbler meubel:möbel meublerad:möblerad meublerade:möblerade meubleradt:möblerat porcellain:porslin porcellin:porslin porcellins:porslins
  thee:te caffe:kaffe caffé:kaffe socker:socker söcker:socker
  järn:järn jern:järn hjelp:hjälp hjelpa:hjälpa tjenst:tjänst tjenstgöra:tjänstgöra
  ordenteligen:ordentligen ordentelig:ordentlig
  wacker:vacker partie:parti partiet:partiet theatren:teatern theater:teater
  afledne:avlidne aflidne:avlidne afton:afton aftonen:aftonen hafre:havre hafra:havre
  drottningegatan:drottninggatan göthgatan:götgatan skepsbron:skeppsbron upsala:uppsala götheborg:göteborg
  lißpund:lispund lißpundet:lispundet lißp:lisp stadsens:stadens konungens:konungens`
    .split(/\s+/)
    .map((pair) => pair.split(':') as [string, string]),
)

/** A name of a street, square or building: safe to respell although it is capitalised. */
const PLACE = /(gatan|gatorna|gränd|gränden|torget|torg|bron|brinken|backen|backe|kyrkan|kyrka|malmen|malm|landet|holmen|huset)$/i

/** Capitalised words that are ordinary words in the notices, not names. */
const COMMON = /^(w(ed|id|i|äl|ill|ar|ara|ore|agn|agnar|agns|aktmästare|aktmästaren|atten|in|iner|ind|ecka|inter|intern|åning|åningen|änster|ictualie|ictualieboden|aror|äg|ägen|issa|ist|idare|ård|ärde|örd|älborne|älborna|äderlek)|hw(ad|ar|ar[a-zåäö]+|it[a-zåäö]*|ilk[a-zåäö]+|em|ete[a-zåäö]*|alf[a-zåäö]*)|qw(arter|arn|inna|arteret)|swar|swart|swarta|swensk|swenska|sw(än|en)sk.*|sil[f]?wer|af(?!wen|ri|gh).*|öfwer.*|äfwen|twå|twänne|gif(t|wes|wa)|adre(ß|sz).*|up.*|til(?!son).*|swea|swerige.*|swagöl|swin|elfwa|landt?wäg|bewis.*|gewär.*|grefw(e|en|innan?)|bränwin.*|hof(wet|wets)|skrifw.*|hufwud.*|tjufw.*|dufw[ao].*|knifw.*|twätt.*|handtwärk.*|qwin.*|qwarn.*|windrufw.*|lefwern.*|\p{L}+(ß\p{L}*|wagnar|wagnen|wagn|qwarnar|qwarnen|qwarn|skrifwaren?|waktaren?))$/iu

/** Words with too little Swedish in them to respell: book lists in German or French. */
const FOREIGN = /(?<![\p{L}])(und|für|auf|zur|zum|nebst|einer|eine|pour|dans|avec|les|sur|aux|with|which|between|your|from)(?![\p{L}])/giu

function letterRules(word: string): string {
  return word
    .replace(/^alfwar/, 'allvar')
    .replace(/^handt(?=w)/, 'hant')
    .replace(/wigt/, 'vikt')
    .replace(/^afw(?=[aiä])/, 'avv')
    .replace(/(?<!tand|hufwud|bröst|ref)wärk/, 'verk')
    .replace(/^(pålit|skick|besked|tilräck|förträff|möj|betyd)elig/, '$1lig')
    .replace(/fw|hw|w/g, 'v')
    .replace(/qv/g, 'kv')
    .replace(/(?<=[a-zåäöé])(ß|sz)/g, 'ss')
    .replace(/sss/g, 'ss')
    .replace(/(?<=.{3})adt$/, 'at')
    .replace(/(?<=[aeiouyåäö])dt$/, 'tt')
    .replace(/(?<=[lnr])dt$/, 't')
    .replace(/^af(?=[bdghklmnrs]|t(ag|al|r|ryck|vätt))(?!ri|gh?an)/, 'av')
    .replace(/^til(?=[bdfghkmnprstv])/, 'till')
    .replace(/^up(?=[bdfghklmnrstvåäö])/, 'upp')
}

/** Give `modern` the capitals of `old`: "Hwit" → "Vit", "WID" → "VID". */
function likeCase(old: string, modern: string): string {
  if (old.length > 1 && old === old.toUpperCase()) return modern.toUpperCase()
  return old[0] === old[0].toUpperCase() ? modern[0].toUpperCase() + modern.slice(1) : modern
}

/** The text in modern spelling, or null when the rules change nothing (or the text is not Swedish). */
export function modernSpelling(text: string, people: string[] = []): string | null {
  if ((text.match(FOREIGN) ?? []).length >= 2) return null
  const names = new Set(people.flatMap((p) => p.split(/[^\p{L}]+/u)).filter((w) => w && w[0] !== w[0].toLowerCase()))
  // A word split over two lines in print is one word.
  const joined = text.replace(/(?<=\p{L})[=¬-]\s*\n\s*(?=\p{Ll})/gu, '').replace(/(?<=\p{L})=(?=\p{L})/gu, '-')
  let changed = false
  const out = joined.replace(/\p{L}+|[^\p{L}]+/gu, (part) => {
    if (!/\p{L}/u.test(part)) return part
    const low = part.toLowerCase()
    const capital = part[0] !== low[0]
    if (part.length === 1 || names.has(part)) return part
    // A capital can mark a name, so only words known not to be one are respelled.
    if (capital && !(WORDS.has(low) || PLACE.test(low) || COMMON.test(low))) return part
    const modern = likeCase(part, WORDS.get(low) ?? letterRules(low))
    if (modern !== part) changed = true
    return modern
  })
  return changed ? out : null
}
