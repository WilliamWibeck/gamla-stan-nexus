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
