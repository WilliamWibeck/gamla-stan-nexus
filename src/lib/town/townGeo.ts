import { Vector3 } from 'three'

/**
 * The town model (public/town/city.glb.bin, built by tools/town/build_gamla_stan.py) is in metres
 * with its origin on Stortorget: x east, y up, z south.
 */
const LNG0 = 18.07
const LAT0 = 59.3234
const METRES_PER_LNG = 56794
const METRES_PER_LAT = 111320
const EAST0 = -46.9
const NORTH0 = -177.6

export function lngLatToTown(lng: number, lat: number, height = 0): Vector3 {
  return new Vector3(
    EAST0 + (lng - LNG0) * METRES_PER_LNG,
    height,
    -(NORTH0 + (lat - LAT0) * METRES_PER_LAT),
  )
}

/** Stadsholmen, Riddarholmen and Helgeandsholmen: the part of the model that is more than backdrop. */
export function insideTown(p: Vector3): boolean {
  return p.x > -560 && p.x < 340 && p.z > -440 && p.z < 420
}
