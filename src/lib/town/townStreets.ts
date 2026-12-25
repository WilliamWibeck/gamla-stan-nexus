import * as THREE from 'three'

import { DEPTH } from './townShaders'
import { insideTown, lngLatToTown } from './townGeo'

type StreetFeature = GeoJSON.Feature<GeoJSON.MultiLineString | GeoJSON.Point, { place: string; placeId: string | null }>
export type StreetCollection = { features: StreetFeature[] }

export type StreetTally = { place: string; count: number; color: string }

type Glow = {
  place: string
  anchor: THREE.Vector3
  mesh: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>
  hit: THREE.Mesh
  /** Points along the street, or the square's centre. */
  spine: THREE.Vector3[]
  lit: number
}

const VERTEX = `attribute float side;varying float s;varying float d;void main(){s=side;vec4 m=modelViewMatrix*vec4(position,1.);d=-m.z;gl_Position=projectionMatrix*m;}`

/** Soft band in the category colour. Behind a house it stays faintly visible, so lanes can be found from any angle. */
const FRAGMENT = `varying float s;varying float d;uniform sampler2D z;uniform vec2 size;uniform vec3 color;uniform float lit,rest,time;${DEPTH}
void main(){float gap=d-D(gl_FragCoord.xy/size);float hidden=smoothstep(.6,3.,gap);float e=1.-abs(s);float band=smoothstep(0.,.75,e);float core=smoothstep(.45,.95,e);
float a=(band*.55+core*.45)*mix(rest,.92+.08*sin(time*3.),lit)*mix(1.,mix(.22,.5,lit),hidden);gl_FragColor=vec4(mix(color,vec3(1.),core*mix(.1,.45,lit)),a);
#include <colorspace_fragment>
}`

function ribbon(lines: THREE.Vector3[][], width: number, lift: number): THREE.BufferGeometry {
  const positions: number[] = []
  const sides: number[] = []
  const index: number[] = []
  for (const line of lines) {
    const start = positions.length / 3
    line.forEach((p, i) => {
      const a = line[Math.max(0, i - 1)]
      const b = line[Math.min(line.length - 1, i + 1)]
      const length = Math.hypot(b.x - a.x, b.z - a.z) || 1
      const nx = (-(b.z - a.z) / length) * (width / 2)
      const nz = ((b.x - a.x) / length) * (width / 2)
      positions.push(p.x + nx, p.y + lift, p.z + nz, p.x - nx, p.y + lift, p.z - nz)
      sides.push(1, -1)
      if (i > 0) {
        const k = start + i * 2
        index.push(k - 2, k - 1, k, k - 1, k + 1, k)
      }
    })
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  g.setAttribute('side', new THREE.Float32BufferAttribute(sides, 1))
  g.setIndex(index)
  return g
}

function disc(center: THREE.Vector3, radius: number, lift: number): THREE.BufferGeometry {
  const positions = [center.x, center.y + lift, center.z]
  const sides = [0]
  const index: number[] = []
  const n = 40
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * Math.PI * 2
    positions.push(center.x + Math.cos(a) * radius, center.y + lift, center.z + Math.sin(a) * radius)
    sides.push(1)
    if (i > 0) index.push(0, i + 1, i)
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  g.setAttribute('side', new THREE.Float32BufferAttribute(sides, 1))
  g.setIndex(index)
  return g
}

/** 0 for a single notice, 1 from about 400. */
const share = (count: number) => Math.min(1, (Math.sqrt(count) - 1) / 19)

export type TownStreets = {
  scene: THREE.Scene
  /** One glow per place. `points` places those the town's street file doesn't know. */
  setTallies: (tallies: StreetTally[], points: Map<string, [lng: number, lat: number]>) => void
  setVisible: (visible: boolean) => void
  setState: (hovered: string | null, opened: string | null) => void
  pick: (ray: THREE.Raycaster) => { place: string; point: THREE.Vector3 } | null
  anchor: (place: string) => THREE.Vector3 | null
  update: (dt: number, time: number) => void
  setSize: (width: number, height: number) => void
  dispose: () => void
}

/** Streets lit by their notices. Drawn after the final pass, so they keep their colour at night and in the engraving. */
export function createStreets(streets: StreetCollection, depth: THREE.Texture): TownStreets {
  const scene = new THREE.Scene()
  const shapes = new Map(streets.features.map((f) => [f.properties.place, f.geometry]))
  const size = { value: new THREE.Vector2(1, 1) }
  const clock = { value: 0 }
  let glows: Glow[] = []
  let hovered: string | null = null
  let opened: string | null = null

  const clear = () => {
    for (const g of glows) {
      scene.remove(g.mesh)
      g.mesh.geometry.dispose()
      g.mesh.material.dispose()
      g.hit.geometry.dispose()
    }
    glows = []
  }

  const make = (t: StreetTally, fallback: [number, number] | undefined): Glow | null => {
    const s = share(t.count)
    const geometry = shapes.get(t.place)
    let shape: THREE.BufferGeometry
    let hitShape: THREE.BufferGeometry
    let anchor: THREE.Vector3
    let spine: THREE.Vector3[]
    if (geometry?.type === 'MultiLineString') {
      const lines = geometry.coordinates.map((line) => line.map(([lng, lat, h]) => lngLatToTown(lng, lat, h ?? 0)))
      const longest = lines.reduce((a, b) => (b.length > a.length ? b : a))
      anchor = longest[Math.floor(longest.length / 2)].clone()
      spine = lines.flat()
      shape = ribbon(lines, 4 + s * 7, 0.6)
      hitShape = ribbon(lines, 13, 1.5)
    } else {
      // Squares and buildings: the model's own position if it has one, else the register's.
      const at = geometry?.type === 'Point' ? geometry.coordinates : fallback
      if (!at) return null
      anchor = lngLatToTown(at[0], at[1], at[2] ?? 6)
      if (!insideTown(anchor)) return null
      spine = [anchor]
      const radius = 9 + s * 16
      shape = disc(anchor, radius, 0.7)
      hitShape = disc(anchor, radius, 1.5)
    }
    const mesh = new THREE.Mesh(
      shape,
      new THREE.ShaderMaterial({
        transparent: true,
        depthTest: false,
        depthWrite: false,
        side: THREE.DoubleSide,
        uniforms: {
          z: { value: depth },
          size,
          time: clock,
          color: { value: new THREE.Color(t.color) },
          rest: { value: 0.3 + s * 0.4 },
          lit: { value: 0 },
        },
        vertexShader: VERTEX,
        fragmentShader: FRAGMENT,
      }),
    )
    mesh.renderOrder = s
    scene.add(mesh)
    const hit = new THREE.Mesh(hitShape, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }))
    return { place: t.place, anchor, mesh, hit, spine, lit: 0 }
  }

  return {
    scene,
    setTallies: (tallies, points) => {
      clear()
      for (const t of tallies) {
        const glow = make(t, points.get(t.place))
        if (glow) glows.push(glow)
      }
    },
    setVisible: (visible) => {
      scene.visible = visible
    },
    setState: (h, o) => {
      hovered = h
      opened = o
    },
    pick: (ray) => {
      if (!scene.visible) return null
      const hits = ray.intersectObjects(glows.map((g) => g.hit), false)
      if (hits.length === 0) return null
      // Bands overlap at crossings: take the street whose middle is nearest the pointer.
      const point = hits[0].point
      let best: Glow | null = null
      let bestDistance = Infinity
      for (const g of glows) {
        if (!hits.some((h) => h.object === g.hit)) continue
        const distance = Math.min(...g.spine.map((p) => Math.hypot(p.x - point.x, p.z - point.z)))
        if (distance < bestDistance) {
          best = g
          bestDistance = distance
        }
      }
      return best && { place: best.place, point }
    },
    anchor: (place) => glows.find((g) => g.place === place)?.anchor ?? null,
    update: (dt, time) => {
      clock.value = time
      for (const g of glows) {
        const target = g.place === hovered || g.place === opened ? 1 : 0
        g.lit += (target - g.lit) * (1 - Math.exp(-dt * 10))
        g.mesh.material.uniforms.lit.value = g.lit
      }
    },
    setSize: (width, height) => {
      size.value.set(width, height)
    },
    dispose: clear,
  }
}
