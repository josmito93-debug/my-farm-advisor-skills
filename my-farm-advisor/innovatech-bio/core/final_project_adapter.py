"""Read-only adapter for Final Project (grower-intelligence-dashboard) packages.

Reads only the tracked portable data packages under
``my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/<grower>/``.
Never imports or modifies ``grower-intelligence-dashboard`` source code.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_FP_OUTPUT_ROOT = (
    Path(__file__).resolve().parents[2]
    / "eda"
    / "grower-intelligence-dashboard"
    / "examples"
    / "output"
)


def _normalize_id(value: Any) -> str:
    return str(value).strip().lower().replace("_", "-")


@dataclass
class FinalProjectBundle:
    slugs: tuple[str, ...]
    field_metrics: pd.DataFrame
    weather_seasonal: pd.DataFrame
    crop_history: pd.DataFrame
    ndvi_scenes: pd.DataFrame
    kpis: dict[str, Any]
    coverage: dict[str, Any]
    ndvi_year_metrics: pd.DataFrame = field(default_factory=pd.DataFrame)
    sources: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _read_csv_if_exists(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def load_final_project(
    slugs: str | tuple[str, ...] | list[str],
    output_root: str | Path | None = None,
) -> FinalProjectBundle:
    """Load one or more grower packages from the Final Project output directory."""
    if isinstance(slugs, str):
        slug_tuple = (slugs,)
    else:
        slug_tuple = tuple(slugs)
    if not slug_tuple:
        raise ValueError("At least one grower slug is required.")

    root = Path(output_root) if output_root is not None else DEFAULT_FP_OUTPUT_ROOT
    if not root.is_dir():
        raise FileNotFoundError(f"Final Project output directory not found: {root}")

    fm_frames: list[pd.DataFrame] = []
    ws_frames: list[pd.DataFrame] = []
    ch_frames: list[pd.DataFrame] = []
    ndvi_frames: list[pd.DataFrame] = []
    ndvi_yr_frames: list[pd.DataFrame] = []
    kpis_by_slug: dict[str, Any] = {}
    cov_by_slug: dict[str, Any] = {}
    sources: list[str] = []
    warnings: list[str] = []

    for slug in slug_tuple:
        gdir = root / slug
        if not gdir.is_dir():
            raise FileNotFoundError(f"Final Project package missing for grower '{slug}': {gdir}")
        fm_path = gdir / "field_metrics.csv"
        if not fm_path.exists():
            raise FileNotFoundError(f"Final Project field_metrics.csv missing for '{slug}': {fm_path}")

        fm = pd.read_csv(fm_path)
        id_col = "field_key" if "field_key" in fm.columns else "field_id"
        fm["unit_id"] = fm[id_col].map(_normalize_id)
        if "grower_slug" not in fm.columns:
            fm["grower_slug"] = slug
        fm_frames.append(fm)

        ws = _read_csv_if_exists(gdir / "weather_seasonal.csv")
        if not ws.empty:
            ws_id = "field_key" if "field_key" in ws.columns else "field_id"
            ws["unit_id"] = ws[ws_id].map(_normalize_id)
            ws["grower_slug"] = slug
            ws_frames.append(ws)

        ch = _read_csv_if_exists(gdir / "crop_history.csv")
        if not ch.empty:
            ch_id = "field_key" if "field_key" in ch.columns else "field_id"
            ch["unit_id"] = ch[ch_id].map(_normalize_id)
            ch["grower_slug"] = slug
            ch_frames.append(ch)

        ns = _read_csv_if_exists(gdir / "ndvi_scenes.csv")
        if not ns.empty:
            ns_id = "field_key" if "field_key" in ns.columns else "field_id"
            ns["unit_id"] = ns[ns_id].map(_normalize_id)
            ns["grower_slug"] = slug
            ndvi_frames.append(ns)

        ny = _read_csv_if_exists(gdir / "ndvi_year_metrics.csv")
        if not ny.empty:
            ny_id = "field_key" if "field_key" in ny.columns else "field_id"
            ny["unit_id"] = ny[ny_id].map(_normalize_id)
            ny["grower_slug"] = slug
            ndvi_yr_frames.append(ny)

        kpi_json = _read_json_if_exists(gdir / "kpi_summary.json")
        if kpi_json:
            kpis_by_slug[slug] = kpi_json.get("kpis", {})
            cov_by_slug[slug] = kpi_json.get("coverage", {})
            warnings.extend(kpi_json.get("warnings", []))
        sources.append(str(gdir))

    field_metrics = pd.concat(fm_frames, ignore_index=True).drop_duplicates(subset=["unit_id"], keep="first")
    weather_seasonal = pd.concat(ws_frames, ignore_index=True) if ws_frames else pd.DataFrame()
    crop_history = pd.concat(ch_frames, ignore_index=True) if ch_frames else pd.DataFrame()
    ndvi_scenes = pd.concat(ndvi_frames, ignore_index=True) if ndvi_frames else pd.DataFrame()
    ndvi_year_metrics = pd.concat(ndvi_yr_frames, ignore_index=True) if ndvi_yr_frames else pd.DataFrame()

    return FinalProjectBundle(
        slugs=slug_tuple,
        field_metrics=field_metrics.reset_index(drop=True),
        weather_seasonal=weather_seasonal.reset_index(drop=True),
        crop_history=crop_history.reset_index(drop=True),
        ndvi_scenes=ndvi_scenes.reset_index(drop=True),
        ndvi_year_metrics=ndvi_year_metrics.reset_index(drop=True),
        kpis=kpis_by_slug,
        coverage=cov_by_slug,
        sources=sources,
        warnings=list(dict.fromkeys(warnings)),
    )


def check_freshness(runtime_ids: set[str], fp_bundle: FinalProjectBundle | None) -> list[str]:
    """Compare runtime field IDs against Final Project field IDs and return any mismatch warnings."""
    if fp_bundle is None or fp_bundle.field_metrics.empty:
        return []
    fp_ids = set(fp_bundle.field_metrics["unit_id"].astype(str))
    missing_in_fp = sorted(runtime_ids - fp_ids)
    missing_in_runtime = sorted(fp_ids - runtime_ids)
    notes: list[str] = []
    if missing_in_fp:
        notes.append(f"Runtime fields absent from Final Project snapshot: {', '.join(missing_in_fp[:5])}")
    if missing_in_runtime:
        notes.append(f"Final Project fields absent from Runtime: {', '.join(missing_in_runtime[:5])}")
    return notes
