import { useEffect, useMemo, useRef, useState } from 'react'
import type { Vector3 } from 'three'

import {
  loadMantal1790,
  mantalBlockPopupHtml,
  mantalBlocks,
  mantalHousePopupHtml,
  type MantalHousehold,
} from '../lib/mantalBlockLayer'
import { groupByLot, loadNoticeLots, noticeLotPopupHtml } from '../lib/noticeLotLayer'
import type { PlaceTally } from '../lib/notices'
import { noticeStreetPopupHtml } from '../lib/noticeStreetLayer'
import { insideTown, lngLatToTown } from '../lib/town/townGeo'
import type { TownMarker } from '../lib/town/townMarkers'
import { createTown, type TownController, type Weather } from '../lib/town/townScene'
import type { StreetTally } from '../lib/town/townStreets'
import type { NexusMapProps } from './NexusMap'

const MONO = 'font-[family-name:var(--font-nexus-mono)]'
const PANEL = 'rounded border border-stone-800/60 bg-[#070608]/85 backdrop-blur-sm'
const WEATHERS: Weather[] = ['clear', 'fog', 'rain', 'snow']

const clock = (hour: number) => {
  const minutes = Math.round(hour * 60) % 1440
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
}

function firstPosition(g: GeoJSON.Geometry): [lng: number, lat: number] | null {
  if (g.type === 'GeometryCollection') return null
  let c: unknown = g.coordinates
  while (Array.isArray(c) && Array.isArray(c[0])) c = c[0]
  return Array.isArray(c) && c.length > 1 ? [Number(c[0]), Number(c[1])] : null
}

const TOGGLE = `${MONO} cursor-pointer rounded border px-2 py-1 text-[9px] uppercase tracking-wider transition-colors`
const toggleClass = (on: boolean) =>
  `${TOGGLE} ${on ? 'border-amber-600/70 bg-amber-950/60 text-amber-100' : 'border-stone-800 text-stone-400 hover:text-stone-200'}`

/** What is open: a street by name, or a marker by id ("block:Iris", "house:inre 25"). */
type Open = { kind: 'street' | 'marker'; id: string; point: Vector3 }

const NO_HOUSEHOLDS: MantalHousehold[] = []

/**
 * Gamla Stan around 1780 in 3D. Takes the same props as NexusMap, so App can swap the two. Shows the
 * notices as lit streets or on their 1729 house lots, and the 1790 households by block; people and
 * events are still only on the modern map.
 */
export function NexusMap3D({ mapGraph, noticeLayer = null, onOpenNotice, onShowNoticePlace }: NexusMapProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const popupRef = useRef<HTMLDivElement>(null)
  const [town, setTown] = useState<TownController | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [open, setOpen] = useState<Open | null>(null)
  const [hovered, setHovered] = useState<string | null>(null)
  const [noticesVisible, setNoticesVisible] = useState(true)
  const [lotsVisible, setLotsVisible] = useState(false)
  const [householdsVisible, setHouseholdsVisible] = useState(true)
  const [households, setHouseholds] = useState<MantalHousehold[] | null | undefined>(undefined)
  const [lots, setLots] = useState<{ year: number; placements: Awaited<ReturnType<typeof loadNoticeLots>> } | null>(null)
  const [hour, setHour] = useState(17.5)
  const [weather, setWeather] = useState<Weather>('clear')
  const [engraving, setEngraving] = useState(false)
  const [streetNames, setStreetNames] = useState(true)
  /** Phones only: the explanations or the view controls, one at a time. Wider screens show both. */
  const [panel, setPanel] = useState<'about' | 'view' | null>(null)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const abort = new AbortController()
    let controller: TownController | null = null
    createTown(
      container,
      {
        onStreetHover: setHovered,
        onStreetClick: (place, point) => {
          setOpen(place && point ? { kind: 'street', id: place, point } : null)
          setPanel(null)
        },
        onMarkerClick: (id, point) => {
          setOpen({ kind: 'marker', id, point })
          setPanel(null)
        },
      },
      abort.signal,
    )
      .then((c) => {
        if (abort.signal.aborted) {
          c.dispose()
          return
        }
        controller = c
        setTown(c)
      })
      .catch((error: unknown) => {
        if (abort.signal.aborted) return
        console.error('[NexusMap3D] could not start', error)
        setFailed(true)
      })
    return () => {
      abort.abort()
      controller?.dispose()
      setTown(null)
    }
  }, [attempt])

  const tallies = useMemo(() => {
    const byPlace = new Map<string, PlaceTally>()
    const list: StreetTally[] = []
    const points = new Map<string, [number, number]>()
    let shown = 0
    for (const f of noticeLayer?.data.features ?? []) {
      const p = f.properties as { place: string; count: number; color: string; tally: string }
      const at = firstPosition(f.geometry)
      if (!at || !insideTown(lngLatToTown(at[0], at[1]))) continue
      byPlace.set(p.place, JSON.parse(p.tally) as PlaceTally)
      list.push({ place: p.place, count: p.count, color: p.color })
      points.set(p.place, at)
      shown += p.count
    }
    return { byPlace, list, points, shown }
  }, [noticeLayer?.data])

  useEffect(() => town?.setTallies(tallies.list, tallies.points), [town, tallies])

  useEffect(() => {
    let cancelled = false
    void loadMantal1790().then((list) => {
      if (!cancelled) setHouseholds(list)
    })
    return () => {
      cancelled = true
    }
  }, [])

  const noticeYear = noticeLayer?.year
  useEffect(() => {
    if (!lotsVisible || noticeYear === undefined) return
    let cancelled = false
    void loadNoticeLots(noticeYear).then((placements) => {
      if (!cancelled) setLots({ year: noticeYear, placements })
    })
    return () => {
      cancelled = true
    }
  }, [lotsVisible, noticeYear])

  const blocks = useMemo(() => mantalBlocks(households ?? NO_HOUSEHOLDS), [households])
  const matched = useMemo(() => (households ?? NO_HOUSEHOLDS).filter((h) => h.lot), [households])
  const noticeLots = useMemo(
    () => (lots?.placements && lots.year === noticeLayer?.year ? groupByLot(noticeLayer.notices, lots.placements) : null),
    [lots, noticeLayer],
  )

  /** Markers with their popup. A house holds both its matched households and its notices. */
  const { markers, popups } = useMemo(() => {
    const markers: TownMarker[] = []
    const popups = new Map<string, string[]>()
    if (householdsVisible) {
      for (const { block, lng, lat, households: list, estimated } of blocks) {
        const id = `block:${block}`
        markers.push({ id, kind: 'block', lng, lat, name: block, count: list.length, uncertain: estimated })
        popups.set(id, [mantalBlockPopupHtml(block, list)])
      }
    }
    const houses = new Map<string, TownMarker>()
    const addHouse = (district: string, number: string, at: { lng: number; lat: number }, more: Partial<TownMarker>, html: string) => {
      const id = `house:${district} ${number}`
      const house = houses.get(id) ?? { id, kind: 'house', lng: at.lng, lat: at.lat, name: `N:o ${number}`, count: 0 }
      houses.set(id, { ...house, ...more })
      popups.set(id, [...(popups.get(id) ?? []), html])
    }
    if (householdsVisible) {
      for (const h of matched) if (h.lot) addHouse(h.lot.district, h.lot.number, h.lot, { matched: true }, mantalHousePopupHtml(h))
    }
    if (noticesVisible && lotsVisible) {
      for (const lot of noticeLots?.values() ?? []) {
        const p = lot.placement
        addHouse(p.district, p.number, p, { uncertain: p.uncertain }, noticeLotPopupHtml(lot, noticeLayer?.periodLabel ?? ''))
      }
    }
    markers.push(...houses.values())
    return { markers, popups }
  }, [blocks, matched, householdsVisible, noticesVisible, lotsVisible, noticeLots, noticeLayer?.periodLabel])

  useEffect(() => town?.setMarkers(markers), [town, markers])

  useEffect(() => town?.setHour(hour), [town, hour])
  useEffect(() => town?.setWeather(weather), [town, weather])
  useEffect(() => town?.setEngraving(engraving), [town, engraving])
  useEffect(() => town?.setStreetNames(streetNames), [town, streetNames])
  useEffect(() => town?.setStreetsVisible(noticesVisible), [town, noticesVisible])

  // The popup follows its street or marker as the camera moves, and closes when the filters empty it.
  const openTally = open?.kind === 'street' && noticesVisible ? tallies.byPlace.get(open.id) : undefined
  const openCards = openTally
    ? [noticeStreetPopupHtml(openTally, noticeLayer?.periodLabel ?? '')]
    : open?.kind === 'marker'
      ? popups.get(open.id)
      : undefined
  const isOpen = openCards !== undefined
  useEffect(() => {
    if (!town) return
    town.setOpenStreet(isOpen && open?.kind === 'street' ? open.id : null)
    town.setOpenMarker(isOpen && open?.kind === 'marker' ? open.id : null)
    town.pin(isOpen ? popupRef.current : null, isOpen && open ? open.point : null)
    return () => town.pin(null, null)
  }, [town, open, isOpen])

  const onPopupClick = (e: React.MouseEvent) => {
    const target = (e.target as HTMLElement).closest<HTMLElement>('[data-notice-id],[data-notice],[data-show-place]')
    const noticeId = target?.dataset.noticeId ?? target?.dataset.notice
    if (noticeId) onOpenNotice?.(noticeId)
    if (target?.dataset.showPlace) onShowNoticePlace?.(target.dataset.showPlace)
  }

  const togglePanel = (which: 'about' | 'view') => {
    setOpen(null)
    setPanel((p) => (p === which ? null : which))
  }
  const aboutText = panel === 'about' ? '' : 'max-md:hidden'

  const hoveredTally = hovered && hovered !== openTally?.place ? tallies.byPlace.get(hovered) : undefined
  const elsewhere = noticeLayer ? noticeLayer.placed - tallies.shown : 0

  return (
    <div className="absolute inset-0 isolate z-0 min-h-0 min-w-0 overflow-hidden bg-[#22383d]">
      <div ref={containerRef} className="absolute inset-0" />

      {!town && (
        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-[#22383d] text-stone-200">
          <p className="font-[family-name:var(--font-nexus-serif)] text-2xl">Gamla Stan, 1780</p>
          {failed ? (
            <>
              <p className={`${MONO} text-[11px] text-stone-300`}>The 3D town could not be loaded.</p>
              <button
                type="button"
                className={toggleClass(false)}
                onClick={() => {
                  setFailed(false)
                  setAttempt((n) => n + 1)
                }}
              >
                Try again
              </button>
            </>
          ) : (
            <p className={`${MONO} animate-pulse text-[11px] text-stone-300`}>Raising the town…</p>
          )}
        </div>
      )}

      <div className="absolute left-3 top-3 z-10 flex max-w-[240px] flex-col gap-2 max-md:right-3 max-md:max-w-none max-md:pointer-events-none max-md:max-h-[calc(100%-5.75rem)] max-md:items-start max-md:gap-1.5 max-md:overflow-y-auto max-md:*:pointer-events-auto max-md:*:shrink-0">
        <div className={`${PANEL} px-2.5 py-2`}>
          <div className="flex items-center gap-3">
            <p className="font-[family-name:var(--font-nexus-serif)] text-[15px] leading-tight text-amber-100">Gamla Stan, c. 1780</p>
            <button
              type="button"
              aria-expanded={panel === 'about'}
              className={`${toggleClass(panel === 'about')} md:hidden`}
              onClick={() => togglePanel('about')}
            >
              About
            </button>
          </div>
          <p className={`${MONO} ${aboutText} mt-1 text-[9px] leading-snug text-stone-500`}>
            The town stays in 1780 whichever year you pick. Drag to move, scroll to zoom, right-drag to turn.
          </p>
        </div>
        {noticeLayer && noticeLayer.total > 0 && (
          <div className={`${PANEL} px-2.5 py-2`}>
            <label className={`${MONO} flex cursor-pointer items-center gap-2 text-[9px] uppercase tracking-wider text-stone-300`}>
              <input
                type="checkbox"
                checked={noticesVisible}
                onChange={(e) => setNoticesVisible(e.target.checked)}
                className="accent-amber-400"
              />
              Notices by street · {noticeLayer.periodLabel}
            </label>
            <p className={`${MONO} ${aboutText} mt-1 text-[9px] leading-snug text-stone-500`}>
              {tallies.shown.toLocaleString('sv-SE')} of {noticeLayer.total.toLocaleString('sv-SE')} notices name a place in the
              town. Wider and brighter = more notices, colour = most common kind.
              {elsewhere > 0 && ` ${elsewhere.toLocaleString('sv-SE')} more name places outside it: see the modern map.`}
            </p>
            <label className={`${MONO} ${aboutText} mt-1.5 flex cursor-pointer items-center gap-2 text-[9px] uppercase tracking-wider text-stone-300`}>
              <input
                type="checkbox"
                checked={lotsVisible}
                disabled={!noticesVisible}
                onChange={(e) => setLotsVisible(e.target.checked)}
                className="accent-amber-500"
              />
              By house (1729 lot numbers)
            </label>
            {lotsVisible && noticesVisible && lots?.year === noticeLayer.year && (
              <p className={`${MONO} ${aboutText} mt-1 text-[9px] leading-snug text-stone-500`}>
                {noticeLots
                  ? `${noticeLots.size.toLocaleString('sv-SE')} houses named by number in these notices, as orange squares.`
                  : `No notices from ${noticeLayer.year} are placed on houses yet.`}
              </p>
            )}
          </div>
        )}
        <div className={`${PANEL} ${aboutText} px-2.5 py-2`}>
          <label className={`${MONO} flex cursor-pointer items-center gap-2 text-[9px] uppercase tracking-wider text-stone-300`}>
            <input
              type="checkbox"
              checked={householdsVisible}
              onChange={(e) => setHouseholdsVisible(e.target.checked)}
              className="accent-sky-400"
            />
            1790 households by block
          </label>
          <p className={`${MONO} mt-1 text-[9px] leading-snug text-stone-500`}>
            {households === null
              ? 'The households could not be loaded.'
              : households &&
                `${households.length.toLocaleString('sv-SE')} households in ${blocks.length} blocks. A blue circle is a whole block, not a house; dashed = uncertain. Only ${matched.length} households are matched to a house: yellow squares.`}
          </p>
        </div>
        {mapGraph.nodes.length > 0 && (
          <p className={`${PANEL} ${MONO} ${aboutText} px-2.5 py-2 text-[9px] leading-snug text-stone-400`}>
            {mapGraph.nodes.length.toLocaleString('sv-SE')} people, places and events are on the modern map.
          </p>
        )}
      </div>

      {hoveredTally && (
        <div className={`${PANEL} ${MONO} pointer-events-none absolute right-3 top-12 z-10 px-2.5 py-1.5 text-[10px] text-stone-200 max-md:hidden`}>
          {hoveredTally.place} · {hoveredTally.total.toLocaleString('sv-SE')} notice{hoveredTally.total === 1 ? '' : 's'}
        </div>
      )}

      {/* On phones the popup is docked at the top instead of following its place, and scrolls inside. */}
      <div
        ref={popupRef}
        className="absolute left-0 top-0 z-20 w-[276px] max-md:left-3 max-md:right-3 max-md:top-3 max-md:flex max-md:max-h-[min(65%,calc(100%-5.75rem))] max-md:w-auto max-md:transform-none!"
        hidden={!isOpen}
        onClick={onPopupClick}
      >
        {openCards && (
          <>
            <div className="custom-scrollbar flex max-h-[min(70vh,440px)] flex-col gap-1 overflow-y-auto max-md:max-h-none max-md:min-w-0 max-md:flex-1">
              {openCards.map((html, i) => (
                <div key={i} dangerouslySetInnerHTML={{ __html: html }} />
              ))}
            </div>
            <button
              type="button"
              aria-label="Close"
              onClick={(e) => {
                e.stopPropagation()
                setOpen(null)
              }}
              className="absolute right-1.5 top-1.5 flex size-7 cursor-pointer items-center justify-center rounded border border-stone-700 bg-stone-950/90 text-lg leading-none text-stone-200 hover:bg-stone-800"
            >
              ×
            </button>
          </>
        )}
      </div>

      <button
        type="button"
        aria-expanded={panel === 'view'}
        className={`${toggleClass(panel === 'view')} absolute bottom-8 right-3 z-10 bg-[#070608]/90 py-2.5 md:hidden`}
        onClick={() => togglePanel('view')}
      >
        Light &amp; view
      </button>

      <div
        className={`${PANEL} absolute bottom-7 left-3 z-10 flex max-w-[calc(100%-1.5rem)] flex-wrap items-center gap-1.5 px-2.5 py-2 max-md:bottom-[4.75rem] ${panel === 'view' ? '' : 'max-md:hidden'}`}
      >
        <label className={`${MONO} flex items-center gap-2 text-[10px] text-stone-300`}>
          <span className="w-9 tabular-nums">{clock(hour)}</span>
          <input
            type="range"
            min={0}
            max={24}
            step={0.05}
            value={hour}
            onChange={(e) => setHour(Number(e.target.value))}
            aria-label="Hour of the day"
            className="w-24 cursor-pointer accent-amber-400"
          />
        </label>
        {WEATHERS.map((w) => (
          <button key={w} type="button" aria-pressed={weather === w} className={toggleClass(weather === w)} onClick={() => setWeather(w)}>
            {w}
          </button>
        ))}
        <button type="button" aria-pressed={engraving} className={toggleClass(engraving)} onClick={() => setEngraving((v) => !v)}>
          Engraving
        </button>
        <button type="button" aria-pressed={streetNames} className={toggleClass(streetNames)} onClick={() => setStreetNames((v) => !v)}>
          Names
        </button>
        <button type="button" className={toggleClass(false)} onClick={() => town?.resetView()}>
          Whole town
        </button>
      </div>

      <p className={`${MONO} absolute bottom-1 left-3 z-10 rounded bg-[#070608]/75 px-1.5 text-[9px] text-stone-200 max-md:right-3 max-md:w-fit max-md:text-[8px] max-md:leading-tight`}>
        ©{' '}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="underline">
          OpenStreetMap contributors
        </a>{' '}
        · hill drawn 1.5× · most facades imagined
      </p>
    </div>
  )
}
