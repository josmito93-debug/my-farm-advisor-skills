# Final Project: Row Crop Intelligence Data Dashboard

## 1. Project overview

This project delivers a reusable grower-level workflow and an interactive
dashboard for the three seeded growers in the runtime data pipeline:

| Grower | Farm | State / county | Fields | Acres |
| --- | --- | --- | ---: | ---: |
| `il-grower` | Prairie Ridge Farm | Illinois / Iroquois | 10 | 1,488.0 |
| `ia-grower` | Hawkeye Valley Farm | Iowa / Kossuth | 10 | 1,474.8 |
| `ne-grower` | Platte Valley Farm | Nebraska / York | 10 | 1,060.0 |

The workflow answers a grower-level question rather than a single-field
question: **across all fields of this grower, what does the data say about the
cropping system, climate exposure, soil, and canopy, and where is the evidence
too thin to make a grower-wide claim?**

The deliverable has four parts:

1. A portable data builder that joins boundaries, weather, CDL, rotation, soil,
   and NDVI for every field of a selected grower.
2. A six-tab Streamlit + Plotly dashboard with KPI cards, exploratory charts, a
   real-boundary map, climate views, coverage-aware soil/canopy diagnostics, and
   generated interpretation.
3. A deterministic Markdown interpretation and a lightweight static preview.
4. Tests, documentation, and a reproducible runbook.

Workflow home:
[`my-farm-advisor/eda/grower-intelligence-dashboard/`](my-farm-advisor/eda/grower-intelligence-dashboard/README.md).

## 2. Dataset description

### 2.1 Sources

All inputs are existing `data-pipeline` artifacts under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline`. No external download is required.

| Product | Source | Role |
| --- | --- | --- |
| Field boundaries | OSM polygons in `boundary/field_boundaries.geojson` | Real field geometry for area and map |
| Daily weather | NASA POWER reanalysis in `derived/tables/<farm>_weather_2021_2025.csv` | GDD, precipitation, heat, rainfall extremes |
| Crop history | USDA CDL in `derived/tables/<farm>_cdl_2019_2023_full_composition.csv` | Crop shares, rotation, CSSI |
| Rotation summary | `derived/tables/<farm>_crop_rotation.csv` | Predicted next crop and pipeline rotation fields |
| Soil | SSURGO summary in `derived/tables/<farm>_ssurgo_summary.csv` | OM, AWC, pH, CEC, drainage, erosion |
| Canopy | Sentinel NDVI in `fields/<field>/satellite/sentinel/...` | Peak/seasonal NDVI and dip screening |
| Admin context | `shared/geoadmin/l1_states/`, `l2_counties/` | Optional locator context |

Exact schemas and units are documented in
[`references/data-contract.md`](my-farm-advisor/eda/grower-intelligence-dashboard/references/data-contract.md).

### 2.2 Coverage

| Product | IL | IA | NE | Total |
| --- | ---: | ---: | ---: | ---: |
| Field boundaries | 10/10 | 10/10 | 10/10 | 30/30 |
| Daily weather 2021–2025 | 10/10 | 10/10 | 10/10 | 30/30 |
| CDL 2019–2023 | 10/10 | 10/10 | 10/10 | 30/30 |
| Rotation summary | 10/10 | 10/10 | 10/10 | 30/30 |
| SSURGO soil summary | 3/10 | 3/10 | 0/10 | 6/30 |
| Sentinel NDVI | 3/10 | 3/10 | 0/10 | 6/30 |

The uneven soil and NDVI coverage is the central data-quality constraint. The
dashboard shows coverage on the Overview, Soil & Canopy, and Interpretation
tabs, and the generated text never turns a 3-of-10-field diagnostic into a
grower-wide average.

### 2.3 Data limitations

- **CDL stops at 2023.** Weather and NDVI cover 2021–2025, but 2024–2025 crop
  labels are unavailable and are shown as unclassified.
- **Weather is gridded reanalysis.** It is sampled at field centroids, not an
  on-farm sensor. Fields within a farm are similar but not identical.
- **Boundaries are OSM polygons.** They are real field shapes but
  volunteer-mapped, not legal farm boundaries.
- **Soil and NDVI are partial.** Nebraska has neither product in the seeded
  runtime.
- **CDL is a 30 m classification.** It is a crop-history layer, not a planting
  or management record.
- **The existing farm reports are not reused as-is.** The new workflow computes
  from daily weather and fixes the previous "5-year precipitation sum labeled
  as average annual precipitation" issue.

## 3. Dashboard explanation

### 3.1 Architecture

```text
DATA_PIPELINE_DATA_ROOT (read-only)
        │
        ▼
src/grower_data.py
  ├─ discover grower → all farms → all fields
  ├─ normalize field IDs
  ├─ join boundaries + weather + CDL + rotation + soil + NDVI
  └─ build field metrics and grower KPIs
        │
        ├──────────────► src/build_dataset.py
        │                  CSV / GeoJSON / JSON / Markdown package
        │
        └──────────────► src/app.py
                           Streamlit + Plotly dashboard
```

Shared metric functions live in `src/metrics.py`; the app, builder, tests, and
report all use the same functions. `src/report.py` generates deterministic
text. `src/theme.py` holds the palette, Plotly template, and KPI card markup.

### 3.2 Tabs and interactions

| Tab | What the user sees | Interaction |
| --- | --- | --- |
| **Overview** | Eight KPI cards, field portfolio, coverage table, field-size chart | Grower selector, year range |
| **Field Map** | Plotly choropleth over real field boundaries | Metric selector, row-crop toggle, pan/zoom, hover |
| **Crop System** | Crop composition, rotation heatmap, CSSI ranking, rotation table | Hover, sortable tables |
| **Weather & Climate** | GDD accumulation by year, precipitation bars, heat days, rainfall extremes, field spread | Year range |
| **Soil & Canopy** | OM vs AWC, soil health score, NDVI seasonal curve, peak NDVI, coverage warnings | Year range |
| **Interpretation** | Generated findings, actions, coverage, caveats | Download Markdown |

The map uses `open-street-map`, which requires no token. The map colors fields
by area, corn share, CSSI, GDD, precipitation, heat days, soil organic matter,
soil health score, or peak NDVI, depending on coverage.

### 3.3 Required project elements

| Requirement | Implementation |
| --- | --- |
| KPI summary cards | Eight custom KPI cards with labels, values, subtext, and coverage context |
| At least 2 exploratory visualizations | Crop composition, rotation heatmap, CSSI ranking, field-size chart, soil scatter, NDVI curve, climate panels |
| At least 1 geospatial map of real boundaries | Plotly choropleth over actual `field_boundaries.geojson` polygons |
| At least 1 weather/climate visualization | GDD accumulation, seasonal precipitation, heat days, rainfall extremes |
| At least 1 soil/crop-stress/sustainability metric | CSSI for all row-crop fields; Soil Health Score for SSURGO fields; NDVI canopy screening for Sentinel fields |
| Written interpretation and actions | In-app findings/actions plus generated `interpretation.md` and this report |

### 3.4 Metric definitions

Full formulas and thresholds are in
[`references/metric-definitions.md`](my-farm-advisor/eda/grower-intelligence-dashboard/references/metric-definitions.md).
The core definitions are:

- **Seasonal GDD:** sum over April 1–September 30 of
  `max(0, (min(TMAX, 30) + max(TMIN, 10)) / 2 − 10)`.
- **Seasonal precipitation:** sum of `PRECTOTCORR` over the same window, in
  millimetres. It is a seasonal total, not an annual total.
- **Heat-stress days:** seasonal days with `TMAX ≥ 32 °C`.
- **Heavy-rain days:** seasonal days with `PRECTOTCORR ≥ 25 mm`.
- **Dry spell:** longest run of seasonal days with `PRECTOTCORR < 1 mm`.
- **CSSI:** `100 × (0.40 × rotation evenness + 0.30 × legume frequency +
  0.30 × corn-run avoidance)`.
- **Soil Health Score:** OM (25), AWC (20), pH (20), CEC (15), erosion risk
  (10), drainage class (10).
- **Canopy vigor:** peak NDVI ≥ 0.70 high, 0.50–0.69 moderate, < 0.50 low.

## 4. Analytical interpretation

### 4.1 Illinois — Prairie Ridge Farm

- **Scale and mix:** 10 fields, 1,488.0 acres, Iroquois County. Latest CDL
  (2023) is 65.5% corn / 34.5% soybeans.
- **Cropping system:** mean CSSI 73.8/100, median 74.8. No field is continuous
  corn across 2019–2023. The weakest scored field is `osm-1288035236` at 56.8;
  the strongest are `osm-1499317764` and `osm-1525396389` at 80.8.
- **Climate:** 1,859 GDD, 536 mm seasonal precipitation, 19.1 heat-stress days
  on average. Heat exposure is moderate and moisture is near-normal for the
  450–600 mm screening band.
- **Soil:** 3/10 fields covered. OM 1.5–3.6%, AWC 0.9–1.8 in, pH 5.9–6.6. Soil
  health scores range 36.0–78.3. The low-OM, low-AWC field is a genuine
  diagnostic, but it is not a grower average.
- **Canopy:** 3/10 fields covered. Mean peak NDVI 0.64, range 0.63–0.65. Three
  NDVI dips were detected across the covered field-years.
- **Actions:** keep the diversified rotation; expand soil and NDVI coverage
  before making grower-wide claims; prioritize drought scouting on the lowest
  AWC covered fields.

### 4.2 Iowa — Hawkeye Valley Farm

- **Scale and mix:** 10 fields, 1,474.8 acres, Kossuth County. Latest CDL
  (2023) is 65.6% corn / 34.2% soybeans.
- **Cropping system:** mean CSSI 70.6/100, median 74.8. No continuous-corn
  field. The weakest scored fields are `osm-1360084788` at 46.9 and
  `osm-1052400056` at 52.9; the strongest are `osm-1360326400` and
  `osm-1539433115` at 80.8.
- **Climate:** 1,732 GDD, 564 mm seasonal precipitation, 21.2 heat-stress days.
  Heat exposure is moderate and moisture is near-normal, but year-to-year
  variability is large; 2024 was notably wet in the seasonal table.
- **Soil:** 3/10 fields covered. OM 3.45–4.88%, AWC 1.86–3.07 in, pH 6.80–6.94.
  Soil health scores range 63.9–80.2, the strongest covered-soil profile of the
  three growers.
- **Canopy:** 3/10 fields covered. Mean peak NDVI 0.62, range 0.56–0.67. Six
  NDVI dips were detected across covered field-years.
- **Actions:** review the two lowest-CSSI fields for rotation fit; use the wet
  years to prioritize drainage and trafficability; expand NDVI coverage.

### 4.3 Nebraska — Platte Valley Farm

- **Scale and mix:** 10 fields, 1,060.0 acres, York County. Latest CDL (2023)
  is 83.8% corn / 16.2% soybeans.
- **Cropping system:** mean CSSI 45.8/100, median 52.9. Three fields are
  continuous corn across 2019–2023: `osm-1276617429`, `osm-1363582358`, and
  `osm-554107587`. Each scores 0 on CSSI. This is the clearest
  cropping-system sustainability risk in the dataset.
- **Climate:** 2,030 GDD, 444 mm seasonal precipitation, 51.7 heat-stress days.
  Heat exposure is high and seasonal moisture is dry relative to the screening
  band. The combination is a real production-risk signal.
- **Soil:** 0/10 fields covered. The soil health score cannot be computed. This
  is a coverage gap, not evidence that the soils are poor.
- **Canopy:** 0/10 fields covered. Canopy screening is unavailable.
- **Actions:** evaluate soybean, cover crop, or a longer rotation on the three
  continuous-corn fields; review hybrid maturity, planting window, and
  irrigation capacity for heat exposure; collect soil and NDVI data before
  making grower-wide soil or canopy claims.

### 4.4 Cross-grower comparison

| Metric | IL | IA | NE |
| --- | ---: | ---: | ---: |
| Fields | 10 | 10 | 10 |
| Acres | 1,488.0 | 1,474.8 | 1,060.0 |
| Latest corn share | 65.5% | 65.6% | 83.8% |
| Mean seasonal GDD | 1,859 | 1,732 | 2,030 |
| Mean seasonal precipitation | 536 mm | 564 mm | 444 mm |
| Mean heat-stress days | 19.1 | 21.2 | 51.7 |
| Mean CSSI | 73.8 | 70.6 | 45.8 |
| Continuous-corn fields | 0 | 0 | 3 |
| Soil coverage | 3/10 | 3/10 | 0/10 |
| NDVI coverage | 3/10 | 3/10 | 0/10 |

The comparison is intentionally descriptive. It does not rank growers on
sustainability, because the metric coverage differs sharply and CSSI only
describes rotation structure.

### 4.5 Uncertainty

- Soil and canopy findings are coverage-aware and field-specific.
- CSSI is a rotation indicator, not a carbon or economic score.
- NDVI is a screening signal, not a yield estimate.
- Weather is gridded reanalysis, not on-farm instrumentation.
- CDL labels stop at 2023.
- OSM boundaries are not legal survey boundaries.

## 5. AI usage documentation

### 5.1 Tasks delegated to AI

- Audited the runtime tree and mapped available products, schemas, and coverage.
- Reviewed Assignments 1–3 and identified reusable loaders, map patterns, and
  NDVI zonal-stat logic.
- Scaffolded the workflow folder, data builder, Streamlit app, theme, report
  generator, tests, and documentation.
- Implemented the metric functions and the coverage-aware joins.
- Wrote the deterministic interpretation rules and the generated narrative.
- Ran unit tests, runtime integration tests, Streamlit `AppTest` checks, a
  headless health check, and repository validation.
- Drafted this report and the README updates.

### 5.2 Verification performed

| Check | Result |
| --- | --- |
| `unittest` metrics tests | Passed |
| Runtime integration tests | Passed: 10 fields per grower, 30 total, soil 3/3/0, NDVI 3/3/0 |
| Streamlit `AppTest` across IL, IA, NE | Passed: no exceptions in any of the six tabs |
| All map metrics for all growers | Passed |
| Year-range and row-crop toggle interactions | Passed |
| Headless Streamlit `/_stcore/health` | HTTP 200 |
| Builder output inspection | 10 fields per grower, clean joins, expected coverage |
| Static preview inspection | Rendered and visually checked |
| `./scripts/validate.sh` | Passed: 44 pass, 0 warnings, 0 failures |

### 5.3 Representative prompts used

- "Audit the runtime grower data and report which products cover all fields
  versus only a subset."
- "Plan a reusable grower-level dashboard with KPI cards, at least two
  exploratory visualizations, a real-boundary map, a climate visualization, and
  a clearly defined sustainability metric."
- "Implement the metric functions with unit tests and keep soil/NDVI coverage
  explicit."
- "Run the app headlessly and verify all six tabs for all three growers,
  including partial and missing coverage."

### 5.4 What was not automated

- Agronomic judgment about whether a rotation change is feasible.
- Verification of OSM boundaries against legal surveys.
- Laboratory soil sampling or calibration of the Soil Health Score.
- Yield estimation or calibration of NDVI to yield.
- Carbon accounting or a sustainability certification.

### 5.5 AI limitations

- The code is AI-assisted and must be reviewed like any other code change.
- The generated interpretation is rule-based, not an LLM call at runtime; it
  cannot reason beyond the rules in `references/interpretation-rules.md`.
- The workflow does not fill data gaps. It reports them.
- The project intentionally avoids claiming more than the coverage supports.

## 6. Reproducibility

### 6.1 Environment

| Component | Version |
| --- | --- |
| Python | 3.14.4 |
| pandas | 3.1.2 |
| numpy | 2.5.5 |
| geopandas | 1.2.1 |
| shapely | 2.2.0 |
| rasterio | 1.5.2 |
| streamlit | 1.68.0 |
| plotly | 7.2.0 |

### 6.2 Commands

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
WORKFLOW="my-farm-advisor/eda/grower-intelligence-dashboard"

# 1. Install dashboard extras
"${PY}" -m pip install -r "${WORKFLOW}/requirements.txt"

# 2. Run unit and runtime tests
"${PY}" -m unittest discover -s "${WORKFLOW}/tests" -v

# 3. Build the portable data package
"${PY}" "${WORKFLOW}/src/build_dataset.py" \
  --grower-slug il-grower --grower-slug ia-grower --grower-slug ne-grower \
  --output-dir "${WORKFLOW}/examples/output"

# 4. Render the static preview
"${PY}" "${WORKFLOW}/src/make_preview.py" \
  --grower-slug il-grower \
  --output "${WORKFLOW}/examples/output/dashboard_preview_il-grower.png"

# 5. Run the dashboard (bind 0.0.0.0 when running inside a remote Coder workspace)
"${PY}" -m streamlit run "${WORKFLOW}/src/app.py" \
  --server.headless true --server.port 8501 --server.address 0.0.0.0

# 6. Validate the repository
./scripts/validate.sh
```

### 6.3 Output checks

- `field_metrics.csv` has one row per field and no duplicate `field_key`.
- `weather_seasonal.csv` has 50 rows per grower (10 fields × 5 years).
- Soil coverage is 3/3/0 and NDVI coverage is 3/3/0.
- Nebraska has exactly three continuous-corn fields.
- The app raises no exception for any grower or map metric.
- The preview PNG is under 1 MB.
- Generated data packages are gitignored.

## 7. Appendix

### 7.1 Data dictionary (selected fields)

| Field | Meaning |
| --- | --- |
| `field_key` | Normalized field identifier |
| `display_name` | Human-readable field label |
| `area_acres` | Field area from projected geometry |
| `dominant_crop_latest` | Dominant CDL crop in the latest CDL year |
| `corn_share_latest`, `soy_share_latest` | Area-weighted crop shares in the latest CDL year |
| `rotation_sequence` | Dominant CDL crop sequence, 2019–2023 |
| `crop_diversity` | Number of distinct crops in the sequence |
| `shannon_evenness` | Normalized Shannon evenness |
| `max_corn_run` | Longest consecutive corn run |
| `cssi` | Cropping System Sustainability Index |
| `mean_gdd`, `mean_precip`, `mean_heat_days` | Field climate averages, 2021–2025 |
| `avg_om_pct`, `total_aws_inches`, `avg_ph`, `avg_cec` | SSURGO soil indicators |
| `soil_health_score` | Coverage-aware soil diagnostic |
| `ndvi_peak_mean`, `ndvi_season_mean`, `ndvi_dip_count` | Sentinel NDVI screening metrics |
| `soil_available`, `ndvi_available` | Coverage flags |

### 7.2 Formula summary

```text
GDD_daily = max(0, (min(TMAX, 30) + max(TMIN, 10)) / 2 - 10)
GDD_season = sum(GDD_daily) over Apr 1 - Sep 30
Precip_season = sum(PRECTOTCORR) over Apr 1 - Sep 30
Heat_days = count(TMAX >= 32) over season
Heavy_rain_days = count(PRECTOTCORR >= 25) over season
Dry_spell = longest run of PRECTOTCORR < 1 over season

CSSI = 100 * (0.40 * evenness
            + 0.30 * soybean_years / n
            + 0.30 * (1 - max_corn_run / n))

Soil_score = 25 * OM_subscore
           + 20 * AWC_subscore
           + 20 * pH_subscore
           + 15 * CEC_subscore
           + 10 * erosion_subscore
           + 10 * drainage_subscore
```

### 7.3 Committed review artifacts

- [Dashboard preview](my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/dashboard_preview_il-grower.png)
- [Illinois KPI summary](my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/kpi_summary_il-grower.csv)
- [All-grower KPI summary](my-farm-advisor/eda/grower-intelligence-dashboard/examples/output/kpi_summary_all_growers.csv)
- [Workflow README](my-farm-advisor/eda/grower-intelligence-dashboard/README.md)
- [Workflow guide](my-farm-advisor/eda/grower-intelligence-dashboard/GUIDE.md)

Runtime data and generated data packages are not committed.
