# The 3D town (c. 1780)

Builds the model behind the 3D map (`src/lib/town`, `src/components/NexusMap3D.tsx`).

```
pip install bpy shapely scipy numpy
mkdir -p site && python3 build_gamla_stan.py     # writes site/city.glb and meta.json
python3 float_check.py                           # lists walls that do not reach the ground
gzip -9nc site/city.glb > ../../public/town/city.glb.bin
cp meta.json ../../public/town/scene.json
```

- `terrain.py`: the ground. Where the steep edges run follows Lantmateriet's terrain shading; the heights are
  estimates, fitted to the 36 steps of Marten Trotzigs grand. `RELIEF = 1.5` draws the hill 1.5 times higher
  than it is (buildings are not stretched); set it to 1 for true scale. `streets.geojson` carries the same
  heights, so it has to be exported again after a change.
- `streets.json`, `plots.json`: street lines and house outlines, traced from OpenStreetMap
  ((c) OpenStreetMap contributors, ODbL). House heights, facades and roofs are invented.
- `slottsbacken.py`: Slottsbacken after M. R. Heland's view and a plan of c. 1790.
