# **🗺️**NYC DOT Curbside Parking Regulations Map

**An interactive civic-tech web application built in collaboration with the NYC Department of Transportation (DOT) Asset Management Unit. Converts point-based street sign work orders from NYC OpenData into continuous, color-coded curb segments with real-time hourly parking availability filtering.**

## Overview

While the NYC DOT publicly shares its **Parking Regulation Locations and Signs** dataset on NYC OpenData, the raw data only records the isolated point coordinates of individual street signs. For drivers and city planners, knowing where a sign pole sits does not immediately answer the practical question: *"Where along this block can I legally park right now?"*

This project bridges that gap through an end-to-end geospatial ETL pipeline and interactive web map:

1. **Ingests & Cleans** active street sign work orders from NYC OpenData.

2. **Snaps & Geometrizes** isolated sign coordinates onto physical street segments from the NYC Department of City Planning (DCP) **LION** street network.

3. **Visualizes & Evaluates** parking legality in real time via color-coded curb lines, address lookup, borough filtering, a day-of-week picker, and an interactive **8:00 AM – 8:00 PM** time slider.

## **✨**Key Features

* **Record Checks:** Every sign record is checked for a coordinate inside the city, a known borough, a street name and a side of the street. Records that fail, and signs that cannot be placed on a curb, go to `rejected_signs.csv` with the reason. Locator numbers and sign panels are skipped, because they are not parking rules.

* **Curb Matching (`map_curb_lines.py`):** Places each sign on the nearest LION segment with the same street name and borough, moves the line from the middle of the street to the sign's side, and cuts the curb where the rules change. A rule runs from its sign to the next post that repeats it, past any other signs in between. 97.3% of parking signs were placed, and all 441,573 records take about a minute. See [SUMMARY.md](SUMMARY.md).

* **Day and Time Filtering (`rules.js`):** Pick a day and an hour, and the curbs recolor. The sign parser reads days, ranges, exceptions, overnight hours and seasons (`MONDAY-FRIDAY 6PM-MIDNIGHT SATURDAY 8AM-MIDNIGHT`, `EXCEPT SUNDAY`, `MAY 15-SEP 15`), and the strictest sign on a curb wins. Signs with missing hours show as "not on record", never as open.

* **Measured Accuracy (`eval/`):** The parser is scored against labeled signs it was not written against. See [Accuracy](#accuracy).

* **Spatial API (`backend/`):** PostGIS and FastAPI answer "what can I park near here at 3 PM, and until when?" over all 156,314 curb zones in about 4 ms. See [Backend API](#backend-api).

* **Find Parking Here (`nearby.js`):** A button that asks the API for the nearest curbs where a car can stay for an hour at the chosen day and time, and shows how long each stays legal. It needs the API, so it works when the map is run with Docker and not on the GitHub Pages site.

* **Borough Filtering & Address Search:** Enables instant lookup of NYC addresses alongside borough-level filtering for focused exploration.

* **Click-to-View Regulation Cards:** Clicking any curb segment opens a high-contrast pop-up displaying the live parking status badge, full underlying sign regulation text, and LION `SegmentID`.

* **WCAG-Compliant Accessibility & Mobile Design:** Built with a WCAG AA/AAA high-contrast color palette (Emerald, Amber, Crimson) paired with explicit text badges, `44px` minimum touch targets, keyboard focus rings, and a responsive mobile control bar.

## System Architecture & Data Pipeline

```
NYC OpenData (nfid-uabd) ──┐
                           ├─► map_curb_lines.py ─► split_boroughs.py ─► zones/*.geojson
NYC DCP LION (lion.gdb)  ──┘                                               │
                                        ┌──────────────────────────────────┤
                                        ▼                                  ▼
                            index.html (Leaflet map)          backend/ (PostGIS + FastAPI)
                                        └──── "Find parking here" ────────►┘

```

### Data Sources

| Dataset | Source | Role in Pipeline | 
| ----- | ----- | ----- | 
| **Parking Regulation Locations and Signs (`nfid-uabd`)** | NYC OpenData / NYC DOT | Provides active work-order sign descriptions, facing directions, and State Plane coordinates. | 
| **LION Single Line Street Base Map (`lion.gdb`)** | NYC Dept. of City Planning (DCP) | Provides physical roadbed polylines (`EPSG:2263`) and unique 7-digit `SegmentID` values for spatial snapping. | 

## **🛠️**Tech Stack

* **Data Engineering & GIS:** Python, `pandas`, `GeoPandas`, `Shapely`, `Pyogrio`

* **Frontend & Mapping:** HTML5, CSS3, Vanilla JavaScript (ES6+), `Leaflet.js`, Fetch API

* **Backend:** PostgreSQL 16, PostGIS, FastAPI, psycopg 3, Docker Compose

* **Deployment:** GitHub Pages (map)

## Accuracy

**Sign reading.** `eval/sample.js` drew a seeded random sample after the parser was committed: 200 signs as they occur on the street, plus 100 wordings from the half of the vocabulary held out during development, where the rare signs are. A sign counts as correct only if everything matches: whether a car may park, every day, every start and end time, and the season.

| | Street signs (200) | Held-out wordings (100) |
| ----- | ----- | ----- |
| **`rules.js`, first run** | **100%** (95% CI 98.1–100%) | **98%** (95% CI 93.0–99.4%) |
| Original map logic, no days (easier test: can I park, 8 AM–8 PM) | 36.5% | 29% |

> **These figures are provisional.** The labels behind them (`eval/labels.ai.json`) were written by an AI assistant that also worked on the parser, so they may share its blind spots. Hand labels will replace them.

The sample was drawn from the signs of 2026-10-30 and is saved in `eval/sample.json`. Do not run `sample.js` again: the map data has been regenerated since, so it would draw different signs.

The two misses have since been fixed, but the score still counts them as wrong. The score covers reading the sign text. It does not cover whether the city's record matches the street, or whether a sign was placed on the right stretch of curb.

To label the sample by hand, serve the project, open `http://localhost:8000/eval/label.html`, and score the downloaded file:

```
node eval/score.js eval/labels.human.json --write
```

**Curb placement.** This has not been measured yet, so how often a sign is on the right stretch of curb is unknown. `eval/sample_blocks.py` drew 300 random curbs to check against Street View. Serve the project, open `http://localhost:8000/eval/blocks.html`, and score the downloaded file, all 300 or as many as are done:

```
python eval/score_blocks.py eval/blocks.human.json --write
```

## Backend API

```
docker compose up --build
```

This starts PostGIS, loads every zone, and serves the map at `http://localhost:8000`, where "Find parking here" asks the API, and interactive docs at `http://localhost:8000/docs`.

```
curl "http://localhost:8000/parking/nearby?lat=40.778&lng=-73.954&at=2026-07-14T15:00&stay_minutes=120"
```

The response is GeoJSON, nearest curb first, with each curb's signs and `parkable_until`, the time the next restriction starts.

**How it works.** `rules.js` is the only sign parser. `backend/export_rules.js` writes its reading of each of the 2,346 sign wordings as minutes of the week, which PostgreSQL stores as an `int4multirange`. "Is this rule on at any point during my stay?" is then a single overlap test. A test checks that the database and the map agree on every combination of signs in the city.

**Benchmark** (`python backend/benchmark.py --queries 200`): random curbs, 250 m radius, 156,314 zones, PostgreSQL 16 on 4 CPUs with data in memory. Both runs must return identical rows. Times depend on the machine; the speedup of the full query was about 150x on both machines it was run on.

| Query | Without GiST index (median / p95) | With GiST index (median / p95) | Speedup (median) |
| ----- | ----- | ----- | ----- |
| Spatial lookup only | 198 ms / 221 ms | 0.56 ms / 1.01 ms | 351x |
| **Full API query** | 661 ms / 905 ms | 4.2 ms / 6.8 ms | **159x** |

**Tests.**

```
node --test tests/*.test.js
pip install -r backend/requirements.txt geopandas pytest httpx
pytest tests/test_matcher.py   # the curb matcher, needs no data
pytest tests/test_api.py       # needs the loaded database, and Node
```

After changing `rules.js` or the zone files, run `node backend/export_rules.js` and then `python backend/load.py`.

## Local Setup & Usage

The map data is in the repository, so the map runs without any setup:

```
git clone https://github.com/ruhma-a/nyc-curb-parking-map.git
cd nyc-curb-parking-map
python -m http.server 8000
```

Open `http://localhost:8000`. To run the map together with the API, use `docker compose up --build` instead.

### Regenerating the map data

The current data was built from the signs of 2027-01-01 and LION 26c. The raw datasets are too large for GitHub, so download them first.

1. **Install Python dependencies**

   ```
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   pip install pandas geopandas shapely pyogrio
   ```

2. **Download the source data**

   * The **Parking Regulation Locations and Signs** CSV from [NYC OpenData](https://data.cityofnewyork.us/).

   * The **LION File Geodatabase (`lion.gdb`)** from [NYC DCP BYTES of the BIG APPLE](https://www.nyc.gov/site/planning/data-maps/open-data/dwn-lion.page).

3. **Run the pipeline**

   ```
   python map_curb_lines.py --signs <signs.csv> --lion <lion.gdb>
   python split_boroughs.py
   python build_street_index.py
   node backend/export_rules.js
   ```

   This writes `zones/`, which the map and the API read, and `backend/sign_rules.json`, which the API needs. If you run the API, load the new data with `python backend/load.py`. `data_cleaning.py` and `generate_curbs.py` are the first version of this pipeline and are no longer part of it.

## Known Limitations & Future Roadmap

To scale this prototype from a borough-level web map into a city-wide production tool for NYC DOT, future iterations will target:

* **Vector Tiles for City-Wide Scale:** Converting static GeoJSON outputs into vector tiles (such as `PMTiles` or Mapbox Vector Tiles) to eliminate mobile browser memory overhead when rendering all 156,314 city-wide curb zones simultaneously.

* **Holidays and School Calendar:** Holiday-only rules and suspensions are not applied yet, and "school days" are treated as every Monday to Friday.

* **Curb Placement Check:** Checking the 300 sampled curbs against Street View, including the rule that lets a sign run to its closing sign, which changed the rules on 3.4% of curbs.

* **Unplaced Signs:** 9,158 parking signs (2.7%) are not on the map, over half of them because their street name is not in LION.

* **Automated OpenData CI/CD Sync:** Scheduling a GitHub Actions workflow connected to the NYC OpenData Socrata API (`nfid-uabd`) to automatically regenerate curb geometries whenever NYC DOT closes new sign work orders.

## **👥**Project Team

* **Ruhma Arshad** — Project Lead, Frontend Architecture & Temporal Logic

* **Sanjar Melikov** — Data Engineering & Geospatial Processing Lead
