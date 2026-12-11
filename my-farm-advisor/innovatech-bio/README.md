# InnovaTech Bio Digital Intelligence Suite

Modular precision-agriculture extension for **InnovaTech Bio** (`https://www.innovatechbio.com`) serving growers and livestock producers who apply microbial biofertilizers and biological soil/seed inoculants.

## Architecture

- [`core/crs_governance.py`](core/crs_governance.py) — Enforces `EPSG:4326` for storage/web maps and projects geometries to local UTM (`EPSG:326xx` / `EPSG:327xx`) for accurate metric area (`ha`), volume, and terrain calculations.
- [`core/quality_gates.py`](core/quality_gates.py) — Screens optical satellite scenes at `>= 95.0%` cloud-free pixels and builds explicit `[COMPLETE]` / `[PARTIAL]` / `[UNAVAILABLE]` coverage badges.
- [`bio-input-intelligence/`](bio-input-intelligence/GUIDE.md) — Connects `yield_comparison.json` trial outputs to spatial boundaries and computes Treated vs. Control `NDVI`/`NDRE`/`EVI` AUC, synthetic NPK offset %, yield stability under drought/heat, and net margin (`USD/ha`).
- [`pasture-livestock-monitor/`](pasture-livestock-monitor/GUIDE.md) — Calibrates rotational grazing paddocks (`potreros`) across *Brachiaria*, *Panicum*, *Cynodon*, and *Lolium* for dry matter availability (`kg DM/ha`), post-grazing recovery rate, and `UGG/ha` stocking rate alerts.
- [`tree-orchard-alerts/`](tree-orchard-alerts/GUIDE.md) — Detects early physiological stress and Z-score dips at sub-parcel or tree-crown level (`LOW`, `WATCH`, `CRITICAL`).
- [`drone-analytics-pipeline/`](drone-analytics-pipeline/GUIDE.md) — Computes Canopy Height Models (`CHM = DSM - DTM`), stand gaps, Topographic Wetness Index (`TWI`), K-means zones (`k=3..5`), and exports `GeoPackage`, `Shapefile`, and `ISO-XML` prescriptions.

## Validation & Tests

```bash
PY="${DATA_PIPELINE_DATA_ROOT:-$HOME/my-farm-advisor-runtime}/data-pipeline/.venv/bin/python"
"${PY}" -m unittest discover -s my-farm-advisor/innovatech-bio/tests -v
./scripts/validate.sh
```
