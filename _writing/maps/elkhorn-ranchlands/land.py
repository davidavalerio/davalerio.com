"""Forest Service records used by both preparation and offline quality replay."""
import csv
import geopandas as gpd
import pandas as pd
import shapely

CRS = 'EPSG:26913'
ACRE = 4046.8564224
EDW = 'https://apps.fs.usda.gov/arcx/rest/services/EDW/'


def purchases(fs):
    so = fs('surface_ownership')
    acq = so[so.statusmethod.eq('Purchase') & so.actioncalyear.isin([2006, 2007]) & so.localcaseid.isin(['DPGPUR0001', 'DPGPUR0002'])].copy()
    assert len(acq) == 2, len(acq)
    acq['phase'] = acq.localcaseid.map({'DPGPUR0001': 'Phase I', 'DPGPUR0002': 'Phase II'})
    acq = acq.sort_values('phase')
    RANCH = acq.union_all()
    phases = gpd.GeoDataFrame({'phase': acq.phase.values, 'year': acq.actioncalyear.astype(int).values, 'case_id': acq.localcaseid.values,
                               'record_acres': acq.recordedacres.values, 'gis_acres': acq.gis_acres.round(1).values,
                               'label': [f'{p}, {int(y)}' for p, y in zip(acq.phase, acq.actioncalyear)]}, geometry=acq.geometry.values, crs=CRS)


    # its tracts: each separate piece of ground, numbered largest first within its phase
    rows = []
    for r in phases.itertuples():
        for part in sorted(shapely.get_parts(r.geometry), key=lambda p: (-p.area,)):
            rows.append({'phase': r.phase, 'year': r.year, 'case_id': r.case_id, 'geometry': part})
    tracts = gpd.GeoDataFrame(rows, crs=CRS)
    tracts['tract'] = range(1, len(tracts) + 1)
    tracts['gis_acres'] = (tracts.area / ACRE).round(1)
    return phases, tracts, RANCH


def rights_below(fs, RANCH):
    mr = fs('mineral_rights')
    mr['geometry'] = mr.geometry.intersection(RANCH)
    mr = mr[mr.area > 100].copy()
    def mclass(r):
        if r.claimanttype == 'US':
            return 'united_states', 'Minerals held by the United States'
        if 'EXCEPT' in str(r.minerals):
            return 'reserved_less_coal', 'Reserved in the acquisition deed: all minerals except an unstated share of coal'
        return 'reserved_all', 'Reserved in the acquisition deed: all minerals'
    mr[['kind', 'status']] = [mclass(r) for r in mr.itertuples()]
    mr['record'] = [f'{m} ({s}, {int(y)})' for m, s, y in zip(mr.minerals, mr.statusmethod, mr.actioncalyear)]
    minerals = gpd.GeoDataFrame({'kind': mr.kind.values, 'status': mr.status.values, 'record': mr.record.values, 'case_id': mr.localcaseid.values,
                                 'record_acres': mr.official_acres.values, 'year': mr.actioncalyear.astype(int).values,
                                 'source': f'{EDW}EDW_MineralRights_01/MapServer/0'}, geometry=mr.geometry.values, crs=CRS)
    gap = [g for g in shapely.get_parts(RANCH.difference(minerals.union_all())) if g.area > 5 * ACRE]          # the slivers where two outlines do not quite meet are far smaller
    if gap:
        minerals = pd.concat([minerals, gpd.GeoDataFrame({'kind': 'no_record', 'status': 'No mineral record in the Forest Service layer', 'record': '', 'case_id': '', 'record_acres': [round(g.area / ACRE) for g in gap],
                                                          'year': 0, 'source': f'{EDW}EDW_MineralRights_01/MapServer/0'}, geometry=gap, crs=CRS)], ignore_index=True)
    minerals['acres_text'] = [f'{a:,.2f} acres of record' if k != 'no_record' else f'{g.area / ACRE:,.1f} acres by GIS' for a, k, g in zip(minerals.record_acres, minerals.kind, minerals.geometry)]
    minerals['case_text'] = [f'Forest Service land status case {c}' if c else '' for c in minerals.case_id]
    return minerals


def mineral_text(geom, minerals):
    """What the mineral rights layer states under a tract: each record's part of it, measured by GIS, with its case."""
    out = []
    words = {'reserved_all': 'all minerals reserved in the acquisition deed', 'reserved_less_coal': 'all minerals except an unstated share of coal reserved in the acquisition deed',
             'united_states': 'minerals held by the United States (donated 1937)', 'no_record': 'no mineral record in the layer'}
    for r in minerals.itertuples():
        ac = r.geometry.intersection(geom).area / ACRE
        if ac >= 1:
            out.append(f'{ac:,.1f} ac by GIS: {words[r.kind]}' + (f' (case {r.case_id})' if r.case_id else ''))
    return '; '.join(out)


def schedule(OUT, tracts, phases):
    with open(OUT / 'Tract Schedule.csv', 'w', newline='', encoding='utf-8') as f:
        wr = csv.writer(f)
        wr.writerow(['Tract', 'Phase', 'Year', 'Legal Description (sections)', 'GIS Acres', 'Surface Owner', 'Minerals of Record', 'Encumbrances of Record', 'Source Record'])
        for r in tracts.itertuples():
            wr.writerow([r.tract, r.phase, r.year, r.legal, f'{r.gis_acres:.1f}', r.surface, r.minerals, r.burdens, r.record])
        for r in phases.itertuples():
            wr.writerow(['', r.phase + ' total', r.year, '', f'{tracts[tracts.phase == r.phase].gis_acres.sum():.1f}', f'Record acres {r.record_acres:,.2f}', '', '', f'Forest Service land status case {r.case_id}'])
        wr.writerow(['', 'Both purchases', '', '', f'{tracts.gis_acres.sum():.1f}', f'Record acres {phases.record_acres.sum():,.2f}', '', '', ''])
