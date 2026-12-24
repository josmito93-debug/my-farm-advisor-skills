# Examples — field-season-storylines

Committed outputs under `output/` are small review artifacts (PNG, CSV, JSON)
generated from the approved `data-pipeline` runtime. Raw Sentinel, weather, and
CDL inputs stay under `DATA_PIPELINE_DATA_ROOT` and are never committed.

## Regenerate

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
SCRIPT="my-farm-advisor/eda/field-season-storylines/src/generate_field_season_storylines.py"

# Prototype one season
"${PY}" "${SCRIPT}" \
  --grower-slug il-grower --farm-slug il-grower-illinois \
  --field-slug osm-1499317763 --years 2023 --overwrite

# All available years + cross-year contact sheet
"${PY}" "${SCRIPT}" \
  --grower-slug il-grower --farm-slug il-grower-illinois \
  --field-slug osm-1499317763 --all-years --contact-sheet --overwrite
```

The second command re-renders 2023 as well and rebuilds the aggregate tables.

## Expected files

| File | Meaning |
| --- | --- |
| `field_season_il-grower_osm-1499317763_2021.png` … `_2025.png` | One dashboard per season |
| `field_season_contact_sheet_il-grower_osm-1499317763_2021-2025.png` | Cross-year comparison |
| `field_season_il-grower_osm-1499317763_events.csv` | All detected events |
| `field_season_il-grower_osm-1499317763_summary.csv` | One row per year |
| `field_season_il-grower_osm-1499317763_summary.json` | Metrics, callouts, provenance |

## Prototype field

`il-grower` / `il-grower-illinois` / `osm-1499317763` (Prairie Ridge Farm,
Iroquois County, Illinois; 259.4 acres). CDL crops: 2021 Corn, 2022 Soybeans,
2023 Corn. 2024–2025 have NDVI and weather but no CDL table, so they render as
"Unclassified / CDL not available".
