"""Bio-Spray Window scorer for biological input application timing.

Scores application windows (0-100) and classifies them as ``OPTIMAL``,
``CAUTION``, or ``AVOID`` using temperature (°C), relative humidity (%),
precipitation (mm), and optional wind (km/h) / solar radiation (MJ/m2).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class SprayWindowResult:
    score: int
    status: str  # OPTIMAL | CAUTION | AVOID
    reason: str


def score_spray_window(
    temp_c: float | None,
    rh_pct: float | None,
    precip_mm: float | None = 0.0,
    wind_kmh: float | None = None,
    solar_mj: float | None = None,
    lang: str = "en",
) -> SprayWindowResult:
    """Score a single biological spray window (0-100) and return status + reason."""
    if temp_c is None or pd.isna(temp_c) or rh_pct is None or pd.isna(rh_pct):
        msg = (
            "Datos meteorológicos parciales; verificar temperatura y humedad en campo."
            if lang == "es"
            else "Partial weather data; verify temperature and humidity in the field."
        )
        return SprayWindowResult(score=50, status="CAUTION", reason=msg)

    t = float(temp_c)
    rh = float(rh_pct)
    rain = float(precip_mm) if precip_mm is not None and not pd.isna(precip_mm) else 0.0
    wind = float(wind_kmh) if wind_kmh is not None and not pd.isna(wind_kmh) else None
    solar = float(solar_mj) if solar_mj is not None and not pd.isna(solar_mj) else None

    score = 100
    reasons_en: list[str] = []
    reasons_es: list[str] = []

    # Rain wash-off risk
    if rain >= 2.0:
        score -= 55
        reasons_en.append(f"rain {rain:.1f} mm (wash-off risk)")
        reasons_es.append(f"lluvia {rain:.1f} mm (riesgo de lavado)")
    elif rain >= 0.5:
        score -= 20
        reasons_en.append(f"light rain {rain:.1f} mm")
        reasons_es.append(f"lluvia ligera {rain:.1f} mm")

    # Temperature stress on live microbes
    if t > 30.0 or t < 8.0:
        score -= 40
        reasons_en.append(f"temp {t:.1f} °C out of range")
        reasons_es.append(f"temp {t:.1f} °C fuera de rango")
    elif t > 26.0 or t < 12.0:
        score -= 15
        reasons_en.append(f"warm/cool temp {t:.1f} °C")
        reasons_es.append(f"temp {t:.1f} °C moderada")

    # Relative humidity / desiccation risk
    if rh < 40.0:
        score -= 40
        reasons_en.append(f"low RH {rh:.0f}% (desiccation risk)")
        reasons_es.append(f"humedad baja {rh:.0f}% (riesgo de desecación)")
    elif rh < 55.0:
        score -= 15
        reasons_en.append(f"moderate RH {rh:.0f}%")
        reasons_es.append(f"humedad moderada {rh:.0f}%")

    # Optional wind drift risk
    if wind is not None:
        if wind > 15.0:
            score -= 40
            reasons_en.append(f"high wind {wind:.1f} km/h (drift risk)")
            reasons_es.append(f"viento alto {wind:.1f} km/h (riesgo de deriva)")
        elif wind > 10.0:
            score -= 15
            reasons_en.append(f"breezy {wind:.1f} km/h")
            reasons_es.append(f"viento {wind:.1f} km/h")

    # Optional solar / UV degradation risk on foliar microbes
    if solar is not None:
        if solar > 24.0:
            score -= 30
            reasons_en.append(f"high UV/solar {solar:.1f} MJ/m² (spray at dusk/dawn)")
            reasons_es.append(f"radiación alta {solar:.1f} MJ/m² (aplicar al amanecer/atardecer)")
        elif solar > 18.0:
            score -= 15
            reasons_en.append(f"strong solar {solar:.1f} MJ/m²")
            reasons_es.append(f"radiación solar {solar:.1f} MJ/m²")

    score = max(0, min(100, int(round(score))))
    if score >= 75:
        status = "OPTIMAL"
        default_reason = "Condiciones óptimas para bioinsumos." if lang == "es" else "Optimal conditions for bio-inputs."
    elif score >= 45:
        status = "CAUTION"
        default_reason = "Aplicar temprano o al atardecer." if lang == "es" else "Apply early morning or late evening."
    else:
        status = "AVOID"
        default_reason = "Evitar aplicación." if lang == "es" else "Avoid application."

    reasons = reasons_es if lang == "es" else reasons_en
    reason_text = "; ".join(reasons) if reasons else default_reason
    return SprayWindowResult(score=score, status=status, reason=reason_text)


def evaluate_spray_windows(weather_df: pd.DataFrame, lang: str = "en") -> pd.DataFrame:
    """Evaluate a weather/forecast DataFrame and return scored spray windows."""
    if weather_df is None or weather_df.empty:
        return pd.DataFrame(columns=["date", "temp_c", "rh_pct", "precip_mm", "score", "status", "reason"])

    rows: list[dict[str, Any]] = []
    for _, row in weather_df.iterrows():
        temp = row.get("tmean", row.get("tmax", row.get("forecast_temp_c")))
        rh = row.get("rh", row.get("forecast_rh_pct"))
        precip = row.get("precip", row.get("precip_mm", 0.0))
        wind = row.get("wind_kmh")
        solar = row.get("solar_mj")
        res = score_spray_window(temp, rh, precip_mm=precip, wind_kmh=wind, solar_mj=solar, lang=lang)
        rows.append(
            {
                "date": str(row.get("date", ""))[:10],
                "temp_c": round(float(temp), 1) if temp is not None and not pd.isna(temp) else None,
                "rh_pct": round(float(rh), 0) if rh is not None and not pd.isna(rh) else None,
                "precip_mm": round(float(precip), 1) if precip is not None and not pd.isna(precip) else 0.0,
                "score": res.score,
                "status": res.status,
                "reason": res.reason,
            }
        )
    return pd.DataFrame(rows)
