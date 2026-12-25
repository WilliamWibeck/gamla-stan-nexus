import mapboxgl from 'mapbox-gl'
import type { Notice } from './notices'

/**
 * Notices placed on their 1729 house lot ("Huset N:o 134 wid Lilla Nygatan"), one circle per lot.
 * Built by tools/place_notices_on_lots.py into public/notices/lots_<year>.json. Follows the same
 * filters as the street layer: it is fed the notices the filters leave.
 */
const SOURCE = 'nexus-notice-lots'
const LAYER = 'nexus-notice-lots-circle'
const LABEL = 'nexus-notice-lots-label'

type LotPlacement = {
  district: string
  number: string
  lat: number
  lng: number
  metres_from_street: number
  uncertain: boolean
}

const cache = new Map<number, Promise<Record<string, LotPlacement> | null>>()
export function loadNoticeLots(year: number): Promise<Record<string, LotPlacement> | null> {
  let p = cache.get(year)
  if (!p) {
    p = fetch(`/notices/lots_${year}.json`)
      .then((r) => (r.ok ? (r.json() as Promise<{ notices: Record<string, LotPlacement> }>) : null))
      .then((d) => d?.notices ?? null)
      .catch(() => null)
    cache.set(year, p)
  }
  return p
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

export type NoticeLot = { key: string; placement: LotPlacement; notices: Notice[] }

/** Notices per house lot, keyed "<district> <number>". Also used by the 3D town (NexusMap3D). */
export function groupByLot(notices: Notice[], lots: Record<string, LotPlacement>): Map<string, NoticeLot> {
  const out = new Map<string, NoticeLot>()
  for (const n of notices) {
    const p = lots[n.id]
    if (!p) continue
    const key = `${p.district} ${p.number}`
    const lot = out.get(key)
    if (lot) lot.notices.push(n)
    else out.set(key, { key, placement: p, notices: [n] })
  }
  return out
}

/** Also used by the 3D town (NexusMap3D). */
export function noticeLotPopupHtml(lot: NoticeLot, period: string): string {
  const { district, number, uncertain } = lot.placement
  const streets = [...new Set(lot.notices.map((n) => n.place).filter(Boolean))].join(', ')
  const items = [...lot.notices]
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 40)
    .map(
      (n) =>
        `<li><button type="button" data-notice="${escapeHtml(n.id)}" class="text-left leading-snug hover:text-amber-200"><span class="text-stone-500">${escapeHtml(n.date.slice(5))}</span> ${escapeHtml(n.label)}</button></li>`,
    )
    .join('')
  const more = lot.notices.length > 40 ? `<div class="mt-1 text-[8px] text-stone-500">… and ${lot.notices.length - 40} more</div>` : ''
  return `<div class="px-3 py-2 pr-9 font-[family-name:var(--font-nexus-mono)] text-[10px] text-stone-200" style="background:#0c0a09;border:1px solid #292524;border-radius:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)">
    <div class="font-[family-name:var(--font-nexus-serif)] text-[13px] text-amber-100">Huset N:o ${escapeHtml(number)} · ${escapeHtml(district)} district</div>
    <div class="mb-1.5 text-[9px] uppercase tracking-[0.18em] text-stone-500">${lot.notices.length} notice${lot.notices.length === 1 ? '' : 's'} · ${escapeHtml(period)}${streets ? ` · ${escapeHtml(streets)}` : ''}</div>
    <ul class="custom-scrollbar flex max-h-64 flex-col gap-0.5 overflow-y-auto border-t border-stone-800 pt-1.5">${items}</ul>${more}
    <div class="mt-1.5 text-[8px] text-stone-500">Placed by the 1729 lot numbering, traced from the 1729 lot map (Stockholms stadsmuseum); the number and street were read from the notice by machine.${
      uncertain ? ' <span class="text-amber-300/90">The map itself marks this lot’s position as uncertain.</span>' : ''
    }</div>
  </div>`
}

export type NoticeLotController = {
  setNotices: (year: number, notices: Notice[], period: string) => void
  setVisible: (visible: boolean) => void
  dispose: () => void
}

export function installNoticeLotLayer(map: mapboxgl.Map, onOpenNotice: (id: string) => void): NoticeLotController {
  let lots = new Map<string, NoticeLot>()
  let period = ''
  let visible = false
  let token = 0
  let disposed = false
  map.addSource(SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  map.addLayer({
    id: LAYER,
    type: 'circle',
    source: SOURCE,
    layout: { visibility: 'none' },
    paint: {
      'circle-color': '#f59e0b',
      'circle-radius': ['interpolate', ['linear'], ['sqrt', ['get', 'count']], 1, 3.5, 10, 13],
      'circle-opacity': 0.55,
      'circle-stroke-color': '#fde68a',
      'circle-stroke-width': 1,
      'circle-stroke-opacity': ['case', ['get', 'uncertain'], 0.35, 0.9],
      'circle-emissive-strength': 1,
    },
  })
  map.addLayer({
    id: LABEL,
    type: 'symbol',
    source: SOURCE,
    minzoom: 17,
    layout: { visibility: 'none', 'text-field': ['get', 'number'], 'text-size': 9, 'text-offset': [0, 1.2] },
    paint: { 'text-color': '#fde68a', 'text-halo-color': '#0c0a09', 'text-halo-width': 1.2, 'text-emissive-strength': 1 },
  })

  const setNotices = (year: number, notices: Notice[], label: string) => {
    const mine = ++token
    period = label
    void loadNoticeLots(year).then((placements) => {
      if (mine !== token || disposed) return
      lots = placements ? groupByLot(notices, placements) : new Map()
      ;(map.getSource(SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [...lots.values()].map((l) => ({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [l.placement.lng, l.placement.lat] },
          properties: { key: l.key, number: l.placement.number, count: l.notices.length, uncertain: l.placement.uncertain },
        })),
      })
    })
  }

  let popup: mapboxgl.Popup | null = null
  const onClick = (e: mapboxgl.MapMouseEvent & { features?: mapboxgl.GeoJSONFeature[] }) => {
    const lot = lots.get(String(e.features?.[0]?.properties?.key ?? ''))
    if (!lot) return
    popup?.remove()
    popup = new mapboxgl.Popup({ closeButton: true, closeOnClick: true, className: 'nexus-popup', maxWidth: '340px', offset: 8 })
      .setLngLat([lot.placement.lng, lot.placement.lat])
      .setHTML(noticeLotPopupHtml(lot, period))
      .addTo(map)
    popup.getElement()?.addEventListener('click', (ev) => {
      const id = (ev.target as HTMLElement | null)?.closest('[data-notice]')?.getAttribute('data-notice')
      if (id) onOpenNotice(id)
    })
  }
  const enter = () => (map.getCanvas().style.cursor = 'pointer')
  const leave = () => (map.getCanvas().style.cursor = '')
  map.on('click', LAYER, onClick)
  map.on('mouseenter', LAYER, enter)
  map.on('mouseleave', LAYER, leave)

  return {
    setNotices,
    setVisible: (v) => {
      visible = v
      if (disposed) return
      for (const id of [LAYER, LABEL]) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
      if (!visible) popup?.remove()
    },
    dispose: () => {
      if (disposed) return
      disposed = true
      token++
      popup?.remove()
      map.off('click', LAYER, onClick)
      map.off('mouseenter', LAYER, enter)
      map.off('mouseleave', LAYER, leave)
      for (const id of [LABEL, LAYER]) if (map.getLayer(id)) map.removeLayer(id)
      if (map.getSource(SOURCE)) map.removeSource(SOURCE)
    },
  }
}
