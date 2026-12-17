import Graph from 'graphology'
import Sigma from 'sigma'
import type { NodeHoverDrawingFunction } from 'sigma/rendering'
import type { EdgeDisplayData, NodeDisplayData } from 'sigma/types'
import { ArrowLeft, ChevronDown, ChevronRight, ExternalLink, Search, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  CLUSTER_COLORS,
  DIM_NODE,
  OTHER_CLUSTER,
  foldName,
  loadNetwork,
  loadRecords,
  sourceColor,
  type Neighbour,
  type NetworkData,
  type PersonRecord,
} from '../lib/peopleNetwork'

/**
 * People network: everyone named in the newspapers and court records, linked when named in the same
 * record. Positions and clusters are computed ahead of time (tools/layout_people_network.mjs), so the
 * browser only draws: WebGL via sigma, no physics. Interaction state lives in refs read by sigma's
 * reducers, so clicking or filtering re-renders the canvas without rebuilding the graph.
 */

type ColorMode = 'cluster' | 'source'

type View = {
  selected: number | null
  hovered: number | null
  neighbours: Set<number>
  sources: number
  multiOnly: boolean
  minStrength: number
  colorMode: ColorMode
}

/** Link strength steps: each record adds 1/(people named − 1), so 1.0 is one entry naming just the two. */
const STRENGTH_STEPS = [
  { value: 0, label: 'all links' },
  { value: 60, label: 'no long lists' },
  { value: 200, label: 'short records' },
  { value: 500, label: 'strong' },
  { value: 1000, label: 'very strong' },
]

const EDGE_COLOR = '#2a2631'

/** Focused link colour: from the edge grey to near white with strength (opaque, see EDGE_COLOR). */
function focusEdgeColor(s: number): string {
  const mix = (a: number, b: number) => Math.round(a + (b - a) * (0.35 + 0.65 * s))
  return `rgb(${mix(42, 231)}, ${mix(38, 229)}, ${mix(49, 228)})`
}

/** Hovered or selected person: a dark label box (sigma's default is white, unreadable with light text). */
const drawHover: NodeHoverDrawingFunction = (ctx, data, settings) => {
  const size = settings.labelSize
  ctx.font = `600 ${size}px ${settings.labelFont}`
  const label = data.label ?? ''
  const pad = 4
  const w = ctx.measureText(label).width
  const x = data.x + data.size + 3
  ctx.fillStyle = 'rgba(12, 10, 16, 0.92)'
  ctx.strokeStyle = data.color
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.roundRect(x - pad, data.y - size / 2 - pad, w + 2 * pad, size + 2 * pad, 3)
  ctx.fill()
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(data.x, data.y, data.size + 2, 0, Math.PI * 2)
  ctx.stroke()
  ctx.fillStyle = '#fafaf9'
  ctx.fillText(label, x, data.y + size / 3)
}

const mono = 'font-[family-name:var(--font-nexus-mono)]'
const serif = 'font-[family-name:var(--font-nexus-serif)]'

export function PeopleNetwork({ onClose }: { onClose: () => void }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const sigmaRef = useRef<Sigma | null>(null)
  const graphRef = useRef<Graph | null>(null)
  const viewRef = useRef<View>({
    selected: null,
    hovered: null,
    neighbours: new Set(),
    sources: 0,
    multiOnly: false,
    minStrength: 0,
    colorMode: 'cluster',
  })

  const [data, setData] = useState<NetworkData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [sources, setSources] = useState(0)
  const [multiOnly, setMultiOnly] = useState(false)
  const [strengthStep, setStrengthStep] = useState(0)
  const [colorMode, setColorMode] = useState<ColorMode>('cluster')
  const [query, setQuery] = useState('')

  useEffect(() => {
    loadNetwork()
      .then((d) => {
        setData(d)
        setSources((1 << d.sources.length) - 1)
      })
      .catch((e: unknown) => setError(String(e)))
  }, [])

  // Build the graph and the renderer once per dataset.
  useEffect(() => {
    if (!data || !containerRef.current) return
    const graph = new Graph({ type: 'undirected' })
    for (let i = 0; i < data.n; i++) {
      graph.addNode(String(i), {
        x: data.x[i],
        y: -data.y[i],
        size: 1.6 + Math.sqrt(data.mentions[i]) * 1.15,
        label: data.label[i],
      })
    }
    const e = data.edges
    for (let k = 0; k < e.length; k += 4) {
      graph.addEdge(String(e[k]), String(e[k + 1]), { strength: e[k + 2], shared: e[k + 3] })
    }
    graphRef.current = graph

    const view = viewRef.current
    const nodeColor = (i: number) =>
      view.colorMode === 'source'
        ? sourceColor(data.sourceMask[i])
        : (CLUSTER_COLORS[data.cluster[i]] ?? OTHER_CLUSTER)
    const visible = (i: number) =>
      (data.sourceMask[i] & view.sources) !== 0 && (!view.multiOnly || (data.sourceMask[i] & (data.sourceMask[i] - 1)) !== 0)

    const sigma = new Sigma(graph, containerRef.current, {
      hideEdgesOnMove: true,
      zIndex: true,
      labelFont: 'Inter, ui-sans-serif, system-ui, sans-serif',
      labelSize: 12,
      labelWeight: '500',
      labelColor: { color: '#e7e5e4' },
      labelDensity: 0.6,
      labelGridCellSize: 90,
      labelRenderedSizeThreshold: 9,
      // Opaque colours: sigma adds up overlapping transparent edges, which turns dense areas white.
      defaultEdgeColor: EDGE_COLOR,
      defaultDrawNodeHover: drawHover,
      minCameraRatio: 0.02,
      maxCameraRatio: 3,
      nodeReducer: (node, attrs) => {
        const i = Number(node)
        const res: Partial<NodeDisplayData> = { ...attrs, color: nodeColor(i) }
        if (!visible(i)) return { ...res, hidden: true }
        const focus = view.selected ?? view.hovered
        if (focus !== null) {
          if (i === focus) return { ...res, highlighted: true, forceLabel: true, zIndex: 2 }
          if (view.neighbours.has(i)) return { ...res, forceLabel: view.neighbours.size <= 60, zIndex: 1 }
          return { ...res, color: DIM_NODE, label: '', zIndex: 0 }
        }
        return res
      },
      edgeReducer: (edge, attrs) => {
        const res: Partial<EdgeDisplayData> = { ...attrs }
        const [a, b] = graph.extremities(edge)
        const ia = Number(a)
        const ib = Number(b)
        if ((attrs.strength as number) < view.minStrength || !visible(ia) || !visible(ib)) return { ...res, hidden: true }
        const focus = view.selected ?? view.hovered
        if (focus !== null) {
          if (ia !== focus && ib !== focus) return { ...res, hidden: true }
          const s = Math.min(1, (attrs.strength as number) / 1000)
          return { ...res, color: focusEdgeColor(s), size: 0.6 + 2 * s, zIndex: 1 }
        }
        return res
      },
    })
    sigmaRef.current = sigma
    if (import.meta.env.DEV) (window as unknown as { __sigma?: Sigma }).__sigma = sigma // for browser tests

    const setFocusNeighbours = (id: number | null) => {
      view.neighbours = id === null ? new Set() : new Set(graph.neighbors(String(id)).map(Number))
    }
    sigma.on('enterNode', ({ node }) => {
      view.hovered = Number(node)
      if (view.selected === null) setFocusNeighbours(view.hovered)
      containerRef.current?.style.setProperty('cursor', 'pointer')
      sigma.refresh({ schedule: true })
    })
    sigma.on('leaveNode', () => {
      view.hovered = null
      if (view.selected === null) setFocusNeighbours(null)
      containerRef.current?.style.removeProperty('cursor')
      sigma.refresh({ schedule: true })
    })
    sigma.on('clickNode', ({ node }) => setSelected(Number(node)))
    sigma.on('clickStage', () => setSelected(null))

    return () => {
      sigma.kill()
      sigmaRef.current = null
      graphRef.current = null
    }
  }, [data])

  // Push React state into the reducers' view and redraw.
  useEffect(() => {
    const view = viewRef.current
    const graph = graphRef.current
    view.selected = selected
    view.neighbours = selected === null || !graph ? new Set() : new Set(graph.neighbors(String(selected)).map(Number))
    view.sources = sources
    view.multiOnly = multiOnly
    view.minStrength = STRENGTH_STEPS[strengthStep].value
    view.colorMode = colorMode
    // Synchronous, so the camera effect below reads positions sigma has already normalised.
    sigmaRef.current?.refresh()
  }, [selected, sources, multiOnly, strengthStep, colorMode, data])

  // Move the camera to a newly selected person.
  useEffect(() => {
    const sigma = sigmaRef.current
    if (!sigma || selected === null) return
    const d = sigma.getNodeDisplayData(String(selected))
    if (!d) return
    const camera = sigma.getCamera()
    void camera.animate({ x: d.x, y: d.y, ratio: Math.min(camera.ratio, 0.25) }, { duration: 450 })
  }, [selected])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelected(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const searchIndex = useMemo(
    () => (data ? data.label.map((l, i) => [foldName(l), ...data.spellings[i].map(foldName)].join(' | ')) : []),
    [data],
  )
  const results = useMemo(() => {
    const q = foldName(query)
    if (!data || q.length < 2) return []
    const hits: number[] = []
    for (let i = 0; i < data.n; i++) if (searchIndex[i].includes(q)) hits.push(i)
    return hits.sort((a, b) => data.mentions[b] - data.mentions[a]).slice(0, 12)
  }, [query, data, searchIndex])

  // Links per person, from the flat edge list (index of each edge's first number).
  const adjacency = useMemo(() => {
    if (!data) return []
    const adj: number[][] = Array.from({ length: data.n }, () => [])
    for (let k = 0; k < data.edges.length; k += 4) {
      adj[data.edges[k]].push(k)
      adj[data.edges[k + 1]].push(k)
    }
    return adj
  }, [data])

  const neighbours = useMemo<Neighbour[]>(() => {
    if (!data || selected === null) return []
    const e = data.edges
    return adjacency[selected]
      .map((k) => ({ id: e[k] === selected ? e[k + 1] : e[k], strength: e[k + 2], shared: e[k + 3] }))
      .sort((a, b) => b.strength - a.strength)
  }, [data, adjacency, selected])

  const select = useCallback((id: number) => {
    setSelected(id)
    setQuery('')
  }, [])

  const visibleCount = useMemo(() => {
    if (!data) return 0
    let c = 0
    for (let i = 0; i < data.n; i++) {
      const m = data.sourceMask[i]
      if ((m & sources) !== 0 && (!multiOnly || (m & (m - 1)) !== 0)) c++
    }
    return c
  }, [data, sources, multiOnly])

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[#09080b] text-stone-200">
      <div className="relative min-w-0 flex-1">
        <div ref={containerRef} className="absolute inset-0" />
        {!data && (
          <div className={`absolute inset-0 flex items-center justify-center text-sm text-stone-500 ${mono}`}>
            {error ? (
              <span>
                No network data ({error}). Run <code>npm run network</code>.
              </span>
            ) : (
              'Loading people…'
            )}
          </div>
        )}
        {data && (
          <div className={`pointer-events-none absolute bottom-3 left-3 text-[10px] text-stone-500 ${mono}`}>
            {visibleCount.toLocaleString()} people · scroll to zoom · click a person · Esc to clear
          </div>
        )}
      </div>

      <aside className="flex w-[min(24rem,38vw)] shrink-0 flex-col border-l border-violet-950/35 bg-[#070608]/95">
        <header className="flex items-center gap-2 border-b border-stone-800/70 px-3 py-3">
          <button
            type="button"
            onClick={onClose}
            title="Back to the map"
            className="rounded p-1 text-stone-400 transition-colors hover:bg-stone-800/60 hover:text-violet-300"
          >
            <ArrowLeft className="size-4" aria-hidden />
          </button>
          <div className="min-w-0">
            <h1 className={`${serif} text-lg font-semibold tracking-[0.04em] text-stone-100`}>People network</h1>
            <p className={`${mono} text-[8px] uppercase tracking-[0.16em] text-violet-300/65`}>
              Named together in the same record
            </p>
          </div>
        </header>

        {data && (
          <div className="flex flex-col gap-3 border-b border-stone-800/70 px-3 py-3">
            <label className="relative block">
              <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-stone-500" aria-hidden />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Find a person (any spelling)"
                className="w-full rounded border border-stone-800 bg-stone-950/70 py-1.5 pl-7 pr-7 text-sm text-stone-100 placeholder:text-stone-600 focus:border-violet-700/60 focus:outline-none"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery('')}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 text-stone-500 hover:text-stone-300"
                >
                  <X className="size-3.5" aria-hidden />
                </button>
              )}
            </label>
            {results.length > 0 && (
              <ul className="-mt-1 max-h-60 overflow-y-auto rounded border border-stone-800 bg-stone-950/90 custom-scrollbar">
                {results.map((i) => (
                  <li key={i}>
                    <button
                      type="button"
                      onClick={() => select(i)}
                      className="flex w-full items-baseline justify-between gap-2 px-2 py-1 text-left text-sm hover:bg-stone-800/60"
                    >
                      <span className="truncate">{data.label[i]}</span>
                      <span className={`${mono} shrink-0 text-[10px] text-stone-500`}>{data.mentions[i]}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className={`flex flex-wrap gap-1.5 ${mono} text-[10px]`}>
              {data.sources.map((s, k) => {
                const on = (sources & (1 << k)) !== 0
                return (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setSources((m) => (m ^ (1 << k) ? m ^ (1 << k) : m))}
                    className={`flex items-center gap-1.5 rounded border px-2 py-1 transition-colors ${
                      on ? 'border-stone-600/60 bg-stone-800/60 text-stone-200' : 'border-stone-800 text-stone-500'
                    }`}
                  >
                    <span className="size-2 rounded-full" style={{ background: sourceColor(1 << k) }} />
                    {s}
                  </button>
                )
              })}
              <button
                type="button"
                aria-pressed={multiOnly}
                onClick={() => setMultiOnly((v) => !v)}
                title="Only people named in more than one source"
                className={`rounded border px-2 py-1 transition-colors ${
                  multiOnly ? 'border-stone-400/60 bg-stone-700/60 text-stone-100' : 'border-stone-800 text-stone-500'
                }`}
              >
                in several sources
              </button>
            </div>

            <div className={`flex items-center gap-2 ${mono} text-[10px] text-stone-400`}>
              <span className="shrink-0">Links</span>
              <input
                type="range"
                min={0}
                max={STRENGTH_STEPS.length - 1}
                value={strengthStep}
                onChange={(e) => setStrengthStep(Number(e.target.value))}
                className="min-w-0 flex-1 accent-violet-400"
              />
              <span className="w-20 shrink-0 text-right">{STRENGTH_STEPS[strengthStep].label}</span>
            </div>

            <div className={`flex items-center gap-1 ${mono} text-[10px]`}>
              <span className="mr-1 text-stone-400">Colour</span>
              {(['cluster', 'source'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  aria-pressed={colorMode === m}
                  onClick={() => setColorMode(m)}
                  className={`rounded border px-2 py-0.5 ${
                    colorMode === m ? 'border-stone-600/60 bg-stone-800/60 text-stone-200' : 'border-stone-800 text-stone-500'
                  }`}
                >
                  {m === 'cluster' ? 'by cluster' : 'by source'}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar">
          {data && selected !== null ? (
            <PersonPanel key={selected} data={data} id={selected} neighbours={neighbours} onSelect={select} />
          ) : (
            data && (
              <p className={`px-3 py-4 text-xs leading-relaxed text-stone-500`}>
                {data.n.toLocaleString()} people from {data.sources.join(' and ')}, linked when the same notice or court
                entry names them. Clusters are groups often named together. Search or click a person to see who they
                are linked to and the records behind it.
              </p>
            )
          )}
        </div>
      </aside>
    </div>
  )
}

function PersonPanel({
  data,
  id,
  neighbours,
  onSelect,
}: {
  data: NetworkData
  id: number
  neighbours: Neighbour[]
  onSelect: (id: number) => void
}) {
  // Remounted per person (key), so the state below starts empty for each one.
  const [records, setRecords] = useState<PersonRecord[] | null>(null)
  const [openLink, setOpenLink] = useState<number | null>(null)
  const [sharedFor, setSharedFor] = useState<{ link: number; records: PersonRecord[] } | null>(null)
  const [showAllLinks, setShowAllLinks] = useState(false)
  const shared = sharedFor && sharedFor.link === openLink ? sharedFor.records : null

  useEffect(() => {
    let live = true
    loadRecords(data, id)
      .then((r) => live && setRecords(r))
      .catch(() => live && setRecords([]))
    return () => {
      live = false
    }
  }, [data, id])

  useEffect(() => {
    if (openLink === null || !records) return
    let live = true
    loadRecords(data, openLink)
      .then((other) => {
        const ids = new Set(other.map((r) => r.r))
        if (live) setSharedFor({ link: openLink, records: records.filter((r) => ids.has(r.r)) })
      })
      .catch(() => live && setSharedFor({ link: openLink, records: [] }))
    return () => {
      live = false
    }
  }, [data, openLink, records])

  const mask = data.sourceMask[id]
  const links = showAllLinks ? neighbours : neighbours.slice(0, 25)

  return (
    <div className="flex flex-col gap-4 px-3 py-3">
      <section>
        <h2 className={`${serif} text-2xl font-semibold leading-tight text-stone-50`}>{data.label[id]}</h2>
        <p className={`${mono} mt-1 text-[10px] text-stone-400`}>
          {data.mentions[id]} records ·{' '}
          {data.sources
            .filter((_, k) => mask & (1 << k))
            .join(', ')}
        </p>
        {data.roles[id].length > 0 && (
          <p className="mt-2 text-xs text-stone-300">{data.roles[id].join(' · ')}</p>
        )}
        {data.spellings[id].length > 0 && (
          <p className="mt-1 text-xs text-stone-500">Also written: {data.spellings[id].join(', ')}</p>
        )}
      </section>

      <section>
        <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>
          Linked to {neighbours.length}
        </h3>
        <ul className="flex flex-col">
          {links.map((n) => (
            <li key={n.id} className="border-b border-stone-900">
              <div className="flex items-center gap-1 py-1">
                <button
                  type="button"
                  onClick={() => setOpenLink((v) => (v === n.id ? null : n.id))}
                  title="Show the shared records"
                  className="text-stone-500 hover:text-stone-200"
                >
                  {openLink === n.id ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                </button>
                <span
                  className="size-2 shrink-0 rounded-full"
                  style={{ background: CLUSTER_COLORS[data.cluster[n.id]] ?? OTHER_CLUSTER }}
                />
                <button
                  type="button"
                  onClick={() => onSelect(n.id)}
                  className="min-w-0 flex-1 truncate text-left text-sm text-stone-200 hover:text-violet-300"
                >
                  {data.label[n.id]}
                </button>
                <span className={`${mono} shrink-0 text-[10px] text-stone-500`} title="shared records">
                  {n.shared}×
                </span>
                <span className="h-1 w-10 shrink-0 overflow-hidden rounded bg-stone-800" title="link strength">
                  <span
                    className="block h-full bg-violet-400/80"
                    style={{ width: `${Math.min(100, (n.strength / 1000) * 100)}%` }}
                  />
                </span>
              </div>
              {openLink === n.id && (
                <div className="mb-2 ml-5">
                  {shared === null ? (
                    <p className={`${mono} text-[10px] text-stone-500`}>Loading…</p>
                  ) : (
                    shared.map((r) => <RecordItem key={r.r} r={r} sources={data.sources} compact />)
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
        {neighbours.length > links.length && (
          <button
            type="button"
            onClick={() => setShowAllLinks(true)}
            className={`${mono} mt-1 text-[10px] text-violet-300/80 hover:text-violet-200`}
          >
            Show all {neighbours.length}
          </button>
        )}
      </section>

      <section>
        <h3 className={`${mono} mb-1.5 text-[10px] uppercase tracking-[0.14em] text-stone-400`}>Records</h3>
        {records === null ? (
          <p className={`${mono} text-[10px] text-stone-500`}>Loading…</p>
        ) : (
          records.map((r) => <RecordItem key={r.r} r={r} sources={data.sources} />)
        )}
      </section>
    </div>
  )
}

function RecordItem({ r, sources, compact = false }: { r: PersonRecord; sources: string[]; compact?: boolean }) {
  const [open, setOpen] = useState(false)
  return (
    <article className="border-b border-stone-900 py-2">
      <p className={`${mono} text-[10px] text-stone-500`}>
        {r.d ?? 'undated'} · {sources[r.s]}
        {r.p ? `, p. ${r.p}` : ''}
        {r.role ? ` · ${r.role}` : ''}
      </p>
      <p className="text-sm text-stone-100">{r.t}</p>
      {!compact && r.x && <p className="mt-0.5 text-xs leading-relaxed text-stone-400">{r.x}</p>}
      <div className={`${mono} mt-1 flex gap-3 text-[10px]`}>
        {r.q && (
          <button type="button" onClick={() => setOpen((v) => !v)} className="text-stone-500 hover:text-stone-300">
            {open ? 'hide text' : 'original text'}
          </button>
        )}
        {r.u && (
          <a
            href={r.u}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-violet-300/80 hover:text-violet-200"
          >
            scan <ExternalLink className="size-3" aria-hidden />
          </a>
        )}
      </div>
      {open && <p className={`${serif} mt-1 text-sm italic leading-snug text-stone-300`}>{r.q}</p>}
    </article>
  )
}

export default PeopleNetwork
