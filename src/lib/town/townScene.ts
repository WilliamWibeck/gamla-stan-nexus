import * as THREE from 'three'
import { MapControls } from 'three/addons/controls/MapControls.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

import { createCrowd, type TownCrowd, type TownScene } from './townCrowd'
import { createMarkers, type TownMarker } from './townMarkers'
import {
  AO_FRAGMENT,
  CAMERA_FAR,
  CAMERA_NEAR,
  DOME_FRAGMENT,
  FLAKE,
  FULLSCREEN_VERTEX,
  LAMP,
  NOISE,
  POST_FRAGMENT,
  SMOKE,
  SURFACE,
  SURFACE_HEAD,
  SURFACE_TAIL,
  WATER_FRAGMENT,
} from './townShaders'
import { createStreets, type StreetCollection, type StreetTally } from './townStreets'

/**
 * Gamla Stan around 1780 as a three.js scene: time of day, weather, townspeople, and streets that
 * light up by their notices. Framework-free; NexusMap3D.tsx wraps it for React.
 */
export type Weather = 'clear' | 'fog' | 'rain' | 'snow'

const WEATHER: Record<Weather, { fog: number; grey: number; fall: number; snow: number; wet: number }> = {
  clear: { fog: 0.00062, grey: 0, fall: 0, snow: 0, wet: 0 },
  fog: { fog: 0.0027, grey: 0.55, fall: 0, snow: 0, wet: 0.4 },
  rain: { fog: 0.0011, grey: 0.75, fall: 1, snow: 0, wet: 1 },
  snow: { fog: 0.0012, grey: 0.6, fall: 1, snow: 1, wet: 0 },
}

/** Named buildings, always labelled: x, height, z in the model's metres. */
const LANDMARKS: [name: string, x: number, y: number, z: number][] = [
  ['Kungliga slottet', 48, 52, -204],
  ['Storkyrkan', -52, 88, -76],
  ['Tyska kyrkan', 39, 97, 107],
  ['Riddarholmskyrkan', -382, 87, 42],
  ['Riddarhuset', -289, 36, -104],
  ['Börshuset', -5, 54, -36],
  ['Stora Bollhuset', 83, 38, -100],
]

const PALETTE = {
  zenithDay: new THREE.Color('#3f78ad'),
  horizonDay: new THREE.Color('#bfd2d6'),
  zenithGold: new THREE.Color('#4a6a90'),
  horizonGold: new THREE.Color('#efb070'),
  zenithNight: new THREE.Color('#050b18'),
  horizonNight: new THREE.Color('#14243a'),
  greyDay: new THREE.Color('#98a3a6'),
  greyNight: new THREE.Color('#18212b'),
  sunDay: new THREE.Color('#fff1d8'),
  sunGold: new THREE.Color('#ffa55a'),
  moon: new THREE.Color('#8fb0e0'),
}

const FLAT_SURFACES = ['window', 'ground', 'flag', 'dirt', 'grass']

const mix = (a: THREE.Color, b: THREE.Color, t: number) => a.clone().lerp(b, t)
const smooth = (from: number, to: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - from) / (to - from)))
  return t * t * (3 - 2 * t)
}

type Assets = { model: ArrayBuffer; scene: TownScene; streets: StreetCollection }
let assetsPromise: Promise<Assets> | null = null

async function fetchModel(): Promise<ArrayBuffer> {
  const response = await fetch('/town/city.glb.bin')
  if (!response.ok) throw new Error(`city.glb.bin: ${response.status}`)
  const data = await response.arrayBuffer()
  const head = new Uint8Array(data, 0, 2)
  // Gzipped on disk; some servers unpack it on the way.
  if (head[0] !== 0x1f || head[1] !== 0x8b) return data
  return new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${url}: ${response.status}`)
  return response.json() as Promise<T>
}

/** Downloaded once per page; a failed download can be tried again. */
function loadAssets(): Promise<Assets> {
  assetsPromise ??= Promise.all([
    fetchModel(),
    fetchJson<TownScene>('/town/scene.json'),
    fetchJson<StreetCollection>('/town/streets.geojson'),
  ])
    .then(([model, scene, streets]) => ({ model, scene, streets }))
    .catch((error) => {
      assetsPromise = null
      throw error
    })
  return assetsPromise
}

export type TownOptions = {
  onStreetHover?: (place: string | null) => void
  onStreetClick?: (place: string | null, point: THREE.Vector3 | null) => void
  /** A block or house marker. Markers win over the street under them. */
  onMarkerClick?: (id: string, point: THREE.Vector3) => void
}

export type TownController = {
  setHour: (hour: number) => void
  setWeather: (weather: Weather) => void
  setEngraving: (on: boolean) => void
  setStreetNames: (on: boolean) => void
  setTallies: (tallies: StreetTally[], points: Map<string, [lng: number, lat: number]>) => void
  setStreetsVisible: (visible: boolean) => void
  setOpenStreet: (place: string | null) => void
  setMarkers: (markers: TownMarker[]) => void
  setOpenMarker: (id: string | null) => void
  resetView: () => void
  /** Keeps an element at a point in the town, every frame. Pass null to let go. */
  pin: (element: HTMLElement | null, point: THREE.Vector3 | null) => void
  dispose: () => void
}

export async function createTown(container: HTMLElement, options: TownOptions = {}, signal?: AbortSignal): Promise<TownController> {
  const assets = await loadAssets()
  const gltf = await new GLTFLoader().parseAsync(assets.model.slice(0), '')
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const renderer = new THREE.WebGLRenderer({ powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5))
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.02
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFShadowMap
  renderer.shadowMap.autoUpdate = false
  renderer.autoClear = false
  const canvas = renderer.domElement
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;outline:none'
  canvas.tabIndex = 0
  canvas.setAttribute('aria-label', '3D map of Gamla Stan around 1780. Drag to move, scroll to zoom, right-drag to turn.')
  const labelLayer = document.createElement('div')
  labelLayer.className = 'nexus-town-labels'
  const markers = createMarkers(assets.streets, (id, point) => options.onMarkerClick?.(id, point))
  container.append(canvas, markers.element, labelLayer)

  const scene = new THREE.Scene()
  const fog = new THREE.FogExp2(0xffffff, 0.0006)
  scene.fog = fog
  const camera = new THREE.PerspectiveCamera(40, 1, CAMERA_NEAR, CAMERA_FAR)
  const controls = new MapControls(camera, canvas)
  controls.enableDamping = true
  controls.dampingFactor = 0.08
  controls.minDistance = 16
  controls.maxDistance = 1400
  controls.maxPolarAngle = 1.45
  /** From the harbour side, far enough back for the whole island to fit the panel's shape. */
  const home = () => {
    const across = Math.tan((camera.fov * Math.PI) / 360) * camera.aspect
    const distance = THREE.MathUtils.clamp(320 / across, 700, 900)
    const target = new THREE.Vector3(-50, 5, 5)
    const position = new THREE.Vector3(0.75, 0.42, 0.42).normalize().multiplyScalar(distance).add(target)
    return { position, target }
  }

  // Shared by every shader.
  const u = {
    night: { value: 0 },
    snow: { value: 0 },
    wet: { value: 0 },
    time: { value: 20 },
    fogc: { value: new THREE.Color() },
    fogd: { value: 0.0006 },
    sun: { value: new THREE.Vector3() },
    sunc: { value: new THREE.Color() },
    zen: { value: new THREE.Color() },
    hor: { value: new THREE.Color() },
    px: { value: 1 },
  }

  const hemisphere = new THREE.HemisphereLight(0xffffff, 0x887766, 1)
  const sun = new THREE.DirectionalLight(0xffffff, 3)
  sun.castShadow = true
  sun.shadow.mapSize.setScalar(4096)
  Object.assign(sun.shadow.camera, { left: -470, right: 470, top: 470, bottom: -470, near: 10, far: 2200 })
  sun.shadow.bias = -0.0004
  sun.shadow.normalBias = 0.9
  scene.add(hemisphere, sun, sun.target)

  // --- the town ---
  const surfaces = new Map<string, THREE.Material>()
  const surface = (name: string): THREE.Material => {
    const existing = surfaces.get(name)
    if (existing) return existing
    const material = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide })
    material.onBeforeCompile = (shader) => {
      shader.uniforms.u_night = u.night
      shader.uniforms.u_snow = u.snow
      shader.uniforms.u_wet = u.wet
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nvarying vec3 vW;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvW=(modelMatrix*vec4(position,1.)).xyz;')
      const weather = name === 'window' ? '' : SURFACE_TAIL
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', `#include <common>\nvarying vec3 vW;uniform float u_night,u_snow,u_wet;${NOISE}`)
        .replace(
          '#include <normal_fragment_maps>',
          `#include <normal_fragment_maps>\n${SURFACE_HEAD}${SURFACE[name] ?? ''}${weather}`,
        )
    }
    material.customProgramCacheKey = () => `town-${name}`
    surfaces.set(name, material)
    return material
  }
  gltf.scene.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return
    const name = (o.material as THREE.Material).name
    o.material = surface(name)
    o.castShadow = !FLAT_SURFACES.includes(name)
    o.receiveShadow = true
  })
  scene.add(gltf.scene)
  const ships = gltf.scene.children
    .filter((o) => o.name.startsWith('ship_'))
    .map((o) => ({ o, y: o.position.y, turn: new THREE.Euler().setFromQuaternion(o.quaternion, 'YXZ').y }))

  // --- sky and water ---
  const skyUniforms = { zen: u.zen, hor: u.hor, sun: u.sun, sunc: u.sunc, night: u.night, time: u.time, fogd: u.fogd, fogc: u.fogc }
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(4500, 32, 16),
    new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: skyUniforms,
      vertexShader: 'varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: DOME_FRAGMENT,
    }),
  )
  const water = new THREE.Mesh(
    new THREE.PlaneGeometry(9000, 9000).rotateX(-Math.PI / 2),
    new THREE.ShaderMaterial({
      uniforms: skyUniforms,
      vertexShader: 'varying vec3 w;void main(){vec4 p=modelMatrix*vec4(position,1.);w=p.xyz;gl_Position=projectionMatrix*viewMatrix*p;}',
      fragmentShader: WATER_FRAGMENT,
    }),
  )
  scene.add(dome, water)

  // --- smoke, lanterns, rain and snow ---
  const particles = (
    count: number,
    place: (i: number) => [x: number, y: number, z: number, a: number, b: number],
    shader: { vertex: string; fragment: string },
    uniforms: Record<string, THREE.IUniform>,
    additive = false,
  ) => {
    const position = new Float32Array(count * 3)
    const q = new Float32Array(count * 2)
    for (let i = 0; i < count; i++) {
      const [x, y, z, a, b] = place(i)
      position.set([x, y, z], i * 3)
      q.set([a, b], i * 2)
    }
    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.BufferAttribute(position, 3))
    geometry.setAttribute('q', new THREE.BufferAttribute(q, 2))
    const points = new THREE.Points(
      geometry,
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
        uniforms,
        vertexShader: `attribute vec2 q;varying float a;uniform float time,px;${shader.vertex}`,
        fragmentShader: `varying float a;${shader.fragment}`,
      }),
    )
    points.frustumCulled = false
    scene.add(points)
    return points
  }
  const PUFFS = 16
  const { smoke, lamps } = assets.scene
  particles(
    smoke.length * PUFFS,
    (i) => {
      const c = Math.floor(i / PUFFS)
      const [x, north, h] = smoke[c]
      return [x, h, -north, (i % PUFFS) / PUFFS + c * 0.137, (i * 7.31) % 1]
    },
    SMOKE,
    { time: u.time, px: u.px, fogc: u.fogc, hor: u.hor },
  )
  const lanterns = particles(
    lamps.length,
    (i) => {
      const [x, north, h] = lamps[i]
      return [x, h, -north, (i * 3.7) % 1, 0]
    },
    LAMP,
    { time: u.time, px: u.px, night: u.night },
    true,
  )
  const fall = { k: { value: 0 }, c: { value: new THREE.Vector3() }, rain: { value: 0 } }
  const flakes = particles(
    9000,
    () => [Math.random(), Math.random(), Math.random(), Math.random(), Math.random()],
    FLAKE,
    { ...fall, time: u.time, px: u.px, night: u.night },
  )

  const crowd: TownCrowd = createCrowd(scene, assets.scene, 420, reducedMotion)

  // --- final pass ---
  const picture = new THREE.WebGLRenderTarget(2, 2, { type: THREE.HalfFloatType, samples: 4 })
  picture.depthTexture = new THREE.DepthTexture(2, 2)
  const occlusion = new THREE.WebGLRenderTarget(2, 2)
  const fullscreen = (uniforms: Record<string, THREE.IUniform>, fragmentShader: string) => {
    const s = new THREE.Scene()
    const material = new THREE.ShaderMaterial({ depthTest: false, uniforms, vertexShader: FULLSCREEN_VERTEX, fragmentShader })
    s.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material))
    return s
  }
  const occlusionUniforms = {
    z: { value: picture.depthTexture },
    s: { value: new THREE.Vector2() },
    f: { value: new THREE.Vector2() },
  }
  const postUniforms = {
    ao: { value: occlusion.texture },
    as: { value: new THREE.Vector2() },
    nt: u.night,
    fd: u.fogd,
    c: { value: picture.texture },
    z: { value: picture.depthTexture },
    s: { value: new THREE.Vector2() },
    eng: { value: 0 },
    dp: { value: 1 },
  }
  const occlusionScene = fullscreen(occlusionUniforms, AO_FRAGMENT)
  const postScene = fullscreen(postUniforms, POST_FRAGMENT)
  const flatCamera = new THREE.Camera()

  const streets = createStreets(assets.streets, picture.depthTexture)

  // --- labels ---
  type Label = { point: THREE.Vector3; element: HTMLElement; width: number; range: number; street: boolean }
  const label = (text: string, point: THREE.Vector3, range: number, street: boolean): Label => {
    const element = document.createElement('span')
    element.textContent = text
    element.className = street ? 'street' : 'landmark'
    labelLayer.append(element)
    return { point, element, width: text.length * 7 + 10, range, street }
  }
  const labels: Label[] = [
    ...LANDMARKS.map(([name, x, y, z]) => label(name, new THREE.Vector3(x, y, z), Infinity, false)),
    ...assets.scene.labels.map(([name, x, north, h, main]) =>
      label(name, new THREE.Vector3(x, h, -north), main ? 430 : 210, true),
    ),
  ]
  let streetNames = true
  let width = 1
  let height = 1
  const projected = new THREE.Vector3()
  const toScreen = (point: THREE.Vector3): [x: number, y: number] | null => {
    projected.copy(point).project(camera)
    return projected.z < 1 ? [((projected.x + 1) * width) / 2, ((1 - projected.y) * height) / 2] : null
  }
  const placeLabels = () => {
    const taken: [number, number, number, number][] = markers.nameBoxes()
    const distance = camera.position.distanceTo(controls.target)
    for (const l of labels) {
      const near = !l.street || (streetNames && distance < l.range && camera.position.distanceTo(l.point) < l.range * 1.45)
      const at = near ? toScreen(l.point) : null
      let show = at !== null && at[0] > 0 && at[0] < width && at[1] > 0 && at[1] < height
      if (at && show) {
        const box: [number, number, number, number] = [at[0] - l.width / 2, at[1] - 10, at[0] + l.width / 2, at[1] + 10]
        show = !taken.some((b) => b[0] < box[2] && b[2] > box[0] && b[1] < box[3] && b[3] > box[1])
        if (show) taken.push(box)
      }
      l.element.style.visibility = show ? 'visible' : 'hidden'
      if (at && show) l.element.style.transform = `translate(-50%,-50%) translate(${Math.round(at[0])}px,${Math.round(at[1])}px)`
    }
  }

  // --- size ---
  const resize = () => {
    const rect = container.getBoundingClientRect()
    if (rect.width < 2 || rect.height < 2) return
    width = rect.width
    height = rect.height
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    // Narrow panels get a wider view, so the island still fits.
    camera.fov = Math.min(62, 40 * Math.max(1, 1.25 / Math.max(camera.aspect, 0.6)))
    camera.updateProjectionMatrix()
    const pixels = renderer.getDrawingBufferSize(new THREE.Vector2())
    picture.setSize(pixels.x, pixels.y)
    streets.setSize(pixels.x, pixels.y)
    const half = pixels.clone().multiplyScalar(0.6).floor()
    occlusion.setSize(half.x, half.y)
    occlusionUniforms.s.value.copy(half)
    postUniforms.as.value.copy(half)
    const tan = Math.tan((camera.fov * Math.PI) / 360)
    occlusionUniforms.f.value.set(tan * camera.aspect, tan)
    postUniforms.s.value.copy(pixels)
    postUniforms.dp.value = renderer.getPixelRatio()
    u.px.value = pixels.y / (2 * tan)
  }
  const observer = new ResizeObserver(resize)
  observer.observe(container)
  resize()

  // --- light ---
  const now = { hour: 17.5, weather: 'clear' as Weather, engraving: 0, ...WEATHER.clear }
  let shadowsFor = Infinity
  const light = () => {
    const angle = ((now.hour - 3.5) / 18) * Math.PI
    const altitude = now.hour > 3.5 && now.hour < 21.5 ? Math.sin(angle) : -0.2
    const day = smooth(-0.02, 0.3, altitude)
    const gold = (1 - smooth(0.12, 0.62, altitude)) * smooth(-0.12, 0.06, altitude)
    const grey = now.grey
    const cloud = mix(PALETTE.greyNight, PALETTE.greyDay, day)
    const p = PALETTE
    u.night.value = 1 - smooth(0, 0.24, altitude)
    u.zen.value.copy(mix(mix(p.zenithNight, p.zenithDay, day), p.zenithGold, gold * 0.7)).lerp(cloud, grey * 0.9)
    u.hor.value
      .copy(mix(mix(p.horizonNight, p.horizonDay, day), p.horizonGold, gold * 0.85))
      .lerp(cloud.multiplyScalar(1.1), grey)
    u.fogc.value.copy(u.hor.value).lerp(u.zen.value, 0.12)
    fog.color.copy(u.fogc.value)
    fog.density = u.fogd.value = now.fog
    u.snow.value = now.snow
    u.wet.value = now.wet
    const moon = altitude <= 0.01
    if (moon) sun.position.set(-0.45, 0.75, 0.5)
    else sun.position.set(Math.cos(angle), Math.max(altitude * 0.95, 0.12), Math.sin(angle) * 0.75 + 0.1)
    sun.position.normalize()
    u.sun.value.copy(sun.position)
    sun.position.multiplyScalar(1000)
    sun.color.copy(moon ? p.moon : mix(p.sunDay, p.sunGold, gold))
    sun.intensity = (moon ? 2.1 : 4.3 * smooth(-0.02, 0.25, altitude) + 0.4) * (1 - grey * 0.82)
    u.sunc.value.copy(sun.color).multiplyScalar((moon ? 0.25 : 1) * (1 - grey * 0.95))
    hemisphere.color.copy(u.zen.value).lerp(u.hor.value, 0.6)
    hemisphere.groundColor.set('#6b5a48').multiplyScalar(0.25 + day * 0.75)
    hemisphere.intensity = 5.5 * (1 - day) + day * 1.75 + grey * day * 0.6
    if (Math.abs(sun.position.x - shadowsFor) > 4) {
      shadowsFor = sun.position.x
      renderer.shadowMap.needsUpdate = true
    }
  }

  // --- moving about ---
  type Flight = { t: number; from: THREE.Vector3; to: THREE.Vector3; targetFrom: THREE.Vector3; targetTo: THREE.Vector3 }
  let flight: Flight | null = null
  const fly = (to: THREE.Vector3, targetTo: THREE.Vector3) => {
    if (reducedMotion) {
      camera.position.copy(to)
      controls.target.copy(targetTo)
      return
    }
    flight = { t: 0, from: camera.position.clone(), to, targetFrom: controls.target.clone(), targetTo }
  }
  controls.addEventListener('start', () => {
    flight = null
  })

  const ray = new THREE.Raycaster()
  const pointer = new THREE.Vector2()
  const pickAt = (e: PointerEvent) => {
    const rect = canvas.getBoundingClientRect()
    pointer.set(((e.clientX - rect.left) / rect.width) * 2 - 1, 1 - ((e.clientY - rect.top) / rect.height) * 2)
    ray.setFromCamera(pointer, camera)
    return streets.pick(ray)
  }
  const inPanel = (e: PointerEvent): [x: number, y: number] => {
    const rect = canvas.getBoundingClientRect()
    return [e.clientX - rect.left, e.clientY - rect.top]
  }
  let hovered: string | null = null
  let opened: string | null = null
  let pressed: [x: number, y: number] | null = null
  const setHovered = (place: string | null) => {
    if (place === hovered) return
    hovered = place
    streets.setState(hovered, opened)
    options.onStreetHover?.(place)
  }
  const onPointerMove = (e: PointerEvent) => {
    if (e.buttons !== 0) return
    const marker = markers.pick(...inPanel(e))
    markers.setHovered(marker?.id ?? null)
    setHovered(marker ? null : (pickAt(e)?.place ?? null))
    canvas.style.cursor = marker || hovered ? 'pointer' : ''
  }
  const onPointerLeave = () => {
    markers.setHovered(null)
    setHovered(null)
  }
  const onPointerDown = (e: PointerEvent) => {
    pressed = e.button === 0 ? [e.clientX, e.clientY] : null
  }
  const onPointerUp = (e: PointerEvent) => {
    // A drag moves the map; only a still click opens a street.
    if (pressed && Math.hypot(e.clientX - pressed[0], e.clientY - pressed[1]) < 5) {
      const marker = markers.pick(...inPanel(e))
      if (marker) options.onMarkerClick?.(marker.id, marker.point)
      else {
        const hit = pickAt(e)
        options.onStreetClick?.(hit?.place ?? null, hit?.point ?? null)
      }
    }
    pressed = null
  }
  canvas.addEventListener('pointermove', onPointerMove)
  canvas.addEventListener('pointerleave', onPointerLeave)
  canvas.addEventListener('pointerdown', onPointerDown)
  canvas.addEventListener('pointerup', onPointerUp)

  let pinned: { element: HTMLElement; point: THREE.Vector3 } | null = null

  // --- frame ---
  let time = 0
  const step = (dt: number) => {
    time += dt
    u.time.value = reducedMotion ? 20 : time
    const goal = WEATHER[now.weather]
    const ease = 1 - Math.exp(-dt * 1.4)
    for (const key of ['fog', 'grey', 'fall', 'snow', 'wet'] as const) now[key] += (goal[key] - now[key]) * ease
    postUniforms.eng.value += (now.engraving - postUniforms.eng.value) * (1 - Math.exp(-dt * 4))
    if (goal.fall) fall.rain.value = now.weather === 'rain' ? 1 : 0
    fall.k.value = now.fall
    flakes.visible = now.fall > 0.02
    lanterns.visible = u.night.value > 0.02
    light()

    if (flight) {
      flight.t = Math.min(1, flight.t + dt / 2.6)
      const e = smooth(0, 1, flight.t)
      camera.position.lerpVectors(flight.from, flight.to, e)
      camera.position.y += Math.sin(Math.PI * e) * Math.min(90, flight.from.distanceTo(flight.to) * 0.18)
      controls.target.lerpVectors(flight.targetFrom, flight.targetTo, e)
      if (flight.t >= 1) flight = null
    }
    controls.target.x = THREE.MathUtils.clamp(controls.target.x, -520, 480)
    controls.target.y = THREE.MathUtils.clamp(controls.target.y, 0, 40)
    controls.target.z = THREE.MathUtils.clamp(controls.target.z, -520, 560)
    controls.update(dt)
    camera.position.y = Math.max(camera.position.y, controls.target.y + 2.5, 8)

    const distance = camera.position.distanceTo(controls.target)
    fall.c.value.copy(camera.position).lerp(controls.target, Math.min(0.4, 60 / distance))
    if (!reducedMotion) {
      ships.forEach(({ o, y, turn }, i) => {
        o.position.y = y + Math.sin(time * 0.8 + i * 2.1) * 0.22
        o.rotation.set(Math.sin(time * 0.6 + i) * 0.022, turn, Math.sin(time * 0.5 + i * 1.7) * 0.012, 'YXZ')
      })
    }
    crowd.update(dt, time, u.night.value, distance < 520)
    streets.update(dt, reducedMotion ? 0 : time)
    dome.position.copy(camera.position)

    renderer.setRenderTarget(picture)
    renderer.clear()
    renderer.render(scene, camera)
    renderer.setRenderTarget(occlusion)
    renderer.render(occlusionScene, flatCamera)
    renderer.setRenderTarget(null)
    renderer.render(postScene, flatCamera)
    renderer.render(streets.scene, camera)

    markers.update(camera, width, height)
    placeLabels()
    if (pinned) {
      const at = toScreen(pinned.point)
      const { element } = pinned
      element.style.visibility = at ? 'visible' : 'hidden'
      if (at) {
        // Above the point where it fits, else below, else beside it; never outside the panel.
        const w = element.offsetWidth
        const h = element.offsetHeight
        let x = at[0] - w / 2
        let y = at[1] - h - 14
        if (y < 8) y = at[1] + 14
        if (y + h > height - 8) {
          y = at[1] - h / 2
          x = at[0] < width / 2 ? at[0] + 24 : at[0] - w - 24
        }
        x = THREE.MathUtils.clamp(x, 8, Math.max(8, width - w - 8))
        y = THREE.MathUtils.clamp(y, 8, Math.max(8, height - h - 8))
        element.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`
      }
    }
  }
  let last = performance.now()
  renderer.setAnimationLoop((t: number) => {
    const dt = Math.min(0.1, Math.max(0, (t - last) / 1000))
    last = t
    if (!document.hidden && width > 1) step(dt)
  })
  const start = home()
  camera.position.copy(start.position).multiplyScalar(1.12)
  controls.target.copy(start.target)
  fly(start.position, start.target)

  return {
    setHour: (hour) => {
      now.hour = hour
    },
    setWeather: (weather) => {
      now.weather = weather
    },
    setEngraving: (on) => {
      now.engraving = on ? 1 : 0
      labelLayer.classList.toggle('engraving', on)
    },
    setStreetNames: (on) => {
      streetNames = on
    },
    setTallies: streets.setTallies,
    setStreetsVisible: streets.setVisible,
    setOpenStreet: (place) => {
      opened = place
      streets.setState(hovered, opened)
    },
    setMarkers: markers.set,
    setOpenMarker: markers.setOpen,
    resetView: () => {
      const { position, target } = home()
      fly(position, target)
    },
    pin: (element, point) => {
      pinned = element && point ? { element, point } : null
    },
    dispose: () => {
      renderer.setAnimationLoop(null)
      observer.disconnect()
      controls.dispose()
      canvas.removeEventListener('pointermove', onPointerMove)
      canvas.removeEventListener('pointerleave', onPointerLeave)
      canvas.removeEventListener('pointerdown', onPointerDown)
      canvas.removeEventListener('pointerup', onPointerUp)
      streets.dispose()
      for (const s of [scene, occlusionScene, postScene]) {
        s.traverse((o) => {
          if (!(o instanceof THREE.Mesh || o instanceof THREE.Points)) return
          o.geometry.dispose()
          for (const m of Array.isArray(o.material) ? o.material : [o.material]) m.dispose()
          if (o instanceof THREE.InstancedMesh) o.dispose()
        })
      }
      sun.shadow.map?.dispose()
      picture.depthTexture?.dispose()
      picture.dispose()
      occlusion.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
      labelLayer.remove()
      markers.element.remove()
    },
  }
}
