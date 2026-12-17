"""Build the map's scrape snapshots and municipality layer.

Each scrape becomes data/snapshot_<id>.js, a compact, uniform record set the
map loads when the timeline slider reaches it. data/snapshots.js lists the
snapshots in date order. Run again after adding a scrape to SNAPSHOTS below.

Every snapshot is processed the same way, so changes between dates reflect the
listings, not the method:
  * listing identity: the Airbnb room id in the listing URL
  * municipality: the point-in-polygon jurisdiction of the listing's map
    coordinates (Airbnb's approximate location, not a matched parcel);
    listings up to 628 m outside Chatham County are kept and assigned to the
    nearest jurisdiction, farther ones are dropped; Vernonburg is excluded as
    in the original map
  * allowed guests: Savannah uses the summed max occupancy of the listing's
    Savannah STVR permits when one is found, otherwise 2 per bedroom with a
    minimum of 4; elsewhere 2 per bedroom plus 2 (2 when bedrooms are unknown).
    These are the rules the original July 2026 map applied.

Usage:  python build_snapshots.py
"""
from pathlib import Path
import csv, json, math, re
from datetime import datetime
from shapely.geometry import shape, Point
from shapely.prepared import prep
import shapely

HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
SOURCES = HERE / 'sources'

# Local inputs that are not committed (large or contain contact details).
DECEMBER_LISTINGS = Path(r'U:\airbnb_listing_results')
SAVANNAH_PERMITS = Path(r'C:\Users\Admin\chatham_county_municipality_STVR_comparisons'
                        r'\city_of_savannah\normalized_addresses\savannah_2026-12-06_normalized.csv')

EXCLUDED = {'VERNONBURG'}


def room_id(url):
    m = re.search(r'/rooms/(?:plus/)?(\d+)', url or '')
    return m.group(1) if m else None


def num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def allowed_guests(muni, bedrooms, permit_occupancy):
    b = int(bedrooms) if bedrooms else 0
    if muni == 'SAVANNAH':
        if permit_occupancy > 0:
            return permit_occupancy
        return max(4, 2 * b)
    return 2 * b + 2 if b else 2


# ---------------------------------------------------------------- geography
geo = json.loads((SOURCES / 'Municipality.geojson').read_text(encoding='utf-8'))
polygons = [(f['properties']['NAME'].strip().upper(), prep(shape(f['geometry']))) for f in geo['features']]
# Test cities before the large unincorporated polygon.
polygons.sort(key=lambda p: p[0] == 'UNINCORPORATED')


# Airbnb shows an approximate location, so a listing just over the county line may really be inside it.
# Points outside every jurisdiction but within NEAR_COUNTY_METERS of one are kept and assigned to the
# nearest jurisdiction; points farther out are dropped.
NEAR_COUNTY_METERS = 628
_LAT0 = 32.05
_MX, _MY = 111320 * math.cos(math.radians(_LAT0)), 110574     # meters per degree near Savannah
_metric = [(name, shapely.transform(shape(f['geometry']), lambda c: c * [_MX, _MY]))
           for f in geo['features'] for name in [f['properties']['NAME'].strip().upper()]]


def municipality(lat, lon):
    """Return (jurisdiction, meters outside the county or 0); jurisdiction is None when too far out."""
    pt = Point(lon, lat)
    for name, poly in polygons:
        if poly.contains(pt):
            return name, 0
    mp = Point(lon * _MX, lat * _MY)
    name, dist = min(((n, g.distance(mp)) for n, g in _metric), key=lambda t: t[1])
    return (name, round(dist)) if dist <= NEAR_COUNTY_METERS else (None, round(dist))


def write_municipality_layer():
    """Small, rounded copy of the boundaries as a script (works from file:// too)."""
    def rnd(c):
        return [rnd(x) for x in c] if isinstance(c[0], list) else [round(c[0], 5), round(c[1], 5)]
    feats = []
    for f in geo['features']:
        name = f['properties']['NAME'].strip().upper()
        if name in EXCLUDED:
            continue
        g = shape(f['geometry']).simplify(0.00005, preserve_topology=True).__geo_interface__
        feats.append({'type': 'Feature', 'properties': {'NAME': name},
                      'geometry': {'type': g['type'], 'coordinates': rnd(json.loads(json.dumps(g['coordinates'])))}})
    out = {'type': 'FeatureCollection', 'features': feats}
    (DATA / 'municipalities.js').write_text('window.MUNICIPALITIES = ' + json.dumps(out, separators=(',', ':')) + ';\n',
                                            encoding='utf-8')


# ---------------------------------------------------------------- permits
def savannah_permit_index():
    idx = {}
    if not SAVANNAH_PERMITS.exists():
        print('  Savannah permit list not found; Savannah permits will lack occupancy:', SAVANNAH_PERMITS)
        return idx
    with SAVANNAH_PERMITS.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            idx[r['Permit Number'].strip().upper()] = {
                'n': r['Permit Number'].strip(),
                'addr': r.get('normalized_address_line_1') or r['Address'],
                'unit': r.get('Unit Number') or '',
                'occ': num(r.get('Max. occupancy')),
                'agent': r.get('Rental Agent Name') or '',
                'owner': r.get('Owner Occupied vs Non-Owner Occupied') or '',
                'hist': r.get('Historic District') or '',
                'area': 'Savannah',
            }
    return idx


# ---------------------------------------------------------------- readers
def read_july():
    """July 2026 scrape as published in MichaelWoodc/stvr_map at commit f7ecfbf0 (2026-07-24)."""
    text = (SOURCES / '2026-07_stvr_map_f7ecfbf0_locations.js').read_text(encoding='utf-8')
    rows = json.loads(text[text.index('['):text.rindex(']') + 1])
    out = []
    for r in rows:
        permits = []
        for p in r.get('verified_licenses') or []:
            permits.append({'n': p.get('permit_number') or '', 'addr': p.get('address') or '', 'unit': p.get('unit') or '',
                            'occ': num(p.get('max_occupancy')), 'agent': p.get('agent_name') or '',
                            'owner': p.get('owner_occupied') or '', 'hist': p.get('historic_district') or '',
                            'area': 'Savannah'})
        out.append({'url': (r.get('url') or '').strip(), 'host': r.get('host_name') or '', 'work': '',
                    'guests': num(r.get('guests')), 'bedrooms': num(r.get('bedrooms')),
                    'lat': num(r.get('latitude')), 'lon': num(r.get('longitude')),
                    'type': r.get('rental_type') or '', 'title': '', 'permits': permits})
    return out, None


def read_december():
    """December 2026 listing-by-listing scrape (one folder per listing on U:)."""
    sav = savannah_permit_index()
    out, stamps = [], []
    for folder in sorted(DECEMBER_LISTINGS.iterdir()):
        meta_path = folder / 'metadata.json'
        if not meta_path.exists():
            continue
        try:
            m = json.loads(meta_path.read_text(encoding='utf-8'))
        except Exception:
            continue
        try:
            stamps.append(json.loads((folder / 'complete.json').read_text(encoding='utf-8'))['timestamp'][:10])
        except Exception:
            pass
        permits = []
        lic = folder / 'regional_licenses.json'
        if lic.exists():
            try:
                for match in json.loads(lic.read_text(encoding='utf-8')).get('matches', []):
                    for reg in match.get('registry', []):
                        key = (reg.get('permit') or '').upper()
                        if reg.get('area') == 'Savannah' and key in sav:
                            permits.append(sav[key])
                        else:
                            permits.append({'n': reg.get('permit') or '', 'addr': reg.get('address') or '',
                                            'unit': reg.get('unit') or '', 'occ': None, 'agent': '', 'owner': '',
                                            'hist': '', 'area': reg.get('area') or ''})
            except Exception:
                pass
        details = m.get('host_details') or ''
        work = re.search(r'My work:\s*(.+)', details)
        out.append({'url': m.get('url') or '', 'host': m.get('host_name') or '', 'work': work.group(1).strip() if work else '',
                    'guests': num(m.get('occupancy')), 'bedrooms': num(m.get('bedrooms')),
                    'lat': num(m.get('latitude')), 'lon': num(m.get('longitude')),
                    'type': m.get('rental_type') or '', 'title': m.get('title') or '', 'permits': permits})
    span = (min(stamps), max(stamps)) if stamps else None
    return out, span


SNAPSHOTS = [
    # id, label, reader, note
    ('2026-07', 'July 2026', read_july,
     'Airbnb listings as published on the original compliance map (MichaelWoodc/stvr_map, commit f7ecfbf0, 2026-07-24).'),
    ('2026-12', 'December 2026', read_december,
     'Listing-by-listing Airbnb capture; permit numbers read from listing text and matched to city and county registries.'),
]


def build_snapshot(sid, label, reader, note):
    raw, span = reader()
    if span is None and sid == '2026-07':
        span = ('2026-07-18', '2026-07-24')   # data assembled in stvr_map between these commits; scrape day not recorded
    records, seen, dropped = [], set(), {'no_id': 0, 'no_coords': 0, 'outside_county': 0, 'excluded': 0, 'duplicate': 0}
    for r in raw:
        rid = room_id(r['url'])
        if not rid:
            dropped['no_id'] += 1; continue
        if rid in seen:
            dropped['duplicate'] += 1; continue
        if r['lat'] is None or r['lon'] is None:
            dropped['no_coords'] += 1; continue
        muni, outside_m = municipality(r['lat'], r['lon'])
        if muni is None:
            dropped['outside_county'] += 1; continue
        if muni in EXCLUDED:
            dropped['excluded'] += 1; continue
        seen.add(rid)
        sav_occ = sum(p['occ'] or 0 for p in r['permits'] if p.get('area') == 'Savannah') if muni == 'SAVANNAH' else 0
        allowed = allowed_guests(muni, r['bedrooms'], sav_occ)
        guests = r['guests']
        rec = {'id': rid, 'u': f'https://www.airbnb.com/rooms/{rid}', 'h': r['host'], 'g': guests,
               'b': r['bedrooms'], 'lat': round(r['lat'], 6), 'lon': round(r['lon'], 6), 'm': muni,
               'a': allowed, 'o': (guests - allowed) if guests is not None else None, 't': r['type']}
        if outside_m: rec['nd'] = outside_m
        if r['title']: rec['ti'] = r['title']
        if r['work']: rec['w'] = r['work']
        if sav_occ: rec['po'] = sav_occ
        if r['permits']:
            rec['p'] = [{k: v for k, v in p.items() if v not in ('', None)} for p in r['permits']]
        records.append(rec)
    over = sum(1 for x in records if (x['o'] or 0) > 0)
    near = sum(1 for x in records if x.get('nd'))
    meta = {'near_county_kept': near, 'id': sid, 'label': label, 'note': note, 'count': len(records), 'over': over,
            'captured': {'from': span[0], 'to': span[1]} if span else None, 'dropped': dropped}
    payload = {'meta': meta, 'listings': records}
    (DATA / f'snapshot_{sid}.js').write_text(
        f'window.SNAPSHOT_DATA = window.SNAPSHOT_DATA || {{}};\nwindow.SNAPSHOT_DATA[{json.dumps(sid)}] = '
        + json.dumps(payload, separators=(',', ':'), ensure_ascii=False) + ';\n', encoding='utf-8')
    print(f'  {label}: {len(records)} listings ({near} within {NEAR_COUNTY_METERS} m outside the county), {over} over the limit; dropped {dropped}')
    return meta


if __name__ == '__main__':
    DATA.mkdir(exist_ok=True)
    write_municipality_layer()
    metas = [build_snapshot(*s) for s in SNAPSHOTS]
    (DATA / 'snapshots.js').write_text(
        '// Generated by build_snapshots.py on ' + datetime.now().strftime('%Y-%m-%d') + '\n'
        'window.SNAPSHOTS = ' + json.dumps(metas, indent=1) + ';\n', encoding='utf-8')
    print('done')
