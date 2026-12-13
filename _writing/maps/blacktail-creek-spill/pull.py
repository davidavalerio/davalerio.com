"""The Blacktail Creek Spill: pull the published sources into a downloads folder, as received.

    python3 pull.py <downloads folder>

From the USGS: the data release behind the two studies of the spill (Jaeschke and others, 2020,
doi:10.5066/P961J30G: site descriptions and the water and sediment chemistry of February and June 2015, June 2016
and June 2017), the site records of the two stream gauges (06331000, Little Muddy River below Cow Creek, and
06330515, Blacktail Creek near Marmon) and every chloride and specific conductance result on record at them (Water
Quality Portal), and the National Hydrography Dataset staged GeoPackages of subbasins 10110101 and 10110102. From
EPA's response archive for the spill (site 9716): North Dakota's oilfield incident report, which gives the reported
location of the rupture. From the Census Bureau: the TIGER/Line 2025 roads and the 2025 place boundaries of North
Dakota. The elevation is read by fetch_dem.py. Files already there are skipped, one request at a time.
"""
import sys, time, urllib.request
from pathlib import Path

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
SB = 'https://www.sciencebase.gov/catalog/file/get/5ee01a8582ce7e579c7089b2?f=__disk__'
WQP = 'https://www.waterqualitydata.us/data/Result/search?mimeType=csv&siteid=USGS-06331000&siteid=USGS-06330515&characteristicName='
NHD = 'https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/HU8/GPKG/'
FILES = [
    (SB + 'f0%2Fc2%2Fae%2Ff0c2ae38e8d5c0260837168ec54e38d534946c0f', 'Blacktail Creek CSV files.zip'),
    (SB + '8e%2Fb4%2F9c%2F8eb49c32267b9fc81c72492bf140214524f7389d', 'Metadata for Geochem data Blacktail Creek.xml'),
    ('https://waterservices.usgs.gov/nwis/site/?format=rdb&sites=06331000,06330515&siteOutput=expanded', 'gauges.rdb'),
    (WQP + 'Chloride', 'gauge-chloride.csv'),
    (WQP + 'Specific%20conductance', 'gauge-conductance.csv'),
    ('https://response.epa.gov/sites/9716/files/rptOilFieldSpillSummary1_OilGas.pdf', 'nd-incident-20150107160242.pdf'),
    (NHD + 'NHD_H_10110101_HU8_GPKG.zip', None), (NHD + 'NHD_H_10110102_HU8_GPKG.zip', None),
    ('https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS/tl_2025_38_prisecroads.zip', None),
    ('https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_38_place_500k.zip', None),
]

for url, name in FILES:
    dest = OUT / (name or url.rsplit('/', 1)[1])
    if dest.exists():
        continue
    tmp = dest.with_suffix(dest.suffix + '.part')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, 'wb') as f:
        f.write(r.read())
    tmp.rename(dest)
    print(dest.name, round(dest.stat().st_size / 1e6, 2), 'MB', flush=True)
    time.sleep(5)
