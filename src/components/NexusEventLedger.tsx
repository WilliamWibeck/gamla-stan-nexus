import {
  Calendar,
  MapPin,
  MapPinOff,
  Newspaper,
  Languages,
  ChevronDown,
  ChevronUp,
  ChevronRight,
} from 'lucide-react'
import { categoryById } from '../lib/nexusCategories'
import { formatEventDate, monthLabel } from '../lib/nexusDates'
import type { PocNode } from '../lib/nexusPoc'
import { modernSpelling } from '../lib/oldSpelling'
import { useEffect, useMemo, useState, type ReactNode } from 'react'

type NexusEventLedgerProps = {
  nodes: PocNode[]
  highlightId: string | null
  onHighlightChange: (id: string | null) => void
  onCollapse?: () => void
  /** Expand this item and scroll to it (a new token re-opens the same item). */
  openRequest?: { id: string; token: number } | null
  /** Filter controls shown under the header. */
  toolbar?: ReactNode
}

function eventDateIso(n: PocNode): string | null {
  if (n.dateStart) return n.dateStart
  const meta = n.metadata || {}
  const inner = (meta.metadata as Record<string, unknown>) || {}
  const d = meta.date ?? meta.year ?? inner.date
  if (typeof d !== 'string') return null
  const match = d.match(/^(\d{4}-\d{2}-\d{2})/)
  return match ? match[1] : null
}

function monthGroupKey(iso: string | null, yearStart: number): string {
  if (iso && iso.length >= 7) return iso.slice(0, 7)
  return `year-${yearStart}`
}

function monthGroupLabel(key: string, yearStart: number): string {
  if (key.startsWith('year-')) return String(yearStart)
  const [y, m] = key.split('-').map(Number)
  if (m >= 1 && m <= 12) return `${monthLabel(m)} ${y}`
  return key
}

const LEDGER_PAGE = 200

const versionButton =
  'rounded border border-stone-700 bg-stone-900 px-2 py-0.5 font-[family-name:var(--font-nexus-mono)] text-[9px] text-stone-400 hover:bg-stone-800 hover:text-stone-200'

export function NexusEventLedger({
  nodes,
  highlightId,
  onHighlightChange,
  onCollapse,
  openRequest = null,
  toolbar = null,
}: NexusEventLedgerProps) {
  const events = useMemo(
    () =>
      nodes
        .filter((n) => n.kind === 'event' && !n.ghost)
        .sort(
          (a, b) =>
            (eventDateIso(a) ?? '').localeCompare(eventDateIso(b) ?? '') ||
            a.name.localeCompare(b.name),
        ),
    [nodes],
  )

  // A year can hold tens of thousands of notices: render them a page at a time.
  // Only a window [start, end) is rendered; it resets whenever the list itself changes
  // (new filter, year or month). Opening an item far down moves the window rather than
  // growing it, so the page never renders thousands of items at once.
  const [windowFor, setWindowFor] = useState({ events, start: 0, end: LEDGER_PAGE })
  const { start, end } = windowFor.events === events ? windowFor : { start: 0, end: LEDGER_PAGE }
  const setWindow = (s: number, e: number) => setWindowFor({ events, start: Math.max(0, s), end: Math.min(events.length, e) })
  const shown = useMemo(() => events.slice(start, end), [events, start, end])
  const totalByGroup = useMemo(() => {
    const counts = new Map<string, number>()
    for (const event of events) {
      const key = monthGroupKey(eventDateIso(event), event.yearStart)
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    return counts
  }, [events])

  const groupedEvents = useMemo(() => {
    const groups = new Map<string, PocNode[]>()
    for (const event of shown) {
      const iso = eventDateIso(event)
      const key = monthGroupKey(iso, event.yearStart)
      const list = groups.get(key) ?? []
      list.push(event)
      groups.set(key, list)
    }
    return [...groups.entries()]
  }, [shown])

  const useMonthGroups = totalByGroup.size > 1

  const [expandedId, setExpandedId] = useState<string | null>(null)
  // The printed text always comes first; another version is opened per item.
  const [version, setVersion] = useState<{ id: string; kind: 'spelling' | 'modern' } | null>(null)

  // Opened from outside (e.g. a notice clicked in a map popup): expand it, make sure it is
  // within the rendered page, then scroll to it once it is in the DOM.
  const [handledToken, setHandledToken] = useState<number | null>(null)
  const [scrollTo, setScrollTo] = useState<string | null>(null)
  if (openRequest && openRequest.token !== handledToken) {
    setHandledToken(openRequest.token)
    const index = events.findIndex((e) => e.id === openRequest.id)
    if (index >= 0) {
      setExpandedId(openRequest.id)
      setVersion(null)
      if (index < start || index >= end) {
        const s = Math.max(0, index - 20)
        setWindowFor({ events, start: s, end: Math.min(events.length, s + LEDGER_PAGE) })
      }
      setScrollTo(openRequest.id)
    }
  }
  useEffect(() => {
    if (!scrollTo) return
    document
      .querySelector(`[data-ledger-id="${CSS.escape(scrollTo)}"]`)
      ?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [scrollTo, start, end])

  const handleToggleExpand = (id: string) => {
    setVersion(null)
    if (expandedId === id) {
      setExpandedId(null)
    } else {
      setExpandedId(id)
      onHighlightChange(id)
    }
  }

  const renderEvent = (event: PocNode) => {
    const isHighlighted = highlightId === event.id
    const isExpanded = expandedId === event.id
    const hasCoords = event.lat !== null && event.lng !== null
    const category = categoryById(event.category)

    const meta = event.metadata || {}
    const description = meta.description as string
    const innerMeta = (meta.metadata as Record<string, unknown>) || {}
    const originalSpelling = innerMeta.original_spelling as string
    const date = formatEventDate(eventDateIso(event), event.yearStart)
    const showModern = Boolean(description) && (!originalSpelling || (version?.id === event.id && version.kind === 'modern'))
    const respelled =
      isExpanded && originalSpelling
        ? modernSpelling(originalSpelling, Array.isArray(innerMeta.people) ? (innerMeta.people as string[]) : [])
        : null
    const showSpelling = respelled !== null && version?.id === event.id && version.kind === 'spelling'

    return (
      <li key={event.id} data-ledger-id={event.id} className="flex flex-col scroll-mt-10">
        <button
          type="button"
          onClick={() => handleToggleExpand(event.id)}
          onMouseEnter={() => !isExpanded && onHighlightChange(event.id)}
          onMouseLeave={() => !isExpanded && onHighlightChange(null)}
          className={`group flex w-full flex-col gap-1.5 px-4 py-3.5 text-left transition-colors ${
            isHighlighted || isExpanded ? 'bg-violet-950/20' : 'hover:bg-stone-900/40'
          }`}
        >
          <div className="flex items-start justify-between gap-3">
            <span
              className={`font-[family-name:var(--font-nexus-serif)] text-[13px] leading-snug transition-colors ${
                isHighlighted || isExpanded ? 'text-violet-200' : 'text-stone-300 group-hover:text-stone-100'
              }`}
            >
              {event.name}
            </span>
            <div className="flex items-center gap-2">
              {hasCoords ? (
                <MapPin className="size-3 shrink-0 text-cyan-500/60" aria-hidden />
              ) : (
                <MapPinOff className="size-3 shrink-0 text-stone-600" aria-hidden />
              )}
              {isExpanded ? (
                <ChevronUp className="size-3 text-stone-500" />
              ) : (
                <ChevronDown className="size-3 text-stone-500" />
              )}
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="flex items-center gap-1.5">
              <Calendar className="size-3 text-stone-500" aria-hidden />
              <span className="font-[family-name:var(--font-nexus-mono)] text-[10px] tabular-nums text-stone-500">
                {date}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              <span
                aria-hidden
                className="size-1.5 rounded-full"
                style={{ background: category.color, boxShadow: `0 0 4px ${category.color}` }}
              />
              <span
                className="font-[family-name:var(--font-nexus-mono)] text-[9px] uppercase tracking-wider"
                style={{ color: category.color }}
              >
                {category.label}
              </span>
            </div>
          </div>
        </button>

        {isExpanded && (
          <div className="border-t border-stone-800/30 bg-stone-950/40 px-4 py-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-stone-500">
                <Languages className="size-3" />
                <span className="font-[family-name:var(--font-nexus-mono)] text-[9px] uppercase tracking-wider">
                  {showSpelling
                    ? 'Modern spelling'
                    : showModern && originalSpelling
                      ? 'Modern Swedish · machine-written'
                      : 'As printed'}
                </span>
              </div>
              <div className="flex gap-1.5">
                {respelled !== null && (
                  <button
                    type="button"
                    onClick={() => setVersion(showSpelling ? null : { id: event.id, kind: 'spelling' })}
                    className={versionButton}
                  >
                    {showSpelling ? 'Show printed text' : 'Modern spelling'}
                  </button>
                )}
                {originalSpelling && description && (
                  <button
                    type="button"
                    onClick={() => setVersion(showModern ? null : { id: event.id, kind: 'modern' })}
                    className={versionButton}
                  >
                    {showModern ? 'Show printed text' : 'Modern Swedish'}
                  </button>
                )}
              </div>
            </div>

            <p
              className={`font-[family-name:var(--font-nexus-serif)] text-[12px] leading-relaxed text-stone-300 ${showModern || showSpelling ? '' : 'italic'}`}
            >
              {showSpelling ? respelled : showModern ? description : originalSpelling || 'No description available.'}
            </p>
            {showSpelling && (
              <p className="mt-2 font-[family-name:var(--font-nexus-mono)] text-[10px] leading-relaxed text-stone-500">
                Only the spelling is changed, by fixed rules. Reading errors from the scan are still there.
              </p>
            )}
            {showModern && originalSpelling && (
              <p className="mt-2 font-[family-name:var(--font-nexus-mono)] text-[10px] leading-relaxed text-amber-200/80">
                Written by a language model, which may have guessed. Check names, places and meaning against the printed text.
              </p>
            )}

            {typeof innerMeta.scan_crop_url === 'string' && (
              <a
                href={typeof innerMeta.scan_page_url === 'string' ? innerMeta.scan_page_url : innerMeta.scan_crop_url}
                target="_blank"
                rel="noreferrer"
                onClick={(e) => e.stopPropagation()}
                className="mt-3 block"
                title="Open the whole page (KB)"
              >
                <img
                  src={innerMeta.scan_crop_url}
                  alt="The notice as printed"
                  loading="lazy"
                  className="w-full rounded border border-stone-800/60 bg-stone-200/90"
                />
                <span className="mt-1 block font-[family-name:var(--font-nexus-mono)] text-[9px] text-stone-500">
                  {typeof innerMeta.source_paper === 'string' ? innerMeta.source_paper : 'Scan'}
                  {typeof innerMeta.page === 'number' ? `, page ${innerMeta.page}` : ''} · open whole page (KB)
                </span>
              </a>
            )}

            {(typeof innerMeta.record_type === 'string' ||
              typeof innerMeta.crime === 'string' ||
              typeof innerMeta.suspect === 'string' ||
              typeof innerMeta.victim === 'string' ||
              typeof innerMeta.fire_cause === 'string' ||
              typeof innerMeta.damage_level === 'string' ||
              typeof innerMeta.parish_event === 'string') && (
              <div className="mt-3 flex flex-wrap gap-2 text-[10px] font-[family-name:var(--font-nexus-mono)] text-stone-400">
                {typeof innerMeta.record_type === 'string' && innerMeta.record_type && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Doc: <span className="text-violet-300">{innerMeta.record_type}</span>
                  </span>
                )}
                {typeof innerMeta.crime === 'string' && innerMeta.crime && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Crime: <span className="text-red-300">{innerMeta.crime}</span>
                  </span>
                )}
                {typeof innerMeta.suspect === 'string' && innerMeta.suspect && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Suspect: <span className="text-stone-300">{innerMeta.suspect}</span>
                  </span>
                )}
                {typeof innerMeta.victim === 'string' && innerMeta.victim && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Victim: <span className="text-stone-300">{innerMeta.victim}</span>
                  </span>
                )}
                {typeof innerMeta.fire_cause === 'string' && innerMeta.fire_cause && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Cause: <span className="text-orange-300">{innerMeta.fire_cause}</span>
                  </span>
                )}
                {typeof innerMeta.damage_level === 'string' && innerMeta.damage_level && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Damage: <span className="text-stone-300">{innerMeta.damage_level}</span>
                  </span>
                )}
                {typeof innerMeta.parish_event === 'string' && innerMeta.parish_event && (
                  <span className="rounded border border-stone-800/60 bg-stone-900 px-2 py-0.5">
                    Event: <span className="text-emerald-300">{innerMeta.parish_event}</span>
                  </span>
                )}
              </div>
            )}

            {!hasCoords && (
              <div className="mt-4 rounded border border-stone-800/50 bg-stone-900/30 px-3 py-2">
                <p className="font-[family-name:var(--font-nexus-mono)] text-[9px] leading-relaxed text-stone-500">
                  Geographic context: Mentions{' '}
                  <span className="text-stone-400">{(meta.address as string) || 'Unknown location'}</span>.
                  Precise coordinates currently being determined from archival cross-referencing.
                </p>
              </div>
            )}
          </div>
        )}
      </li>
    )
  }

  return (
    <div className="flex h-full flex-col bg-[#070608]/40 backdrop-blur-md">
      <header className="flex shrink-0 items-center gap-2 border-b border-stone-800/50 px-4 py-3">
        <Newspaper className="size-4 text-violet-400" aria-hidden />
        <div className="min-w-0">
          <h2 className="font-[family-name:var(--font-nexus-serif)] text-sm font-semibold tracking-wide text-stone-200">
            Notices
          </h2>
          <p className="font-[family-name:var(--font-nexus-mono)] text-[8px] uppercase tracking-[0.14em] text-stone-600">
            Tidningsnotiser
          </p>
        </div>
        <span className="ml-auto font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-500">
          {events.length}
        </span>
        {onCollapse && (
          <button
            type="button"
            onClick={onCollapse}
            title="Collapse notices"
            className="rounded border border-stone-700/70 bg-stone-950/80 p-1.5 text-stone-400 transition-colors hover:border-stone-600 hover:text-stone-100"
          >
            <ChevronRight className="size-3.5 max-md:rotate-90" aria-hidden />
          </button>
        )}
      </header>

      {toolbar}

      <div className="custom-scrollbar flex-1 overflow-x-hidden overflow-y-auto">
        {start > 0 && (
          <div className="flex justify-center border-b border-stone-800/30 px-4 py-3">
            <button
              type="button"
              onClick={() => setWindow(start - LEDGER_PAGE, end)}
              className="rounded border border-stone-700 bg-stone-900 px-3 py-1 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-300 hover:bg-stone-800 hover:text-stone-100"
            >
              Show {Math.min(LEDGER_PAGE, start).toLocaleString('sv-SE')} earlier ({start.toLocaleString('sv-SE')} hidden)
            </button>
          </div>
        )}
        {events.length === 0 ? (
          <div className="flex h-full items-center justify-center p-8 text-center">
            <p className="font-[family-name:var(--font-nexus-mono)] text-[11px] leading-relaxed text-stone-600">
              No active events found for this time period or dossier.
            </p>
          </div>
        ) : useMonthGroups ? (
          <div className="divide-y divide-stone-800/30">
            {groupedEvents.map(([key, group]) => (
              <section key={key}>
                <div className="sticky top-0 z-10 border-b border-stone-800/40 bg-[#070608]/95 px-4 py-2 backdrop-blur-sm">
                  <h3 className="font-[family-name:var(--font-nexus-mono)] text-[9px] uppercase tracking-[0.16em] text-stone-500">
                    {monthGroupLabel(key, group[0]?.yearStart ?? 0)}
                    <span className="ml-2 text-stone-600">{totalByGroup.get(key) ?? group.length}</span>
                  </h3>
                </div>
                <ul className="divide-y divide-stone-800/20">{group.map(renderEvent)}</ul>
              </section>
            ))}
          </div>
        ) : (
          <ul className="divide-y divide-stone-800/30">{shown.map(renderEvent)}</ul>
        )}
        {end < events.length && (
          <div className="flex flex-col items-center gap-1.5 px-4 py-4">
            <button
              type="button"
              onClick={() => setWindow(start, end + LEDGER_PAGE)}
              className="rounded border border-stone-700 bg-stone-900 px-3 py-1 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-300 hover:bg-stone-800 hover:text-stone-100"
            >
              Show {Math.min(LEDGER_PAGE, events.length - end).toLocaleString('sv-SE')} more
            </button>
            <span className="font-[family-name:var(--font-nexus-mono)] text-[9px] text-stone-600">
              {(start + 1).toLocaleString('sv-SE')}–{end.toLocaleString('sv-SE')} of {events.length.toLocaleString('sv-SE')} shown · pick a month to narrow the list
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
