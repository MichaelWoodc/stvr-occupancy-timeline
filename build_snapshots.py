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
import collections, csv, json, math, re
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
# SAGIS parcel polygons (Chatham County), downloaded 2026-12-06; matched to permits by APN = PIN without spaces.
SAGIS_PARCELS = Path(r'C:\Users\Admin\chatham_county_municipality_STVR_comparisons\sagis_parcels\2026-12-06_14-15-43_154934')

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


def _round_coords(c, nd=6):
    return [_round_coords(x, nd) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], nd), round(c[1], nd)]


PARCEL_NEIGHBORS = {}   # permit parcel APN -> APNs of permit parcels touching it (filled by write_parcel_layer)


def write_parcel_layer():
    """data/parcels.js: outline of every parcel holding a permit on the City of Savannah list, with its permits.
    Also fills PARCEL_NEIGHBORS: permit parcels that touch each other (within 1 m, to allow for slivers)."""
    sav = savannah_permit_index()
    by_apn = {}
    for q in sav.values():
        if q.get('_apn'):
            by_apn.setdefault(q['_apn'], []).append(q)
    feats, shapes = [], {}
    if SAGIS_PARCELS.exists():
        for f in sorted(SAGIS_PARCELS.glob('parcels_*.geojson')):
            for ft in json.loads(f.read_text(encoding='utf-8'))['features']:
                apn = (ft['properties'].get('PIN') or '').replace(' ', '')
                if apn not in by_apn or not ft.get('geometry'):
                    continue
                shp = shape(ft['geometry'])
                shapes[apn] = shp
                g = shp.simplify(0.000005, preserve_topology=True).__geo_interface__
                ps = sorted(by_apn[apn], key=lambda q: (q.get('unit') or '', q['n']))
                feats.append({'type': 'Feature', 'properties': {
                    'apn': apn, 'addr': ft['properties'].get('PropAddress_Full') or '',
                    'permits': [{'n': q['n'], 'unit': q.get('unit') or '', 'beds': q.get('beds'), 'occ': q.get('occ'),
                                 'agent': q.get('agent') or ''} for q in ps]},
                    'geometry': {'type': g['type'], 'coordinates': _round_coords(json.loads(json.dumps(g['coordinates'])))}})
    else:
        print('  SAGIS parcels not found; no parcel layer:', SAGIS_PARCELS)
    from shapely.strtree import STRtree
    apns = list(shapes)
    tree = STRtree([shapes[a] for a in apns])
    for i, a in enumerate(apns):
        near = tree.query(shapes[a].buffer(0.00001))
        PARCEL_NEIGHBORS[a] = {apns[j] for j in near if j != i and shapes[apns[j]].distance(shapes[a]) < 0.00001}
    (DATA / 'parcels.js').write_text('window.PARCELS = ' + json.dumps({'type': 'FeatureCollection', 'features': feats},
                                     separators=(',', ':'), ensure_ascii=False) + ';\n', encoding='utf-8')
    print(f'  parcels with Savannah permits: {len(feats)} of {len(by_apn)} permit parcels')


def possible_combo_permits(own, max_n=8):
    """Permits that could belong to the same combo as the permits a listing quotes: other permits on the same
    parcel, or next door (same street or its lane, same side, within 4 house numbers). Shown on the card so the
    reader can judge; they do not change the limit."""
    sav = savannah_permit_index()
    listed = [sav[p['n'].upper()] for p in own if (p.get('n') or '').upper() in sav]
    if not listed:
        return []
    have = {(p.get('n') or '').upper() for p in own}
    parcels = {q.get('_apn') for q in listed} - {'', None}
    spots = [street_key(q.get('addr')) for q in listed]
    out = []
    for q in sav.values():
        if q['n'].upper() in have:
            continue
        why = None
        if q.get('_apn') in parcels:
            why = 'same parcel'
        else:
            st, num = street_key(q.get('addr'))
            if st and any(st == s2 and num != n2 and (num - n2) % 2 == 0 and abs(num - n2) <= 4 for s2, n2 in spots if s2):
                why = 'next door'
        if why:
            out.append({'n': q['n'], 'addr': q.get('addr') or '', 'unit': q.get('unit') or '', 'beds': q.get('beds'),
                        'occ': q.get('occ'), 'agent': q.get('agent') or '', 'why': why})
    out.sort(key=lambda c: (c['why'] != 'same parcel', c['addr'], c['unit']))
    return out[:max_n]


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
_SAV_INDEX = None


def savannah_permit_index():
    global _SAV_INDEX
    if _SAV_INDEX is not None:
        return _SAV_INDEX
    idx = _SAV_INDEX = {}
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
                'beds': num(r.get('Bedrooms')),
                'agent': r.get('Rental Agent Name') or '',
                '_email': (r.get('Rental Agent Email') or '').strip().lower(),
                '_phone': re.sub(r'\D', '', r.get('Rental Agent Phone') or '')[-10:],
                'owner': r.get('Owner Occupied vs Non-Owner Occupied') or '',
                'hist': r.get('Historic District') or '',
                '_apn': (r.get('APN') or '').strip(),
                'area': 'Savannah',
            }
    return idx


def permit_capacity(p):
    """Legal guests for one Savannah permit: its listed max occupancy, otherwise the city rule
    (2 per bedroom, minimum 4) from the permit's bedrooms. None when neither is known."""
    if p.get('occ'):
        return p['occ'], 'list'
    if p.get('beds'):
        return max(4, 2 * int(p['beds'])), 'bedrooms'
    return None, None


# ---------------------------------------------------------------- readers
def read_july():
    """July 2026 scrape as published in MichaelWoodc/stvr_map at commit f7ecfbf0 (2026-07-24)."""
    sav = savannah_permit_index()   # July's permits carry max occupancy but not bedrooms: take those from the city list
    text = (SOURCES / '2026-07_stvr_map_f7ecfbf0_locations.js').read_text(encoding='utf-8')
    rows = json.loads(text[text.index('['):text.rindex(']') + 1])
    out = []
    for r in rows:
        permits = []
        for p in r.get('verified_licenses') or []:
            permits.append({'n': p.get('permit_number') or '', 'addr': p.get('address') or '', 'unit': p.get('unit') or '',
                            'occ': num(p.get('max_occupancy')), 'agent': p.get('agent_name') or '',
                            'beds': (sav.get((p.get('permit_number') or '').upper()) or {}).get('beds'),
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
        # Savannah permits quoted in the listing (labeled "SVR-00786" or a bare permit number), as matched
        # against the city's license list by the capture tool. Details come from the normalized list,
        # falling back to the bedrooms and guests recorded with the match.
        sav_file = folder / 'savannah_licenses.json'
        if sav_file.exists():
            try:
                for match in json.loads(sav_file.read_text(encoding='utf-8')).get('matches', []):
                    if match.get('kind') not in ('labeled', 'number only'):
                        continue    # year-based numbers are county/Tybee permits with no occupancy on file
                    if not match.get('registry'):
                        # Quoted with an "SVR" label but not on the city's list (expired, mistyped or never
                        # issued): its occupancy is unknown, so this listing's limit can't be confirmed.
                        if match.get('kind') == 'labeled' and match.get('number'):
                            key = 'SVR-' + str(match['number']).zfill(5)
                            permits.append(sav[key] if key in sav else
                                           {'n': key, 'area': 'Savannah', 'unlisted': True})
                        continue
                    for reg in match.get('registry', []):
                        key = (reg.get('permit') or '').upper()
                        permits.append(sav[key] if key in sav else {
                            'n': reg.get('permit') or '', 'addr': reg.get('address') or '', 'unit': reg.get('unit') or '',
                            'occ': num(reg.get('guests')), 'beds': num(reg.get('bedrooms')),
                            'agent': '', 'owner': '', 'hist': '', 'area': 'Savannah'})
            except Exception:
                pass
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
        # A permit can be found by both match files or quoted twice: count each permit once.
        unique = {}
        for p in permits:
            unique.setdefault((p.get('n') or '').upper(), p)
        permits = list(unique.values())
        try:
            desc = (folder / 'description.txt').read_text(encoding='utf-8', errors='replace')
        except Exception:
            desc = ''
        says_combo = bool(re.search(r'\bcombo', (m.get('title') or '') + ' ' + desc, re.I))
        details = m.get('host_details') or ''
        work = re.search(r'My work:\s*(.+)', details)
        out.append({'url': m.get('url') or '', 'host': m.get('host_name') or '', 'work': work.group(1).strip() if work else '',
                    'guests': num(m.get('occupancy')), 'bedrooms': num(m.get('bedrooms')),
                    'lat': num(m.get('latitude')), 'lon': num(m.get('longitude')),
                    'type': m.get('rental_type') or '', 'title': m.get('title') or '', 'permits': permits,
                    'says_combo': says_combo})
    span = (min(stamps), max(stamps)) if stamps else None
    return out, span


SNAPSHOTS = [
    # id, label, reader, note
    ('2026-07', 'July 2026', read_july,
     'Airbnb listings as published on the original compliance map (MichaelWoodc/stvr_map, commit f7ecfbf0, 2026-07-24).'),
    ('2026-12', 'December 2026', read_december,
     'Listing-by-listing Airbnb capture; permit numbers read from listing text and matched to city and county registries.'),
]


STREET_SUFFIX = re.compile(r'\s+(ST|STREET|LN|LANE|AVE|AVENUE|RD|ROAD|DR|DRIVE|BLVD|PL|PLACE|CT|COURT|WAY|TER|TERRACE|ROW|SQ)$')


def street_key(addr):
    """('E BROUGHTON', 530) from '530 E BROUGHTON ST': street name without its suffix, so a lane behind a street
    (526 E BROUGHTON LN) matches the street (carriage houses), plus the house number."""
    m = re.match(r'\s*(\d+)\s+(.+?)\s*$', (addr or '').upper())
    if not m:
        return None, None
    return STREET_SUFFIX.sub('', re.sub(r'\s+', ' ', m.group(2))), int(m.group(1))


def detect_combo(own, guests, bedrooms, allowed, says_combo=False, max_add=3, near=10):
    """Detected combo: a listing over the total of the permits it quotes, where the city list has other permits
    with the same rental agent on the same street (or its lane) within `near` house numbers, and some set of them
    covers the advertised guests while the total permit bedrooms still fit within the listing's bedrooms. Units
    of a combo are often also listed on their own, so other listings may quote the same permits. When the
    listing itself says "combo" (title or description), the bedroom check is skipped: some rooms may be kept
    out of the combined listing. Returns the smallest such set (then the one whose bedrooms come closest
    to the listing's), each marked inferred; [] when none fits. Listings often leave some of a combo's permit
    numbers out of their text."""
    from itertools import combinations
    sav = savannah_permit_index()
    listed = [sav[p['n'].upper()] for p in own if (p.get('n') or '').upper() in sav]
    if not listed or not bedrooms:
        return []
    have_beds = sum(int(q['beds'] or 0) for q in listed)
    if any(q.get('beds') is None for q in listed) or (have_beds >= bedrooms and not says_combo):
        return []
    def agent(q):   # same rental agent: any of email, business email domain, phone or name in common
        e = q.get('_email') or ''
        dom = e.split('@')[-1] if '@' in e else ''
        keys = {'e:' + e, 'p:' + (q.get('_phone') or ''), 'n:' + (q.get('agent') or '').strip().lower()}
        if dom and dom not in FREE_MAIL:
            keys.add('d:' + dom)
        return {k for k in keys if not k.endswith(':')}
    agents = set().union(*(agent(q) for q in listed))
    spots = [street_key(q.get('addr')) for q in listed]
    have = {(p.get('n') or '').upper() for p in own}
    def nearby(q):
        st, num = street_key(q.get('addr'))
        return st and any(st == s2 and abs(num - n2) <= near for s2, n2 in spots if s2)
    parcels = {q.get('_apn') for q in listed} - {'', None}
    touching = set().union(*(PARCEL_NEIGHBORS.get(a, set()) for a in parcels)) - parcels if parcels else set()
    # Same parcel (APN) as a quoted permit, whoever the agent; or nearby with the same rental agent.
    pool = [q for q in sav.values() if q['n'].upper() not in have and q.get('beds') and permit_capacity(q)[0]
            and (q.get('_apn') in parcels or (agent(q) & agents and nearby(q)))]
    # Strong combo evidence: same parcel with the same agent, or a parcel that touches it with the same agent.
    strong = [q for q in pool if agent(q) & agents and (q.get('_apn') in parcels or q.get('_apn') in touching)]
    if not pool or len(pool) > 14:
        return []
    need_guests, room = guests - allowed, bedrooms - have_beds
    for k in range(1, max_add + 1):
        fits = [c for c in combinations(pool, k)
                if (says_combo or sum(int(q['beds']) for q in c) <= room) and sum(permit_capacity(q)[0] for q in c) >= need_guests]
        if fits:
            # Bedrooms closest to the listing's (fewest extra when it says combo), then the fewest extra guests.
            best = min(fits, key=lambda c: (abs(room - sum(int(q['beds']) for q in c)), sum(permit_capacity(q)[0] for q in c)))
            out = []
            for q in best:
                cap, src = permit_capacity(q)
                out.append(dict(q, cap=cap, capsrc=src, inferred=True))
            return out
    # The listing shows more bedrooms than its quoted permits, and the same rental agent holds a permit on the same
    # parcel or a touching one: a combo even when the permit bedrooms add up to more than the listing shows. Smallest set that covers the advertised guests.
    for k in range(1, max_add + 1):
        fits = [c for c in combinations(strong, k) if sum(permit_capacity(q)[0] for q in c) >= need_guests]
        if fits:
            best = min(fits, key=lambda c: (sum(int(q['beds']) for q in c), sum(permit_capacity(q)[0] for q in c)))
            return [dict(q, cap=permit_capacity(q)[0], capsrc=permit_capacity(q)[1], inferred=True) for q in best]
    # No set covers every advertised guest. When the listing has more bedrooms than its quoted permits, the
    # bedroom gap still points to a combo: use the set that fits the bedrooms and allows the most guests, and
    # let the slider's threshold judge what is left over.
    if room > 0 and not says_combo:
        sets = [c for k in range(1, max_add + 1) for c in combinations(pool, k) if sum(int(q['beds']) for q in c) <= room]
        if sets:
            best = max(sets, key=lambda c: (sum(permit_capacity(q)[0] for q in c), -len(c)))
            return [dict(q, cap=permit_capacity(q)[0], capsrc=permit_capacity(q)[1], inferred=True) for q in best]
    return []


def load_overrides():
    f = SOURCES / 'manual_overrides.json'
    return json.loads(f.read_text(encoding='utf-8')).get('listings', {}) if f.exists() else {}


def build_snapshot(sid, label, raw, span, note, carried=None, says_combo_ids=frozenset(), later_permits=None):
    """carried: listing id -> permits quoted in a later scrape's text but not on the city list, added to this
    scrape's copy of the listing (earlier data kept only permits found on the list)."""
    carried = carried or {}
    later_permits = later_permits or {}
    overrides = load_overrides()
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
        # Savannah: add up the legal capacity of every Savannah permit the listing quotes, so a "combo
        # listing" that joins several licensed units gets their combined limit (a one-bedroom permit still
        # counts 4). Other jurisdictions have no occupancy list, so the bedroom rule applies there.
        sav_occ, permits = 0, []
        src_permits = r['permits']
        if rid in later_permits and any(p.get('area') == 'Savannah' for p in src_permits):
            # The later scrape read this listing's permit numbers more reliably: where this scrape matched permits
            # for the listing, use the later scrape's city-list permits instead (earlier matching missed some and
            # picked wrong ones). Listings this scrape found no permit for are left as they were.
            mine = {(p.get('n') or '').upper() for p in src_permits}
            src_permits = [p for p in src_permits if p.get('area') != 'Savannah'] + [
                p if (p.get('n') or '').upper() in mine else dict(p, carried=True) for p in later_permits[rid]]
        for p in src_permits:
            p = dict(p)
            if p.get('area') == 'Savannah':
                cap, src = permit_capacity(p)
                if cap:
                    p['cap'], p['capsrc'] = cap, src
                    if muni == 'SAVANNAH':
                        sav_occ += cap
            permits.append(p)
        for extra in carried.get(rid, []):
            if (extra['n'] or '').upper() not in {(p.get('n') or '').upper() for p in permits}:
                permits.append(dict(extra, carried=True))
        guests = r['guests']
        detected_combo = False
        if muni == 'SAVANNAH' and sav_occ and guests and guests > sav_occ:
            combo = detect_combo(permits, guests, r['bedrooms'], sav_occ, r.get('says_combo') or rid in says_combo_ids)
            for q in combo:
                permits.append(q)
                sav_occ += q['cap']
            detected_combo = bool(combo)
        r['permits'] = permits
        # High confidence: a Savannah listing whose limit is the sum of the max occupancy the city list gives for
        # every permit it quotes. Anything else (no permit, a permit not on the list or without a listed
        # occupancy, or outside the city) uses an estimated limit.
        sav_permits = [p for p in permits if p.get('area') == 'Savannah']
        high = (muni == 'SAVANNAH' and bool(sav_permits) and
                all(p.get('capsrc') == 'list' and not p.get('unlisted') and not p.get('inferred') for p in sav_permits))
        allowed = allowed_guests(muni, r['bedrooms'], sav_occ)
        rec = {'id': rid, 'u': f'https://www.airbnb.com/rooms/{rid}', 'h': r['host'], 'g': guests,
               'b': r['bedrooms'], 'lat': round(r['lat'], 6), 'lon': round(r['lon'], 6), 'm': muni,
               'a': allowed, 'o': (guests - allowed) if guests is not None else None, 't': r['type']}
        if outside_m: rec['nd'] = outside_m
        if r['title']: rec['ti'] = r['title']
        if r['work']: rec['w'] = r['work']
        if sav_occ: rec['po'] = sav_occ
        if high: rec['k'] = 'h'
        if detected_combo: rec['dc'] = True   # within the limit once the inferred combo permits are added
        # Possible combo: more bedrooms than its quoted permits, or over their total. List candidate permits.
        quoted_beds = sum(int(p.get('beds') or 0) for p in permits if p.get('area') == 'Savannah' and not p.get('inferred'))
        if muni == 'SAVANNAH' and sav_occ and ((r['bedrooms'] or 0) > quoted_beds or (rec['o'] or 0) > 0):
            pc = possible_combo_permits([p for p in permits if not p.get('inferred')])
            pc = [c for c in pc if c['n'] not in {p.get('n') for p in permits}]
            if pc:
                rec['pc'] = pc
        if rid in overrides:
            rec['mo'] = overrides[rid]['note']   # confirmed directly with the host; never counted as a violation
            rec.pop('k', None)
        if r['permits']:
            rec['p'] = [{k: v for k, v in p.items() if v not in ('', None)} for p in r['permits']]
        records.append(rec)
        rec['_permits_private'] = r['permits']   # keeps agent email/phone for company grouping; removed before writing
    over = sum(1 for x in records if (x['o'] or 0) > 0 and not x.get('mo'))
    over_high = sum(1 for x in records if (x['o'] or 0) > 0 and x.get('k') == 'h')
    near = sum(1 for x in records if x.get('nd'))
    meta = {'near_county_kept': near, 'id': sid, 'label': label, 'note': note, 'count': len(records), 'over': over, 'over_high': over_high,
            'captured': {'from': span[0], 'to': span[1]} if span else None, 'dropped': dropped}
    print(f'  {label}: {len(records)} listings ({near} within {NEAR_COUNTY_METERS} m outside the county), {over} over the limit ({over_high} high confidence); dropped {dropped}')
    return meta, records


def write_snapshot(meta, records):
    for rec in records:
        rec.pop('_permits_private', None)
        for p in rec.get('p', []):
            for k in [k for k in p if k.startswith('_')]:
                del p[k]
    payload = {'meta': meta, 'listings': records}
    (DATA / f"snapshot_{meta['id']}.js").write_text(
        f"window.SNAPSHOT_DATA = window.SNAPSHOT_DATA || {{}};\nwindow.SNAPSHOT_DATA[{json.dumps(meta['id'])}] = "
        + json.dumps(payload, separators=(',', ':'), ensure_ascii=False) + ';\n', encoding='utf-8')


# ---------------------------------------------------------------- companies
FREE_MAIL = {'gmail.com', 'yahoo.com', 'hotmail.com', 'outlook.com', 'aol.com', 'icloud.com', 'comcast.net', 'me.com',
             'bellsouth.net', 'att.net', 'msn.com', 'live.com', 'mac.com', 'ymail.com', 'protonmail.com', 'proton.me',
             'sbcglobal.net', 'verizon.net', 'gmx.com', 'mail.com', 'hushmail.com', 'zoho.com', 'yahoo.co.uk', 'googlemail.com'}
SUFFIX = re.compile(r'\b(llc|l l c|inc|incorporated|co|corp|corporation|company|group|ltd|pllc|lp|llp|the)\b')
# Names that read as a business win when naming a company (over a person's name in the same group).
BUSINESS = re.compile(r'rental|vacation|management|mgmt|propert|\bstays?\b|\bhomes\b|realty|hospitality|cottage|getaway'
                      r'|suites|\bgroup\b|\bllc\b|\binc\b|company|collection|hosting', re.I)


def norm_name(name):
    n = (name or '').lower().replace('&', ' and ')
    n = re.sub(r'[^a-z0-9 ]+', ' ', n)
    n = SUFFIX.sub(' ', n)
    return re.sub(r'\s+', ' ', n).strip()


def build_companies(all_records):
    """Group host names, hosts' "My work" business names and permit rental agents into companies.

    Linked into one company when they share: the same normalized name; a rental-agent email, phone number
    or (non-free-mail) email domain on the Savannah license list; or when a host's permit-matched listings
    mostly (>= 3 listings and >= 60%) go through one agent. Contact details are used only here and are
    never written to the map data."""
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent[rb] = ra

    display = collections.defaultdict(collections.Counter)   # name node -> original spellings
    weight = collections.Counter()                            # listings per name node
    host_agents = collections.defaultdict(collections.Counter)
    business_like = set()
    for rec in all_records:
        hn = norm_name(rec['h'])
        if hn:
            node = 'n:' + hn; find(node); display[node][rec['h']] += 1; weight[node] += 1
        for p in rec['_permits_private']:
            an = norm_name(p.get('agent'))
            if not an: continue
            anode = 'n:' + an; find(anode); display[anode][p['agent']] += 1; weight[anode] += 1
            business_like.add(anode)
            if p.get('_email'):
                union(anode, 'e:' + p['_email'])
                dom = p['_email'].split('@')[-1]
                if dom and dom not in FREE_MAIL: union(anode, 'd:' + dom)
            if len(p.get('_phone') or '') == 10: union(anode, 'p:' + p['_phone'])
            if hn: host_agents['n:' + hn][anode] += 1
    # A host's "My work" line joins it to a business only when that business is a known agent or host name.
    for rec in all_records:
        hn, wn = norm_name(rec['h']), norm_name(rec.get('w'))
        if hn and wn and wn != hn and ('n:' + wn) in parent:
            union('n:' + hn, 'n:' + wn)
    for host, agents in host_agents.items():
        total = sum(agents.values())
        agent, n = agents.most_common(1)[0]
        if n >= 3 and n / total >= 0.6:
            union(host, agent)

    groups = collections.defaultdict(list)
    for node in list(parent):
        if node.startswith('n:'): groups[find(node)].append(node)
    companies, node_company = [], {}
    used_ids = set()
    for root, nodes in groups.items():
        names = collections.Counter()
        for nd in nodes:
            for spelling, c in display[nd].items(): names[spelling] += c
        if not names: continue
        # Name the company after a business-sounding name if it has one, then agent names, then the most used.
        named = [nd for nd in nodes if display[nd]]
        best = max(named, key=lambda nd: (bool(BUSINESS.search(display[nd].most_common(1)[0][0])),
                                          nd in business_like, weight[nd]))
        name = display[best].most_common(1)[0][0]
        cid = re.sub(r'[^a-z0-9]+', '-', norm_name(name)).strip('-')[:40] or 'host'
        base, k = cid, 2
        while cid in used_ids: cid, k = f'{base}-{k}', k + 1
        used_ids.add(cid)
        companies.append({'id': cid, 'name': name, 'aka': [n for n, _ in names.most_common() if n != name][:12]})
        for nd in nodes: node_company[nd] = cid
    for rec in all_records:
        hn, wn = norm_name(rec['h']), norm_name(rec.get('w'))
        ch = node_company.get('n:' + hn) if hn else None
        if ch: rec['c'] = ch
        agents = sorted({node_company['n:' + norm_name(p.get('agent'))] for p in rec['_permits_private']
                         if norm_name(p.get('agent')) and ('n:' + norm_name(p.get('agent'))) in node_company} - {ch})
        if agents: rec['ca'] = agents
    merged = sum(1 for c in companies if c['aka'])
    print(f'  companies: {len(companies)} ({merged} combine more than one name)')
    return companies


if __name__ == '__main__':
    DATA.mkdir(exist_ok=True)
    write_municipality_layer()
    write_parcel_layer()
    raws = {sid: reader() for sid, _, reader, _ in SNAPSHOTS}
    # Permit numbers a listing quotes that are not on the city list, by listing, from the latest scrape that
    # records them; carried back to earlier scrapes of the same listing.
    unlisted = {}
    for r in raws['2026-12'][0]:
        rid = room_id(r['url'])
        u = [{'n': p['n'], 'area': 'Savannah', 'unlisted': True} for p in r['permits'] if p.get('unlisted')]
        if rid and u:
            unlisted[rid] = u
    # Listings whose December title or description says "combo" (July kept no text).
    says_combo_ids = frozenset(room_id(r['url']) for r in raws['2026-12'][0] if r.get('says_combo'))
    # City-list Savannah permits each listing quotes in December, used for its July copy too.
    later = {}
    for r in raws['2026-12'][0]:
        rid = room_id(r['url'])
        ps = [p for p in r['permits'] if p.get('area') == 'Savannah' and not p.get('unlisted') and p.get('n')]
        if rid and ps:
            later[rid] = ps
    built = [build_snapshot(sid, label, raws[sid][0], raws[sid][1], note, unlisted if sid == '2026-07' else None,
                            says_combo_ids, later if sid == '2026-07' else None)
             for sid, label, _, note in SNAPSHOTS]
    companies = build_companies([rec for _, recs in built for rec in recs])
    (DATA / 'companies.js').write_text('window.COMPANIES = ' + json.dumps(companies, separators=(',', ':'), ensure_ascii=False) + ';\n',
                                       encoding='utf-8')
    for meta, recs in built:
        write_snapshot(meta, recs)
    metas = [meta for meta, _ in built]
    (DATA / 'snapshots.js').write_text(
        '// Generated by build_snapshots.py on ' + datetime.now().strftime('%Y-%m-%d') + '\n'
        'window.SNAPSHOTS = ' + json.dumps(metas, indent=1) + ';\n', encoding='utf-8')
    print('done')
