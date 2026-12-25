import * as THREE from 'three'

import { lngLatToTown } from './townGeo'
import type { StreetCollection } from './townStreets'

/**
 * Markers over the roofs: a round one for a whole block (kvarter), a small square one for a single
 * house. HTML, so they stay sharp and can be reached with the keyboard; the pointer goes through
 * them to the canvas, which asks pick(), so dragging and zooming work on top of a marker too.
 */
export type TownMarker = {
  id: string
  kind: 'block' | 'house'
  lng: number
  lat: number
  /** Shown when the marker is hovered or open, and for blocks also up close. */
  name: string
  /** Households in the block; sets its size. */
  count: number
  /** Drawn dashed: the position is a guess. */
  uncertain?: boolean
  /** Houses only: a household is known to belong here. */
  matched?: boolean
}

/** Metres above the ground: the tallest eaves are at 16.5 (tools/town/build_gamla_stan.py). */
const LIFT = { block: 23, house: 19 }
/** Block names show when the camera is nearer than this, in metres. */
const NAME_RANGE = 300

type Box = [left: number, top: number, right: number, bottom: number]

type Placed = {
  marker: TownMarker
  point: THREE.Vector3
  element: HTMLButtonElement
  count: HTMLSpanElement
  /** Steps to the side, for markers that share a position. */
  shift: number
  x: number
  y: number
  size: number
  distance: number
  shown: boolean
  named: boolean
}

export type TownMarkers = {
  element: HTMLElement
  set: (markers: TownMarker[]) => void
  setHovered: (id: string | null) => void
  setOpen: (id: string | null) => void
  /** The marker at a pixel of the panel. Houses win over the block behind them. */
  pick: (x: number, y: number) => { id: string; point: THREE.Vector3 } | null
  update: (camera: THREE.PerspectiveCamera, width: number, height: number) => void
  /** Where names are drawn now, so street labels can keep clear. */
  nameBoxes: () => Box[]
}

export function createMarkers(streets: StreetCollection, onActivate: (id: string, point: THREE.Vector3) => void): TownMarkers {
  const element = document.createElement('div')
  element.className = 'nexus-town-markers'
  let placed: Placed[] = []
  let hovered: string | null = null
  let opened: string | null = null
  let boxes: Box[] = []
  const isLit = (p: Placed) => p.marker.id === hovered || p.marker.id === opened

  // The street lines carry the model's ground height; a marker takes the nearest one.
  const ground = streets.features.flatMap(({ geometry: g }) =>
    (g.type === 'Point' ? [g.coordinates] : g.coordinates.flat()).map(([lng, lat, h]) => lngLatToTown(lng, lat, h ?? 0)),
  )
  const groundAt = (p: THREE.Vector3) => {
    let height = 0
    let nearest = Infinity
    for (const g of ground) {
      const d = (g.x - p.x) ** 2 + (g.z - p.z) ** 2
      if (d < nearest) {
        nearest = d
        height = g.y
      }
    }
    return height
  }

  const mark = () => {
    for (const p of placed) {
      p.element.classList.toggle('hover', p.marker.id === hovered)
      p.element.classList.toggle('open', p.marker.id === opened)
    }
  }

  return {
    element,
    set: (markers) => {
      const positionKey = (m: TownMarker) => `${m.kind} ${m.lng} ${m.lat}`
      const together = new Map<string, number>()
      for (const m of markers) together.set(positionKey(m), (together.get(positionKey(m)) ?? 0) + 1)
      const seen = new Map<string, number>()
      placed = markers.map((marker) => {
        const key = positionKey(marker)
        const nth = seen.get(key) ?? 0
        seen.set(key, nth + 1)
        const point = lngLatToTown(marker.lng, marker.lat)
        point.y = groundAt(point) + LIFT[marker.kind]
        const button = document.createElement('button')
        button.type = 'button'
        button.className = marker.kind
        button.classList.toggle('uncertain', Boolean(marker.uncertain))
        button.classList.toggle('matched', Boolean(marker.matched))
        button.setAttribute(
          'aria-label',
          marker.kind === 'block' ? `Kvarteret ${marker.name}, ${marker.count} households` : marker.name,
        )
        const count = document.createElement('span')
        count.className = 'count'
        if (marker.kind === 'block') count.textContent = String(marker.count)
        const name = document.createElement('span')
        name.className = 'name'
        name.textContent = marker.name
        button.append(count, name)
        button.addEventListener('click', () => onActivate(marker.id, point))
        const shift = nth - ((together.get(key) ?? 1) - 1) / 2
        return { marker, point, element: button, count, shift, x: 0, y: 0, size: 0, distance: 0, shown: false, named: false }
      })
      element.replaceChildren(...placed.map((p) => p.element))
      mark()
    },
    setHovered: (id) => {
      if (id === hovered) return
      hovered = id
      mark()
    },
    setOpen: (id) => {
      opened = id
      mark()
    },
    pick: (x, y) => {
      let best: Placed | null = null
      let bestScore = Infinity
      for (const p of placed) {
        if (!p.shown) continue
        const distance = Math.hypot(p.x - x, p.y - y)
        if (distance > Math.max(p.size / 2, 8)) continue
        const score = distance + (p.marker.kind === 'house' ? 0 : 1000)
        if (score < bestScore) {
          best = p
          bestScore = score
        }
      }
      return best && { id: best.marker.id, point: best.point }
    },
    update: (camera, width, height) => {
      const pixels = height / (2 * Math.tan((camera.fov * Math.PI) / 360))
      const at = new THREE.Vector3()
      for (const p of placed) {
        const { marker, element: button } = p
        const distance = camera.position.distanceTo(p.point)
        at.copy(p.point).project(camera)
        const scale = pixels / distance
        p.size =
          marker.kind === 'block'
            ? THREE.MathUtils.clamp((7 + Math.sqrt(marker.count) * 1.5) * scale, 9, 26 + Math.sqrt(marker.count) * 1.4)
            : THREE.MathUtils.clamp(6 * scale, marker.matched ? 9 : 6, 16)
        p.x = ((at.x + 1) * width) / 2 + p.shift * (p.size + 2)
        p.y = ((1 - at.y) * height) / 2
        p.shown = at.z < 1 && p.x > -p.size && p.x < width + p.size && p.y > -p.size && p.y < height + p.size
        p.distance = distance
        p.named = false
        const lit = isLit(p)
        button.style.visibility = p.shown ? 'visible' : 'hidden'
        if (!p.shown) continue
        const size = Math.round(p.size)
        button.style.width = button.style.height = `${size}px`
        button.style.transform = `translate(${Math.round(p.x - size / 2)}px,${Math.round(p.y - size / 2)}px)`
        // Nearer markers on top, houses above blocks, the one in use above all.
        button.style.zIndex = String((lit ? 20000 : marker.kind === 'house' ? 10000 : 0) + Math.max(0, 5000 - Math.round(distance)))
        p.count.hidden = size < 17
      }
      // The marker in use is always named; then the nearest blocks, where names don't collide.
      boxes = []
      const candidates = placed.filter((p) => p.shown && (isLit(p) || (p.marker.kind === 'block' && p.distance < NAME_RANGE)))
      candidates.sort((a, b) => Number(isLit(b)) - Number(isLit(a)) || a.distance - b.distance)
      for (const p of candidates) {
        const half = p.marker.name.length * 3 + 4
        const top = p.y + p.size / 2
        const box: Box = [p.x - half, top, p.x + half, top + 16]
        p.named = isLit(p) || !boxes.some((b) => b[0] < box[2] && b[2] > box[0] && b[1] < box[3] && b[3] > box[1])
        if (p.named) boxes.push(box)
      }
      for (const p of placed) p.element.classList.toggle('named', p.named)
    },
    nameBoxes: () => [...boxes],
  }
}
