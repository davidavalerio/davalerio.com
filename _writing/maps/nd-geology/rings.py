"""Separate self-touching rings without changing any mapped contact or unit."""
import math

import shapely


def separate_rings(frame):
    repaired = frame.copy()
    for index, row in frame.loc[~frame.geometry.is_valid].iterrows():
        before = row.geometry
        reason = shapely.is_valid_reason(before) or "missing"
        if reason.startswith("Ring Self-intersection"):
            after = shapely.make_valid(before, method="linework")
            if (after.geom_type == before.geom_type and after.is_valid and not after.is_empty
                    and after.boundary.equals(before.boundary)
                    and math.isclose(after.area, before.area, rel_tol=1e-12, abs_tol=1e-6)):
                repaired.at[index, frame.geometry.name] = after
                continue
        raise ValueError(f"Surface geology {row['OBJECTID']}: {reason}; review source boundaries")
    return repaired
