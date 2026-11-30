"""Cadastro pelo município (sem pin e sem talhão): o produtor recebe o relatório do clima dos próximos dias, e o pin
mandado depois libera a análise da lavoura."""
from datetime import date, datetime

import pytest

import app.ingest.conversation as cv
from app import db, schedule, webhooks
from app.message import render
from app.message.templates import Report, weather_days

TEL = "5565999990802"


@pytest.fixture
def enviados(monkeypatch):
    monkeypatch.setattr(cv, "geocode", lambda *a, **k: (-12.545, -55.711))
    out = []
    monkeypatch.setattr(webhooks, "deliver",
                        lambda pid, phone, ch, text, **k: (out.append({"kind": k.get("kind"), "text": text, **k}),
                                                           {"ok": True, "channel": ch})[1])
    return out


def _cadastro_municipio():
    for i, t in enumerate(["oi", "sim", "Sorriso MT", "soja", "20/10"]):
        webhooks.process_whatsapp(webhooks.Incoming(f"m-{i}", TEL, t))


def test_cadastro_pelo_municipio_recebe_o_clima_dos_proximos_dias(enviados):
    _cadastro_municipio()
    assert enviados[-2]["text"] == cv.DONE_MUNI  # não promete a análise da área
    rel = enviados[-1]
    assert rel["kind"] == "report" and "clima no seu município" in rel["text"] and "MAPA" in rel["text"]
    assert "Próxima análise: amanhã" in rel["text"] and "engenheiro agrônomo" in rel["text"]
    assert len(rel["sms_text"]) <= 160 and "MAPA" in rel["sms_text"]
    assert db.report_last_sent(db.get_producer_by_phone(TEL).id)


def test_pin_depois_do_cadastro_libera_a_analise_da_lavoura(enviados):
    _cadastro_municipio()
    enviados.clear()
    webhooks.process_whatsapp(webhooks.Incoming("m-pin", TEL, "", location=(-12.55, -55.72)))
    assert enviados[0]["text"] == cv.PIN_OK
    assert enviados[1]["kind"] == "report" and "/100" in enviados[1]["text"]
    assert db.get_producer_by_phone(TEL).location_precision == "ponto"


def test_analise_periodica_tambem_chega_para_quem_e_do_municipio(enviados, monkeypatch):
    _cadastro_municipio()
    p = db.get_producer_by_phone(TEL)
    db.mark_report_sent(p.id, "2026-11-20")
    from app.channels import OUTBOX
    OUTBOX.clear()
    monkeypatch.setattr("app.delivery.BACKOFF_S", 0)
    feitos = schedule.run_periodic_reports(datetime(2026, 11, 27, 5, 0, tzinfo=schedule.BRT))
    assert [f["producer_id"] for f in feitos] == [p.id]
    assert any("clima no seu município" in m["text"] for m in OUTBOX)


def test_resumo_por_dia():
    horas = [{"time": f"2026-11-30T{h:02d}:00", "temp": 15 + h, "rain_mm": 0.5, "wind_kmh": h} for h in range(24)]
    horas += [{"time": "2026-11-29T12:00", "temp": 99, "rain_mm": 9, "wind_kmh": 99}]  # ontem: fora
    d = weather_days(horas, date(2026, 11, 30))
    assert len(d) == 1 and d[0]["tmin"] == 15 and d[0]["tmax"] == 38 and d[0]["chuva_mm"] == 12 and d[0]["vento_kmh"] == 23
    txt = render(Report(ranking=[], stats=None, only_weather=True, weather_days=d), "whatsapp", "pt")
    assert "seg 30/11: 15 a 38 °C, chuva 12 mm" in txt
