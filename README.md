# Chatham County STVR Occupancy Timeline

An interactive map of Airbnb short-term vacation rentals in Chatham County, Georgia, that compares each listing's advertised guest count with the local occupancy limit. A slider steps through scrapes taken at different dates, so you can see how advertised occupancy, and the number of listings over the limit, changed over time.

It is built on the original July 2026 compliance map (`MichaelWoodc/stvr_map`, commit `f7ecfbf0`), from before parcel matching was added. Listings are placed where Airbnb shows them, which is an approximate location, not a confirmed address.

## What it shows

- **Data caveats.** A notice opens first on each visit (once per browser session) explaining why flags can be wrong: combo listings, omitted or unlisted permit numbers, rules that changed over time, including grandfathered permits, and estimated limits outside the city. **About the data** (top right) opens it again.

- **The map.** Each dot is a listing. Red is a high-confidence violation, with the number of guests over shown on it; green is within the limit. A listing over an *estimated* limit is light gray, or orange with its number when estimated violations are included (see below). Clusters show how many listings they hold and how many of those are over.
- **Timeline (bottom).** The slider shows each scrape's dates and opens on the earliest. Drag it, click a date, or press ▶ to step through them. Two options apply from the second scrape on:
  - *Ring listings that changed since previous scrape:* a dark red ring means the listing now advertises more guests, dark green means fewer, and blue means it is new. The fill keeps showing red (with the number over) or green.
  - *Show listings gone since previous scrape:* hollow gray circles.
- **Company focus (right).** Check one or more companies; Southern Belle Vacation Rentals is checked by default. Host names are grouped into one company when they share a rental agent email or phone on the Savannah permit list, a business email domain, or a business name (the host's "My work" line, or the permit rental agent for hosts whose listings mostly go through that agent). The list shows each company's listings and listings over the limit at the selected scrape, plus the other names grouped under it; the find box narrows it. For the checked companies the panel shows:
  - the company's listings, how many are over the limit and the total extra guests at the selected scrape, with the change since the previous scrape
  - a row per scrape; click a row to jump to that scrape
  - counts of the company's listings that advertised more or fewer guests, became newly over, stopped being over, appeared or disappeared since the previous scrape

  A listing belongs to a company through its host. Unless you turn it off, it also counts when a Savannah permit it quotes names that company as rental agent. "Most listings over the limit" ranks companies at the selected scrape; click one to check or uncheck it.
- **Share this card.** Each popup has a button that copies a link which opens the map with the same settings and that listing's popup open.
- **Popups.** Click a dot to see the listing's advertised guests, bedrooms, legal limit and how the limit was set; a line plot of advertised guests and bedrooms by scrape date around a dashed horizontal line at the legal limit (the area above it is shaded); a table of the listing across all scrapes; and any permits quoted in the listing.
- **Violation threshold.** The slider *Count as a violation when over by at least* (default 3 guests) sets how far over the limit a listing must be to count. Listings over by less stay green: small overages can come from permits grandfathered under earlier, more generous rules that the city list doesn't show. Every count on the page follows the slider.
- **Violation confidence.** By default only high-confidence violations are counted and shown in red. Check *Include estimated or probable violations* to count the rest too. Every count on the page (timeline, company panel, clusters) follows this setting.
- **Came into compliance.** From the second scrape on, this checkbox shows only listings that were counted as violations at the previous scrape and are within the limit now. On the map each one is a red circle with the guests over at the previous scrape, an arrow, and a green circle with the guests over now (0, or a negative number for that many under). Their popup says how far over they were before. It replaces "Show violations only" while checked.
- **Filters (left).** These carry over from the original map: violations only, permit found in the listing, text search, municipalities (Savannah included), minimum guests over, minimum permit count, permit type and rental type.
- **Sharing.** Every setting (scrape, ring and gone options, filters, checked companies, map position and zoom) is kept in the page address as you change it. **Share this page** (top right) copies that address, so whoever opens it sees the same view, and refreshing the page keeps your place.

## Occupancy rules used

These are the rules the original map applied:

| Jurisdiction | Legal limit |
|---|---|
| City of Savannah | Sum over the Savannah STVR permits quoted in the listing of each permit's max occupancy from the city permit list (2 per permit bedroom, minimum 4, when the list gives none). If no permit is found, 2 per listing bedroom with a minimum of 4 |
| All others (Tybee Island, unincorporated county, Pooler, Thunderbolt, Port Wentworth, Garden City, Bloomingdale) | 2 per bedroom plus 2 (2 when bedrooms are unknown) |

"Over the limit" means the advertised maximum guests exceed that number. It is a screening measure built from listing text, not a finding of a violation.

**High-confidence violations** are Savannah listings where every Savannah permit quoted in the listing is on the city permit list with a guests-permitted number, so the limit is those numbers added up. Every other limit is **estimated**:
- no permit found in the listing
- a permit number quoted with an SVR label that is not on the city list (expired, mistyped or never issued; the card says so)
- a permit on the list with no guests-permitted number
- a listing outside the City of Savannah, where there is no occupancy list

- a **detected combo** (green with a yellow ring on the map): a Savannah listing over the total of the permits it quotes, where the city list has other permits on the same parcel (any agent), or permits with the same rental agent (same email, business email domain, phone or name) on the same street or its lane, within 10 house numbers, and some set of up to 3 of them covers the advertised guests while the total permit bedrooms still fit within the listing's bedrooms. When the listing shows more bedrooms than its quoted permits and the same rental agent holds a permit on the same parcel or on a parcel that touches it (two buildings side by side), those permits count even if their bedrooms add up to more than the listing shows. When the listing's own title or description says "combo", the bedroom check is skipped. When the listing has more bedrooms than its quoted permits but no set covers every advertised guest, the set that fits the bedrooms and allows the most guests is used, and the slider's threshold judges what is left over.

**Possible combo permits.** Cards for Savannah listings with more bedrooms than their quoted permits, or over their total, list other permits on the same parcel or next door (same street or lane, same side, within 4 house numbers), with their bedrooms, guests permitted and rental agent. They are there for you to judge and don't change the limit.

**Permitted parcels.** Parcels holding a permit on the City of Savannah list are drawn with a green fill and outline from zoom 13 (SAGIS parcels downloaded 2026-12-06, matched by APN). Click one to see its permits. A checkbox in the Filters panel turns them off. The added permits are marked on the card as not in the listing text. Units of a combo are often listed on their own as well, so other listings may quote the same permits.

A combo listing whose other permit numbers were not written in the listing, or were not detected, can look over an estimated limit when it is not. That is why those are off by default.

**Confirmed compliant.** `sources/manual_overrides.json` lists listings confirmed compliant by direct contact with the host, each with a note: for example, a combo listing, or a permit grandfathered under the city's earlier occupancy rules. These are never counted as violations; the popup shows the note. The file now holds Anderson VIP Concierge's listings. Each permit card shows the permit's bedrooms and guests permitted from the city list. July's permit data carries guests permitted but not bedrooms, so July cards take bedrooms from the December 2026 list. July's permit matching was weaker than December's: it missed some permits and picked wrong ones. Where July matched any Savannah permit for a listing that December also matched, July uses December's city-list permits instead. SVR numbers the December listing quotes that are not on the list are also carried back. July listings with no permit match are left as they were.

Some Savannah listings combine several units and quote a permit for each ("combo listings"). Their limit is the total of those permits, so a 1-bedroom permit still adds its minimum of 4. For example, listing 669669543066757661 quotes SVR-00786, SVR-00787 and SVR-00788 at 6 each, for a limit of 18. Outside the city there is no permit list with occupancy, so the limit is calculated from bedrooms.

## Scrapes included

| Snapshot | Source | Listings | Over the limit (all) | High confidence, any amount over |
|---|---|---|---|---|
| Jul 18–24, 2026 | Original map data (`sources/2026-07_stvr_map_f7ecfbf0_locations.js`); assembled in `stvr_map` between these dates, exact scrape day not recorded | 4,038 | 592 | 104 |
| Dec 5–9, 2026 | Listing-by-listing capture | 4,347 | 581 | 95 |

The December listing count includes 5 listings whose map point is less than 628 m outside the county line. Airbnb shows only an approximate location, so these are assigned to the nearest jurisdiction and say so in their popup. Points farther outside are dropped. Vernonburg is excluded, as in the original map. With the default threshold of 3 guests over, the map counts 17 high-confidence violations in July and 16 in December.

## Run it

Open `index.html` in a browser; no server is needed. It loads MapLibre and OpenStreetMap tiles from the internet.

To publish on GitHub Pages, push this folder to a new repository and turn on Pages for the `main` branch, root folder.

## Add a scrape

1. Write a reader function in `build_snapshots.py` that returns a list of dicts with `url, host, work, guests, bedrooms, lat, lon, type, title, permits`. Use `read_july` or `read_december` as the pattern.
2. Add a line to `SNAPSHOTS` with an id (`YYYY-MM`), a label, the reader and a note, in date order.
3. Run `python build_snapshots.py`. It rewrites `data/` and the map picks up the new snapshot automatically.

The December reader uses two local inputs that are not part of this repository: the per-listing folders on `U:\airbnb_listing_results`, and the normalized Savannah permit list (its agent email and phone columns are used only to group hosts into companies and are not copied into the map data). Their paths are at the top of `build_snapshots.py`. The built files in `data/` are all the map needs.

## Files

```
index.html               the map
build_snapshots.py       builds data/ from the scrapes
data/snapshots.js        list of snapshots (generated)
data/snapshot_*.js       one file per scrape (generated)
data/municipalities.js   jurisdiction boundaries (generated, simplified)
sources/manual_overrides.json  listings confirmed compliant by contact with the host
data/parcels.js          parcels with a Savannah permit (generated from SAGIS parcels)
data/companies.js        company groups: id, name, other names (generated; no contact details)
sources/                 July 2026 map data and the municipality boundary file
```
