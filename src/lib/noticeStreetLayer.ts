/**
 * Street layer for newspaper notices: each street named in the notices is drawn along its real
 * shape (OpenStreetMap), thicker and brighter the more notices it has, coloured by its most common
 * category. Squares and buildings without a street shape are drawn as circles.
 *
 * Notices are placed only to street level, so this shows "how much happened on this street",
 * never a position inside it.
 */
import mapboxgl from 'mapbox-gl'

import { categoryById, categoryColor, NEXUS_CATEGORIES, type CategoryId } from './nexusCategories'
import type { PlaceTally } from './notices'

export const NOTICE_SOURCE = 'nexus-notice-places'
export const NOTICE_LAYERS = {
  glow: 'nexus-notice-street-glow',
  line: 'nexus-notice-street-line',
  point: 'nexus-notice-place-point',
} as const

type PlacesCollection = GeoJSON.FeatureCollection<GeoJSON.Geometry, { place: string; shape: 'street' | 'point' }>

let placesPromise: Promise<PlacesCollection | null> | null = null

export function loadNoticePlaces(): Promise<PlacesCollection | null> {
  placesPromise ??= fetch('/notices/places.geojson')
    .then((r) => (r.ok ? (r.json() as Promise<PlacesCollection>) : null))
    .catch(() => null)
  return placesPromise
}

/** Join tallies onto the place shapes; places with no notices in the current filter are dropped. */
export function noticePlacesData(
  places: PlacesCollection | null,
  tallies: Map<string, PlaceTally>,
): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = []
  for (const f of places?.features ?? []) {
    const t = tallies.get(f.properties.place)
    if (!t) continue
    features.push({
      type: 'Feature',
      geometry: f.geometry,
      properties: {
        place: t.place,
        shape: f.properties.shape,
        count: t.total,
        color: categoryColor(t.top),
        tally: JSON.stringify(t),
      },
    })
  }
  return { type: 'FeatureCollection', features }
}

const countScale = (lo: number, hi: number): mapboxgl.Expression => [
  'interpolate', ['linear'], ['sqrt', ['get', 'count']],
  1, lo,
  20, hi,
]

/** Streets stay faint until hovered (or opened): then they light up. */
const lit: mapboxgl.Expression = [
  'any',
  ['boolean', ['feature-state', 'hover'], false],
  ['boolean', ['feature-state', 'open'], false],
]
const whenLit = (on: unknown, off: unknown): mapboxgl.Expression => ['case', lit, on, off] as mapboxgl.Expression

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

/** Also used by the 3D town (NexusMap3D). */
export function noticeStreetPopupHtml(t: PlaceTally, monthLabel: string): string {
  const rows = NEXUS_CATEGORIES.filter((c) => t.byCategory[c.id as CategoryId])
    .map(
      (c) =>
        `<li class="flex items-center gap-1.5"><span style="background:${c.color}" class="inline-block size-1.5 rounded-full"></span>${escapeHtml(c.label)} <span class="ml-auto text-stone-400">${t.byCategory[c.id as CategoryId]}</span></li>`,
    )
    .join('')
  const samples = t.samples
    .map(
      (s) =>
        `<li><button type="button" data-notice-id="${escapeHtml(s.id)}" class="w-full cursor-pointer rounded px-1 py-0.5 text-left leading-snug hover:bg-stone-800/80 hover:text-amber-100"><span class="text-stone-500">${s.date.slice(5)}</span> <span style="color:${categoryById(s.category).color}">●</span> ${escapeHtml(s.label)}</button></li>`,
    )
    .join('')
  return `<div class="nexus-notice-popup px-3 py-2 pr-9 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200" style="background:#0c0a09;border:1px solid #292524;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)">
    <div class="font-[family-name:var(--font-nexus-serif)] text-[13px] text-amber-100">${escapeHtml(t.place)}</div>
    <div class="mb-1.5 text-[9px] uppercase tracking-[0.18em] text-stone-500">${t.total} notice${t.total === 1 ? '' : 's'} · ${escapeHtml(monthLabel)}</div>
    <ul class="mb-1.5 flex flex-col gap-0.5">${rows}</ul>
    <ul class="custom-scrollbar flex max-h-56 flex-col gap-0.5 overflow-y-auto border-t border-stone-800 pt-1.5">${samples}</ul>
    <button type="button" data-show-place="${escapeHtml(t.place)}" class="mt-2 w-full cursor-pointer rounded border border-amber-700/60 bg-amber-950/40 px-2 py-1 text-[10px] text-amber-100 hover:bg-amber-900/50">Show all ${t.total} in the notice list →</button>
    <div class="mt-1.5 text-[8px] text-stone-500">Click a notice to read it in full. Placed by street name only, not by house.</div>
  </div>`
}

export type NoticeLayerController = {
  setData: (data: GeoJSON.FeatureCollection) => void
  setVisible: (visible: boolean) => void
  dispose: () => void
}

/** Adds the source and layers. Call after the style has loaded, before other overlays so they draw on top. */
export function installNoticeStreetLayer(
  map: mapboxgl.Map,
  initial: GeoJSON.FeatureCollection,
  getMonthLabel: () => string,
  onOpenNotice?: (noticeId: string) => void,
  onShowPlace?: (place: string) => void,
): NoticeLayerController {
  map.addSource(NOTICE_SOURCE, { type: 'geojson', data: initial, promoteId: 'place' })

  map.addLayer({
    id: NOTICE_LAYERS.glow,
    type: 'line',
    source: NOTICE_SOURCE,
    filter: ['==', ['get', 'shape'], 'street'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-color': ['get', 'color'],
      'line-width': countScale(10, 26),
      'line-blur': 10,
      // Nearly invisible, but still there to catch the mouse on a wide band around the street.
      'line-opacity': whenLit(0.55, 0.01),
      'line-emissive-strength': 1,
    },
  })
  map.addLayer({
    id: NOTICE_LAYERS.line,
    type: 'line',
    source: NOTICE_SOURCE,
    filter: ['==', ['get', 'shape'], 'street'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-color': ['get', 'color'],
      'line-width': whenLit(countScale(3, 8), countScale(1, 3)),
      'line-opacity': whenLit(1, countScale(0.18, 0.45)),
      'line-emissive-strength': 1,
    },
  })
  map.addLayer({
    id: NOTICE_LAYERS.point,
    type: 'circle',
    source: NOTICE_SOURCE,
    filter: ['==', ['get', 'shape'], 'point'],
    paint: {
      'circle-color': ['get', 'color'],
      'circle-radius': countScale(4, 18),
      'circle-opacity': whenLit(0.45, 0.06),
      'circle-stroke-color': ['get', 'color'],
      'circle-stroke-width': whenLit(2, 1),
      'circle-stroke-opacity': whenLit(1, 0.35),
      'circle-emissive-strength': 1,
    },
  })

  let popup: mapboxgl.Popup | null = null
  let hovered: string | number | null = null
  let opened: string | number | null = null
  const setState = (id: string | number | null, key: 'hover' | 'open', on: boolean) => {
    if (id !== null && map.getSource(NOTICE_SOURCE)) map.setFeatureState({ source: NOTICE_SOURCE, id }, { [key]: on })
  }
  const onClick = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const raw = e.features?.[0]?.properties?.tally
    if (typeof raw !== 'string') return
    popup?.remove()
    setState(opened, 'open', false)
    opened = e.features?.[0]?.id ?? null
    setState(opened, 'open', true)
    popup = new mapboxgl.Popup({ closeButton: true, closeOnClick: true, className: 'nexus-popup', maxWidth: '300px', offset: 8 })
      .setLngLat(e.lngLat)
      .setHTML(noticeStreetPopupHtml(JSON.parse(raw) as PlaceTally, getMonthLabel()))
      .addTo(map)
    const thisPopup = popup
    thisPopup.on('close', () => {
      if (popup === thisPopup) {
        setState(opened, 'open', false)
        opened = null
      }
    })
    popup.getElement()?.addEventListener('click', (ev) => {
      const btn = (ev.target as HTMLElement).closest<HTMLElement>('[data-notice-id]')
      if (btn?.dataset.noticeId) onOpenNotice?.(btn.dataset.noticeId)
      const all = (ev.target as HTMLElement).closest<HTMLElement>('[data-show-place]')
      if (all?.dataset.showPlace) onShowPlace?.(all.dataset.showPlace)
    })
  }
  const enter = () => (map.getCanvas().style.cursor = 'pointer')
  const move = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const id = e.features?.[0]?.id ?? null
    if (id === hovered) return
    setState(hovered, 'hover', false)
    hovered = id
    setState(hovered, 'hover', true)
  }
  const leave = () => {
    map.getCanvas().style.cursor = ''
    setState(hovered, 'hover', false)
    hovered = null
  }
  const hitLayers = [NOTICE_LAYERS.glow, NOTICE_LAYERS.point]
  for (const id of hitLayers) {
    map.on('click', id, onClick)
    map.on('mouseenter', id, enter)
    map.on('mousemove', id, move)
    map.on('mouseleave', id, leave)
  }

  return {
    setData: (data) => (map.getSource(NOTICE_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(data),
    setVisible: (visible) => {
      for (const id of Object.values(NOTICE_LAYERS)) {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
      }
      if (!visible) popup?.remove()
    },
    dispose: () => {
      popup?.remove()
      for (const id of hitLayers) {
        map.off('click', id, onClick)
        map.off('mouseenter', id, enter)
        map.off('mousemove', id, move)
        map.off('mouseleave', id, leave)
      }
    },
  }
}
