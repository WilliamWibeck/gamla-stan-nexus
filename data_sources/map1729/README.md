# 1729 lot map

From 1729 until 1810 the houses of Gamla Stan were numbered in four series, one per district (inre, östra,
södra, västra). The 1792 newspapers use these numbers ("Huset N:o 134 wid Lilla Nygatan"); the 1790 tax
rolls use a different, larger series.

- `map1729.jpg`: "Karta över Gamla stan, 1729 års tomtnummer", L. Bengtsson, Stockholms stadsmuseum 1972
  (rev. 1979, 1983, 1987), from Stockholmskällan post 27670. Check the terms before publishing anything
  traced from it.
- `georef.json`: the affine transform from map pixels to lng/lat, fitted to today's Västerlånggatan,
  Österlånggatan and Järntorget (median error 3.4 m; the west side drifts more).
- `lots_traced.txt`: every lot number read by hand from the map, with its label position in map pixels.
  `?` marks lots the map itself puts in parentheses (uncertain position).
  Not on the map: västra 142-151 (Riddarholmen, only noted), östra 8-10, södra 38 and 49.
- `lots_1729.json`: the same lots with lng/lat (630 lots).
- `overlay_check.jpg`: today's streets and block points drawn on the map, to check the fit.

`tools/place_notices_on_lots.py` uses these to place notices on lots (public/notices/lots_<year>.json).
