"""Build Commute Pulse data from the MTA NYC Subway static GTFS feed.

Download https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip, unzip it into SRC,
then run:  python3 build_network.py
Also needs the NYC borough outlines GeoJSON (BORO below), from
https://raw.githubusercontent.com/dwillis/nyc-maps/master/boroughs.geojson

Writes, next to this script:
  network.json   routes, track shapes, stations, borough outlines (shared)
  weekday.json   stop patterns + trips for one service day (also saturday/sunday)

Coordinates are projected to integer meters on a local plane centred on
Manhattan (x east, y south), so the page needs no map projection library.
"""
import json, math, os, sys
from collections import defaultdict
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else '/tmp/claude-0/gtfs/sub/'
BORO = sys.argv[2] if len(sys.argv) > 2 else '/tmp/claude-0/gtfs/boro.geojson'

LAT0, LON0 = 40.73, -73.95
KX = 111320 * math.cos(math.radians(LAT0))
KY = 110574
def proj(lon, lat):
    return (np.asarray(lon) - LON0) * KX, (LAT0 - np.asarray(lat)) * KY

def dp(pts, tol):
    """Douglas-Peucker simplification of an (n,2) array; returns kept indices."""
    n = len(pts)
    if n < 3: return list(range(n))
    keep = np.zeros(n, bool); keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1: continue
        p, q = pts[a], pts[b]
        seg = pts[a + 1:b]
        d = q - p; L = math.hypot(*d)
        if L == 0: dist = np.hypot(*(seg - p).T)
        else: dist = np.abs(d[0] * (seg[:, 1] - p[1]) - d[1] * (seg[:, 0] - p[0])) / L
        i = int(np.argmax(dist))
        if dist[i] > tol:
            m = a + 1 + i; keep[m] = True
            stack += [(a, m), (m, b)]
    return list(np.nonzero(keep)[0])

def tsec(x):
    h, m, s = map(int, x.split(':')); return h * 3600 + m * 60 + s

# ---------- routes ----------
routes = pd.read_csv(SRC + 'routes.txt', dtype=str)
# drop the FX (4 trips/day) and 6X/7X are kept as separate express services
ROUTES = []
RI = {}
for _, r in routes.sort_values('route_sort_order', key=lambda s: s.astype(int)).iterrows():
    RI[r.route_id] = len(ROUTES)
    ROUTES.append({'id': r.route_id, 'name': r.route_short_name, 'color': '#' + r.route_color,
                   'long': r.route_long_name})

# ---------- shapes ----------
sh = pd.read_csv(SRC + 'shapes.txt').sort_values(['shape_id', 'shape_pt_sequence'])
trips = pd.read_csv(SRC + 'trips.txt', dtype={'route_id': str})
used_shapes = sorted(set(trips.shape_id))
SHAPES, SI, SHAPE_XY = [], {}, {}
for sid, g in sh.groupby('shape_id'):
    if sid not in used_shapes: continue
    x, y = proj(g.shape_pt_lon.values, g.shape_pt_lat.values)
    pts = np.round(np.c_[x, y]).astype(float)
    # drop consecutive duplicates
    m = np.r_[True, np.any(np.diff(pts, axis=0) != 0, axis=1)]
    pts = pts[m]
    pts = pts[dp(pts, 6.0)]
    SI[sid] = len(SHAPES)
    SHAPE_XY[sid] = pts
    flat = []
    px, py = 0, 0
    for X, Y in pts.astype(int):
        flat += [int(X - px), int(Y - py)]; px, py = X, Y
    route = trips[trips.shape_id == sid].route_id.mode().iloc[0]
    SHAPES.append({'r': RI[route], 'p': flat})

# ---------- stations ----------
stops = pd.read_csv(SRC + 'stops.txt', dtype=str)
parent = {r.stop_id: (r.parent_station if isinstance(r.parent_station, str) else r.stop_id)
          for _, r in stops.iterrows()}
par = stops[stops.location_type == '1'].copy()
sx, sy = proj(par.stop_lon.astype(float).values, par.stop_lat.astype(float).values)
# GTFS lists each line's platforms at a complex (e.g. Times Sq-42 St) as its own
# parent station. Merge parents that share a name and sit within 400 m.
STATIONS, STI, ST_XY, members = [], {}, {}, []
for (sid, name), X, Y in zip(par[['stop_id', 'stop_name']].values, sx, sy):
    ST_XY[sid] = np.array([X, Y], float)
    hit = next((i for i, s in enumerate(STATIONS) if s['n'] == name and
                min(math.hypot(X - ST_XY[m][0], Y - ST_XY[m][1]) for m in members[i]) < 400), None)
    if hit is None:
        hit = len(STATIONS); STATIONS.append({'n': name, 'r': []}); members.append([])
    members[hit].append(sid); STI[sid] = hit
for s, ms in zip(STATIONS, members):
    s['x'] = int(round(np.mean([ST_XY[m][0] for m in ms])))
    s['y'] = int(round(np.mean([ST_XY[m][1] for m in ms])))

# ---------- stop times ----------
st = pd.read_csv(SRC + 'stop_times.txt', dtype={'stop_id': str})
st['t'] = st.arrival_time.map(tsec)
st = st.sort_values(['trip_id', 'stop_sequence'])
st['p'] = st.stop_id.map(parent)
trip_info = trips.set_index('trip_id')

def stop_dists(pts, seq):
    """Distance along polyline pts for each station in seq (monotone)."""
    seg_a, seg_b = pts[:-1], pts[1:]
    v = seg_b - seg_a
    L = np.hypot(*v.T)
    cum = np.r_[0, np.cumsum(L)]
    out, prev = [], -1.0
    for s in seq:
        P = ST_XY[s]
        with np.errstate(invalid='ignore', divide='ignore'):
            u = np.clip(np.einsum('ij,ij->i', P - seg_a, v) / (L * L), 0, 1)
        u = np.nan_to_num(u)
        proj_pt = seg_a + v * u[:, None]
        dist = np.hypot(*(proj_pt - P).T)
        along = cum[:-1] + u * L
        dist = np.where(along >= prev - 1, dist, np.inf)
        i = int(np.argmin(dist))
        d = float(along[i]) if np.isfinite(dist[i]) else prev
        out.append(d); prev = d
    return out, float(cum[-1])

served = defaultdict(set)
for svc in ['Weekday', 'Saturday', 'Sunday']:
    tsv = trips[trips.service_id == svc]
    sts = st[st.trip_id.isin(set(tsv.trip_id))]
    PATTERNS, PI, TRIPS = [], {}, []
    for tid, g in sts.groupby('trip_id', sort=False):
        info = trip_info.loc[tid]
        seq = tuple(g.p.values)
        key = (info.shape_id, seq)
        if key not in PI:
            d, total = stop_dists(SHAPE_XY[info.shape_id], seq)
            PI[key] = len(PATTERNS)
            PATTERNS.append({'s': SI[info.shape_id], 'r': RI[info.route_id],
                             'h': info.trip_headsign,
                             'st': [STI[x] for x in seq], 'd': [int(round(x)) for x in d]})
        for x in seq: served[STI[x]].add(RI[info.route_id])
        t = g.t.values
        dt = (np.diff(t) // 30).astype(int).tolist()
        TRIPS.append([PI[key], int(t[0] // 30)] + dt)
    TRIPS.sort(key=lambda r: r[1])
    out = {'service': svc, 'unit': 30, 'patterns': PATTERNS, 'trips': TRIPS}
    s = json.dumps(out, separators=(',', ':'))
    open(os.path.join(HERE, svc.lower() + '.json'), 'w').write(s)
    print(svc, 'trips', len(TRIPS), 'patterns', len(PATTERNS), 'bytes', len(s), file=sys.stderr)

for i, rs in served.items(): STATIONS[i]['r'] = sorted(rs)
STATIONS_KEEP = [s for s in STATIONS]

# ---------- boroughs ----------
g = json.load(open(BORO))
BOROS = []
for f in g['features']:
    rings = []
    for poly in f['geometry']['coordinates']:
        ring = np.array(poly[0])
        x, y = proj(ring[:, 0], ring[:, 1])
        pts = np.c_[x, y]
        area = 0.5 * abs(np.dot(pts[:-1, 0], pts[1:, 1]) - np.dot(pts[1:, 0], pts[:-1, 1]))
        if area < 60000: continue
        pts = np.round(pts[dp(pts, 20.0)]).astype(int)
        flat, px, py = [], 0, 0
        for X, Y in pts:
            flat += [int(X - px), int(Y - py)]; px, py = X, Y
        rings.append(flat)
    BOROS.append({'n': f['properties']['BoroName'], 'p': rings})

feed = pd.read_csv(SRC + 'feed_info.txt', dtype=str).iloc[0]
net = {'source': 'MTA New York City Transit static GTFS, feed ' + feed.feed_version,
       'valid': [feed.feed_start_date, feed.feed_end_date],
       'origin': [LON0, LAT0], 'routes': ROUTES, 'shapes': SHAPES,
       'stations': STATIONS_KEEP, 'boroughs': BOROS}
s = json.dumps(net, separators=(',', ':'), ensure_ascii=False)
open(os.path.join(HERE, 'network.json'), 'w').write(s)
print('network shapes', len(SHAPES), 'pts', sum(len(x['p']) // 2 for x in SHAPES),
      'stations', len(STATIONS), 'bytes', len(s), file=sys.stderr)
