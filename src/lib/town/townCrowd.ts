import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

type Point = [x: number, y: number, z: number]

/** From public/town/scene.json. `walks` start with a kind: 0 lane, 1 street, 2 quay, 5 coach road. */
export type TownScene = {
  smoke: Point[]
  lamps: Point[]
  labels: [name: string, x: number, north: number, height: number, main: number][]
  walks: [kind: number, path: Point[]][]
  stand: Point[]
  guards: Point[]
}

const KIND = { man: 0, woman: 1, cart: 2, guard: 3, coach: 4 } as const

type Member = {
  kind: number
  scale: number
  /** Someone walking to and fro along a path … */
  path?: Point[]
  progress: number
  speed: number
  offset: number
  /** … or standing at a point. */
  at?: Point
  turn: number
  still?: boolean
}

const COATS = ['#2f3f5c', '#6b2f2a', '#4c4a43', '#7a6a4a', '#3c5146', '#8c7a5c', '#26282c']
const GOWNS = ['#8a4a3f', '#5a6c82', '#a08a5c', '#6d5a72', '#7d8a66', '#b5a68c', '#3f4a5a']

function tint(source: THREE.BufferGeometry, color: string): THREE.BufferGeometry {
  const g = source.index ? source.toNonIndexed() : source
  g.deleteAttribute('uv')
  const c = new THREE.Color(color)
  const n = g.attributes.position.count
  const colors = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) c.toArray(colors, i * 3)
  g.setAttribute('color', new THREE.BufferAttribute(colors, 3))
  return g
}

type Num = number
const box = (w: Num, h: Num, d: Num, x: Num, y: Num, z: Num, c: string) =>
  tint(new THREE.BoxGeometry(w, h, d).translate(x, y, z), c)
const cyl = (top: Num, bottom: Num, h: Num, x: Num, y: Num, z: Num, c: string, sides = 7) =>
  tint(new THREE.CylinderGeometry(top, bottom, h, sides).translate(x, y, z), c)
const ball = (r: Num, x: Num, y: Num, z: Num, c: string) =>
  tint(new THREE.IcosahedronGeometry(r, 1).translate(x, y, z), c)
const wheel = (r: Num, x: Num, z: Num, c: string) =>
  tint(new THREE.CylinderGeometry(r, r, 0.1, 13).rotateZ(Math.PI / 2).translate(x, r, z), c)

function horse(c: string): THREE.BufferGeometry[] {
  const legs = [[-0.17, 1], [0.17, 1], [-0.17, 2.2], [0.17, 2.2]].map(([x, z]) => box(0.13, 1, 0.14, x, 0.5, z, c))
  return [
    box(0.5, 0.6, 1.5, 0, 1.25, 1.6, c),
    box(0.24, 0.8, 0.35, 0, 1.75, 2.4, c),
    box(0.22, 0.28, 0.6, 0, 2.1, 2.65, c),
    ...legs,
    box(0.1, 0.6, 0.1, 0, 1.2, 0.82, '#221a14'),
  ]
}

/** Per kind: a body tinted per person, and a head in fixed colours. */
function shapes(): [THREE.BufferGeometry, THREE.BufferGeometry | null][] {
  const manHead = mergeGeometries([
    ball(0.13, 0, 1.56, 0, '#d9ab86'),
    cyl(0.3, 0.3, 0.04, 0, 1.65, 0, '#211d1a', 3),
    cyl(0.12, 0.14, 0.13, 0, 1.71, 0, '#211d1a'),
  ])
  const man = mergeGeometries([
    cyl(0.2, 0.27, 0.75, 0, 1.05, 0, '#ffffff'),
    cyl(0.09, 0.08, 0.7, 0.1, 0.35, 0, '#cfc6b4', 5),
    cyl(0.09, 0.08, 0.7, -0.1, 0.35, 0, '#cfc6b4', 5),
  ])
  const woman = mergeGeometries([cyl(0.15, 0.2, 0.45, 0, 1.2, 0, '#ffffff'), cyl(0.2, 0.46, 1, 0, 0.5, 0, '#eeeeee')])
  const womanHead = mergeGeometries([ball(0.13, 0, 1.54, 0, '#d9ab86'), ball(0.16, 0, 1.59, -0.04, '#efe8d8')])
  const cart = mergeGeometries([
    ...horse('#5b3a24'),
    box(1.3, 0.12, 2.4, 0, 1, -1.2, '#7d5a38'),
    box(0.08, 0.5, 2.4, 0.62, 1.3, -1.2, '#8a6540'),
    box(0.08, 0.5, 2.4, -0.62, 1.3, -1.2, '#8a6540'),
    wheel(0.6, 0.75, -1.3, '#4a3524'),
    wheel(0.6, -0.75, -1.3, '#4a3524'),
    box(0.07, 0.07, 2.8, 0.35, 1.05, 0.9, '#6b4a30'),
    box(0.07, 0.07, 2.8, -0.35, 1.05, 0.9, '#6b4a30'),
    cyl(0.4, 0.4, 0.9, 0.05, 1.5, -0.6, '#a07a4c'),
    cyl(0.4, 0.4, 0.9, -0.1, 1.5, -1.7, '#93704a'),
  ])
  const guard = mergeGeometries([
    cyl(0.19, 0.25, 0.7, 0, 1.08, 0, '#27406e'),
    box(0.09, 0.62, 0.44, 0, 1.1, 0, '#e8e0c8'),
    cyl(0.08, 0.08, 0.72, 0.1, 0.36, 0, '#e4dcc6', 5),
    cyl(0.08, 0.08, 0.72, -0.1, 0.36, 0, '#e4dcc6', 5),
    box(0.05, 1.35, 0.05, 0.27, 1.5, 0.05, '#5b3a24'),
    box(0.02, 0.45, 0.02, 0.27, 2.35, 0.05, '#c9ced2'),
  ])
  const team = [1.2, 3.7].flatMap((z) => [-0.6, 0.6].flatMap((x) => horse('#e6e0d4').map((g) => g.translate(x, 0, z))))
  const coach = mergeGeometries([
    box(1.5, 1.35, 2, 0, 1.75, -1.4, '#6e1f22'),
    box(1.62, 0.14, 2.2, 0, 2.48, -1.4, '#1d1a1a'),
    box(1.56, 0.42, 0.8, 0, 2, -1.4, '#28343c'),
    box(1.54, 0.08, 2.04, 0, 1.12, -1.4, '#c79a3a'),
    box(1.54, 0.08, 2.04, 0, 1.62, -1.4, '#c79a3a'),
    box(1.1, 0.5, 0.6, 0, 1.75, 0.1, '#3a2a20'),
    cyl(0.2, 0.27, 0.7, 0, 2.3, 0.1, '#27406e'),
    ball(0.15, 0, 2.8, 0.1, '#d9ab86'),
    box(0.12, 0.12, 7, 0, 0.9, 3, '#3a2a20'),
    ...[0.9, -0.9].map((x) => wheel(0.75, x, -2.4, '#8f6a2c')),
    ...[0.85, -0.85].map((x) => wheel(0.55, x, 0.3, '#8f6a2c')),
    ...team,
  ])
  return [[man, manHead], [woman, womanHead], [cart, null], [guard, manHead], [coach, null]]
}

function recruit(data: TownScene, count: number): Member[] {
  const members: Member[] = []
  const base = { progress: 0, speed: 0, offset: 0, turn: 0, scale: 1 }
  const size = () => 0.92 + Math.random() * 0.16
  // Longer and busier streets get more people.
  const weights = data.walks.map(([kind, path]) =>
    kind === 5 ? 0 : path.length * (kind === 2 ? 2.2 : kind === 1 ? 1.5 : 0.7),
  )
  const total = weights.reduce((a, b) => a + b, 0)
  const pickWalk = () => {
    let r = Math.random() * total
    let i = 0
    while ((r -= weights[i]) > 0 && i < weights.length - 1) i++
    return data.walks[i]
  }
  for (let i = 0; i < count; i++) {
    const [kind, path] = pickWalk()
    members.push({
      ...base,
      kind: i % 2 ? KIND.woman : KIND.man,
      scale: size(),
      path,
      progress: Math.random() * 2 * (path.length - 1),
      speed: (0.8 + Math.random() * 0.6) / 3,
      offset: (Math.random() - 0.5) * (kind === 2 ? 6 : kind === 1 ? 3 : 1.2),
    })
  }
  for (const at of data.stand) {
    members.push({ ...base, kind: Math.random() < 0.5 ? KIND.woman : KIND.man, scale: size(), at, turn: Math.random() * 6.3 })
  }
  for (const at of data.guards) members.push({ ...base, kind: KIND.guard, at, turn: -0.55, still: true })
  const coachRoad = data.walks.find(([kind]) => kind === 5)?.[1]
  if (coachRoad) {
    members.push({ ...base, kind: KIND.coach, path: coachRoad, progress: 8, speed: 0.5, offset: 2.6 })
    members.push({ ...base, kind: KIND.coach, path: coachRoad, progress: 60, speed: 0.5, offset: -2.6 })
  }
  const wide = data.walks.filter(([kind, path]) => (kind === 1 || kind === 2) && path.length > 14)
  for (let i = 0; i < 9 && wide.length; i++) {
    const path = wide[(i * 5) % wide.length][1]
    members.push({ ...base, kind: KIND.cart, path, progress: Math.random() * 2 * (path.length - 1), speed: 0.42, offset: 1 })
  }
  return members
}

export type TownCrowd = { update: (dt: number, time: number, night: number, visible: boolean) => void }

/** Townspeople, carts, coaches and the palace guard, as instanced meshes. */
export function createCrowd(scene: THREE.Scene, data: TownScene, count: number, reducedMotion: boolean): TownCrowd {
  const members = recruit(data, count)
  const color = new THREE.Color()
  const groups = shapes().map(([body, head], kind) => {
    const list = members.filter((m) => m.kind === kind)
    const add = (g: THREE.BufferGeometry) => {
      const mesh = new THREE.InstancedMesh(
        g,
        new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true }),
        list.length,
      )
      mesh.frustumCulled = false
      mesh.receiveShadow = true
      scene.add(mesh)
      return mesh
    }
    const meshes = head ? [add(body), add(head)] : [add(body)]
    list.forEach((_, i) => {
      const cloth = kind === KIND.man ? COATS : kind === KIND.woman ? GOWNS : ['#ffffff']
      meshes[0].setColorAt(i, color.set(cloth[(i * 5) % cloth.length]))
    })
    return { list, meshes }
  })

  const matrix = new THREE.Matrix4()
  const turn = new THREE.Quaternion()
  const up = new THREE.Vector3(0, 1, 0)
  const position = new THREE.Vector3()
  const scale = new THREE.Vector3()

  const pose = (m: Member, i: number, dt: number, time: number): number => {
    if (m.at) {
      position.set(...m.at)
      return m.still ? m.turn : m.turn + Math.sin(time * 0.3 + i) * 0.5
    }
    const path = m.path!
    if (!reducedMotion) m.progress += m.speed * dt
    const n = path.length - 1
    const lap = m.progress % (2 * n)
    const back = lap > n
    const t = back ? 2 * n - lap : lap
    const j = Math.min(n - 1, Math.floor(t))
    const a = path[j]
    const b = path[j + 1]
    const dx = b[0] - a[0]
    const dz = b[2] - a[2]
    const length = Math.hypot(dx, dz) || 1
    const f = t - j
    const bob = reducedMotion ? 0 : Math.abs(Math.sin(m.progress * 13 + i)) * 0.05
    position.set(
      a[0] + dx * f - (dz / length) * m.offset,
      a[1] + (b[1] - a[1]) * f + bob,
      a[2] + dz * f + (dx / length) * m.offset,
    )
    return Math.atan2(dx, dz) + (back ? Math.PI : 0)
  }

  return {
    update: (dt, time, night, visible) => {
      const asleep = 0.72 * night
      for (const { list, meshes } of groups) {
        for (const mesh of meshes) mesh.visible = visible
        if (!visible) continue
        list.forEach((m, i) => {
          const angle = pose(m, i, dt, time)
          position.y += 0.05
          const home = (i * 0.618) % 1 < asleep && m.kind <= KIND.cart
          matrix.compose(position, turn.setFromAxisAngle(up, angle), scale.setScalar(home ? 0 : m.scale))
          for (const mesh of meshes) mesh.setMatrixAt(i, matrix)
        })
        for (const mesh of meshes) mesh.instanceMatrix.needsUpdate = true
      }
    },
  }
}
