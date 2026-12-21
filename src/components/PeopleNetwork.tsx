import Graph from 'graphology'
import Sigma from 'sigma'
import type { NodeHoverDrawingFunction } from 'sigma/rendering'
import type { EdgeDisplayData, NodeDisplayData } from 'sigma/types'
import { ArrowLeft, ChevronDown, ChevronRight, ExternalLink, GitCompareArrows, Plus, Search, Users, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { ConnectionPanel, PERSON_A, PERSON_B } from './ConnectionPanel'
import { FamilyPanel, GroupPanel } from './GroupPanel'
import {
  CLUSTER_COLORS,
  DIM_NODE,
  OTHER_CLUSTER,
  buildLinks,
  buildSearchIndex,
  buildSurnames,
  byShared,
  groupColor,
  groupLinks,
  loadNetwork,
  loadRecords,
  searchPeople,
  searchSurnames,
  sharedPeople,
  shortestPaths,
  sourceColor,
  type Family,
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

/** Two people being compared: who is drawn, and which links between them. */
type Pair = { a: number; b: number; nodes: Set<number>; pathEdges: Set<string> }

/** How many of the people linked to both are drawn and labelled in the graph. */
const PAIR_SHARED_SHOWN = 30

const edgeKey = (i: number, j: number) => (i < j ? `${i}-${j}` : `${j}-${i}`)

/** Several people searched together: their colours, and who and which links are drawn. */
type GroupView = { colors: Map<number, string>; nodes: Set<number>; edges: Set<string> }

/** How many of the people linked to two or more group members are drawn. */
const GROUP_COMMON_SHOWN = 40

/** Surname families: parent nodes are keyed "s:<folded surname>". */
const FAMILY_PREFIX = 's:'
const FAMILY_COLOR = '#d9a441'

type View = {
  pair: Pair | null
  group: GroupView | null
  family: { key: string; members: Set<number> } | null
  showFamilies: boolean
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
    pair: null,
    group: null,
    family: null,
    showFamilies: false,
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
  const [pairWith, setPairWith] = useState<number | null>(null)
  const [sources, setSources] = useState(0)
  const [multiOnly, setMultiOnly] = useState(false)
  const [strengthStep, setStrengthStep] = useState(0)
  const [colorMode, setColorMode] = useState<ColorMode>('cluster')
  const [query, setQuery] = useState('')
  const [group, setGroup] = useState<number[]>([])
  const [family, setFamily] = useState<string | null>(null)
  const [showFamilies, setShowFamilies] = useState(false)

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
    // Surname parent nodes, one per surname shared by two or more people, at the middle of their
    // members with a thin line to each. Always in the graph (sigma breaks if nodes are added later);
    // the reducers hide them unless the "surnames" toggle is on or that surname is open.
    for (const f of buildSurnames(data).values()) {
      let x = 0
      let y = 0
      for (const m of f.members) {
        x += data.x[m]
        y -= data.y[m]
      }
      const id = FAMILY_PREFIX + f.key
      graph.addNode(id, {
        x: x / f.members.length,
        y: y / f.members.length,
        size: 2.5 + Math.sqrt(f.members.length) * 1.6,
        label: `${f.name} (${f.members.length})`,
      })
      for (const m of f.members) graph.addEdge(id, String(m), { family: true, strength: 0, shared: 0 })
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
        if (node.startsWith(FAMILY_PREFIX)) {
          const fam = view.family
          if (fam && view.selected === null && !view.pair)
            return fam.key === node.slice(2)
              ? { ...attrs, color: '#fbbf24', highlighted: true, forceLabel: true, zIndex: 3 }
              : { ...attrs, hidden: true }
          if (view.pair || view.selected !== null || view.group || !view.showFamilies) return { ...attrs, hidden: true }
          return { ...attrs, color: FAMILY_COLOR }
        }
        const i = Number(node)
        const res: Partial<NodeDisplayData> = { ...attrs, color: nodeColor(i) }
        const pair = view.pair
        if (pair) {
          if (i === pair.a || i === pair.b)
            return { ...res, color: i === pair.a ? PERSON_A : PERSON_B, highlighted: true, forceLabel: true, zIndex: 3 }
          if (pair.nodes.has(i)) return { ...res, forceLabel: true, zIndex: 1 }
          return { ...res, color: DIM_NODE, label: '', zIndex: 0 }
        }
        const fam = view.family
        if (fam && view.selected === null) {
          if (fam.members.has(i)) return { ...res, forceLabel: true, zIndex: 2 }
          return { ...res, color: DIM_NODE, label: '', zIndex: 0 }
        }
        const group = view.group
        const focus = view.selected ?? (group ? null : view.hovered)
        if (focus === null && group) {
          const c = group.colors.get(i)
          if (c) return { ...res, color: c, highlighted: true, forceLabel: true, zIndex: 3 }
          if (group.nodes.has(i)) return { ...res, forceLabel: true, zIndex: 1 }
          return { ...res, color: DIM_NODE, label: '', zIndex: 0 }
        }
        if (!visible(i)) return { ...res, hidden: true }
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
        if (attrs.family) {
          const fam = view.family
          if (fam && view.selected === null && !view.pair)
            return a === FAMILY_PREFIX + fam.key ? { ...res, color: '#b8862e', size: 1.2, zIndex: 1 } : { ...res, hidden: true }
          if (view.pair || view.selected !== null || view.group || !view.showFamilies) return { ...res, hidden: true }
          return { ...res, color: '#4a3c22', size: 0.5 }
        }
        if (view.family && view.selected === null && !view.pair) {
          const m = view.family.members
          return m.has(Number(a)) && m.has(Number(b))
            ? { ...res, color: '#fafaf9', size: 2, zIndex: 2 }
            : { ...res, hidden: true }
        }
        const ia = Number(a)
        const ib = Number(b)
        const pair = view.pair
        if (pair) {
          if ((ia === pair.a && ib === pair.b) || (ia === pair.b && ib === pair.a))
            return { ...res, color: '#fafaf9', size: 4, zIndex: 2 }
          const onPath = pair.pathEdges.has(edgeKey(ia, ib))
          const touches = ia === pair.a || ia === pair.b || ib === pair.a || ib === pair.b
          if (!onPath && !(touches && pair.nodes.has(ia) && pair.nodes.has(ib))) return { ...res, hidden: true }
          const s = Math.min(1, (attrs.strength as number) / 1000)
          return { ...res, color: focusEdgeColor(s), size: onPath ? 2.5 : 0.6 + 2 * s, zIndex: 1 }
        }
        const group = view.group
        const focus = view.selected ?? (group ? null : view.hovered)
        if (focus === null && group) {
          if (!group.edges.has(edgeKey(ia, ib))) return { ...res, hidden: true }
          const s = Math.min(1, (attrs.strength as number) / 1000)
          const between = group.colors.has(ia) && group.colors.has(ib)
          return { ...res, color: between ? '#fafaf9' : focusEdgeColor(s), size: between ? 3 : 0.5 + 1.5 * s, zIndex: between ? 2 : 1 }
        }
        if ((attrs.strength as number) < view.minStrength || !visible(ia) || !visible(ib)) return { ...res, hidden: true }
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
      if (node.startsWith(FAMILY_PREFIX)) {
        containerRef.current?.style.setProperty('cursor', 'pointer')
        return
      }
      if (view.pair || view.group || view.family) return
      view.hovered = Number(node)
      if (view.selected === null) setFocusNeighbours(view.hovered)
      containerRef.current?.style.setProperty('cursor', 'pointer')
      sigma.refresh({ schedule: true })
    })
    sigma.on('leaveNode', () => {
      if (view.pair || view.group || view.family) {
        containerRef.current?.style.removeProperty('cursor')
        return
      }
      view.hovered = null
      if (view.selected === null) setFocusNeighbours(null)
      containerRef.current?.style.removeProperty('cursor')
      sigma.refresh({ schedule: true })
    })
    sigma.on('clickNode', ({ node, event }) => {
      if (node.startsWith(FAMILY_PREFIX)) {
        setPairWith(null)
        setSelected(null)
        setFamily(node.slice(FAMILY_PREFIX.length))
        return
      }
      const id = Number(node)
      // Shift-click a second person to see how the selected one is connected to them.
      if (event.original.shiftKey && view.selected !== null && id !== view.selected) {
        setPairWith(id)
        return
      }
      setPairWith(null)
      setSelected(id)
    })
    sigma.on('clickStage', () => {
      setPairWith(null)
      setSelected(null)
      setFamily(null)
    })

    return () => {
      sigma.kill()
      sigmaRef.current = null
      graphRef.current = null
    }
  }, [data])

  const links = useMemo(() => (data ? buildLinks(data) : []), [data])
  const pairA = pairWith !== null ? selected : null
  const pairShared = useMemo(
    () => (pairA !== null && pairWith !== null ? sharedPeople(links, pairA, pairWith) : []),
    [links, pairA, pairWith],
  )
  const pairPaths = useMemo(
    () => (pairA !== null && pairWith !== null && !links[pairA].has(pairWith) ? shortestPaths(links, pairA, pairWith) : []),
    [links, pairA, pairWith],
  )
  const pair = useMemo<Pair | null>(() => {
    if (pairA === null || pairWith === null) return null
    const nodes = new Set<number>([pairA, pairWith])
    const pathEdges = new Set<string>()
    for (const p of pairPaths)
      p.forEach((id, i) => {
        nodes.add(id)
        if (i > 0) pathEdges.add(edgeKey(p[i - 1], id))
      })
    for (const s of pairShared.slice(0, PAIR_SHARED_SHOWN)) nodes.add(s.id)
    return { a: pairA, b: pairWith, nodes, pathEdges }
  }, [pairA, pairWith, pairShared, pairPaths])

  const groupInfo = useMemo(
    () => (group.length >= 2 ? groupLinks(links, group) : { direct: [], common: [] }),
    [links, group],
  )
  const groupView = useMemo<GroupView | null>(() => {
    if (group.length < 2) return null
    const colors = new Map(group.map((m, k) => [m, groupColor(k)]))
    const nodes = new Set(group)
    const edges = new Set<string>(groupInfo.direct.map((l) => edgeKey(l.a, l.b)))
    for (const c of groupInfo.common.slice(0, GROUP_COMMON_SHOWN)) {
      nodes.add(c.id)
      for (const t of c.to) edges.add(edgeKey(c.id, t.m))
    }
    return { colors, nodes, edges }
  }, [group, groupInfo])

  const surnames = useMemo(() => (data ? buildSurnames(data) : new Map<string, Family>()), [data])
  const familyObj = family ? (surnames.get(family) ?? null) : null
  const familyDirect = useMemo(
    () => (familyObj ? groupLinks(links, familyObj.members).direct : []),
    [links, familyObj],
  )

  // Push React state into the reducers' view and redraw.
  useEffect(() => {
    const view = viewRef.current
    const graph = graphRef.current
    view.pair = pair
    view.group = groupView
    view.family = familyObj ? { key: familyObj.key, members: new Set(familyObj.members) } : null
    view.showFamilies = showFamilies
    view.hovered = pair || groupView ? null : view.hovered
    view.selected = selected
    view.neighbours = selected === null || !graph ? new Set() : new Set(graph.neighbors(String(selected)).map(Number))
    view.sources = sources
    view.multiOnly = multiOnly
    view.minStrength = STRENGTH_STEPS[strengthStep].value
    view.colorMode = colorMode
    // Synchronous, so the camera effect below reads positions sigma has already normalised.
    sigmaRef.current?.refresh()
  }, [selected, pair, groupView, familyObj, showFamilies, sources, multiOnly, strengthStep, colorMode, data])

  // Frame both people of a connection.
  useEffect(() => {
    const sigma = sigmaRef.current
    if (!sigma || pairA === null || pairWith === null) return
    const da = sigma.getNodeDisplayData(String(pairA))
    const db = sigma.getNodeDisplayData(String(pairWith))
    if (!da || !db) return
    const spread = Math.max(Math.abs(da.x - db.x), Math.abs(da.y - db.y))
    void sigma.getCamera().animate(
      { x: (da.x + db.x) / 2, y: (da.y + db.y) / 2, ratio: Math.min(1.2, Math.max(0.08, spread * 1.6)) },
      { duration: 450 },
    )
  }, [pairA, pairWith])

  // Frame the group's (or the open surname's) members when they change.
  const framed = familyObj ? familyObj.members : group
  useEffect(() => {
    const sigma = sigmaRef.current
    if (!sigma || framed.length < 2) return
    const pts = framed.map((m) => sigma.getNodeDisplayData(String(m))).filter((d) => d !== undefined)
    if (pts.length < 2) return
    const xs = pts.map((d) => d.x)
    const ys = pts.map((d) => d.y)
    const spread = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys))
    void sigma.getCamera().animate(
      {
        x: (Math.max(...xs) + Math.min(...xs)) / 2,
        y: (Math.max(...ys) + Math.min(...ys)) / 2,
        ratio: Math.min(1.2, Math.max(0.08, spread * 1.6)),
      },
      { duration: 450 },
    )
  }, [framed])

  // Move the camera to a newly selected person.
  useEffect(() => {
    const sigma = sigmaRef.current
    if (!sigma || selected === null || viewRef.current.pair) return
    const d = sigma.getNodeDisplayData(String(selected))
    if (!d) return
    const camera = sigma.getCamera()
    void camera.animate({ x: d.x, y: d.y, ratio: Math.min(camera.ratio, 0.25) }, { duration: 450 })
  }, [selected])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      // First leave a connection, then the selection.
      if (viewRef.current.pair) setPairWith(null)
      else if (viewRef.current.selected !== null) setSelected(null)
      else setFamily(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const searchIndex = useMemo(() => (data ? buildSearchIndex(data) : []), [data])
  const results = useMemo(() => (data ? searchPeople(data, searchIndex, query) : []), [query, data, searchIndex])
  const search = useCallback((q: string) => (data ? searchPeople(data, searchIndex, q, 8) : []), [data, searchIndex])
  const surnameResults = useMemo(() => searchSurnames(surnames, query), [surnames, query])
  const addToGroup = useCallback((ids: number[]) => {
    setGroup((g) => [...g, ...ids.filter((i) => !g.includes(i))].slice(0, 12))
    setPairWith(null)
    setSelected(null)
    setFamily(null)
  }, [])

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
      .sort(byShared)
  }, [data, adjacency, selected])

  const select = useCallback((id: number) => {
    setPairWith(null)
    setSelected(id)
    setQuery('')
  }, [])
  const openFamily = useCallback((key: string) => {
    setPairWith(null)
    setSelected(null)
    setFamily(key)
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
            {pair
              ? 'connection · Esc to go back to the person'
              : familyObj && selected === null
                ? `surname ${familyObj.name} · ${familyObj.members.length} people · white lines: named together · Esc to close`
                : groupView && selected === null
                ? `group of ${group.length} · white lines link members directly · click a person for details`
                : `${visibleCount.toLocaleString()} people · scroll to zoom · click a person · shift-click a second to connect · Esc to clear`}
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
            {(results.length > 0 || surnameResults.length > 0) && (
              <ul className="-mt-1 max-h-72 overflow-y-auto rounded border border-stone-800 bg-stone-950/90 custom-scrollbar">
                {surnameResults.map((f) => (
                  <li key={`s-${f.key}`} className="flex items-center border-b border-stone-900">
                    <button
                      type="button"
                      onClick={() => openFamily(f.key)}
                      title={f.members.slice(0, 12).map((i) => data.label[i]).join('\n')}
                      className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1 text-left text-sm text-amber-200/90 hover:bg-stone-800/60"
                    >
                      <Users className="size-3.5 shrink-0" aria-hidden />
                      <span className="truncate">Surname {f.name}</span>
                      <span className={`${mono} ml-auto shrink-0 text-[10px] text-stone-500`}>
                        {f.members.length} people
                      </span>
                    </button>
                  </li>
                ))}
                {results.map((i) => (
                  <li key={i} className="flex items-center">
                    <button
                      type="button"
                      onClick={() => select(i)}
                      className="flex min-w-0 flex-1 items-baseline justify-between gap-2 px-2 py-1 text-left text-sm hover:bg-stone-800/60"
                    >
                      <span className="truncate">{data.label[i]}</span>
                      <span className={`${mono} shrink-0 text-[10px] text-stone-500`}>{data.mentions[i]}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        addToGroup([i])
                        setQuery('')
                      }}
                      title={group.includes(i) ? 'Already in the group' : 'Add to the group, to search several people together'}
                      disabled={group.includes(i)}
                      className="px-2 py-1 text-stone-500 hover:text-amber-300 disabled:opacity-30"
                    >
                      <Plus className="size-3.5" aria-hidden />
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
              <button
                type="button"
                aria-pressed={showFamilies}
                onClick={() => setShowFamilies((v) => !v)}
                title="Draw a parent node per surname, linked to everyone filed under it"
                className={`ml-auto rounded border px-2 py-0.5 ${
                  showFamilies ? 'border-amber-600/60 bg-amber-900/30 text-amber-200' : 'border-stone-800 text-stone-500'
                }`}
              >
                surnames
              </button>
            </div>
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar">
          {data && pair ? (
            <ConnectionPanel
              key={`${pair.a}-${pair.b}`}
              data={data}
              links={links}
              a={pair.a}
              b={pair.b}
              shared={pairShared}
              paths={pairPaths}
              onSelect={select}
              onSwap={() => {
                setSelected(pair.b)
                setPairWith(pair.a)
              }}
              onClose={() => setPairWith(null)}
            />
          ) : data && selected === null && familyObj ? (
            <FamilyPanel
              key={familyObj.key}
              data={data}
              family={familyObj}
              direct={familyDirect}
              onSelect={select}
              onSearchAll={() => addToGroup(familyObj.members.slice(0, 12))}
              onConnect={(a, b) => {
                setSelected(a)
                setPairWith(b)
              }}
              onClose={() => setFamily(null)}
            />
          ) : data && selected === null && group.length > 0 ? (
            <GroupPanel
              data={data}
              members={group}
              direct={groupInfo.direct}
              common={groupInfo.common}
              onSelect={select}
              onRemove={(id) => setGroup((g) => g.filter((m) => m !== id))}
              onClear={() => setGroup([])}
              onConnect={(a, b) => {
                setSelected(a)
                setPairWith(b)
              }}
            />
          ) : data && selected !== null ? (
            <PersonPanel
              key={selected}
              data={data}
              id={selected}
              neighbours={neighbours}
              onSelect={select}
              onConnect={setPairWith}
              search={search}
              inGroup={group.includes(selected)}
              groupSize={group.length}
              onAddToGroup={() => addToGroup([selected])}
              onBackToGroup={() => setSelected(null)}
            />
          ) : (
            data && (
              <p className={`px-3 py-4 text-xs leading-relaxed text-stone-500`}>
                {data.n.toLocaleString()} people from {data.sources.join(' and ')}, linked when the same notice or court
                entry names them. Clusters are groups often named together. Search or click a person to see who they
                are linked to and the records behind it, then use “Connect to…” (or shift-click a second person) to
                see how two people are connected.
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
  onConnect,
  search,
  inGroup,
  groupSize,
  onAddToGroup,
  onBackToGroup,
}: {
  data: NetworkData
  id: number
  neighbours: Neighbour[]
  onSelect: (id: number) => void
  onConnect: (id: number) => void
  search: (q: string) => number[]
  inGroup: boolean
  groupSize: number
  onAddToGroup: () => void
  onBackToGroup: () => void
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
        <div className={`${mono} mb-1 flex gap-3 text-[10px]`}>
          {groupSize > 0 && (
            <button type="button" onClick={onBackToGroup} className="text-amber-300/80 hover:text-amber-200">
              ← group ({groupSize})
            </button>
          )}
          <button
            type="button"
            onClick={onAddToGroup}
            disabled={inGroup}
            className="text-stone-400 hover:text-amber-200 disabled:text-stone-600"
          >
            {inGroup ? 'in the group' : '+ add to group'}
          </button>
        </div>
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
        <ConnectTo id={id} data={data} onConnect={onConnect} search={search} />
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

/** "Connect to…": pick a second person to see how this one is connected to them. */
function ConnectTo({
  id,
  data,
  onConnect,
  search,
}: {
  id: number
  data: NetworkData
  onConnect: (id: number) => void
  search: (q: string) => number[]
}) {
  const [q, setQ] = useState('')
  const hits = useMemo(() => search(q).filter((i) => i !== id), [search, q, id])
  return (
    <div className="mt-3">
      <label className="relative block">
        <GitCompareArrows className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-stone-500" aria-hidden />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Connect to… (how are they linked?)"
          className="w-full rounded border border-stone-800 bg-stone-950/70 py-1.5 pl-7 pr-2 text-sm text-stone-100 placeholder:text-stone-600 focus:border-amber-600/60 focus:outline-none"
        />
      </label>
      {hits.length > 0 && (
        <ul className="mt-1 max-h-52 overflow-y-auto rounded border border-stone-800 bg-stone-950/90 custom-scrollbar">
          {hits.map((i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => onConnect(i)}
                className="flex w-full items-baseline justify-between gap-2 px-2 py-1 text-left text-sm hover:bg-stone-800/60"
              >
                <span className="truncate">{data.label[i]}</span>
                <span className={`${mono} shrink-0 text-[10px] text-stone-500`}>{data.mentions[i]}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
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
