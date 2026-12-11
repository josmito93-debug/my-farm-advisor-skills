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
  --theme.base dark \
  --server.headless true --server.port 8501 --server.address 0.0.0.0
```

Open `http://localhost:8501` locally, or forward port `8501` from the Coder
dashboard / VS Code **Ports** panel. Tabs: **Overview**, **Bio-Input ROI**,
**Pasture & Livestock**, **Orchard Alerts**, **Drone & VRT**, **Suite Report**.

The header toggle switches between **Sample Fixtures** and **Runtime Data**
(a folder with the same filenames); coverage and sensor-quality pills sit next
to it on every screen.

### Design system (5-second hierarchy)

[`app/theme.py`](app/theme.py) owns the dark-slate palette, CSS, KPI cards,
coverage pills, decision banners, and the unified Plotly layout helper. Every
tab follows the same order:

1. Brand header + data-source toggle + coverage/quality pills.
2. Four hero KPI cards with plain-language labels, units, and delta pills.
3. **Today's field decision** banner with a bilingual operator recommendation.
4. 65% map / 35% ranked bar canvas with pill-style layer switchers.
5. Technical audit tables, rejected scenes, CRS metadata, and formulas inside
   `st.expander(...)` at the bottom.

Semantic colors: emerald `#10B981` (optimal / bio gain), cyan `#06B6D4`
(moisture / TWI), amber `#F59E0B` (watch / mild stress), coral `#EF4444`
(critical / severe stress).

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
├── core/                    # CRS governance, quality gates, fixture factory
├── bio-input-intelligence/  # Pillar 1
├── pasture-livestock-monitor/  # Pillar 2
├── tree-orchard-alerts/     # Pillar 3
├── drone-analytics-pipeline/  # Pillar 4
├── app/innovatech_app.py    # Unified Streamlit + Plotly dashboard
├── app/theme.py             # Dark-slate design system, KPI cards, Plotly layout
├── references/              # Data contracts, formulas, CRS policy
├── examples/
│   ├── fixtures/            # Committed <100 KB deterministic samples
│   └── output/.gitignore    # Heavy exports stay untracked
└── tests/                   # 27 unit/integration tests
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
