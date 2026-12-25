import { Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import { EMPTY_NOTICE_FILTER, noticeFilterActive, type NoticeFilter } from '../lib/notices'

type Props = {
  filter: NoticeFilter
  onChange: (next: NoticeFilter) => void
  /** Streets and places in the current notices, busiest first. */
  places: { place: string; count: number }[]
  /** Notices matching right now, before paging. */
  matching: number
  /** Notices in this period too poorly read to show by default. */
  damaged: number
}

const AREAS: { id: NoticeFilter['area']; label: string; title: string }[] = [
  { id: 'all', label: 'All', title: 'Every notice' },
  { id: 'gamla_stan', label: 'Gamla Stan', title: 'The text places it in the old town' },
  { id: 'elsewhere', label: 'Elsewhere', title: 'Norrmalm, Södermalm, Ladugårdslandet …' },
  { id: 'unknown', label: 'Unknown', title: 'No place could be told from the text' },
]

const chip = (active: boolean) =>
  `rounded border px-1.5 py-0.5 font-[family-name:var(--font-nexus-mono)] text-[9px] transition-colors ${
    active
      ? 'border-amber-600/70 bg-amber-950/50 text-amber-100'
      : 'border-stone-800 bg-stone-950/60 text-stone-400 hover:border-stone-600 hover:text-stone-200'
  }`

/** Search and filters at the top of the notices panel. */
export function NoticeFilters({ filter, onChange, places, matching, damaged }: Props) {
  // Typing updates the box at once and the filter after a short pause.
  const [draft, setDraft] = useState(filter.query)
  const [draftFor, setDraftFor] = useState(filter.query)
  if (filter.query !== draftFor) {
    setDraftFor(filter.query)
    setDraft(filter.query)
  }
  useEffect(() => {
    if (draft === filter.query) return
    const timer = setTimeout(() => onChange({ ...filter, query: draft }), 250)
    return () => clearTimeout(timer)
  }, [draft, filter, onChange])

  return (
    <div className="flex shrink-0 flex-col gap-2 border-b border-stone-800/50 px-4 py-2.5">
      <div className="flex items-center gap-1.5 rounded border border-stone-800 bg-stone-950/70 px-2 py-1 focus-within:border-stone-600">
        <Search className="size-3 shrink-0 text-stone-500" aria-hidden />
        <input
          type="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Search notices — e.g. hund, snusdosa, Nyvart"
          className="min-w-0 flex-1 bg-transparent font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200 placeholder:text-stone-600 focus:outline-none"
        />
        {draft && (
          <button type="button" onClick={() => setDraft('')} title="Clear search" className="text-stone-500 hover:text-stone-200">
            <X className="size-3" aria-hidden />
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1">
        {AREAS.map((a) => (
          <button
            key={a.id}
            type="button"
            title={a.title}
            onClick={() => onChange({ ...filter, area: a.id })}
            className={chip(filter.area === a.id)}
          >
            {a.label}
          </button>
        ))}
        <button
          type="button"
          title="Only notices placed on a named street or place"
          onClick={() => onChange({ ...filter, withStreet: !filter.withStreet })}
          className={chip(filter.withStreet)}
        >
          Has street
        </button>
        <button
          type="button"
          title="Leave notices off the map when their only place is where to reply or claim (e.g. the paper's shop)"
          onClick={() => onChange({ ...filter, hideReplies: !filter.hideReplies })}
          className={chip(filter.hideReplies)}
        >
          No reply addresses
        </button>
        {damaged > 0 && (
          <button
            type="button"
            title="Also show notices the computer could barely read. Open one to see the scanned page."
            onClick={() => onChange({ ...filter, showDamaged: !filter.showDamaged })}
            className={chip(filter.showDamaged)}
          >
            Show unreadable ({damaged.toLocaleString('sv-SE')})
          </button>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        <select
          value={filter.place ?? ''}
          onChange={(e) => onChange({ ...filter, place: e.target.value || null })}
          className="min-w-0 flex-1 rounded border border-stone-800 bg-stone-950/70 px-1.5 py-1 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-300 focus:border-stone-600 focus:outline-none"
        >
          <option value="">Any street or place</option>
          {filter.place && !places.some((p) => p.place === filter.place) && (
            <option value={filter.place}>{filter.place} (0)</option>
          )}
          {places.map((p) => (
            <option key={p.place} value={p.place}>
              {p.place} ({p.count})
            </option>
          ))}
        </select>
        {noticeFilterActive(filter) && (
          <button
            type="button"
            onClick={() => {
              setDraft('')
              onChange(EMPTY_NOTICE_FILTER)
            }}
            className="shrink-0 rounded border border-stone-700 bg-stone-900 px-2 py-1 font-[family-name:var(--font-nexus-mono)] text-[9px] text-stone-300 hover:bg-stone-800 hover:text-stone-100"
          >
            Clear
          </button>
        )}
      </div>
      {noticeFilterActive(filter) && (
        <p className="font-[family-name:var(--font-nexus-mono)] text-[9px] text-stone-500">
          {matching.toLocaleString('sv-SE')} notice{matching === 1 ? '' : 's'} match
          {filter.query.trim() ? ' · search ignores w/v and long-s spelling' : ''}
        </p>
      )}
    </div>
  )
}
