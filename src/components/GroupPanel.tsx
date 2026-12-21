import { GitCompareArrows, X } from 'lucide-react'
import { useState } from 'react'

import {
  CLUSTER_COLORS,
  OTHER_CLUSTER,
  groupColor,
  type Family,
  type GroupCommon,
  type GroupLink,
  type NetworkData,
} from '../lib/peopleNetwork'

/**
 * Several people at once: who they are, the direct links among them, and the people linked to two or
 * more of them. Each direct link opens the two-person connection view.
 */

const mono = 'font-[family-name:var(--font-nexus-mono)]'


export function GroupPanel({
  data,
  members,
  direct,
  common,
  onSelect,
  onRemove,
  onClear,
  onConnect,
}: {
  data: NetworkData
  members: number[]
  direct: GroupLink[]
  common: GroupCommon[]
  onSelect: (id: number) => void
  onRemove: (id: number) => void
  onClear: () => void
  onConnect: (a: number, b: number) => void
}) {
  const [showAll, setShowAll] = useState(false)
  const colorOf = new Map(members.map((m, k) => [m, groupColor(k)]))
  const linkedPairs = new Set(direct.map((l) => `${l.a}-${l.b}`))
  const unlinked: [number, number][] = []
  for (let i = 0; i < members.length; i++)
    for (let j = i + 1; j < members.length; j++)
      if (!linkedPairs.has(`${members[i]}-${members[j]}`)) unlinked.push([members[i], members[j]])
  const commonShown = showAll ? common : common.slice(0, 25)

  const name = (id: number) => (
    <button
      type="button"
      onClick={() => onSelect(id)}
      className="truncate text-left hover:underline"
      style={{ color: colorOf.get(id) }}
    >
      {data.label[id]}
    </button>
  )

  return (
    <div className="flex flex-col gap-5 px-3 py-3">
      <section>
        <div className="flex items-baseline justify-between">
          <h3 className={`${mono} text-[10px] uppercase tracking-[0.14em] text-stone-400`}>
            Group · {members.length} people
          </h3>
          <button type="button" onClick={onClear} className={`${mono} text-[10px] text-stone-500 hover:text-stone-300`}>
            clear
          </button>
        </div>
        <ul className="mt-1.5 flex flex-col">
          {members.map((m) => (
            <li key={m} className="flex items-center gap-2 border-b border-stone-900 py-1 text-sm">
              <span className="size-2.5 shrink-0 rounded-full" style={{ background: colorOf.get(m) }} />
              <span className="min-w-0 flex-1 truncate">{name(m)}</span>
              <span className={`${mono} shrink-0 text-[10px] text-stone-500`}>{data.mentions[m]} records</span>
              <button
                type="button"
                onClick={() => onRemove(m)}
                title="Remove from the group"
                className="text-stone-500 hover:text-stone-200"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
        {members.length < 2 && (
          <p className="mt-2 text-xs text-stone-500">Add at least one more person with + in the search results.</p>
        )}
      </section>

      {members.length >= 2 && (
        <section>
          <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>
            Direct links · {direct.length} of {(members.length * (members.length - 1)) / 2} pairs
          </h3>
          {direct.length === 0 && <p className="text-xs text-stone-500">None of them are named in the same record.</p>}
          <ul className="flex flex-col">
            {direct.map((l) => (
              <li key={`${l.a}-${l.b}`} className="flex items-center gap-1.5 border-b border-stone-900 py-1 text-sm">
                <span className="min-w-0 flex-1 truncate">
                  {name(l.a)} <span className="text-stone-600">—</span> {name(l.b)}
                </span>
                <span className={`${mono} shrink-0 text-[10px] text-stone-400`} title="shared records">
                  {l.shared}×
                </span>
                <button
                  type="button"
                  onClick={() => onConnect(l.a, l.b)}
                  title="Show the records naming both"
                  className="text-stone-500 hover:text-amber-300"
                >
                  <GitCompareArrows className="size-3.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          {unlinked.length > 0 && unlinked.length <= 12 && (
            <p className={`${mono} mt-2 text-[10px] leading-relaxed text-stone-500`}>
              Not named together:{' '}
              {unlinked.map(([a, b], k) => (
                <span key={`${a}-${b}`}>
                  {k > 0 && ' · '}
                  <button
                    type="button"
                    onClick={() => onConnect(a, b)}
                    title="Find the chains between them"
                    className="hover:text-stone-300"
                  >
                    {data.label[a]} / {data.label[b]}
                  </button>
                </span>
              ))}
            </p>
          )}
        </section>
      )}

      {members.length >= 2 && (
        <section>
          <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>
            Linked to two or more · {common.length}
          </h3>
          {common.length === 0 && <p className="text-xs text-stone-500">Nobody is linked to more than one of them.</p>}
          <ul className="flex flex-col">
            {commonShown.map((c) => (
              <li key={c.id} className="flex items-center gap-1.5 border-b border-stone-900 py-1 text-sm">
                <span
                  className="size-2 shrink-0 rounded-full"
                  style={{ background: CLUSTER_COLORS[data.cluster[c.id]] ?? OTHER_CLUSTER }}
                />
                <button
                  type="button"
                  onClick={() => onSelect(c.id)}
                  className="min-w-0 flex-1 truncate text-left text-stone-200 hover:text-violet-300"
                >
                  {data.label[c.id]}
                </button>
                <span className={`${mono} flex shrink-0 gap-1.5 text-[10px]`}>
                  {c.to.map((t) => (
                    <span key={t.m} style={{ color: colorOf.get(t.m) }} title={`${t.shared} records with ${data.label[t.m]}`}>
                      {t.shared}×
                    </span>
                  ))}
                </span>
              </li>
            ))}
          </ul>
          {common.length > commonShown.length && (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              className={`${mono} mt-1 text-[10px] text-violet-300/80 hover:text-violet-200`}
            >
              Show all {common.length}
            </button>
          )}
        </section>
      )}
    </div>
  )
}

/** A surname family: everyone filed under one surname, and how they are linked to each other. */
export function FamilyPanel({
  data,
  family,
  direct,
  onSelect,
  onSearchAll,
  onConnect,
  onClose,
}: {
  data: NetworkData
  family: Family
  direct: GroupLink[]
  onSelect: (id: number) => void
  onSearchAll: () => void
  onConnect: (a: number, b: number) => void
  onClose: () => void
}) {
  const linkCount = new Map<number, number>()
  for (const l of direct) {
    linkCount.set(l.a, (linkCount.get(l.a) ?? 0) + 1)
    linkCount.set(l.b, (linkCount.get(l.b) ?? 0) + 1)
  }
  return (
    <div className="flex flex-col gap-5 px-3 py-3">
      <section>
        <div className="flex items-start justify-between gap-2">
          <div>
            <p className={`${mono} text-[10px] uppercase tracking-[0.14em] text-amber-300/80`}>Surname</p>
            <h2 className="font-[family-name:var(--font-nexus-serif)] text-2xl font-semibold text-stone-50">
              {family.name}
            </h2>
            <p className={`${mono} mt-1 text-[10px] text-stone-400`}>
              {family.members.length} people filed under this name ·{' '}
              {family.members.reduce((s, m) => s + data.mentions[m], 0)} records
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-stone-500 hover:text-stone-200" title="Close">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-stone-500">
          Same surname does not mean same family: these are grouped by spelling only. Some are probably one
          person written several ways.
        </p>
        <button
          type="button"
          onClick={onSearchAll}
          className={`${mono} mt-2 rounded border border-amber-700/50 px-2 py-1 text-[10px] text-amber-200 hover:bg-amber-900/20`}
        >
          Search {family.members.length > 12 ? 'the first 12' : 'all'} as a group
        </button>
      </section>

      <section>
        <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>People</h3>
        <ul className="flex flex-col">
          {family.members.map((m) => (
            <li key={m} className="flex items-center gap-2 border-b border-stone-900 py-1 text-sm">
              <span
                className="size-2 shrink-0 rounded-full"
                style={{ background: CLUSTER_COLORS[data.cluster[m]] ?? OTHER_CLUSTER }}
              />
              <button
                type="button"
                onClick={() => onSelect(m)}
                className="min-w-0 flex-1 truncate text-left text-stone-200 hover:text-violet-300"
              >
                {data.label[m]}
              </button>
              {(linkCount.get(m) ?? 0) > 0 && (
                <span className={`${mono} shrink-0 text-[10px] text-amber-300/70`} title="linked to others of this name">
                  ↔{linkCount.get(m)}
                </span>
              )}
              <span className={`${mono} shrink-0 text-[10px] text-stone-500`}>{data.mentions[m]} records</span>
            </li>
          ))}
        </ul>
      </section>

      {direct.length > 0 && (
        <section>
          <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>
            Named together · {direct.length}
          </h3>
          <ul className="flex flex-col">
            {direct.map((l) => (
              <li key={`${l.a}-${l.b}`} className="flex items-center gap-1.5 border-b border-stone-900 py-1 text-sm">
                <span className="min-w-0 flex-1 truncate text-stone-300">
                  {data.label[l.a]} <span className="text-stone-600">—</span> {data.label[l.b]}
                </span>
                <span className={`${mono} shrink-0 text-[10px] text-stone-400`}>{l.shared}×</span>
                <button
                  type="button"
                  onClick={() => onConnect(l.a, l.b)}
                  title="Show the records naming both"
                  className="text-stone-500 hover:text-amber-300"
                >
                  <GitCompareArrows className="size-3.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
