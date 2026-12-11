"""K-means management zones and Variable-Rate Application (VRT) exports.

Supports k = 3..5 zones from a standardized multi-layer feature stack
(NDVI, NDRE, GNDVI, CHM, TWI), polygonization in local UTM, reprojection to
EPSG:4326 for storage/web maps, and export as GeoPackage, ESRI Shapefile, and
ISO 11783-10 (ISO-XML) TaskData.
"""

from __future__ import annotations

import csv
import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio.features
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import crs_governance as crs_gov


SQM_PER_HECTARE = 10_000.0
SHAPEFILE_FIELD_MAP = {
    "zone_id": "zone_id",
    "zone_name": "zone_name",
    "rate_l_ha": "rate_l_ha",
    "product": "product",
    "area_ha": "area_ha",
    "vigor_idx": "vigor_idx",
}


@dataclass
class VrtPrescription:
    zones_gdf: gpd.GeoDataFrame
    zones_gdf_utm: gpd.GeoDataFrame
    cluster_raster: np.ndarray
    metrics: dict[str, Any]
    export_paths: dict[str, Path] = field(default_factory=dict)

    @property
    def total_area_ha(self) -> float:
        return round(float(self.zones_gdf_utm["area_ha"].sum()), 3)


def _standardize(matrix: np.ndarray) -> np.ndarray:
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0)
    std[std < 1e-9] = 1.0
    return (matrix - mean) / std


def build_vrt_prescription(
    stack: Any,
    topography: Any,
    k: int = 3,
    product: str = "InnovaTech Bio Soil & Foliar Consortium",
    min_rate_l_ha: float = 10.0,
    max_rate_l_ha: float = 25.0,
    output_dir: str | Path | None = None,
    export_formats: tuple[str, ...] = ("gpkg", "shp", "isoxml", "csv"),
    random_state: int = 42,
) -> VrtPrescription:
    """Cluster sub-field management zones and export VRT prescriptions.

    Lowest-vigor zones receive the highest biological application rate.
    """
    if k not in (3, 4, 5):
        raise ValueError(f"k must be 3, 4, or 5 (got {k}).")
    if min_rate_l_ha > max_rate_l_ha:
        raise ValueError("min_rate_l_ha must be <= max_rate_l_ha.")

    from sklearn.cluster import KMeans

    mask = np.asarray(stack.mask, dtype=bool)
    if mask.sum() < k:
        raise ValueError("Not enough valid field pixels for the requested zone count.")

    layers: list[np.ndarray] = []
    layer_names: list[str] = []
    for name in ("ndvi", "ndre", "gndvi"):
        if name in stack.arrays:
            layers.append(np.asarray(stack.arrays[name], dtype=float))
            layer_names.append(name)
    layers.append(np.asarray(topography.chm, dtype=float))
    layer_names.append("chm")
    layers.append(np.asarray(topography.twi, dtype=float))
    layer_names.append("twi")

    stack_matrix = np.stack([layer[mask] for layer in layers], axis=1)
    valid = np.isfinite(stack_matrix).all(axis=1)
    features = _standardize(stack_matrix[valid])

    model = KMeans(n_clusters=int(k), random_state=random_state, n_init=10)
    labels_valid = model.fit_predict(features)

    rows, cols = mask.shape
    cluster_raster = np.full((rows, cols), -1, dtype=np.int32)
    masked_indices = np.flatnonzero(mask.ravel())
    valid_indices = masked_indices[valid]
    flat = cluster_raster.ravel()
    flat[valid_indices] = labels_valid
    cluster_raster = flat.reshape(rows, cols)

    cell_area_m2 = abs(float(stack.resolution_m[0]) * float(stack.resolution_m[1]))
    pixel_area_ha = cell_area_m2 / SQM_PER_HECTARE

    # Per-cluster statistics from the stack
    cluster_stats: list[dict[str, Any]] = []
    for cluster_id in range(int(k)):
        cluster_mask = (cluster_raster == cluster_id) & mask
        count = int(cluster_mask.sum())
        if count == 0:
            continue
        stats: dict[str, Any] = {"cluster": cluster_id, "pixels": count, "area_ha": count * pixel_area_ha}
        for idx, name in enumerate(layer_names):
            values = layers[idx][cluster_mask]
            stats[f"mean_{name}"] = float(np.nanmean(values)) if values.size else 0.0
        cluster_stats.append(stats)

    chm_values = [s["mean_chm"] for s in cluster_stats]
    chm_min, chm_max = min(chm_values), max(chm_values)
    for s in cluster_stats:
        chm_norm = (s["mean_chm"] - chm_min) / (chm_max - chm_min) if chm_max > chm_min else 0.5
        # Vigor index: 0-1, blends canopy greenness (NDVI) and canopy height
        s["vigor_index"] = round(0.65 * s["mean_ndvi"] + 0.35 * chm_norm, 4)

    ordered = sorted(cluster_stats, key=lambda s: s["vigor_index"])
    for rank, s in enumerate(ordered):
        frac = rank / max(len(ordered) - 1, 1)
        s["rate_l_ha"] = round(max_rate_l_ha - frac * (max_rate_l_ha - min_rate_l_ha), 1)
        s["zone_name"] = (
            "High Stress / High Bio Rate"
            if rank == 0 and len(ordered) > 1
            else "Optimal Vigor / Maintenance Rate"
            if rank == len(ordered) - 1
            else "Moderate Vigor / Balanced Rate"
        )

    stats_by_cluster = {s["cluster"]: s for s in cluster_stats}

    # Polygonize the cluster raster and dissolve per zone
    zone_polygons: dict[int, list[Any]] = {cid: [] for cid in stats_by_cluster}
    shapes_iter = rasterio.features.shapes(
        cluster_raster.astype("int32"), mask=(cluster_raster >= 0), transform=stack.transform
    )
    for geom, value in shapes_iter:
        cluster_id = int(value)
        if cluster_id in zone_polygons:
            zone_polygons[cluster_id].append(shape(geom))

    records: list[dict[str, Any]] = []
    geometries: list[Any] = []
    for idx, s in enumerate(ordered, start=1):
        polys = zone_polygons.get(s["cluster"], [])
        if not polys:
            continue
        geom = unary_union(polys)
        if geom.is_empty:
            continue
        area_ha = round(float(geom.area) / SQM_PER_HECTARE, 3)
        records.append(
            {
                "zone_id": f"Z{idx}",
                "zone_name": s["zone_name"],
                "rate_l_ha": float(s["rate_l_ha"]),
                "product": product,
                "area_ha": area_ha,
                "vigor_idx": float(s["vigor_index"]),
                "mean_ndvi": round(float(s.get("mean_ndvi", 0.0)), 3),
                "mean_ndre": round(float(s.get("mean_ndre", 0.0)), 3),
                "mean_chm_m": round(float(s.get("mean_chm", 0.0)), 2),
                "mean_twi": round(float(s.get("mean_twi", 0.0)), 2),
            }
        )
        geometries.append(geom)

    zones_utm = gpd.GeoDataFrame(records, geometry=geometries, crs=stack.crs)
    zones_4326 = crs_gov.to_storage(zones_utm)

    # Shapefile-safe columns (<= 10 characters)
    zones_shp = zones_utm.rename(columns=SHAPEFILE_FIELD_MAP)[list(SHAPEFILE_FIELD_MAP.values()) + ["geometry"]]
    zones_shp = gpd.GeoDataFrame(zones_shp, geometry="geometry", crs=zones_utm.crs)

    metrics = {
        "k": int(k),
        "product": product,
        "min_rate_l_ha": float(min_rate_l_ha),
        "max_rate_l_ha": float(max_rate_l_ha),
        "total_area_ha": round(float(zones_utm["area_ha"].sum()), 3),
        "mean_field_vigor_index": round(float(np.mean([s["vigor_index"] for s in ordered])), 4),
        "zone_count": len(records),
        "feature_layers": layer_names,
    }

    prescription = VrtPrescription(
        zones_gdf=zones_4326,
        zones_gdf_utm=zones_utm,
        cluster_raster=cluster_raster,
        metrics=metrics,
    )

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        paths = export_vrt_prescription(prescription, out, formats=export_formats)
        prescription.export_paths = paths

    return prescription


def export_vrt_prescription(
    prescription: VrtPrescription,
    output_dir: str | Path,
    formats: tuple[str, ...] = ("gpkg", "shp", "isoxml", "csv"),
) -> dict[str, Path]:
    """Export a VRT prescription to GeoPackage, Shapefile, ISO-XML, and summary CSV."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    zones_utm = prescription.zones_gdf_utm
    zones_shp = zones_utm.rename(columns=SHAPEFILE_FIELD_MAP)[list(SHAPEFILE_FIELD_MAP.values()) + ["geometry"]]

    if "gpkg" in formats:
        gpkg_path = out / "vrt_prescription.gpkg"
        if gpkg_path.exists():
            gpkg_path.unlink()
        gpd.GeoDataFrame(prescription.zones_gdf, geometry="geometry", crs="EPSG:4326").to_file(
            gpkg_path, driver="GPKG", layer="vrt_zones"
        )
        paths["gpkg"] = gpkg_path

    if "shp" in formats:
        shp_path = out / "vrt_prescription.shp"
        for suffix in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            stale = out / f"vrt_prescription{suffix}"
            if stale.exists():
                stale.unlink()
        gpd.GeoDataFrame(zones_shp, geometry="geometry", crs=zones_utm.crs).to_file(
            shp_path, driver="ESRI Shapefile"
        )
        paths["shp"] = shp_path

    if "isoxml" in formats:
        xml_path = out / "TASKDATA.XML"
        xml_path.write_text(build_iso_xml(prescription), encoding="utf-8")
        paths["isoxml"] = xml_path

    if "csv" in formats:
        csv_path = out / "vrt_zones_summary.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                ["zone_id", "zone_name", "area_ha", "rate_l_ha", "product", "vigor_idx", "mean_ndvi", "mean_ndre", "mean_chm_m", "mean_twi"]
            )
            for _, row in prescription.zones_gdf.iterrows():
                writer.writerow(
                    [
                        row["zone_id"],
                        row["zone_name"],
                        row["area_ha"],
                        row["rate_l_ha"],
                        row["product"],
                        row["vigor_idx"],
                        row["mean_ndvi"],
                        row["mean_ndre"],
                        row["mean_chm_m"],
                        row["mean_twi"],
                    ]
                )
        paths["csv"] = csv_path

    metadata_path = out / "vrt_prescription.json"
    metadata_path.write_text(json.dumps(prescription.metrics, indent=2) + "\n", encoding="utf-8")
    paths["metadata"] = metadata_path

    return paths


def build_iso_xml(prescription: VrtPrescription) -> str:
    """Build a lightweight ISO 11783-10 (ISO-XML) TaskData skeleton carrying zone rates.

    Geometry is exchanged through the companion GeoPackage and Shapefile because
    full ISO-XML polygon encoding uses a separate binary polygon format.
    """
    root = ET.Element(
        "ISO11783_TaskData",
        {
            "VersionMajor": "4",
            "VersionMinor": "3",
            "ManagementSoftwareManufacturer": "InnovaTech Bio",
            "ManagementSoftwareVersion": "1.0",
            "TaskControllerManufacturer": "InnovaTech Bio",
            "TaskControllerVersion": "1.0",
            "DataTransferLanguage": "en",
        },
    )
    task = ET.SubElement(
        root,
        "TSK",
        {"A": "TSK1", "B": "InnovaTech Bio VRT Prescription", "C": "1"},
    )
    ET.SubElement(
        task,
        "PZN",
        {
            "A": "PZN1",
            "B": prescription.metrics.get("product", "InnovaTech Bio"),
            "C": "L/ha",
        },
    )
    for idx, (_, zone) in enumerate(prescription.zones_gdf.iterrows(), start=1):
        ET.SubElement(
            task,
            "PDV",
            {
                "A": f"PDV{idx}",
                "B": str(zone["zone_id"]),
                "C": f"{float(zone['rate_l_ha']):.1f}",
                "D": "L/ha",
                "E": str(zone["product"]),
            },
        )
    ET.SubElement(
        task,
        "PDT",
        {
            "A": "external_geometry",
            "B": "vrt_prescription.gpkg#vrt_zones",
            "C": "vrt_prescription.shp",
        },
    )

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    return ET.tostring(root, encoding="unicode") + "\n"
