"""M2: clima. get_weather devolve Weather (72 h) do Open-Meteo, com cache e reserva.

Ordem: Open-Meteo -> MET Norway (reserva REAL: o Open-Meteo gratuito limita por IP, e o IP de saída do Render é dividido com
outros serviços) -> última previsão guardada -> dado simulado (só em DATA_MODE=auto, e o relatório e a mensagem avisam).
"""
import logging
import math
import time
from datetime import datetime, timedelta
from typing import Optional

import requests

from app import config, db
from app.data import simulated
from app.models import Weather

log = logging.getLogger("balk.clima")
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
HOURLY = ("temperature_2m,relative_humidity_2m,precipitation_probability,precipitation,"
          "wind_speed_10m,et0_fao_evapotranspiration")


def parse_open_meteo(payload: dict, now: Optional[datetime] = None, n_hours: int = 72) -> list[dict]:
    """Converte a resposta JSON do Open-Meteo em linhas do contrato Weather.

    Horários vêm no fuso do ponto (timezone=auto); vento em km/h (pedido explicitamente).
    """
    h = payload["hourly"]
    now = now or datetime.now()
    floor = now.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:00")
    rows = []
    for i, t in enumerate(h["time"]):
        if t < floor:
            continue
        temp, rh = h["temperature_2m"][i], h["relative_humidity_2m"][i]
        if temp is None or rh is None:
            continue
        g = lambda k: (h.get(k) or [None] * len(h["time"]))[i] or 0.0  # noqa: E731
        rows.append({"time": t, "temp": temp, "rh": rh, "rain_prob": g("precipitation_probability"),
                     "rain_mm": g("precipitation"), "wind_kmh": g("wind_speed_10m"),
                     "et0": g("et0_fao_evapotranspiration")})
        if len(rows) == n_hours:
            break
    return rows


def _fetch(lat: float, lon: float, now: datetime) -> list[dict]:
    params = {"latitude": lat, "longitude": lon, "hourly": HOURLY, "forecast_days": 4,  # 4 dias: garante 72 h à frente em qualquer hora do dia
              "timezone": "auto", "wind_speed_unit": "kmh"}
    last_err: Exception | None = None
    for attempt in range(2):  # uma nova tentativa
        try:
            r = requests.get(FORECAST_URL, params=params, timeout=10)
            r.raise_for_status()
            rows = parse_open_meteo(r.json(), now)
            if rows:
                return rows
            raise ValueError("resposta sem horas")
        except Exception as e:  # noqa: BLE001
            last_err = e
            if getattr(getattr(e, "response", None), "status_code", None) == 429:
                break  # limite de uso: insistir não adianta
            time.sleep(0.5)
    raise RuntimeError(f"Open-Meteo falhou: {last_err}")


def _et0_day(lat: float, day: datetime, tmin: float, tmax: float) -> float:
    """ET0 do dia em mm (Hargreaves-Samani, FAO-56 eq. 52), com a radiação no topo da atmosfera (eq. 21)."""
    phi, j = math.radians(max(-60.0, min(60.0, lat))), day.timetuple().tm_yday
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    dec = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    ws = math.acos(-math.tan(phi) * math.tan(dec))
    ra = 24 * 60 / math.pi * 0.0820 * dr * (ws * math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.sin(ws))
    return max(0.0, 0.0023 * 0.408 * ra * ((tmin + tmax) / 2 + 17.8) * math.sqrt(max(0.0, tmax - tmin)))


def parse_met(payload: dict, lat: float, lon: float, now: datetime, n_hours: int = 72) -> list[dict]:
    """Resposta do MET Norway em linhas do contrato Weather. Ele não informa chance de chuva nem ET0 para o Brasil: a chance
    vem do volume previsto (sem chuva = 20%, com chuva = 70%: confiança nunca "alta") e a ET0 é estimada (Hargreaves)."""
    fuso = timedelta(hours=round(lon / 15))  # o serviço responde em UTC
    floor = now.replace(minute=0, second=0, microsecond=0)
    rows = []
    for x in payload["properties"]["timeseries"]:
        chuva = x["data"].get("next_1_hours")
        if chuva is None:
            break  # daqui em diante a previsão é de 6 em 6 horas
        t = datetime.strptime(x["time"], "%Y-%m-%dT%H:%M:%SZ") + fuso
        if t < floor:
            continue
        d, mm = x["data"]["instant"]["details"], chuva["details"].get("precipitation_amount") or 0.0
        rows.append({"time": t.strftime("%Y-%m-%dT%H:00"), "temp": d["air_temperature"], "rh": d["relative_humidity"],
                     "rain_prob": 70.0 if mm >= 0.1 else 20.0, "rain_mm": mm, "wind_kmh": round(d["wind_speed"] * 3.6, 1), "et0": 0.0})
        if len(rows) == n_hours:
            break
    if rows:
        temps = [r["temp"] for r in rows[:24]]
        dia = _et0_day(lat, now, min(temps), max(temps))
        for r in rows:  # a ET0 do dia, distribuída das 6h às 18h
            h = int(r["time"][11:13])
            r["et0"] = round(dia * math.pi / 24 * math.sin((h - 6) / 12 * math.pi), 3) if 6 < h < 18 else 0.0
    return rows


def _fetch_met(lat: float, lon: float, now: datetime) -> list[dict]:
    r = requests.get(MET_URL, params={"lat": f"{lat:.3f}", "lon": f"{lon:.3f}"}, timeout=10, headers={"User-Agent": "weather-client/1.0"})
    r.raise_for_status()
    rows = parse_met(r.json(), lat, lon, now)
    if len(rows) < 24:
        raise ValueError("MET Norway: previsão curta demais")
    return rows


def get_weather(lat: float, lon: float, now: Optional[datetime] = None) -> Weather:
    now = now or datetime.now()
    mode = config.data_mode()
    sim = lambda: Weather(hours=simulated.scenario_weather(simulated.scenario_for(lat, lon), now),  # noqa: E731
                          source="simulado")
    if mode == "simulado":
        return sim()
    key = f"wx:{lat:.2f}:{lon:.2f}"
    hour_key = f"{key}:{now:%Y-%m-%dT%H}"
    cached = db.cache_get(hour_key, max_age_s=3600)  # cache de 1 hora por ponto
    if cached:
        return Weather(hours=cached["hours"], source=cached.get("source", "cache"))
    try:
        try:
            rows, fonte = _fetch(lat, lon, now), "open-meteo"
        except Exception as e:  # noqa: BLE001
            log.warning("%s; usando o MET Norway", str(e).split(" for url")[0])
            try:
                rows, fonte = _fetch_met(lat, lon, now), "met-norway"
            except Exception as e2:  # noqa: BLE001
                raise RuntimeError(f"Open-Meteo falhou e o MET Norway também ({type(e2).__name__})") from e
        guardar = {"hours": rows, "source": "cache" if fonte == "open-meteo" else fonte}
        db.cache_set(hour_key, guardar)
        db.cache_set(key + ":last", guardar)
        return Weather(hours=rows, source=fonte)
    except Exception as e:  # noqa: BLE001
        log.warning("previsão do tempo indisponível (%s)", type(e).__name__)
        last = db.cache_get(key + ":last")  # último valor salvo como reserva
        if last:
            return Weather(hours=last["hours"], source="cache")
        if mode == "auto":
            return sim()
        raise
