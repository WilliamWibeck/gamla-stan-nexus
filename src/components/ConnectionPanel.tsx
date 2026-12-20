import { ArrowLeftRight, ChevronDown, ChevronRight, ExternalLink, X } from 'lucide-react'
import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'

import {
  CLUSTER_COLORS,
  OTHER_CLUSTER,
  foldName,
  loadRecords,
  type Links,
  type NetworkData,
  type PersonRecord,
  type SharedPerson,
} from '../lib/peopleNetwork'

/**
 * How two people are connected: the records naming both (the evidence, first), the people linked to
 * both, when their records fall, and (if they never appear together) the shortest chains between them.
 */

const mono = 'font-[family-name:var(--font-nexus-mono)]'
const serif = 'font-[family-name:var(--font-nexus-serif)]'

export const PERSON_A = '#a78bfa'
export const PERSON_B = '#f59e0b'

/** Words the sources use for people mapped from a title (tools/build_obsidian_vault.py). */
const TITLE_WORDS: Record<string, string[]> = {
  'Gustav III': ['Konungen', 'Konung', 'Kungen'],
  'Gustav IV Adolf': ['Konungen', 'Konung', 'Kungen'],
  'Sofia Magdalena': ['Drottningen', 'Drottning'],
  'Carl Axel Wachtmeister': ['Riksdrotset', 'Riksdrotsen'],
}

/** Folded words that identify a person in the original text: surnames of every spelling. */
function nameWords(data: NetworkData, id: number): Set<string> {
  const words = new Set<string>()
  for (const name of [data.label[id], ...data.spellings[id], ...(TITLE_WORDS[data.label[id]] ?? [])]) {
    // Capitalised words, not Roman numerals ("III" would fold to "i" and mark every "i").
    const parts = name.split(/\s+/).filter((w) => /^\p{Lu}/u.test(w) && !/^[IVXL]+$/.test(w))
    const last = parts[parts.length - 1]
    if (last && last.length >= 3) words.add(foldName(last))
  }
  return words
}

/** The original text with both people's names marked in their colours (matched in folded spelling). */
function Highlighted({ text, a, b }: { text: string; a: Set<string>; b: Set<string> }) {
  const parts = text.split(/([\p{L}]+)/u)
  return (
    <>
      {parts.map((p, i) => {
        if (i % 2 === 0) return <Fragment key={i}>{p}</Fragment>
        const f = foldName(p)
        const who = a.has(f) ? PERSON_A : b.has(f) ? PERSON_B : null
        return who ? (
          <mark key={i} className="rounded-sm bg-transparent px-0.5 font-semibold not-italic" style={{ color: who, boxShadow: `inset 0 -1px ${who}` }}>
            {p}
          </mark>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        )
      })}
    </>
  )
}

function Section({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <section>
      <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>{title}</h3>
      {children}
    </section>
  )
}

function Dot({ data, id }: { data: NetworkData; id: number }) {
  return (
    <span className="size-2 shrink-0 rounded-full" style={{ background: CLUSTER_COLORS[data.cluster[id]] ?? OTHER_CLUSTER }} />
  )
}

export function ConnectionPanel({
  data,
  links,
  a,
  b,
  shared,
  paths,
  onSelect,
  onSwap,
  onClose,
}: {
  data: NetworkData
  links: Links
  a: number
  b: number
  shared: SharedPerson[]
  paths: number[][]
  onSelect: (id: number) => void
  onSwap: () => void
  onClose: () => void
}) {
  const [recA, setRecA] = useState<PersonRecord[] | null>(null)
  const [recB, setRecB] = useState<PersonRecord[] | null>(null)
  const [showAllShared, setShowAllShared] = useState(false)
  const [openPerson, setOpenPerson] = useState<number | null>(null)

  useEffect(() => {
    let live = true
    Promise.all([loadRecords(data, a), loadRecords(data, b)])
      .then(([ra, rb]) => {
        if (!live) return
        setRecA(ra)
        setRecB(rb)
      })
      .catch(() => {
        if (!live) return
        setRecA([])
        setRecB([])
      })
    return () => {
      live = false
    }
  }, [data, a, b])

  const wordsA = useMemo(() => nameWords(data, a), [data, a])
  const wordsB = useMemo(() => nameWords(data, b), [data, b])
  const both = useMemo(() => {
    if (!recA || !recB) return null
    const ids = new Set(recB.map((r) => r.r))
    return recA.filter((r) => ids.has(r.r)).sort((x, y) => (x.d ?? '').localeCompare(y.d ?? ''))
  }, [recA, recB])
  const direct = links[a].get(b)
  // The link counts leave out long lists (tools/build_people_network.py --max-list); the records do not.
  const together = both?.length ?? direct?.[1] ?? 0
  const alsoShared = shared.length ? ` · ${shared.length} people linked to both` : ''
  const sharedShown = showAllShared ? shared : shared.slice(0, 15)

  return (
    <div className="flex flex-col gap-5 px-3 py-3">
      <section>
        <div className="flex items-start gap-2">
          <h2 className={`${serif} min-w-0 flex-1 text-xl font-semibold leading-tight text-stone-50`}>
            <button type="button" onClick={() => onSelect(a)} className="text-left hover:underline" style={{ color: PERSON_A }}>
              {data.label[a]}
            </button>
            <span className="mx-1.5 text-stone-500">↔</span>
            <button type="button" onClick={() => onSelect(b)} className="text-left hover:underline" style={{ color: PERSON_B }}>
              {data.label[b]}
            </button>
          </h2>
          <button type="button" onClick={onSwap} title="Swap" className="mt-1 text-stone-500 hover:text-stone-200">
            <ArrowLeftRight className="size-3.5" aria-hidden />
          </button>
          <button type="button" onClick={onClose} title="Close the connection (Esc)" className="mt-1 text-stone-500 hover:text-stone-200">
            <X className="size-3.5" aria-hidden />
          </button>
        </div>
        <p className={`${mono} mt-1.5 text-[10px] text-stone-400`}>
          {direct
            ? `Named together in ${together} record${together === 1 ? '' : 's'}${alsoShared}`
            : paths.length
              ? `Never named together · ${paths[0].length - 1} steps apart${alsoShared}`
              : 'Not connected in the records (within 6 steps)'}
        </p>
      </section>

      {recA && recB && <Timeline a={recA} b={recB} both={both ?? []} />}

      {direct && (
        <Section title={`Records naming both · ${both?.length ?? direct[1]}`}>
          {both === null ? (
            <p className={`${mono} text-[10px] text-stone-500`}>Loading…</p>
          ) : (
            both.map((r) => <EvidenceItem key={r.r} r={r} sources={data.sources} a={wordsA} b={wordsB} />)
          )}
        </Section>
      )}

      {!direct && paths.length > 0 && (
        <Section title="Shortest chains">
          <ul className="flex flex-col gap-2">
            {paths.map((p) => (
              <li key={p.join('-')} className="flex flex-wrap items-center gap-x-1 gap-y-1 text-sm">
                {p.map((id, i) => (
                  <Fragment key={id}>
                    {i > 0 && (
                      <span className={`${mono} text-[10px] text-stone-500`} title="records naming both">
                        —{links[p[i - 1]].get(id)?.[1]}×—
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => onSelect(id)}
                      className="rounded px-1 hover:bg-stone-800/70"
                      style={{ color: id === a ? PERSON_A : id === b ? PERSON_B : '#e7e5e4' }}
                    >
                      {data.label[id]}
                    </button>
                  </Fragment>
                ))}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-stone-500">Each step is a pair named in the same record; click a person to see theirs.</p>
        </Section>
      )}

      {shared.length > 0 && (
        <Section title={`Linked to both · ${shared.length}`}>
          <ul className="flex flex-col">
            {sharedShown.map((s) => (
              <li key={s.id} className="border-b border-stone-900">
                <div className="flex items-center gap-1 py-1">
                  <button
                    type="button"
                    onClick={() => setOpenPerson((v) => (v === s.id ? null : s.id))}
                    title="Show the records behind both links"
                    className="text-stone-500 hover:text-stone-200"
                  >
                    {openPerson === s.id ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                  </button>
                  <Dot data={data} id={s.id} />
                  <button
                    type="button"
                    onClick={() => onSelect(s.id)}
                    className="min-w-0 flex-1 truncate text-left text-sm text-stone-200 hover:text-violet-300"
                  >
                    {data.label[s.id]}
                  </button>
                  <span className={`${mono} shrink-0 text-[10px]`} title="records with each of the two">
                    <span style={{ color: PERSON_A }}>{s.a[1]}×</span>
                    <span className="text-stone-600"> · </span>
                    <span style={{ color: PERSON_B }}>{s.b[1]}×</span>
                  </span>
                </div>
                {openPerson === s.id && recA && recB && (
                  <Bridge data={data} id={s.id} recA={recA} recB={recB} a={a} b={b} />
                )}
              </li>
            ))}
          </ul>
          {shared.length > sharedShown.length && (
            <button
              type="button"
              onClick={() => setShowAllShared(true)}
              className={`${mono} mt-1 text-[10px] text-violet-300/80 hover:text-violet-200`}
            >
              Show all {shared.length}
            </button>
          )}
        </Section>
      )}

      <p className="text-xs leading-relaxed text-stone-500">
        A link means the two are named in the same notice or court entry, not what their relation was: read the records.
      </p>
    </div>
  )
}

/** Records behind a shared person's two links: with the first person, then with the second. */
function Bridge({
  data,
  id,
  recA,
  recB,
  a,
  b,
}: {
  data: NetworkData
  id: number
  recA: PersonRecord[]
  recB: PersonRecord[]
  a: number
  b: number
}) {
  const [mine, setMine] = useState<PersonRecord[] | null>(null)
  useEffect(() => {
    let live = true
    loadRecords(data, id)
      .then((r) => live && setMine(r))
      .catch(() => live && setMine([]))
    return () => {
      live = false
    }
  }, [data, id])
  if (!mine) return <p className={`${mono} mb-2 ml-5 text-[10px] text-stone-500`}>Loading…</p>
  const ids = new Set(mine.map((r) => r.r))
  const groups: [number, string, PersonRecord[]][] = [
    [a, PERSON_A, recA.filter((r) => ids.has(r.r))],
    [b, PERSON_B, recB.filter((r) => ids.has(r.r))],
  ]
  return (
    <div className="mb-2 ml-5 flex flex-col gap-1.5">
      {groups.map(([who, color, recs]) => (
        <div key={who}>
          <p className={`${mono} text-[10px]`} style={{ color }}>
            with {data.label[who]}
          </p>
          {recs.map((r) => (
            <p key={r.r} className="text-xs text-stone-300">
              <span className={`${mono} text-[10px] text-stone-500`}>{r.d ?? 'undated'}</span> {r.t}
            </p>
          ))}
        </div>
      ))}
    </div>
  )
}

function EvidenceItem({
  r,
  sources,
  a,
  b,
}: {
  r: PersonRecord
  sources: string[]
  a: Set<string>
  b: Set<string>
}) {
  return (
    <article className="border-b border-stone-900 py-2">
      <p className={`${mono} text-[10px] text-stone-500`}>
        {r.d ?? 'undated'} · {sources[r.s]}
        {r.p ? `, p. ${r.p}` : ''}
      </p>
      <p className="text-sm text-stone-100">{r.t}</p>
      {r.x && <p className="mt-0.5 text-xs leading-relaxed text-stone-400">{r.x}</p>}
      {r.q && (
        <p className={`${serif} mt-1 text-sm italic leading-snug text-stone-300`}>
          <Highlighted text={r.q} a={a} b={b} />
        </p>
      )}
      {r.u && (
        <a
          href={r.u}
          target="_blank"
          rel="noreferrer"
          className={`${mono} mt-1 inline-flex items-center gap-1 text-[10px] text-violet-300/80 hover:text-violet-200`}
        >
          scan <ExternalLink className="size-3" aria-hidden />
        </a>
      )}
    </article>
  )
}

/** When each person's records fall: one row each, records naming both marked between them. */
function Timeline({ a, b, both }: { a: PersonRecord[]; b: PersonRecord[]; both: PersonRecord[] }) {
  const time = (r: PersonRecord) => (r.d && /^\d{4}-\d{2}-\d{2}/.test(r.d) ? Date.parse(r.d.slice(0, 10)) : NaN)
  const all = [...a, ...b].map(time).filter((t) => !Number.isNaN(t))
  if (all.length < 2) return null
  const lo = Math.min(...all)
  const hi = Math.max(...all)
  const span = Math.max(hi - lo, 86_400_000)
  const x = (t: number) => 2 + ((t - lo) / span) * 96
  const row = (recs: PersonRecord[], y: number, color: string, r = 1.6) =>
    recs.map((rec) => {
      const t = time(rec)
      return Number.isNaN(t) ? null : <circle key={`${y}-${rec.r}`} cx={`${x(t)}%`} cy={y} r={r} fill={color} opacity={0.85} />
    })
  const fmt = (t: number) => new Date(t).toISOString().slice(0, 10)
  return (
    <Section title="When">
      <svg width="100%" height="46" className="block">
        <line x1="2%" x2="98%" y1="10" y2="10" stroke="#292524" />
        <line x1="2%" x2="98%" y1="36" y2="36" stroke="#292524" />
        {both.map((rec) => {
          const t = time(rec)
          return Number.isNaN(t) ? null : (
            <line key={`both-${rec.r}`} x1={`${x(t)}%`} x2={`${x(t)}%`} y1="10" y2="36" stroke="#e7e5e4" strokeWidth="1.2" />
          )
        })}
        {row(a, 10, PERSON_A)}
        {row(b, 36, PERSON_B)}
      </svg>
      <div className={`${mono} flex justify-between text-[10px] text-stone-500`}>
        <span>{fmt(lo)}</span>
        <span>{both.length ? 'white lines: named together' : ''}</span>
        <span>{fmt(hi)}</span>
      </div>
    </Section>
  )
}
