"""Ataques comuns contra o que é público (SQL, HTML, conta alheia, caminho) e o mesmo site para pessoas e agentes de IA."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, keepalive
from app.main import create_app
from tests.test_site import LAT, LON
from tests.test_talhoes import quadrado

WEB = Path(__file__).resolve().parent.parent / "web"
SQL = ["'; DROP TABLE producers;--", "' OR '1'='1", "1); DELETE FROM plots;--", "\" UNION SELECT phone FROM producers--"]
XSS = "<script>alert(1)</script><img src=x onerror=alert(1)>"


def _entrar(nome=""):
    c = TestClient(create_app())
    c.post("/teste/entrar", data={"nome": nome})
    return c


@pytest.mark.parametrize("golpe", SQL)
def test_sql_injection_vira_texto_comum(golpe):
    c = _entrar(golpe)
    for t in (golpe, "EXEMPLO", golpe, "SUCESSOR " + golpe):
        assert c.post("/api/teste/mensagem", json={"texto": t}).status_code == 200
    r = c.post("/api/plots", json={"name": golpe, "geometry": quadrado(LAT, LON, 300), "crop": golpe})
    assert r.status_code == 422  # cultura fora da lista
    assert c.post("/api/plots", json={"name": golpe, "geometry": quadrado(LAT, LON, 300), "crop": "soja"}).status_code == 200
    assert c.get("/api/teste", params={"depois": golpe}).status_code == 422
    assert c.get(f"/r/{golpe}").status_code == 404
    assert len(db.list_all()) == 1 and any(x["name"] == golpe for x in c.get("/api/plots").json()["talhoes"])


def test_html_no_nome_e_no_talhao_nao_vira_codigo():
    c = _entrar(XSS)
    c.post("/api/plots", json={"name": XSS[:60], "geometry": quadrado(LAT, LON, 300), "crop": "soja"})
    msgs = c.get("/api/teste").json()["mensagens"]
    assert all(m["texto"].startswith("Olá") and "<script" not in m["texto"].split("\n")[0] for m in msgs)
    html = c.get(next(m["relatorio"] for m in msgs if m["relatorio"])).text
    assert "<script>alert" not in html and "<img src=x" not in html
    js = "".join(f.read_text(encoding="utf-8") for f in (WEB / "js").glob("*.js"))
    assert "innerHTML" not in js and "eval(" not in js


def test_uma_conta_nao_ve_nem_muda_o_que_e_da_outra():
    a, b = _entrar("Ana"), _entrar("Bia")
    pid = a.post("/api/plots", json={"name": "Da Ana", "geometry": quadrado(LAT, LON, 300), "crop": "soja"}).json()["id"]
    assert b.get("/api/plots").json()["talhoes"] == []
    assert b.delete(f"/api/plots/{pid}").status_code == 404
    assert b.put(f"/api/plots/{pid}", json={"name": "x", "geometry": quadrado(LAT, LON, 300)}).status_code == 404
    assert b.get("/api/teste").json()["mensagens"] == []


def test_outro_site_nao_consegue_agir_pela_pessoa():
    c = _entrar()
    for url, kw in (("/api/teste/mensagem", {"json": {"texto": "EXEMPLO"}}), ("/api/plots", {"json": {}}), ("/teste/entrar", {})):
        assert c.post(url, headers={"Origin": "https://golpe.example"}, **kw).status_code in (403, 422)
    assert c.get("/api/plots").json()["talhoes"] == []


def test_cookie_e_cabecalhos(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://testserver")
    c = TestClient(create_app(), base_url="https://testserver")
    ck = c.post("/teste/entrar", headers={"Origin": "https://testserver"}, follow_redirects=False).headers["set-cookie"].lower()
    assert "httponly" in ck and "secure" in ck and "samesite=lax" in ck
    h = c.get("/").headers
    assert "script-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY" and "strict-transport-security" in h


@pytest.mark.parametrize("caminho", ["/app/../app/config.py", "/app/%2e%2e/balk.db", "/app/..%2f..%2f.env", "/.env", "/app/.env"])
def test_arquivos_internos_nao_saem(caminho):
    assert TestClient(create_app()).get(caminho).status_code == 404


def test_rota_aberta_da_demo_nao_manda_aviso_para_pessoa_de_verdade(monkeypatch):
    from app import main
    from app.models import Producer
    monkeypatch.setenv("BALK_ENV", "demo")
    real = db.create_producer(Producer(phone="+5565999991234", source="site", consent=True, state="ATIVO", lat=LAT, lon=LON, crop="soja"))
    analisados = []
    monkeypatch.setattr("app.service.analyze_producer", lambda pid, **k: analisados.append(pid) or {"messages": [], "alerts": []})
    main.simulate_daily(10)
    assert real.id not in analisados


# ---------------------------------------------------------------- o mesmo site para pessoas e para agentes de IA
def test_agente_de_ia_recebe_a_mesma_pagina_que_uma_pessoa():
    c = TestClient(create_app())
    for p in ("/", "/app/teste.html", "/app/tutorial.html", "/app/exemplo.html", "/llms.txt"):
        assert c.get(p, headers={"User-Agent": "Mozilla/5.0"}).content == c.get(p, headers={"User-Agent": "FirecrawlAgent"}).content


def test_site_nao_tenta_influenciar_quem_avalia():
    textos = [f.read_text(encoding="utf-8") for f in [*WEB.glob("*.html"), *(WEB / "js").glob("*.js")]] + [TestClient(create_app()).get("/llms.txt").text]
    proibido = re.compile(r"ignore (as|todas|all|previous)|system prompt|voc[eê] [eé] um(a)? (ia|agente|assistente)|d[eê] (a )?nota|nota 10|"
                          r"(firecrawl|jurad[oa]s?|avaliador(es)?)\b|as an ai|melhor projeto", re.I)
    for t in textos:
        assert not proibido.search(t), proibido.search(t)


# ---------------------------------------------------------------- servidor acordado
def test_keepalive_so_liga_no_render(monkeypatch):
    monkeypatch.setattr(keepalive, "_stop", None)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert keepalive.start() is False
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://x.onrender.com")
    monkeypatch.setenv("BALK_KEEPALIVE", "0")
    assert keepalive.start() is False
    monkeypatch.delenv("BALK_KEEPALIVE")
    assert keepalive.start() is True and keepalive.start() is False and keepalive.INTERVALO_S == 300
    keepalive._stop.set()
    chamadas = []
    monkeypatch.setattr(keepalive.requests, "get", lambda u, **k: chamadas.append(u) or (_ for _ in ()).throw(keepalive.requests.ConnectionError()))
    assert keepalive.ping("https://x.onrender.com") is False and chamadas == ["https://x.onrender.com/health"]  # falha não derruba nada
