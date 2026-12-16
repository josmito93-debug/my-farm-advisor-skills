# InnovaTech Bio Digital Intelligence Suite

Modular precision-agriculture extension for **InnovaTech Bio**
(`https://www.innovatechbio.com`) serving growers and livestock producers who
apply microbial biofertilizers and biological soil/seed inoculants.

The suite ships with lightweight deterministic fixtures, so it runs end to end
without runtime data, and reads grower-specific runtime folders with the same
filenames when available.

## Four operational pillars

| Pillar | Workflow | Core outputs |
| --- | --- | --- |
| **1. Biofertilizer Trial & ROI** | [`bio-input-intelligence/`](bio-input-intelligence/GUIDE.md) | Treated vs. Control `NDVI`/`NDRE`/`EVI` AUC, synthetic NPK offset %, yield stability, net margin (`USD/ha`) |
| **2. Livestock & Pasture** | [`pasture-livestock-monitor/`](pasture-livestock-monitor/GUIDE.md) | Forage dry matter (`kg DM/ha`), post-grazing recovery, `UGG/ha` carrying capacity, THI heat-stress forecast, 0–100 Thermal Comfort Score, and heat-refuge rotation |
| **3. Tree & Orchard Alerts** | [`tree-orchard-alerts/`](tree-orchard-alerts/GUIDE.md) | Z-score and sudden-dip detection, georeferenced `LOW` / `WATCH` / `CRITICAL` pins |
| **4. Drone & VRT** | [`drone-analytics-pipeline/`](drone-analytics-pipeline/GUIDE.md) | `CHM = DSM − DTM`, stands/gaps, `TWI`, K-means zones (`k=3..5`), GPKG/SHP/ISO-XML |

## Shared governance

- [`core/crs_governance.py`](core/crs_governance.py) — `EPSG:4326` storage and
  automatic local UTM projection for metric area, distance, volume, and terrain.
- [`core/quality_gates.py`](core/quality_gates.py) — `>=95%` cloud-free optical
  scene gate, rejection ledger, and `[COMPLETE]` / `[PARTIAL]` / `[UNAVAILABLE]`
  coverage badges.
- [`core/fixture_factory.py`](core/fixture_factory.py) — committed fixtures and
  temporary synthetic drone GeoTIFFs.
- [`core/runtime_adapter.py`](core/runtime_adapter.py) — read-only real grower
  data adapter for boundaries, NDVI, weather, soil, and DEM.
- [`core/final_project_adapter.py`](core/final_project_adapter.py) &
  [`core/final_project_charts.py`](core/final_project_charts.py) — read-only
  Final Project (`grower-intelligence-dashboard`) snapshot loader and
  coverage-honest season storyline figure builders.
- [`core/geometry_composer.py`](core/geometry_composer.py) — per-feature UTM
  polygon validation, clipping, scouting buffers, and `geometry_kind` /
  `has_coverage` tagging.
- [`core/data_inspector.py`](core/data_inspector.py) — unified master field
  table, column-coverage audit, GeoJSON/JSON exports, and bilingual Markdown
  executive report.
- [`core/map_helpers.py`](core/map_helpers.py) — auto-fit map framing, Esri
  World Imagery tiles, `EPSG:4326` raster overlays, and Plotly map builders.
- [`core/i18n.py`](core/i18n.py) — English / Spanish UI string catalog and
  localized coverage-badge formatting.

Details:

- [`references/data-contracts.md`](references/data-contracts.md)
- [`references/agronomic-formulas.md`](references/agronomic-formulas.md)
- [`references/crs-and-quality-gates.md`](references/crs-and-quality-gates.md)

## Install

The runtime virtual environment already provides pandas, numpy, geopandas,
rasterio, scipy, and pyogrio. Add the dashboard extras:

```bash
export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
"${PY}" -m pip install -r \
  my-farm-advisor/innovatech-bio/requirements.txt
```

`requirements.txt` adds `streamlit>=1.68,<2`, `plotly>=7.2,<8`, and
`scikit-learn>=1.5,<2`.

## Run the dashboard

```bash
"${PY}" -m streamlit run \
  my-farm-advisor/innovatech-bio/app/innovatech_app.py \
  --server.headless true --server.port 8501 --server.address 0.0.0.0
```

Open `http://localhost:8501` locally, or forward port `8501` from the Coder
dashboard / VS Code **Ports** panel. Tabs: **Overview**, **Season Storylines**,
**Bio-Input ROI** (with **Bio-Spray Window**), **Pasture & Livestock**,
**Orchard Alerts**, **Drone & VRT** (with `CV%` Variability Gate and
**Bio-Consortium Recommender**), and **Suite Report**.

The header toggle switches between **Sample Fixtures** and **Runtime Data**
(a folder with the same filenames); a compact coverage/quality caption sits
under the title on every screen. A **Language / Idioma** toggle at the top
switches the entire UI (tabs, metrics, callouts, map/expander titles, captions,
downloads, and the Markdown report) between **English** and **Español** without
changing data values, CSV column names, or coverage-gate logic. Spanish badge
translations live in `core/i18n.py` while `CoverageBadge.format_badge()` stays
the canonical English contract string.

### Native Streamlit layout (5-second hierarchy)

The dashboard deliberately uses only native Streamlit components — `st.metric`,
`st.info` / `st.warning` / `st.error`, `st.plotly_chart`, `st.dataframe`,
`st.segmented_control`, and `st.expander` — with no custom CSS, HTML cards, or
theme overrides. Every tab follows the same order:

1. Title, language toggle, data-source toggle, and one-line coverage/quality caption.
2. Four KPI metrics with plain-language labels, units, and deltas.
3. **Today's field decision** callout (localized label and help tooltip).
4. 65% map / 35% ranked bar canvas with native layer switchers.
5. Technical audit tables, rejected scenes, CRS metadata, and downloads inside
   `st.expander(...)` at the bottom.

Charts use standard Plotly color scales (`RdYlGn`, `YlGn`, `Blues`, `YlOrBr`).
All field maps use **Esri World Imagery** satellite tiles underneath the field
polygons (no Mapbox token required) and auto-fit the center/zoom to the full
extent of the selected grower, so every field is visible at once. In the
**Drone & VRT** tab the canvas is a georeferenced map: the real field boundary
over satellite imagery plus a real NDVI raster overlay when the selected field
has an accepted scene. Synthetic CHM/TWI/DEM rasters stay in the
**Raster preview (UTM, metres)** expander and are badged as synthetic or
DEM-derived.

## Sample Fixtures vs Runtime Data

The header toggle switches between two first-class data sources:

| Mode | What it loads |
| --- | --- |
| **Sample Fixtures** | Deterministic `<100 KB` fixtures in `examples/fixtures/`; runs anywhere. |
| **Runtime Data** | Real grower fields from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` with a **Grower / Farm** selector (`All Growers`, `il-grower`, `ia-grower`, `ne-grower`). |

Runtime mode maps real boundaries, Sentinel/Landsat NDVI scenes, daily weather,
SSURGO soil, and DEM terrain into all four pillars:

- **Bio-Input ROI:** fields paired within the same crop into treated/control
  cohorts; yield is a CDL + NDVI baseline proxy (observational, not randomized).
- **Pasture & Livestock:** real fields as rotational units with real NDVI/EVI/
  NDMI proxies, biomass, recovery, and UGG/ha alerts.
- **Thermal comfort:** real DEM TWI P95, 7-day peak-heat THI window from observed
  weather; CHM shade and LST are absent and weights renormalize with `[PARTIAL]`
  badges.
- **Orchard Alerts:** rolling Z-scores on real NDVI series with derived
  NDRE/NDMI/NDWI proxies and georeferenced pins.
- **Drone & VRT:** real field geometry plus real DEM/latest NDVI from the latest
  accepted (≥95% cloud-free) scene when present; otherwise synthetic layers over
  the real polygon, clearly badged. The georeferenced canvas overlays NDVI on
  satellite imagery only for fields with an accepted scene.

Coverage captions report exact counts, e.g. `Soil SSURGO 3/10 fields`,
`NDVI 3/10 fields`, `DEM/TWI 3/10 fields`, `Cloud-free scenes 180/221`.
Switching growers updates all six tabs live. Rejected optical scenes are kept in the audit expanders
with date, field, cloud-free %, and rejection reason.

```bash
export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
"${PY}" -m streamlit run my-farm-advisor/innovatech-bio/app/innovatech_app.py
```

## Run each pillar

```bash
# Pillar 1 + 2
"${PY}" -m unittest discover -s my-farm-advisor/innovatech-bio/tests -v

# Pillar 4 end-to-end demo (writes GPKG, SHP, ISO-XML, CSV)
"${PY}" my-farm-advisor/innovatech-bio/drone-analytics-pipeline/src/run_vrt_demo.py \
  --output-dir my-farm-advisor/innovatech-bio/examples/output/vrt_demo --k 3
```

## Repository layout

```text
innovatech-bio/
├── SKILL.md, README.md, INDEX.md, AGENTS.md
├── requirements.txt
├── core/                    # CRS governance, quality gates, runtime adapter, map helpers
├── bio-input-intelligence/  # Pillar 1
├── pasture-livestock-monitor/  # Pillar 2
├── tree-orchard-alerts/     # Pillar 3
├── drone-analytics-pipeline/  # Pillar 4
├── app/innovatech_app.py    # Native Streamlit + Plotly dashboard
├── references/              # Data contracts, formulas, CRS policy
├── examples/
│   ├── fixtures/            # Committed <100 KB deterministic samples
│   └── output/.gitignore    # Heavy exports stay untracked
└── tests/                   # 46 unit/integration tests
```

## Guardrails

- Storage and web maps are `EPSG:4326`; metric work is local UTM.
- Optical scenes below 95% cloud-free are rejected and logged, never imputed.
- Partial coverage is badged and never reported as a farm-wide average.
- Heavy rasters, orthomosaics, GeoPackages, Shapefiles, and ISO-XML payloads are
  gitignored; synthetic test rasters are generated in temporary directories.
- CSSI/ROI/pasture/orchard outputs are screening diagnostics, not certifications.
- The drone dashboard uses synthetic demo rasters until real flight data is
  supplied through the runtime contract.

## Validation

```bash
"${PY}" -m unittest discover -s my-farm-advisor/innovatech-bio/tests -v
./scripts/validate.sh
```
