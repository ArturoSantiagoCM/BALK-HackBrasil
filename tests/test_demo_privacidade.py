"""Demo pública: as rotas do simulador são abertas, então não podem mostrar quem se cadastrou de verdade
(site ou Telegram). Regulamento do Hack Brasil, item 6.9: a demo não expõe dados pessoais reais de terceiros."""
from fastapi.testclient import TestClient

from app import db
from app.channels import OUTBOX
from app.main import create_app
from app.models import Producer

DEMO = dict(BALK_ENV="demo", BALK_API_KEY="k" * 32, BALK_AUTH_SECRET="a" * 32,
            PUBLIC_BASE_URL="https://balk.exemplo", DATA_MODE="simulado")
FICTICIO = "+5500900000001"
REAL_TG = "+5511912345678"
REAL_SITE = "+5511987654321"


def _client(monkeypatch):
    for k, v in DEMO.items():
        monkeypatch.setenv(k, v)
    return TestClient(create_app())


def _base():
    fic =db.create_producer(Producer(phone=FICTICIO, channel="whatsapp", source="coop_demo", consent=True))
    tg = db.create_producer(Producer(phone=REAL_TG, channel="whatsapp", consent=True, name="Pessoa Real"))
    db.link_telegram(REAL_TG, "424242")
    site = db.create_producer(Producer(phone=REAL_SITE, channel="whatsapp", source="site", consent=True))
    return fic, tg, site


def test_listas_do_simulador_nao_mostram_pessoas_reais(monkeypatch):
    c = _client(monkeypatch)
    _base()
    fones = [p["phone"] for p in c.get("/producers").json()]
    assert fones == [FICTICIO]
    estado = c.get("/demo/estado").json()
    assert [p["phone"] for p in estado["produtores"]] == [FICTICIO]
    assert "Pessoa Real" not in str(estado)


def test_simulador_nao_fala_em_nome_de_pessoa_real(monkeypatch):
    c = _client(monkeypatch)
    _base()
    for fone in (REAL_TG, REAL_SITE):
        r = c.post("/simulate", json={"phone": fone, "text": "SAIR", "channel": "whatsapp"})
        assert r.status_code == 403
    assert c.post("/simulate", json={"phone": "+5500900002222", "text": "Oi", "channel": "whatsapp"}).status_code == 200


def test_outbox_mapa_e_logistica_escondem_pessoas_reais(monkeypatch):
    c = _client(monkeypatch)
    fic, tg, site = _base()
    OUTBOX.clear()
    OUTBOX.extend([{"seq": 1, "to": REAL_SITE, "text": "relatório"}, {"seq": 2, "to": FICTICIO, "text": "aviso"}])
    assert [m["to"] for m in c.get("/outbox").json()] == [FICTICIO]
    assert c.get(f"/maps/{tg.id}.png").status_code == 404
    assert c.post("/logistics/plan", json={"producer_id": site.id, "lat": -12.5, "lon": -55.7}).status_code == 404
    OUTBOX.clear()
