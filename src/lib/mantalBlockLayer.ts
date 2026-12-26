import mapboxgl from 'mapbox-gl'

/**
 * The 1790 mantalslängd (tax roll) households, one circle per block (kvarter).
 * Built by tools/build_mantal_blocks.py into public/mantal/1790.json. Placed by block only.
 */
export const MANTAL_SOURCE = 'nexus-mantal-blocks'
const LAYER = 'nexus-mantal-blocks-circle'
const LABEL = 'nexus-mantal-blocks-label'
const LOT_SOURCE = 'nexus-mantal-lots'
const LOT_LAYER = 'nexus-mantal-lots-circle'

export type MantalHousehold = {
  id: string
  block: string
  placed: 'wikidata' | 'estimated'
  lat: number
  lng: number
  district: string
  head_name: string | null
  head_title: string | null
  display: string | null
  /** person: a readable name; house: a building listed by its owner; role: only a title; none: unreadable. */
  kind: 'person' | 'house' | 'role' | 'none'
  widow: boolean
  /** Two separate readings of the page agree on the surname. False: only one reading has it. */
  name_sure: boolean
  /** The head's age and the number of people, only when both readings agree. */
  age: number | null
  size: number | null
  items: string[]
  /** The lines as the machine read them, errors included. Not shown on the map. */
  text: string
  property: string | null
  image: string | null
  block_uncertain: boolean
  /** Set when a 1792 notice puts this household on a 1729 house lot (checked by hand). */
  lot?: {
    district: string
    number: string
    lat: number
    lng: number
    relation: 'owner' | 'home' | 'shop' | 'office' | 'family'
    notice: string
    quote: string
  } | null
}

const RELATION: Record<string, string> = {
  owner: 'owns',
  home: 'lives in',
  shop: 'has a shop in',
  office: 'has an office in',
  family: 'same family and trade in',
}

function lotNote(h: MantalHousehold): string {
  if (!h.lot) return ''
  return `${RELATION[h.lot.relation] ?? 'at'} Huset N:o ${h.lot.number} (${h.lot.district})`
}

let dataPromise: Promise<MantalHousehold[] | null> | null = null
export function loadMantal1790(): Promise<MantalHousehold[] | null> {
  dataPromise ??= fetch('/mantal/1790.json')
    .then((r) => (r.ok ? (r.json() as Promise<MantalHousehold[]>) : null))
    .catch(() => null)
  return dataPromise
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

export type MantalBlock = {
  block: string
  lng: number
  lat: number
  households: MantalHousehold[]
  /** The block's position is a guess, or most of its households may belong to a neighbour. */
  estimated: boolean
}

/** Households per block. Also used by the 3D town (NexusMap3D). */
export function mantalBlocks(households: MantalHousehold[]): MantalBlock[] {
  const byBlock = new Map<string, MantalHousehold[]>()
  for (const h of households) {
    const list = byBlock.get(h.block)
    if (list) list.push(h)
    else byBlock.set(h.block, [h])
  }
  return [...byBlock.entries()].map(([block, list]) => ({
    block,
    lng: list[0].lng,
    lat: list[0].lat,
    households: list,
    estimated: list[0].placed === 'estimated' || list.filter((h) => h.block_uncertain).length > list.length / 2,
  }))
}

function blocksData(households: MantalHousehold[]): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: mantalBlocks(households).map(({ block, lng, lat, households: list, estimated }) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [lng, lat] },
      properties: {
        block,
        count: list.length,
        estimated,
      },
    })),
  }
}

const isNamed = (h: MantalHousehold) => h.kind === 'person' || h.kind === 'house'

function scanLink(image: string | null, label = 'scan'): string {
  return image
    ? `<a href="${escapeHtml(image)}" target="_blank" rel="noreferrer" class="shrink-0 text-amber-300/80 hover:text-amber-200">${label}</a>`
    : ''
}

function householdLine(h: MantalHousehold): string {
  const unsure = isNamed(h) && !h.name_sure
  const mark = unsure ? ' <span class="text-amber-300/90">(?)</span>' : ''
  const age = h.age ? `, ${h.age}` : ''
  const size = h.size && h.size > 1 ? ` <span class="text-stone-500">· ${h.size} people</span>` : ''
  const lot = h.lot ? ` <span class="text-amber-300/90">· ${escapeHtml(lotNote(h))}</span>` : ''
  return `<li class="flex items-baseline gap-2 leading-snug"><span class="min-w-0 flex-1${unsure ? ' text-stone-400' : ''}">${escapeHtml(h.display ?? '')}${age}${mark}${size}${lot}</span>${scanLink(h.image)}</li>`
}

/** Households without a readable name: the title where there is one, the rest as links to their pages. */
function unreadHtml(list: MantalHousehold[]): string {
  if (!list.length) return ''
  const pages = new Map<string, number>()
  for (const h of list) if (!h.display && h.image) pages.set(h.image, (pages.get(h.image) ?? 0) + 1)
  const links = [...pages].map(([image, n], i) => scanLink(image, `page ${i + 1}${n > 1 ? ` (${n})` : ''}`)).join(' ')
  return `<details class="mt-1.5 text-stone-400"><summary class="cursor-pointer text-[9px] text-stone-500 hover:text-stone-300">${list.length} more whose name could not be read</summary>
    <ul class="mt-1 flex flex-col gap-0.5">${list.filter((h) => h.display).map(householdLine).join('')}</ul>${
      links ? `<div class="mt-1.5 flex flex-wrap gap-x-2 gap-y-0.5"><span class="text-stone-500">Nothing readable, see the scans:</span>${links}</div>` : ''
    }</details>`
}

/** Also used by the 3D town (NexusMap3D). */
export function mantalBlockPopupHtml(block: string, list: MantalHousehold[]): string {
  const estimated = list[0]?.placed === 'estimated'
  const unsure = list.filter((h) => h.block_uncertain).length
  const named = list.filter(isNamed)
  const unnamed = list.filter((h) => !isNamed(h))
  return `<div class="px-3 py-2 pr-9 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200" style="background:#0c0a09;border:1px solid #292524;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)">
    <div class="font-[family-name:var(--font-nexus-serif)] text-[13px] text-sky-100">Kvarteret ${escapeHtml(block)}</div>
    <div class="mb-1.5 text-[9px] uppercase tracking-[0.18em] text-stone-500">${list.length} households · ${named.length} with a readable name · 1790</div>
    <div class="custom-scrollbar max-h-64 overflow-y-auto border-t border-stone-800 pt-1.5">
      <ul class="flex flex-col gap-0.5">${named.map(householdLine).join('')}</ul>${unreadHtml(unnamed)}
    </div>
    <div class="mt-1.5 text-[8px] text-stone-500">From the 1790 mantalslängd, read by machine and placed by block, not by house. Names marked <span class="text-amber-300/90">(?)</span> are less certain. What could not be read is left out: see the scan.${
      estimated ? ' This block no longer exists; its position is estimated from its neighbours.' : ''
    }${
      unsure
        ? ` <span class="text-amber-300/90">${unsure} of these households follow a block heading the OCR missed; many probably belong to neighbouring blocks.</span>`
        : ''
    }</div>
  </div>`
}

/** A household matched by hand to a house. Also used by the 3D town (NexusMap3D). */
export function mantalHousePopupHtml(h: MantalHousehold): string {
  if (!h.lot) return ''
  return `<div class="px-3 py-2 pr-9 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200" style="background:#0c0a09;border:1px solid #292524;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)">
    <div class="font-[family-name:var(--font-nexus-serif)] text-[13px] text-amber-100">${escapeHtml(h.display ?? '')}</div>
    <div class="mb-1.5 text-[9px] uppercase tracking-[0.18em] text-stone-500">Kvarteret ${escapeHtml(h.block)} · ${escapeHtml(lotNote(h))}</div>
    <div class="border-t border-stone-800 pt-1.5 italic text-stone-300">“${escapeHtml(h.lot.quote)}”</div>
    <div class="mt-1.5 text-[8px] text-stone-500">Mantalslängd 1790 household, matched by hand to a 1792 notice that names the same person and trade at this 1729 lot number.${
      h.image ? ` <a href="${escapeHtml(h.image)}" target="_blank" rel="noreferrer" class="text-amber-300/80 hover:text-amber-200">Roll scan</a>` : ''
    }</div>
  </div>`
}

export type MantalLayerController = { setVisible: (visible: boolean) => void; dispose: () => void }

/** Adds the block circles (hidden until setVisible(true)). Loads its own data. */
export function installMantalBlockLayer(map: mapboxgl.Map): MantalLayerController {
  let households: MantalHousehold[] = []
  let visible = false
  map.addSource(MANTAL_SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  const scale = (lo: number, hi: number): mapboxgl.Expression => ['interpolate', ['linear'], ['sqrt', ['get', 'count']], 1, lo, 24, hi]
  map.addLayer({
    id: LAYER,
    type: 'circle',
    source: MANTAL_SOURCE,
    layout: { visibility: 'none' },
    paint: {
      'circle-color': '#38bdf8',
      'circle-radius': scale(4, 22),
      'circle-opacity': ['case', ['get', 'estimated'], 0.12, 0.28],
      'circle-stroke-color': '#7dd3fc',
      'circle-stroke-width': 1.2,
      'circle-stroke-opacity': ['case', ['get', 'estimated'], 0.45, 0.9],
      'circle-emissive-strength': 1,
    },
  })
  map.addLayer({
    id: LABEL,
    type: 'symbol',
    source: MANTAL_SOURCE,
    minzoom: 15.5,
    layout: {
      visibility: 'none',
      'text-field': ['get', 'block'],
      'text-size': 10,
      'text-offset': [0, 1.4],
      'text-allow-overlap': false,
    },
    paint: { 'text-color': '#bae6fd', 'text-halo-color': '#0c0a09', 'text-halo-width': 1.2, 'text-emissive-strength': 1 },
  })

  map.addSource(LOT_SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  map.addLayer({
    id: LOT_LAYER,
    type: 'circle',
    source: LOT_SOURCE,
    layout: { visibility: 'none' },
    paint: {
      'circle-color': '#fbbf24',
      'circle-radius': 5,
      'circle-stroke-color': '#0c0a09',
      'circle-stroke-width': 1.5,
      'circle-emissive-strength': 1,
    },
  })

  void loadMantal1790().then((list) => {
    if (!list) return
    households = list
    ;(map.getSource(MANTAL_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(blocksData(list))
    ;(map.getSource(LOT_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData({
      type: 'FeatureCollection',
      features: list
        .filter((h) => h.lot)
        .map((h) => ({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [h.lot!.lng, h.lot!.lat] },
          properties: { id: h.id },
        })),
    })
  })

  let popup: mapboxgl.Popup | null = null
  const onClick = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const block = e.features?.[0]?.properties?.block
    if (typeof block !== 'string') return
    // A matched house sits on top of its block circle: let its own popup win
    if (map.getLayer(LOT_LAYER) && map.queryRenderedFeatures(e.point, { layers: [LOT_LAYER] }).length) return
    popup?.remove()
    popup = new mapboxgl.Popup({ closeButton: true, closeOnClick: true, className: 'nexus-popup', maxWidth: '320px', offset: 8 })
      .setLngLat(e.lngLat)
      .setHTML(mantalBlockPopupHtml(block, households.filter((h) => h.block === block)))
      .addTo(map)
  }
  const enter = () => (map.getCanvas().style.cursor = 'pointer')
  const leave = () => (map.getCanvas().style.cursor = '')
  const onLotClick = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const h = households.find((x) => x.id === e.features?.[0]?.properties?.id)
    if (!h?.lot) return
    popup?.remove()
    popup = new mapboxgl.Popup({ closeButton: true, closeOnClick: true, className: 'nexus-popup', maxWidth: '320px', offset: 8 })
      .setLngLat([h.lot.lng, h.lot.lat])
      .setHTML(mantalHousePopupHtml(h))
      .addTo(map)
  }
  map.on('click', LAYER, onClick)
  map.on('mouseenter', LAYER, enter)
  map.on('mouseleave', LAYER, leave)
  map.on('click', LOT_LAYER, onLotClick)
  map.on('mouseenter', LOT_LAYER, enter)
  map.on('mouseleave', LOT_LAYER, leave)

  return {
    setVisible: (v) => {
      visible = v
      for (const id of [LAYER, LABEL, LOT_LAYER]) {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
      }
      if (!visible) popup?.remove()
    },
    dispose: () => {
      popup?.remove()
      map.off('click', LAYER, onClick)
      map.off('mouseenter', LAYER, enter)
      map.off('mouseleave', LAYER, leave)
      map.off('click', LOT_LAYER, onLotClick)
      map.off('mouseenter', LOT_LAYER, enter)
      map.off('mouseleave', LOT_LAYER, leave)
    },
  }
}
