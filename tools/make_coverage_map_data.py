"""Build the data file behind the county coverage map (docs/counties.js).

The map page reads one small file. This script makes that file from two inputs:

  1. the county status file that src/build_map_data.py writes
     (output/counties_status.geojson): county totals and fill rates
  2. the source manifest (data/parcels/manifest.json): each county's public
     map-service address, the name of its parcel-number field, the names of
     its fields for facts about the land (land use, value, size, year built,
     building size, zoning, last sale), and the names of its owner,
     site-address and mailing-address fields
  3. the publication policy (config/publication_policy.json): states, and single
     counties, whose owner and address fields must not be passed to the map at
     all. A county rule is how a removal request is honored (README, "Removal
     requests"); the build stops if a county rule names an unknown county or field.

One county (King, WA) is drawn from a different public layer of the same county
than the manifest names. See MAP_ONLY_SOURCE below.

The output holds county-level totals, public source addresses and field NAMES
only. It holds no parcel records, no owner names and no addresses of properties.

The map uses the source address to draw parcel outlines live from the county's
own server when a visitor zooms in. When a visitor clicks one parcel, the map
asks that server, for that one parcel only, for its owner's name, its street
address and the owner's mailing address, and shows what the county sends. The
page keeps nothing. States the publication policy bars (New Jersey), and
counties it bars one by one, get none of those field names, so the map never asks
for them there. Only secure (https)
ArcGIS layer addresses are passed through, because a secure page cannot call
anything else.

(Until 2026-11-30 the map showed an owner's name only when it read as an
organization, and the site address only next to such a name.)

Usage:
  python tools/make_coverage_map_data.py output/counties_status.geojson data/parcels/manifest.json docs/counties.js
"""
import collections
import json
import pathlib
import re
import sys

POLICY_PATH = pathlib.Path(__file__).resolve().parent.parent / 'config' / 'publication_policy.json'

LAYER_QUERY = re.compile(r'^https://[^?#\s]+/(FeatureServer|MapServer)/[0-9]+/query$')
SIMPLE_FIELD = re.compile(r'^[A-Za-z_][A-Za-z0-9_.]*$')
# A parcel-number field whose name could be a person or address field is not passed to the map.
DOUBTFUL_FIELD = re.compile('own|name|addr|mail|situs|street|taxpayer', re.I)
# Facts about the land the map may ask a county's server for, besides the parcel number.
# Short key in the data file -> column name in the manifest's field map.
EXTRA_FIELDS = [
    ('lu', 'land_use'), ('lud', 'land_use_desc'), ('av', 'assessed_value'), ('lv', 'land_value'),
    ('iv', 'improvement_value'), ('ac', 'acreage'), ('yb', 'year_built'), ('sf', 'building_sqft'),
    ('zn', 'zoning'), ('sd', 'sale_date'), ('sp', 'sale_price'), ('nm', 'property_name'),
]
# The owner's mailing address, in parts. Short key in the data file -> column in the field map.
MAIL_PARTS = [('ma', 'mailing_address'), ('mc', 'mail_city'), ('ms', 'mail_state'), ('mz', 'mail_zip')]
MAX_PART_FIELDS = 6
# A source field whose name suggests a person or an address is never passed to the map,
# whatever column the manifest files it under.
PERSON_FIELD = re.compile('owner|ownr|ownnam|own_|^own|mail|taxpayer|addr|situs|street|grantee|grantor|'
                          'buyer|seller|resident|occupant|contact|phone|email|person', re.I)
# The owner column may list several source fields ("NAME1|NAME2"). A part whose name says
# it is a mailing or care-of line is left out of the owner's name (the mailing address is
# passed separately, from the manifest's mailing columns).
NOT_AN_OWNER_NAME = re.compile('mail|addr|care|street|city|zip|phone|email|attn|contact', re.I)
# A site-address field whose name suggests the owner's mailing address is not passed on.
NOT_A_SITE_ADDRESS = re.compile('mail|taxpayer|ownr|owner(?!ship)|care|contact|phone|email', re.I)
MAX_OWNER_FIELDS = 4

# Map-only sources. For these counties the map draws from a different public layer of the
# same county than the one named in the manifest. This changes what the map asks for when a
# visitor zooms in. It does not change the store or the manifest.
#
# King County, WA: the layer in the manifest (Property/KingCo_Parcels/MapServer/0) carries
# the parcel number and nothing else, so the map could show only that. The county publishes
# land use, land and building value, size and zoning on its own property-information layer
# on the same server (checked 2026-11-26), with the street address and a property name
# (listed since 2026-11-30). That layer carries no owner or mailing field (checked
# 2026-11-30), so King County parcels show no owner.
MAP_ONLY_SOURCE = {
    '53033': {
        'source_url': 'https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/2/query',
        'field_map': {
            'apn': 'PIN',
            'land_use': 'PREUSE_CODE',
            'land_use_desc': 'PREUSE_DESC',
            'land_value': 'APPRLNDVAL',
            'improvement_value': 'APPR_IMPR',
            'acreage': 'KCA_ACRES',
            'zoning': 'KCA_ZONING',
            'situs_address': 'ADDR_FULL+POSTALCTYNAME+ZIP5',
            'property_name': 'PROP_NAME',
        },
    },
}


def clean_date(value):
    """Keep a source date only when it starts with a plausible YYYY-MM-DD."""
    value = str(value or '')
    match = re.match('20[0-9]{2}-[0-9]{2}-[0-9]{2}', value)
    if match and '2000' <= value[:4] <= '2026':
        return match.group(0)
    return ''


def category(props):
    """One of: store, viewer, none, suppressed, pending, unprobed, pr."""
    if props['fips'].startswith('72'):
        return 'pr'
    if props['ingested']:
        return 'store'
    method = props['method']
    if method == 'web-app-only':
        return 'viewer'
    if method == 'none':
        return 'none'
    if method == 'suppressed':
        return 'suppressed'
    if method == 'unprobed':
        return 'unprobed'
    return 'pending'


def live_source(entry):
    """Return (layer query address, parcel-number field) for a manifest entry, or ('', '')."""
    for key in ('source_url', 'query_url'):
        url = entry.get(key)
        if isinstance(url, str) and LAYER_QUERY.match(url):
            field = (entry.get('field_map') or {}).get('apn')
            ok = isinstance(field, str) and SIMPLE_FIELD.match(field) and not DOUBTFUL_FIELD.search(field)
            field = field if ok else ''
            return url, field
    return '', ''


def extra_fields(entry):
    """Return 'key=field;key=field' for the land facts this county's source carries, or ''."""
    field_map = entry.get('field_map') or {}
    out = []
    for key, column in EXTRA_FIELDS:
        field = field_map.get(column)
        if isinstance(field, str) and SIMPLE_FIELD.match(field) and not PERSON_FIELD.search(field):
            out.append(key + '=' + field)
    return ';'.join(out)


def excluded_columns(policy, state, fips=''):
    """Columns the publication policy bars for one county: its state's rule (or the default),
    plus the county's own rule if it has one."""
    rule = (policy.get('states') or {}).get(state) or policy.get('default') or {}
    county = (policy.get('counties') or {}).get(fips) or {}
    return set(rule.get('exclude_fields') or []) | set(county.get('exclude_fields') or [])


# The only columns a county rule may name: the owner and address columns the map can ask for.
PERSON_COLUMNS = ('owner', 'owner_norm', 'owner_family', 'situs_address',
                  'mailing_address', 'mail_city', 'mail_state', 'mail_zip')


def check_policy(policy, known_fips):
    """Stop the build when a county rule could fail to take effect. A removal request that
    hides nothing because of a typo must fail here, loudly, and never ship quietly."""
    rules = policy.get('counties') or {}
    if not isinstance(rules, dict):
        sys.exit('publication policy: "counties" must be an object keyed by county FIPS code')
    problems = []
    for fips, rule in rules.items():
        if not re.fullmatch(r'[0-9]{5}', str(fips)) or fips not in known_fips:
            problems.append(f'{fips!r} is not the five-digit FIPS code of a county on the map')
        fields = rule.get('exclude_fields') if isinstance(rule, dict) else None
        if not isinstance(fields, list) or not fields:
            problems.append(f'{fips}: exclude_fields must be a non-empty list')
        else:
            unknown = sorted(set(fields) - set(PERSON_COLUMNS))
            if unknown:
                problems.append(f'{fips}: unknown field names {unknown}; use only {list(PERSON_COLUMNS)}')
    if problems:
        sys.exit('publication policy county rules:\n  ' + '\n  '.join(problems))


def withheld_ok(row, barred):
    """True when a county's output row names none of the fields that are barred for it."""
    if 'owner' in barred and row.get('o'):
        return False
    if 'situs_address' in barred and row.get('sa'):
        return False
    parts = {kv.split('=', 1)[0] for kv in (row.get('m') or '').split(';') if kv}
    return not any(column in barred and key in parts for key, column in MAIL_PARTS)


def owner_fields(entry, barred):
    """Return 'FIELD|FIELD' naming the source fields that hold the owner's name, or ''."""
    if 'owner' in barred:
        return ''
    raw = (entry.get('field_map') or {}).get('owner')
    if not isinstance(raw, str) or not raw.strip():
        return ''
    parts = [part.strip() for part in raw.split('|')]
    # Anything that is not a plain list of field names (a "withheld" marker, say) is skipped.
    if not all(SIMPLE_FIELD.match(part) for part in parts):
        return ''
    keep = [part for part in parts if not NOT_AN_OWNER_NAME.search(part)]
    return '|'.join(keep[:MAX_OWNER_FIELDS])


def field_list(raw, drop=()):
    """'A', 'A|B' or 'A+B' -> (['A', 'B'], separator) when every part is a plain field name,
    else ([], ''). The separator keeps the pipeline's meaning (src/normalize.py): '+' joins
    the parts with spaces, '|' takes the first part that is filled. Mixed separators are not used."""
    if not isinstance(raw, str) or not raw.strip() or ('+' in raw and '|' in raw):
        return [], ''
    sep = '+' if '+' in raw else '|'
    parts = [part.strip() for part in raw.split(sep) if part.strip() and part.strip() not in drop]
    if parts and all(SIMPLE_FIELD.match(part) for part in parts):
        return parts, sep
    return [], ''


def site_field(entry, barred):
    """Return 'FIELD' or 'FIELD+FIELD' naming the parcel's own street address, or ''."""
    if 'situs_address' in barred:
        return ''
    parts, sep = field_list((entry.get('field_map') or {}).get('situs_address'))
    if not parts or any(NOT_A_SITE_ADDRESS.search(part) for part in parts):
        return ''
    return sep.join(parts[:MAX_PART_FIELDS])


def mail_fields(entry, barred):
    """Return 'ma=F+F;mc=F;ms=F|F;mz=F' naming the owner's mailing-address fields, or ''."""
    field_map = entry.get('field_map') or {}
    out = []
    for key, column in MAIL_PARTS:
        if column in barred:
            continue
        # 'ZIP3' marks a state derived from the ZIP code, and 'mail_zip' names the store's own
        # column; neither is a field on the county's layer.
        parts, sep = field_list(field_map.get(column), drop=('ZIP3', 'mail_zip'))
        if parts:
            out.append(key + '=' + sep.join(parts[:MAX_PART_FIELDS]))
    return ';'.join(out)


def main(src, manifest_path, dest, policy_path=POLICY_PATH):
    with open(src, encoding='utf-8') as fh:
        feats = json.load(fh)['features']
    with open(manifest_path, encoding='utf-8') as fh:
        manifest = json.load(fh)
    with open(policy_path, encoding='utf-8') as fh:
        policy = json.load(fh)
    check_policy(policy, {feat['properties']['fips'] for feat in feats})
    county_rules = policy.get('counties') or {}

    # State abbreviation by FIPS prefix, learned from counties that carry one.
    state_by_prefix = {}
    for feat in feats:
        props = feat['properties']
        if props.get('state'):
            state_by_prefix.setdefault(props['fips'][:2], props['state'])
    state_by_prefix.setdefault('72', 'PR')

    out = []
    cats = collections.Counter()
    total = 0
    live = 0
    with_owner = with_site = with_mail = barred_live = map_only = 0
    withheld = []
    for feat in feats:
        props = feat['properties']
        cat = category(props)
        cats[cat] += 1
        row = {
            'fips': props['fips'],
            'name': props['name'],
            'st': props.get('state') or state_by_prefix.get(props['fips'][:2], ''),
            'cat': cat,
        }
        if cat == 'store':
            total += int(props['parcels'] or 0)
            row.update({
                'parcels': int(props['parcels'] or 0),
                'shapes_only': bool(props['geom_only']),
                'vintage': clean_date(props.get('vintage')),
                'retrieved': props.get('retrieved') or '',
                'host': props.get('source') or '',
                'owner': round(float(props.get('owner_cov') or 0), 3),
                'value': round(float(props.get('value_cov') or 0), 3),
                'situs': round(float(props.get('situs_cov') or 0), 3),
                'mail': round(float(props.get('mail_cov') or 0), 3),
                'landuse': round(float(props.get('landuse_cov') or 0), 3),
            })
            # A map-only source replaces the manifest entry whole, and goes through the same checks.
            entry = MAP_ONLY_SOURCE.get(props['fips']) or manifest.get(props['fips']) or {}
            if props['fips'] in MAP_ONLY_SOURCE:
                map_only += 1
            url, field = live_source(entry)
            if url:
                live += 1
                row['q'] = url
                if field:
                    row['pn'] = field
                extras = extra_fields(entry)
                if extras:
                    row['x'] = extras
                barred = excluded_columns(policy, row['st'], row['fips'])
                if barred:
                    barred_live += 1
                owners = owner_fields(entry, barred)
                if owners:
                    with_owner += 1
                    row['o'] = owners
                site = site_field(entry, barred)
                if site:
                    with_site += 1
                    row['sa'] = site
                mail = mail_fields(entry, barred)
                if mail:
                    with_mail += 1
                    row['m'] = mail
        if row['fips'] in county_rules:
            withheld.append(f"{row['fips']} {row['name']} {row['st']}")
        out.append({'type': 'Feature', 'properties': row, 'geometry': feat['geometry']})

    # Every county rule must leave its county with none of the barred fields. Check the
    # output itself, and write nothing if one slipped through.
    rows = {f['properties']['fips']: f['properties'] for f in out}
    leaks = [fips for fips in county_rules
             if not withheld_ok(rows[fips], excluded_columns(policy, rows[fips]['st'], fips))]
    if leaks:
        sys.exit(f'county rules not applied for {leaks}; nothing written')

    body = json.dumps({'type': 'FeatureCollection', 'features': out},
                      separators=(',', ':'), ensure_ascii=False)
    with open(dest, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('// County-level coverage status, public source addresses and field names. No parcel records, no owner names, no addresses.\n')
        fh.write('window.COUNTY_STATUS = ')
        fh.write(body)
        fh.write(';\n')

    print('counties', len(out), dict(cats))
    print('parcel records in the store', f'{total:,}')
    print('counties excluding Puerto Rico', len(out) - cats['pr'])
    print('store counties with a live map-service address', live)
    print('  of those: owner field passed', with_owner, '| site-address field passed', with_site,
          '| mailing-address fields passed', with_mail, '| barred by the policy (state or county)', barred_live)
    print('counties withheld by a county rule:', '; '.join(withheld) if withheld else 'none')
    print('  of those: drawn from a map-only source (MAP_ONLY_SOURCE)', map_only)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3])
