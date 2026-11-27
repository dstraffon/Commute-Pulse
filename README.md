# Commute Pulse

Every scheduled New York City subway train over 24 hours, animated on a map. I live in New York and wanted to see how the rest of the city gets around, so I mapped the whole timetable. Built from the MTA's open GTFS timetable (fall 2026 schedule): 8,498 weekday trips across 447 stations, plus the Saturday and Sunday schedules.

## What you can do

- **Watch the day.** Trains move along the real track geometry as dots with short trails, colored by line. The map's light follows the sun: dark with glowing trains overnight, bright and solid by day, with sunrise and sunset at late-November times. Press **Play** and pick Slow, Normal or Fast. Normal runs a full day in about 2.5 minutes.
- **Scrub time.** Drag across the timeline, which stacks trains on the move by trunk line. Dashed outlines show the other service days for comparison. With the timeline focused, the arrow keys step 5 minutes and up/down step an hour. Space plays and pauses.
- **Zoom in.** Scroll, pinch or double-click to zoom, and drag to pan. Station dots appear as you zoom in, then names.
- **Pick a station.** Click a station to see its next departures at the current time, by line and destination, and how many leave in the next hour.
- **Hover a train.** See its line, destination and how long until it gets there.
- **Filter lines.** Tap route bullets to show only those lines; everything else fades.
- **Switch days.** Weekday, Saturday and Sunday each have their own schedule.
- **Moments in the day.** Five cards jump to the overnight low, the morning wake-up, both rush peaks and midday. Their numbers come from the data.
- **Every line's day.** A heat grid of trains running per hour for each line, each row scaled to its own busiest hour. Click a row to show only that line.

## Files

```
index.html               the whole app (HTML, CSS and JS in one file, no libraries)
data/network.json        routes, track shapes, stations, borough outlines (~200 KB)
data/weekday.json        stop patterns and trips for each service day (~630 KB)
data/saturday.json       (~420 KB)
data/sunday.json         (~390 KB)
data/build_network.py    script that builds the JSON from the GTFS feed
```

The page has no script dependencies. Fonts (Schibsted Grotesk and JetBrains Mono) come from Google Fonts with system fallbacks. Weekday data loads first; the weekend files load in the background. All the JSON compresses well (a static host serving gzip sends about a quarter of the bytes).

## Deploy

It's a static site, so any static host works. Upload the folder as-is.

- **GitHub Pages:** put `index.html` and `data/` at the root of a repo (or in `/docs`), then turn on Pages in the repo settings.
- **Netlify / Vercel / Cloudflare Pages:** drag the folder into the dashboard, or point a project at the repo with no build command.
- **Inside a portfolio site:** copy the folder to something like `/projects/commute-pulse/` and link to it.

The data is fetched by relative URL, so `index.html` and `data/` must stay side by side. Opening `index.html` from disk (`file://`) won't load the data; run a local server:

```
cd commute-pulse
python3 -m http.server 8000   # then open http://localhost:8000
```

## Embed

```html
<iframe src="https://your-site.com/projects/commute-pulse/"
        title="Commute Pulse: 24 hours of the NYC subway"
        style="width:100%;height:1500px;border:0;border-radius:12px"
        loading="lazy"></iframe>
```

The layout stacks at tablet and phone widths. Map gestures are captured inside the map, so the iframe page still scrolls normally around it.

## How it works

The build script projects all coordinates to integer meters on a flat plane centered on Manhattan, so the page needs no map projection library. Track shapes are simplified (Douglas-Peucker, 6 m tolerance) and each stop is snapped to its distance along the track. Each trip is stored as a stop pattern, a start time and the gaps between stops in 30-second units, which is the timetable's precision.

In the browser, a train's position at time *t* is found by interpolating its distance along the track between the two stops it's between, then walking the track geometry to that distance. The trail is the stretch of track it covered in the previous 150 seconds. All of it renders to canvas at 60 fps with ~500 trains on screen.

## Data

**Source:** MTA New York City Transit static GTFS for the subway and Staten Island Railway, from `https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip` (feed version `20261028-fall-2026-pick-with-long-term-supplements`, valid Nov 1, 2026 to May 15, 2027). See the [MTA developer page](https://www.mta.info/developers) for terms. Borough outlines are NYC Department of City Planning boundaries via [dwillis/nyc-maps](https://github.com/dwillis/nyc-maps).

**How it's counted:**
- A train is "on the move" from its first scheduled stop to its last.
- Trips that run past midnight (the schedule goes up to 28:03) wrap around to the early morning of the same day, so the overnight hours look like a real night.
- GTFS lists each line's platforms at a big complex as separate stations. Stations with the same name within 400 m are merged, so Times Sq-42 St is one station with ten lines. Complexes with different names on each side (like 42 St-Port Authority and Times Sq) stay separate.

**Known gaps:**
- This is the timetable, not live positions. Between stops trains move at an even pace, with no dwell time at stations.
- Planned work and service changes published separately (the "supplemented" feed) aren't included.
- Shuttles (42 St, Franklin Av, Rockaway Park) share the route sign "S" and are drawn in a light grey. A few dark signage colors are brightened slightly so they show on the dark map.

## Rebuilding the data

```
curl -LO https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip && unzip gtfs_subway.zip -d gtfs
curl -LO https://raw.githubusercontent.com/dwillis/nyc-maps/master/boroughs.geojson
python3 data/build_network.py gtfs/ boroughs.geojson
```

Requires pandas and numpy. Takes about 6 seconds. The MTA updates the feed a few times a year when schedules change.

Not affiliated with the MTA.
