#!/usr/bin/env node
// Lay out the people network once, ahead of time, so the browser draws it without any physics.
//
//   node tools/layout_people_network.mjs [public/network] [--iterations 600]
//
// Reads <dir>/people.raw.json from tools/build_people_network.py, finds clusters of people who are
// often named together (Louvain, on link strength), places everyone with ForceAtlas2 (Barnes-Hut,
// so ~10k people take seconds), and writes <dir>/people.json in a compact column layout:
//   { sources, shards, clusters, n,
//     label[], x[], y[], mentions[], sourceMask[], cluster[], spellings[][], roles[][],
//     edges: [a, b, strength×1000, records, a, b, ...] }
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import Graph from 'graphology'
import louvain from 'graphology-communities-louvain'
import forceAtlas2 from 'graphology-layout-forceatlas2'

const args = process.argv.slice(2)
const dir = args.find((a) => !a.startsWith('--') && !/^\d+$/.test(a)) ?? 'public/network'
const itIdx = args.indexOf('--iterations')
const iterations = itIdx >= 0 ? Number(args[itIdx + 1]) : 600

const t0 = Date.now()
const raw = JSON.parse(readFileSync(join(dir, 'people.raw.json'), 'utf8'))
const n = raw.nodes.length
const graph = new Graph({ type: 'undirected' })

// Start on a golden-angle spiral, most mentioned in the middle: a deterministic, untangled start.
const order = [...raw.nodes.keys()].sort((a, b) => raw.nodes[b].mentions - raw.nodes[a].mentions)
const rank = new Array(n)
order.forEach((i, r) => (rank[i] = r))
raw.nodes.forEach((node, i) => {
  const r = Math.sqrt(rank[i] + 1) * 10
  const a = rank[i] * 2.399963
  graph.addNode(String(i), { x: r * Math.cos(a), y: r * Math.sin(a), size: 1 + Math.sqrt(node.mentions) })
})
for (const [a, b, w] of raw.edges) graph.addEdge(String(a), String(b), { weight: w })

const clusters = louvain(graph, { getEdgeWeight: 'weight', rng: mulberry32(1792) })
const clusterIds = new Map()
const sizes = new Map()
for (const c of Object.values(clusters)) sizes.set(c, (sizes.get(c) ?? 0) + 1)
// Renumber clusters by size, largest first, so the view can colour the big ones distinctly.
;[...sizes.entries()].sort((a, b) => b[1] - a[1]).forEach(([c], i) => clusterIds.set(c, i))

const settings = {
  ...forceAtlas2.inferSettings(graph),
  barnesHutOptimize: true,
  barnesHutTheta: 0.6,
  adjustSizes: false,
  outboundAttractionDistribution: true, // hubs (Ankarström, Konungen) do not swallow their neighbours
  strongGravityMode: true, // keeps the many small groups near the main body
  gravity: 0.05,
  scalingRatio: 6,
  slowDown: 2,
}
forceAtlas2.assign(graph, { iterations, getEdgeWeight: 'weight', settings })

const out = {
  sources: raw.sources,
  shards: raw.shards,
  clusters: sizes.size,
  n,
  label: [],
  x: [],
  y: [],
  mentions: [],
  sourceMask: [],
  cluster: [],
  spellings: [],
  roles: [],
  edges: [],
}
raw.nodes.forEach((node, i) => {
  const a = graph.getNodeAttributes(String(i))
  out.label.push(node.label)
  out.x.push(Math.round(a.x * 10) / 10)
  out.y.push(Math.round(a.y * 10) / 10)
  out.mentions.push(node.mentions)
  out.sourceMask.push(node.sources)
  out.cluster.push(clusterIds.get(clusters[String(i)]))
  out.spellings.push(node.spellings)
  out.roles.push(node.roles)
})
for (const [a, b, w, c] of raw.edges) out.edges.push(a, b, Math.max(1, Math.round(w * 1000)), c)
writeFileSync(join(dir, 'people.json'), JSON.stringify(out))

const big = [...sizes.values()].filter((s) => s >= 20).length
console.log(
  `${n} people, ${raw.edges.length} links, ${sizes.size} clusters (${big} with 20+ people), ` +
    `${iterations} layout iterations in ${((Date.now() - t0) / 1000).toFixed(1)} s -> ${join(dir, 'people.json')}`,
)

function mulberry32(seed) {
  return () => {
    seed |= 0
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
