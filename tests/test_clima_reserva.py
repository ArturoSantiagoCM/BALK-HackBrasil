"""Clima: segunda fonte real quando o Open-Meteo falha; sem nenhuma, a mensagem avisa e não aconselha sobre a chuva.
E a mensagem não espera o desenho dos mapas na demo publicada."""
from datetime import datetime, timedelta

import requests
from fastapi.testclient import TestClient

from app import config, db, report, service
from app.data import weather
from app.main import create_app


def entrar():
    c = TestClient(create_app())
    c.post("/teste/entrar")
    return c


NOW = datetime(2026, 12, 12, 13, 20)


class _R:
    def __init__(self, status, corpo=None):
        self.status_code, self.corpo = status, corpo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def json(self):
        return self.corpo


def _met(n=80):
    t0 = datetime(2026, 12, 12, 15)
    return {"properties": {"timeseries": [
        {"time": (t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "data": {"instant": {"details": {"air_temperature": 20.0 + i % 10, "relative_humidity": 70.0, "wind_speed": 5.0}},
                  "next_1_hours": {"details": {"precipitation_amount": 0.5 if i == 3 else 0.0}}}} for i in range(n)]}}


def test_open_meteo_no_limite_usa_o_met_norway(monkeypatch):
    monkeypatch.setenv("DATA_MODE", "auto")
    urls = []
    monkeypatch.setattr(weather.requests, "get", lambda u, **k: urls.append(u) or (_R(429) if "open-meteo" in u else _R(200, _met())))
    w = weather.get_weather(-23.2, -51.2, NOW)
    assert w.source == "met-norway" and len(w.hours) == 72 and len(urls) == 2  # 429: não insiste
    assert w.hours[0]["time"] == "2026-12-12T13:00" and w.hours[0]["wind_kmh"] == 18.0  # 16h UTC = 13h no Paraná
    assert w.hours[2]["rain_prob"] == 70 and w.hours[0]["rain_prob"] == 20
    assert 3 < sum(h["et0"] for h in w.hours[:24]) < 8  # mm por dia, plausível em dezembro
    assert weather.get_weather(-23.2, -51.2, NOW).source == "met-norway" and len(urls) == 2  # veio do cache


def test_sem_previsao_nenhuma_a_mensagem_avisa_e_nao_aconselha_com_dado_inventado(monkeypatch):
    c = entrar()
    monkeypatch.setenv("DATA_MODE", "auto")
    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: _R(503))
    monkeypatch.setattr(weather.time, "sleep", lambda s: None)
    c.post("/api/teste/mensagem", json={"texto": "EXEMPLO"})
    m = [x for x in c.get("/api/teste").json()["mensagens"] if x["relatorio"]][-1]["texto"]
    assert "não consegui ver a previsão do tempo" in m and "chuva que vem" not in m
    assert service.analyze_producer(db.list_all()[0].id, full=False)["alerts"] == []


def test_na_demo_a_mensagem_e_a_pagina_nao_esperam_os_mapas(monkeypatch):
    c = entrar()
    pedidos, desenhar = [], report.ensure_images
    monkeypatch.setattr(config, "is_demo", lambda: True)
    monkeypatch.setattr(report, "draw_in_background", lambda d: pedidos.append(d))
    c.post("/api/teste/mensagem", json={"texto": "EXEMPLO"})
    link = [x for x in c.get("/api/teste").json()["mensagens"] if x["relatorio"]][-1]["relatorio"]
    r = c.get(link)
    assert pedidos and r.status_code == 200 and "sendo desenhados" in r.text and r.headers["refresh"] == "15"
    desenhar(pedidos[0])
    r = c.get(link)
    assert "sendo desenhados" not in r.text and "refresh" not in r.headers and "/img/ndvi.png" in r.text
