"""Unchanged ATL24 GeoParquet decoding, used only by the isolated reader."""
from pathlib import Path
import json
import numpy as np
from .atl_heights import REFERENCE, finite
from .atl_times import from_dataframe
from .providers import file_hash, json_atomic

def frames(path, batch_size: int = 65536):
    import geopandas as gpd
    import pyarrow.parquet as pq
    import shapely

    file = pq.ParquetFile(path)
    try:
        metadata = file.schema_arrow.metadata or {}
        geo = json.loads(metadata[b"geo"]) if b"geo" in metadata else None
        for batch in file.iter_batches(batch_size=batch_size):
            frame = batch.to_pandas()
            if geo:
                primary = geo.get("primary_column", "geometry")
                spec = geo["columns"][primary]
                if spec.get("encoding") != "WKB":
                    raise ValueError("Unsupported ATL24 geometry encoding")
                crs = spec.get("crs", "OGC:CRS84")
                if crs is None:
                    raise ValueError("ATL24 GeoParquet declares unknown CRS")
                if primary not in frame:
                    raise ValueError("ATL24 geometry column missing")
                geometry = shapely.from_wkb(frame.pop(primary).to_numpy())
                frame = gpd.GeoDataFrame(frame, geometry=geometry, crs=crs)
            yield frame
    finally:
        file.close()


def save_points(path, area, start, end, threshold, request, output, log, cancelled=lambda: False):
    import pyarrow.parquet as pq
    from pyproj import Transformer

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    target = output / "atl24_points.csv"
    temporary = output / "atl24_points.csv.part"
    header = None
    count = 0
    received = 0
    source_crs = None
    height_field = None
    time_field = None
    metadata = {k: [] for k in ("longitude", "latitude", "confidence", "heights", "timestamps_utc")}
    with pq.ParquetFile(path) as file:
        total = file.metadata.num_rows

    for _number, points in enumerate(frames(path), 1):
        if cancelled():
            raise InterruptedError("ATL24 local import cancelled; source file retained")
        received += len(points)
        if "confidence" not in points:
            raise ValueError("ATL24 response lacks confidence; cannot verify selected threshold")
        confidence = np.asarray(points["confidence"], dtype=float)
        points = points.loc[np.isfinite(confidence) & (confidence >= threshold) & (confidence <= 1)].copy()
        if not len(points):
            continue
        if getattr(points, "geometry", None) is not None:
            source = points.crs
            if source is None:
                raise ValueError("Service geometry has no CRS; will not guess")
            geographic = points.to_crs(4326)
            lon = geographic.geometry.x.to_numpy()
            lat = geographic.geometry.y.to_numpy()
            projected = points.to_crs(area.epsg)
            points["utm_easting"] = projected.geometry.x
            points["utm_northing"] = projected.geometry.y
        elif {"lon_ph", "lat_ph"} <= set(points.columns):
            lon = np.asarray(points["lon_ph"])
            lat = np.asarray(points["lat_ph"])
            source = "EPSG:7912 (service documented coordinates)"
            points["utm_easting"], points["utm_northing"] = Transformer.from_crs(7912, area.epsg, always_xy=True).transform(lon, lat)
        elif {"longitude", "latitude"} <= set(points.columns):
            lon = np.asarray(points["longitude"])
            lat = np.asarray(points["latitude"])
            source = "EPSG:7912 (service documented coordinates)"
            points["utm_easting"], points["utm_northing"] = Transformer.from_crs(7912, area.epsg, always_xy=True).transform(lon, lat)
        else:
            raise ValueError("ATL24 response lacks supported coordinates")

        if not np.isfinite(lon).all() or not np.isfinite(lat).all():
            raise ValueError("ATL24 returned nonfinite coordinates")
        if source_crs is not None and source_crs != str(source):
            raise ValueError("ATL24 source CRS changes between record batches")
        source_crs = str(source)
        points["longitude"] = lon
        points["latitude"] = lat
        timestamps, current_time = from_dataframe(points)
        field = next((name for name in ("ortho_h", "h_ortho") if name in points.columns), None)
        if count and (field != height_field or current_time != time_field):
            raise ValueError("ATL24 schema changes between batches")
        height_field = field
        time_field = current_time
        table = points.drop(columns=["geometry"], errors="ignore")
        if header is None:
            header = list(table.columns)
        if list(table.columns) != header:
            raise ValueError("ATL24 CSV columns change between batches")
        table.to_csv(temporary, mode="a" if count else "w", header=not count, index=True)
        metadata["longitude"].extend(lon.tolist())
        metadata["latitude"].extend(lat.tolist())
        metadata["confidence"].extend(points["confidence"].tolist())
        metadata["heights"].extend([finite(v) for v in points[field]] if field else [None] * len(points))
        metadata["timestamps_utc"].extend(timestamps)
        count += len(points)
        log(f"ATL24 file import: {received:,}/{total:,} source rows · {count:,} retained at confidence ≥ {threshold:.2f}")

    if cancelled():
        raise InterruptedError("ATL24 local import cancelled before publication")
    if received != total:
        raise ValueError("ATL24 Parquet row count differs from decoded rows")
    if not count:
        json_atomic(
            output / "empty-result.json",
            dict(status="verified_empty_after_read", source_path=str(path), source_sha256=file_hash(path), received_count=received, threshold=threshold),
        )
        log("Validated annual file contains no bathymetry points meeting the selected confidence.")
        return None

    temporary.replace(target)
    try:
        client_ver = __import__("sliderule").__version__
    except Exception:
        client_ver = "unknown"
    json_atomic(
        output / "atl24_provenance.json",
        dict(
            endpoint="atl24x",
            source_crs=source_crs,
            client_version=client_ver,
            served_granule_version="Unknown; inspect source metadata",
            project_crs=f"EPSG:{area.epsg}",
            vertical_conversion=False,
            received_count=received,
            count=count,
            spatial_request="polygon_exterior_only",
            interior_rings_omitted=len(area.wgs84["coordinates"]) - 1,
            local_spatial_filter=False,
            start=start,
            end=end,
            confidence_threshold=threshold,
            request=request,
            time_field=time_field,
            time_reference="UTC",
            dated_count=sum(t is not None for t in metadata["timestamps_utc"]),
            transport="annual-geoparquet-ams-ccw-v4",
            request_polygon_winding="counter_clockwise",
            source_parquet=str(path),
            source_sha256=file_hash(path),
            batch_size=65536,
        ),
    )
    log(f"Saved {count:,} ATL24 bathymetry points: {target}")
    return dict(
        path=str(target),
        count=count,
        request_threshold=float(threshold),
        height_field=height_field,
        height_reference=REFERENCE if height_field else "Height unavailable",
        start=start,
        end=end,
        time_field=time_field,
        time_reference="UTC",
        **metadata,
    )
