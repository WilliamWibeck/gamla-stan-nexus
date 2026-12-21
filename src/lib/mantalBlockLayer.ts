import mapboxgl from 'mapbox-gl'

/**
 * The 1790 mantalslängd (tax roll) households, one circle per block (kvarter).
 * Built by tools/build_mantal_blocks.py into public/mantal/1790.json. Placed by block only.
 */
export const MANTAL_SOURCE = 'nexus-mantal-blocks'
const LAYER = 'nexus-mantal-blocks-circle'
const LABEL = 'nexus-mantal-blocks-label'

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
  widow: boolean
  size: number | null
  items: string[]
  text: string
  property: string | null
  image: string | null
  block_uncertain: boolean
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

function blocksData(households: MantalHousehold[]): GeoJSON.FeatureCollection {
  const byBlock = new Map<string, MantalHousehold[]>()
  for (const h of households) {
    const list = byBlock.get(h.block)
    if (list) list.push(h)
    else byBlock.set(h.block, [h])
  }
  return {
    type: 'FeatureCollection',
    features: [...byBlock.entries()].map(([block, list]) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [list[0].lng, list[0].lat] },
      properties: {
        block,
        count: list.length,
        people: list.reduce((n, h) => n + (h.size ?? 1), 0),
        estimated: list[0].placed === 'estimated' || list.filter((h) => h.block_uncertain).length > list.length / 2,
      },
    })),
  }
}

function householdLine(h: MantalHousehold): string {
  const who = h.display || [h.head_title, h.head_name].filter(Boolean).join(' ') || h.text.split('\n')[0] || '(unread)'
  const size = h.size && h.size > 1 ? ` <span class="text-stone-500">· ${h.size}</span>` : ''
  const scan = h.image
    ? ` <a href="${escapeHtml(h.image)}" target="_blank" rel="noreferrer" class="text-amber-300/80 hover:text-amber-200">scan</a>`
    : ''
  return `<li class="leading-snug" title="${escapeHtml(h.text)}">${escapeHtml(who)}${size}${scan}</li>`
}

function popupHtml(block: string, list: MantalHousehold[]): string {
  const estimated = list[0]?.placed === 'estimated'
  const people = list.reduce((n, h) => n + (h.size ?? 1), 0)
  const unsure = list.filter((h) => h.block_uncertain).length
  return `<div class="px-3 py-2 pr-9 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200" style="background:#0c0a09;border:1px solid #292524;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)">
    <div class="font-[family-name:var(--font-nexus-serif)] text-[13px] text-sky-100">Kvarteret ${escapeHtml(block)}</div>
    <div class="mb-1.5 text-[9px] uppercase tracking-[0.18em] text-stone-500">${list.length} households · ${people} people · 1790</div>
    <ul class="custom-scrollbar flex max-h-64 flex-col gap-0.5 overflow-y-auto border-t border-stone-800 pt-1.5">${list.map(householdLine).join('')}</ul>
    <div class="mt-1.5 text-[8px] text-stone-500">Mantalslängd 1790, read by machine; abbreviations expanded (hover a line for the text as written). Check names against the scan.${
      estimated ? ' This block no longer exists; its position is estimated from its neighbours.' : ''
    }${
      unsure
        ? ` <span class="text-amber-300/90">${unsure} of these households follow a block heading the OCR missed; many probably belong to neighbouring blocks.</span>`
        : ''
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

  void loadMantal1790().then((list) => {
    if (!list) return
    households = list
    ;(map.getSource(MANTAL_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(blocksData(list))
  })

  let popup: mapboxgl.Popup | null = null
  const onClick = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const block = e.features?.[0]?.properties?.block
    if (typeof block !== 'string') return
    popup?.remove()
    popup = new mapboxgl.Popup({ closeButton: true, closeOnClick: true, className: 'nexus-popup', maxWidth: '320px', offset: 8 })
      .setLngLat(e.lngLat)
      .setHTML(popupHtml(block, households.filter((h) => h.block === block)))
      .addTo(map)
  }
  const enter = () => (map.getCanvas().style.cursor = 'pointer')
  const leave = () => (map.getCanvas().style.cursor = '')
  map.on('click', LAYER, onClick)
  map.on('mouseenter', LAYER, enter)
  map.on('mouseleave', LAYER, leave)

  return {
    setVisible: (v) => {
      visible = v
      for (const id of [LAYER, LABEL]) {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
      }
      if (!visible) popup?.remove()
    },
    dispose: () => {
      popup?.remove()
      map.off('click', LAYER, onClick)
      map.off('mouseenter', LAYER, enter)
      map.off('mouseleave', LAYER, leave)
    },
  }
}
