/**
 * Newspaper notices from the OCR pipeline (built by tools/build_notices.py into public/notices/).
 *
 * Notices are kept apart from nexus_master.json on purpose: a year holds tens of thousands of them,
 * too many for the master graph. They feed the street layer on the map and, for one month at a time,
 * the notice ledger.
 */
import type { CategoryId } from './nexusCategories'
import type { PocNode } from './nexusPoc'

export type Notice = {
  id: string
  /** Issue date, YYYY-MM-DD. */
  date: string
  /** A date the text itself refers to, if the model found one. */
  mentioned: string | null
  paper: string | null
  page: number | null
  category: CategoryId
  /** Rough area from the text: gamla_stan / elsewhere / unknown. */
  where: 'gamla_stan' | 'elsewhere' | 'unknown'
  /** Street or place the notice was matched to (street level, not the house). */
  place: string | null
  /** Register id of the place, and why the notice is there: it happened there, the place is just
   *  named, or it is only where to reply or claim (the paper's shop, a shop taking lost items). */
  placeId?: string | null
  placeRole?: 'event' | 'mentioned' | 'reply' | null
  lat: number | null
  lng: number | null
  label: string
  /** OCR text, 1700s spelling as printed. */
  text: string
  /** The same notice in modern Swedish, written by an LLM (ocr_pipeline/stage3_modernize.py). */
  modern?: string
  people: string[]
  /** KB IIIF image service for the page; append e.g. /full/800,/0/default.jpg */
  scan: string | null
  image: string | null
  /** The notice's box on the page, in pageSize pixels: [x0, y0, x1, y1]. */
  bbox: [number, number, number, number] | null
  pageSize: [number, number] | null
  ocrConf: number | null
  /** Above 0: a printed rule inside the notice, so probably two items joined. */
  spansSeparator: number
}

export type NoticeIndex = { years: { year: number; count: number; placed: number }[] }

let indexPromise: Promise<NoticeIndex> | null = null
const yearCache = new Map<number, Promise<Notice[]>>()

export function loadNoticeIndex(): Promise<NoticeIndex> {
  indexPromise ??= fetch('/notices/index.json')
    .then((r) => (r.ok ? (r.json() as Promise<NoticeIndex>) : { years: [] }))
    .catch(() => ({ years: [] }))
  return indexPromise
}

export function loadNoticeYear(year: number): Promise<Notice[]> {
  let p = yearCache.get(year)
  if (!p) {
    p = fetch(`/notices/${year}.json`)
      .then((r) => (r.ok ? (r.json() as Promise<Notice[]>) : []))
      .catch(() => [])
    yearCache.set(year, p)
  }
  return p
}

/**
 * Below this OCR confidence most notices are word salad, so they are hidden unless asked for.
 * Set by reading the 1792 notices on both sides of it: it hides 577 of 26,861.
 */
const READABLE_CONF = 0.6

export function isDamaged(n: Notice): boolean {
  return n.ocrConf !== null && n.ocrConf < READABLE_CONF
}

export function filterNotices(
  notices: Notice[],
  month: number | null,
  activeCategories: Set<CategoryId>,
): Notice[] {
  const mm = month == null ? null : String(month).padStart(2, '0')
  return notices.filter(
    (n) =>
      (mm == null || n.date.slice(5, 7) === mm) &&
      (activeCategories.size === 0 || activeCategories.has(n.category)),
  )
}

export function noticeMonthCounts(notices: Notice[]): Record<number, number> {
  const out: Record<number, number> = {}
  for (const n of notices) {
    const m = Number(n.date.slice(5, 7))
    out[m] = (out[m] ?? 0) + 1
  }
  return out
}

/** Per place: how many notices, split by category, and the newest few for the popup. */
export type PlaceTally = {
  place: string
  total: number
  byCategory: Partial<Record<CategoryId, number>>
  top: CategoryId
  samples: Pick<Notice, 'id' | 'date' | 'label' | 'category'>[]
}

export function tallyByPlace(notices: Notice[], samplesPerPlace = 25): Map<string, PlaceTally> {
  const out = new Map<string, PlaceTally>()
  for (const n of notices) {
    if (!n.place) continue
    let t = out.get(n.place)
    if (!t) {
      t = { place: n.place, total: 0, byCategory: {}, top: n.category, samples: [] }
      out.set(n.place, t)
    }
    t.total += 1
    t.byCategory[n.category] = (t.byCategory[n.category] ?? 0) + 1
    if (t.samples.length < samplesPerPlace) t.samples.push(n)
  }
  for (const t of out.values()) {
    t.top = (Object.entries(t.byCategory) as [CategoryId, number][]).sort((a, b) => b[1] - a[1])[0][0]
  }
  return out
}

/** IIIF address of the notice cut out of its page, or null without scan data. */
export function noticeCropUrl(n: Notice, width = 800): string | null {
  if (!n.scan || !n.bbox || !n.pageSize) return null
  const [w, h] = n.pageSize
  const [x0, y0, x1, y1] = n.bbox
  const pct = (v: number) => (Math.max(0, v) * 100).toFixed(2)
  return `${n.scan}/pct:${pct(x0 / w)},${pct(y0 / h)},${pct((x1 - x0) / w)},${pct((y1 - y0) / h)}/${width},/0/default.jpg`
}

export function noticePageUrl(n: Notice, width = 1600): string | null {
  return n.scan ? `${n.scan}/full/${width},/0/default.jpg` : null
}

/** Shape the notice ledger understands. Notices are never put on the map as markers. */
export function noticeToPocNode(n: Notice): PocNode {
  const year = Number(n.date.slice(0, 4))
  return {
    id: `notice:${n.id}`,
    name: n.label || n.text.slice(0, 60),
    kind: 'event',
    category: n.category,
    lat: n.lat,
    lng: n.lng,
    yearStart: year,
    yearEnd: year,
    dateStart: n.date,
    themes: [],
    markerType: 'event',
    metadata: {
      date: n.date,
      address: n.place ?? undefined,
      description: n.modern ?? '',
      metadata: {
        source_paper: n.paper,
        page: n.page,
        original_spelling: n.text,
        people: n.people,
        archive_ref: n.image,
        scan_crop_url: noticeCropUrl(n),
        scan_page_url: noticePageUrl(n),
        ocr_conf: n.ocrConf,
        spans_separator: n.spansSeparator,
      },
    },
  }
}

/** Filters from the notices panel. Search, area and "has a street" also shape the map layer. */
export type NoticeFilter = {
  query: string
  area: 'all' | Notice['where']
  /** Only notices placed on this street or place (list only). */
  place: string | null
  withStreet: boolean
  /** Leave notices off the map whose only place is a reply address. */
  hideReplies: boolean
  /** Also show notices whose scan was read too poorly to understand (see isDamaged). */
  showDamaged: boolean
}

export const EMPTY_NOTICE_FILTER: NoticeFilter = { query: '', area: 'all', place: null, withStreet: false, hideReplies: false, showDamaged: false }

export function noticeFilterActive(f: NoticeFilter): boolean {
  return f.query.trim() !== '' || f.area !== 'all' || f.place !== null || f.withStreet || f.hideReplies || f.showDamaged
}

/**
 * Lower-case and even out 1700s spelling so a modern search finds old forms:
 * w→v ("wid" = "vid"), long s, ß, and the OCR's "sz".
 */
export function normalizeForSearch(text: string): string {
  return text
    .toLowerCase()
    .replace(/ſ/g, 's')
    .replace(/ß/g, 'ss')
    .replace(/w/g, 'v')
    .replace(/[-=]\s*\n\s*/g, '')
    .replace(/\s+/g, ' ')
}

/** Every term must appear (in label or text). */
export function makeNoticeMatcher(query: string): ((haystack: string) => boolean) | null {
  const terms = normalizeForSearch(query).split(' ').filter(Boolean)
  if (terms.length === 0) return null
  return (haystack) => terms.every((t) => haystack.includes(t))
}

/** Normalised search text per notice, built once per year. */
export function buildSearchIndex(notices: Notice[]): Map<string, string> {
  return new Map(notices.map((n) => [n.id, normalizeForSearch(`${n.label} ${n.text} ${n.place ?? ''}`)]))
}

export function applyNoticeFilter(
  notices: Notice[],
  f: NoticeFilter,
  index: Map<string, string>,
  { ignorePlace = false } = {},
): Notice[] {
  const match = makeNoticeMatcher(f.query)
  // Hidden reply addresses: keep the notice in the list, but unplaced.
  const shown = f.hideReplies
    ? notices.map((n) => (n.placeRole === 'reply' ? { ...n, place: null, lat: null, lng: null } : n))
    : notices
  return shown.filter(
    (n) =>
      (f.showDamaged || !isDamaged(n)) &&
      (f.area === 'all' || n.where === f.area) &&
      (!f.withStreet || n.place !== null) &&
      (ignorePlace || f.place === null || n.place === f.place) &&
      (!match || match(index.get(n.id) ?? '')),
  )
}
