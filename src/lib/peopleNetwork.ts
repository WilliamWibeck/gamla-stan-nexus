/**
 * Data for the People network view: public/network/people.json (tools/build_people_network.py, then
 * tools/layout_people_network.mjs) and per-person records in public/network/details/<i % shards>.json.
 */

export type NetworkData = {
  sources: string[]
  shards: number
  clusters: number
  n: number
  label: string[]
  x: number[]
  y: number[]
  mentions: number[]
  sourceMask: number[]
  cluster: number[]
  spellings: string[][]
  roles: string[][]
  /** Flat: a, b, strength × 1000, shared records, a, b, … */
  edges: number[]
}

export type PersonRecord = {
  /** Record number, shared by everyone named in the record (for finding shared records). */
  r: number
  t: string
  d: string | null
  s: number
  p: number | null
  role: string | null
  x: string
  q: string
  u: string | null
}

export type Neighbour = { id: number; strength: number; shared: number }

export async function loadNetwork(): Promise<NetworkData> {
  const res = await fetch('/network/people.json')
  if (!res.ok) throw new Error(`people.json: ${res.status}`)
  return (await res.json()) as NetworkData
}

const shardCache = new Map<number, Promise<Record<string, PersonRecord[]>>>()

export function loadRecords(data: NetworkData, id: number): Promise<PersonRecord[]> {
  const shard = id % data.shards
  let p = shardCache.get(shard)
  if (!p) {
    p = fetch(`/network/details/${shard}.json`).then((r) => {
      if (!r.ok) throw new Error(`details/${shard}.json: ${r.status}`)
      return r.json() as Promise<Record<string, PersonRecord[]>>
    })
    p.catch(() => shardCache.delete(shard))
    shardCache.set(shard, p)
  }
  return p.then((s) => s[String(id)] ?? [])
}

/** Lower case, no accents, 1700s spelling folded (w/v, c/k …), as the Python name matching does. */
export function foldName(s: string): string {
  let n = s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  for (const [a, b] of [
    ['w', 'v'],
    ['ph', 'f'],
    ['ck', 'k'],
    ['c', 'k'],
    ['q', 'k'],
    ['z', 's'],
    ['th', 't'],
    ['y', 'i'],
    ['j', 'i'],
  ] as const)
    n = n.replaceAll(a, b)
  return n.replace(/(.)\1+/g, '$1').replace(/[^a-z ]+/g, ' ').replace(/\s+/g, ' ').trim()
}

export const CLUSTER_COLORS = [
  '#e7c547',
  '#e15759',
  '#5b8fd1',
  '#59a14f',
  '#f28e2b',
  '#b07aa1',
  '#76b7b2',
  '#ff9da7',
  '#c49a6c',
  '#9c8ade',
  '#8cd17d',
  '#f1ce63',
]
export const OTHER_CLUSTER = '#6e6878'
export const DIM_NODE = '#25222b'

/** Colours for colouring by source: one source each, then "more than one". */
export const SOURCE_COLORS = ['#e7c547', '#a78bfa', '#5b8fd1', '#59a14f']
export const MULTI_SOURCE = '#f5f5f4'

export function sourceColor(mask: number): string {
  if (mask & (mask - 1)) return MULTI_SOURCE
  return SOURCE_COLORS[Math.log2(mask)] ?? OTHER_CLUSTER
}

/** Search index: each person's label and spellings, folded, for substring search. */
export function buildSearchIndex(data: NetworkData): string[] {
  return data.label.map((l, i) => [foldName(l), ...data.spellings[i].map(foldName)].join(' | '))
}

/** Up to `limit` people matching a query in any spelling, most mentioned first. */
export function searchPeople(data: NetworkData, index: string[], query: string, limit = 12): number[] {
  const q = foldName(query)
  if (q.length < 2) return []
  const hits: number[] = []
  for (let i = 0; i < data.n; i++) if (index[i].includes(q)) hits.push(i)
  return hits.sort((a, b) => data.mentions[b] - data.mentions[a]).slice(0, limit)
}

/** Per person: their links as neighbour → [strength × 1000, shared records]. */
export type Links = Map<number, [number, number]>[]

export function buildLinks(data: NetworkData): Links {
  const links: Links = Array.from({ length: data.n }, () => new Map())
  const e = data.edges
  for (let k = 0; k < e.length; k += 4) {
    links[e[k]].set(e[k + 1], [e[k + 2], e[k + 3]])
    links[e[k + 1]].set(e[k], [e[k + 2], e[k + 3]])
  }
  return links
}

export type SharedPerson = { id: number; a: [number, number]; b: [number, number] }

/** People linked to both a and b, strongest first (by the weaker of the two links, so someone
 * tied closely to both ranks above someone tied closely to one and loosely to the other). */
export function sharedPeople(links: Links, a: number, b: number): SharedPerson[] {
  const out: SharedPerson[] = []
  const [small, large] = links[a].size <= links[b].size ? [a, b] : [b, a]
  for (const [id] of links[small]) {
    if (id === a || id === b || !links[large].has(id)) continue
    out.push({ id, a: links[a].get(id)!, b: links[b].get(id)! })
  }
  return out.sort(
    (x, y) => Math.min(y.a[0], y.b[0]) - Math.min(x.a[0], x.b[0]) || y.a[0] + y.b[0] - (x.a[0] + x.b[0]),
  )
}

/**
 * The strongest shortest chains from a to b: breadth-first distances from both ends, then every
 * shortest path (capped) scored by its weakest link. Empty if they are not connected within maxHops.
 */
export function shortestPaths(links: Links, a: number, b: number, count = 3, maxHops = 6): number[][] {
  const bfs = (start: number) => {
    const dist = new Map<number, number>([[start, 0]])
    let frontier = [start]
    for (let d = 1; d <= maxHops && frontier.length; d++) {
      const next: number[] = []
      for (const u of frontier)
        for (const [v] of links[u])
          if (!dist.has(v)) {
            dist.set(v, d)
            next.push(v)
          }
      frontier = next
    }
    return dist
  }
  const fromA = bfs(a)
  const total = fromA.get(b)
  if (total === undefined) return []
  const fromB = bfs(b)
  const paths: { path: number[]; score: number }[] = []
  const walk = (path: number[], score: number) => {
    if (paths.length >= 2000) return
    const u = path[path.length - 1]
    if (u === b) {
      paths.push({ path: [...path], score })
      return
    }
    const d = path.length // distance of the next node from a
    for (const [v, [s]] of links[u])
      if (fromA.get(v) === d && fromB.get(v) === total - d) {
        path.push(v)
        walk(path, Math.min(score, s))
        path.pop()
      }
  }
  walk([a], Infinity)
  return paths
    .sort((x, y) => y.score - x.score)
    .slice(0, count)
    .map((p) => p.path)
}
