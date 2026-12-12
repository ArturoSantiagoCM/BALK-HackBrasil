"""Um domínio só, metadados completos, dados estruturados iguais ao que está na tela e o teste funcionando pelo domínio público."""
import html
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import create_app

WEB = Path(__file__).resolve().parent.parent / "web"
W = config.SITE_OFICIAL
PAGINAS = sorted(WEB.glob("*.html"))


def _demo(monkeypatch):
    monkeypatch.setenv("SITE_URL", W)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://balk-demo.onrender.com")


def test_teste_abre_pelo_dominio_publico(monkeypatch):
    _demo(monkeypatch)
    c = TestClient(create_app(), base_url="https://balk-demo.onrender.com")  # o repasse troca o Host; o navegador manda o Origin público
    r = c.post("/teste/entrar", headers={"Origin": W}, follow_redirects=False)
    assert r.status_code == 200 and "balk_session=" in r.headers["set-cookie"]  # sem 303: o repasse o seguiria e perderia o cookie
    assert 'http-equiv="refresh" content="0;url=/app/tutorial.html"' in r.text
    direto = TestClient(create_app(), base_url="https://balk-demo.onrender.com")
    assert direto.post("/teste/entrar", headers={"Origin": "https://balk-demo.onrender.com"}, follow_redirects=False).status_code == 303
    assert c.post("/api/teste/mensagem", json={"texto": "EXEMPLO"}, headers={"Origin": W}).status_code == 200
    assert c.post("/teste/entrar", headers={"Origin": "https://golpe.workers.dev"}, follow_redirects=False).status_code == 403


def test_robots_sitemap_e_llms_usam_so_o_dominio_publico(monkeypatch):
    _demo(monkeypatch)
    c = TestClient(create_app())
    for p in ("/robots.txt", "/sitemap.xml", "/llms.txt"):
        t = c.get(p).text
        assert W in t and "onrender.com" not in t, p
    for p in ("/", "/health", "/robots.txt", "/sitemap.xml", "/llms.txt", "/app/teste.html"):
        assert c.head(p).status_code == 200, p


@pytest.mark.parametrize("f", PAGINAS, ids=lambda f: f.stem)
def test_metadados_de_cada_pagina(f):
    s = f.read_text(encoding="utf-8")
    url = W + ("/" if f.stem == "index" else f"/app/{f.name}")
    assert s.count(f'<link rel="canonical" href="{url}">') == 1 and f'property="og:url" content="{url}"' in s
    for m in ('name="description"', 'property="og:image"', 'property="og:title"', 'name="twitter:card"', 'name="twitter:image"'):
        assert s.count(m) == 1, m
    assert (WEB / "assets" / "compartilhar.png").stat().st_size < 300_000


def test_dados_estruturados_dizem_o_mesmo_que_a_pagina():
    s = (WEB / "index.html").read_text(encoding="utf-8")
    g = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', s, re.S).group(1))["@graph"]
    assert {x["@type"] for x in g} == {"Organization", "WebSite", "SoftwareApplication", "FAQPage"}
    faq = next(x for x in g if x["@type"] == "FAQPage")["mainEntity"]
    tela = list(zip(re.findall(r"<dt>(.*?)</dt>", s), re.findall(r"<dd>(.*?)</dd>", s)))
    assert [(q["name"], q["acceptedAnswer"]["text"]) for q in faq] == [(html.unescape(a), html.unescape(b)) for a, b in tela]
    assert "aggregateRating" not in s and '"review"' not in s  # nenhuma avaliação inventada
