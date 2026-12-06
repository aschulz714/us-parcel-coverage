# National Parcel Coverage

Every US county keeps a public record of who owns each piece of land. Most publish it
online, each in its own format, on its own website. Commercial copies of the whole
country exist, and they are priced for companies.

This project asks how much of that national record can be put together from free public
sources alone. As of the July 2026 build the answer is **143,955,093 parcel records from
2,613 of 3,143 US counties (83%)**, in one schema, with the source recorded for every county.

## See it

The county coverage map is at <https://aschulz714.github.io/us-parcel-coverage/> (or open
`docs/index.html` from a copy of this repository). It shows, county by county, whether the
record could be collected, where it came from, and how often each field is filled.

Zoom in on a county and the map draws its parcel outlines. Click one for its parcel number
and, where the county's server has them, its land use, value, size, year built, building
size, zoning and last sale. All of that comes live from the county's own public server, at the address
recorded in the catalog, not from the store.

At parcel level the map tilts and draws buildings in 3D; a button on the map lays it flat. The
building shapes and heights are OpenStreetMap's, read from the background map tiles the page
already loads (OpenFreeMap), so no extra source is asked. A building with no height or floor
count on record is drawn 5 meters tall, and a building missing from OpenStreetMap is not drawn.
A click on a building picks the parcel under the middle of its footprint. A tilted view holds
more ground than a flat one, so it asks the county's server for about twice as many outlines
or more; where that is more than a server sends at once, the page asks again for the nearer
part of the view only.

King County, Washington is the one exception to "the address recorded in the catalog". The
layer the catalog names for it carries the parcel number and nothing else, so the map reads
the county's own property-information layer on the same server instead, for land use, land
and building value, size, zoning, the street address and a property name. That layer has no
owner or mailing field, so King County parcels show no owner. The substitution is
`MAP_ONLY_SOURCE` in `tools/make_coverage_map_data.py`.

A click also asks that server, by its parcel number, for the one parcel clicked: the owner's
name, the parcel's street address and the owner's mailing address. They are shown as the
county records them; these are public records the county itself publishes. Where the request
cannot be narrowed to that one parcel, the page does not ask. The page keeps nothing. New
Jersey counties are not asked for owners or addresses at all
(`config/publication_policy.json`). Until November 30, 2026 the map showed an owner's name
only when it plainly read as an organization.

A county draws only while its server still answers at that address and allows other websites
to read it.

Shown inside a frame on another page, the map page leaves out its own heading and totals so
the map is on the first screen; the notes under the map, with the address for removal
requests, stay. In a frame the mouse wheel and a single finger scroll the page around the
map instead of the map: zooming takes Ctrl + wheel or the map's buttons, and on a touch
screen two fingers move it. `?embed=1` or `?embed=0` in the address turns all of this on or
off by hand.

## Removal requests

To have an owner's name or address taken off the map, email alex@alexjschulz.com. A request
is acted on within 72 hours, the shortest deadline in the laws that can apply (the federal
Daniel Anderl Judicial Security and Privacy Act and Maryland's judicial privacy law):

1. Find the county's five-digit FIPS code (its `fips` in `docs/counties.js`).
2. Add the county under `"counties"` in `config/publication_policy.json`:

   ```json
   "counties": {
    "53063": {
     "exclude_fields": ["owner", "owner_norm", "owner_family", "situs_address",
                        "mailing_address", "mail_city", "mail_state", "mail_zip"],
     "reason": "removal request",
     "added": "2026-12-01"
    }
   }
   ```

3. Rebuild the map data with `python tools/make_coverage_map_data.py
   output/counties_status.geojson data/parcels/manifest.json docs/counties.js`. Its last line
   names the counties withheld. It stops, and writes nothing, if a code or field name is wrong.
4. Push, check that a click in that county shows no owner or address, and tell the requester.

The whole county is withheld, never one parcel: a public list of withheld parcels would show
where the people who asked live. Names, parcel numbers and addresses from a request stay out
of this repository, its commits and its issues. Map tiles cannot apply a county rule yet, so
the release gate blocks a tile release while any county rule exists.

## What is in this repository

| Folder | What it holds |
|---|---|
| `src/` | The pipeline: pull a county's parcels, put them in one schema, standardize owners and land use, clean values, build map tiles, back up. Also the live owner lookup (`resolve.py`). |
| `adapters/` | Readers for the common county map-service types. |
| `qa/` | Regression tests and the validation suite. |
| `config/` | The publication policy: which fields may be published, state by state, plus counties withheld after a removal request. |
| `data/parcels/manifest.json` | One entry per county in the store: source address, field mapping, record count, fill rates, and dates. |
| `src/county_methods.csv` | One row per county or county-equivalent (3,230 rows: 3,221 county-equivalents plus 9 alias rows for Connecticut's planning regions): how its owner record can be reached, or why it cannot. |
| `data/landuse_codes/` | Land-use code tables by state. |
| `docs/` | The coverage map, the land-use taxonomy, and the release-safety rules. |
| `tools/` | The script that builds the map's data file: county totals, each county's public source address and the names of its fields. No records. |

## What is not here

- **The parcel records themselves.** This is a code and catalog release. The repository
  holds no parcel record, owner name, or street address. The coverage map reads the fields
  described above live from county servers and keeps none of them. `docs/RELEASE_SAFETY.md`
  describes the checks a data release has to pass first, including source terms and privacy
  review.
- **Per-county research notes and probe evidence.** They are held back until they have been
  reviewed for personal information.
- **Sources known to prohibit redistribution.** They were kept out of the store. The rest
  still need a rights review before any data release.

Some scripts and tests expect files that are not in this release, so the pipeline does not
run end to end from this copy.

## How it was built

AI agents searched every state for public sources in parallel and wrote most of the code.
Every source they found was then checked by hand with a live query before it was trusted,
because the agents both missed sources and oversold others. Each pull is checked against
the source's own record count where the source reports one.

## The pipeline, per county or state

```bash
python src/ingest.py --state WA          # pull full parcel layers
python src/normalize.py --state WA       # one standard schema
python src/owners_std.py --state WA      # standardized owner names
python src/mailing_std.py --state WA     # standardized mailing addresses
python src/landuse_std.py --state WA     # land-use codes and categories
python src/value_clean.py --fips 53069   # remove placeholder values
python qa/validate.py --state WA         # regression suite
python src/build_tiles.py --state WA     # map tiles
```

Every county ends up in the same schema: state, county_fips, county_name, apn, owner,
owner_norm, owner_family, situs_address, mailing_address, mailing_norm, mail_city, mail_state,
mail_zip, assessed_value, land_value, improvement_value, land_use, land_use_code,
land_use_category, land_use_desc, zoning, year_built, building_sqft, sale_price, sale_date,
acreage, source_url, source_vintage, retrieved_at, geometry.

## Limits

- Counts above are from the July 2026 build. `data/parcels/manifest.json` is newer (September
  2026) and counts rows as pulled, before cleanup: its 2,613 entries sum to 144,005,324.
- A source date is recorded for 901 of the 2,613 counties in the store. Those dates run from 2017 to 2026.
- A filled field is not a verified field. Fill rates measure presence, not correctness.
- Puerto Rico's 78 municipios are recorded but are outside the store.

## License

The code is released under the MIT License (see `LICENSE`). County and state source data
remains under each source's own terms.
