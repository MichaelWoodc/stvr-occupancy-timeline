# Chatham County STVR Occupancy Timeline

An interactive map of Airbnb short-term vacation rentals in Chatham County, Georgia, that compares each listing's advertised guest count with the local occupancy limit. A slider steps through scrapes taken at different dates, so you can see how advertised occupancy, and the number of listings over the limit, changed over time.

It is built on the original July 2026 compliance map (`MichaelWoodc/stvr_map`, commit `f7ecfbf0`), from before parcel matching was added. Listings are placed where Airbnb shows them, which is an approximate location, not a confirmed address.

## What it shows

- **The map.** Each dot is a listing: red is over the limit, with the number of guests over shown on the dot; green is within it. Clusters show how many listings they hold and how many of those are over.
- **Timeline (bottom).** Pick a scrape by dragging the slider, clicking a date, or pressing ▶ to step through them. Two options apply from the second scrape on:
  - *Color by change since previous scrape:* red means the listing now advertises more guests, or is new and over the limit; green means it advertises fewer; gray means no change. A blue ring marks a new listing.
  - *Show listings gone since previous scrape:* hollow gray circles.
- **Company focus (right).** Type a company or host name; the box is preset to Southern Belle. It shows:
  - the company's listings, how many are over the limit and the total extra guests at the selected scrape, with the change since the previous scrape
  - a row per scrape; click a row to jump to that scrape
  - counts of the company's listings that advertised more or fewer guests, became newly over, stopped being over, appeared or disappeared since the previous scrape

  Matching covers the Airbnb host name and, unless you turn it off, the host's "My work" line and the rental agent on Savannah permits. "Most listings over the limit" ranks hosts at the selected scrape; click one to focus on it.
- **Popups.** Click a dot to see the listing's advertised guests, bedrooms, legal limit and how the limit was set, any permits quoted in the listing, a table of the listing across all scrapes and, when its advertised guests changed, a line plot of advertised guests against the legal limit.
- **Filters (left).** These carry over from the original map: violations only, permit found in the listing, text search, municipalities (Savannah included), minimum guests over, minimum permit count, permit type and rental type.

## Occupancy rules used

These are the rules the original map applied:

| Jurisdiction | Legal limit |
|---|---|
| City of Savannah | Total max occupancy of the Savannah STVR permits quoted in the listing; if none is found, 2 per bedroom with a minimum of 4 |
| All others (Tybee Island, unincorporated county, Pooler, Thunderbolt, Port Wentworth, Garden City, Bloomingdale) | 2 per bedroom plus 2 (2 when bedrooms are unknown) |

"Over the limit" means the advertised maximum guests exceed that number. It is a screening measure built from listing text, not a finding of a violation.

## Scrapes included

| Snapshot | Source | Listings | Over the limit |
|---|---|---|---|
| July 2026 | Original map data (`sources/2026-07_stvr_map_f7ecfbf0_locations.js`) | 4,038 | 650 |
| December 2026 | Listing-by-listing capture, 8–12 Dec 2026 | 4,347 | 747 |

The December listing count includes 5 listings whose map point is less than 628 m outside the county line. Airbnb shows only an approximate location, so these are assigned to the nearest jurisdiction and say so in their popup. Points farther outside are dropped. Vernonburg is excluded, as in the original map.

## Run it

Open `index.html` in a browser; no server is needed. It loads MapLibre and OpenStreetMap tiles from the internet.

To publish on GitHub Pages, push this folder to a new repository and turn on Pages for the `main` branch, root folder.

## Add a scrape

1. Write a reader function in `build_snapshots.py` that returns a list of dicts with `url, host, work, guests, bedrooms, lat, lon, type, title, permits`. Use `read_july` or `read_december` as the pattern.
2. Add a line to `SNAPSHOTS` with an id (`YYYY-MM`), a label, the reader and a note, in date order.
3. Run `python build_snapshots.py`. It rewrites `data/` and the map picks up the new snapshot automatically.

The December reader uses two local inputs that are not part of this repository: the per-listing folders on `U:\airbnb_listing_results`, and the normalized Savannah permit list (its agent email and phone columns are not copied into the map data). Their paths are at the top of `build_snapshots.py`. The built files in `data/` are all the map needs.

## Files

```
index.html               the map
build_snapshots.py       builds data/ from the scrapes
data/snapshots.js        list of snapshots (generated)
data/snapshot_*.js       one file per scrape (generated)
data/municipalities.js   jurisdiction boundaries (generated, simplified)
sources/                 July 2026 map data and the municipality boundary file
```
