"""Conta de teste sem telefone, área de exemplo, três jeitos de escolher o local e o que um agente de IA lê no site."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, exemplo, teste, webhooks
from app.delivery import deliver
from app.ingest.conversation import TEST_NO_INVITE, handle_message
from app.main import create_app
from tests.test_telegram import CHAT, FONE, _upd, tg  # noqa: F401

WEB = Path(__file__).resolve().parent.parent / "web"


@pytest.fixture
def c():
    return TestClient(create_app())


def _entrar(c):
    r = c.post("/teste/entrar", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/tutorial.html"
    return db.list_all()[-1]


def _textos(c):
    return [m["texto"] for m in c.get("/api/teste").json()["mensagens"] if m["de"] == "balk"]


# ---------------------------------------------------------------- site
def test_um_clique_abre_a_conta_sem_pedir_nada(c):
    p = _entrar(c)
    assert db.is_test_phone(p.phone) and p.state == "PEDE_LOCAL" and p.consent and db.has_consent(p.phone, "dados_localizacao")
    assert c.get("/api/me").json()["teste"] is True
    _entrar(c)
    assert len(db.list_all()) == 1  # clicar de novo retoma a mesma conta


def test_exemplo_pela_conversa_do_site_entrega_nota_e_relatorio(c):
    _entrar(c)
    assert c.post("/api/teste/mensagem", json={"texto": "EXEMPLO"}).status_code == 200
    d = c.get("/api/teste").json()
    assert d["estado"] == "ATIVO" and not d["ocupado"]
    assert "Embrapa" in _textos(c)[0] and "bom para a soja" in _textos(c)[1] and "/r/" in _textos(c)[1]
    rel = next(m["relatorio"] for m in d["mensagens"] if m["relatorio"])
    html = c.get(rel).text
    assert "Sentinel-2" in html and "argila 41%" in html  # o pacote guardado é o dado real


def test_coordenadas_pela_conversa(c):
    _entrar(c)
    for t in ("-12.5400, -55.7200", "soja", "não sei"):
        c.post("/api/teste/mensagem", json={"texto": t})
    p = db.list_all()[0]
    assert (p.state, p.lat, p.lon) == ("ATIVO", -12.54, -55.72) and "Eu olhei" in _textos(c)[-1]
    c.post("/api/teste/mensagem", json={"texto": "EXEMPLO"})
    assert len(db.list_plots(p.id)) == 1
    c.post("/api/teste/mensagem", json={"texto": "-15.5, -47.7"})  # outro ponto troca o local e não repete as perguntas
    assert db.list_plots(p.id) == [] and db.get_producer(p.id).lat == -15.5 and "Eu olhei" in _textos(c)[-1]


def test_talhao_salvo_no_mapa_conclui_o_teste(c):
    _entrar(c)
    c.post("/api/teste/mensagem", json={"texto": "MAPA"})
    assert "/m/" in _textos(c)[0]
    x = c.get("/api/config").json()["exemplo"]
    r = c.post("/api/plots", json={"name": x["nome"], "geometry": x["geometry"], "crop": x["cultura"], "planting_date": x["plantio"]})
    assert r.status_code == 200 and r.json()["relatorio_a_caminho"] is True
    assert "Eu olhei" in _textos(c)[-1]


def test_conversa_do_site_e_so_da_conta_de_teste(c):
    assert c.get("/api/teste").status_code == 401 and c.post("/api/teste/mensagem", json={"texto": "oi"}).status_code == 401


def test_conta_de_teste_nao_manda_mensagem_para_terceiros(c):
    p = _entrar(c)
    assert c.post("/api/contacts", json={"phone": "65999990001"}).status_code == 403
    exemplo.aplicar(p.id)
    r = handle_message(p.phone, "SUCESSOR 65999990001")
    assert r.text == TEST_NO_INVITE and r.notify == [] and db.list_contacts(p.id) == []


def test_contas_vencidas_sao_apagadas(c):
    p = _entrar(c)
    assert teste.limpar() == 0
    assert teste.limpar(datetime.now() + timedelta(days=8)) == 1 and db.get_producer(p.id) is None


# ---------------------------------------------------------------- Telegram
def _ultimo(tg):
    return [x["json"] for x in tg if x["method"] == "sendMessage"][-1]


def test_link_do_site_liga_o_bot_sem_telefone(c, tg):
    p = _entrar(c)
    link = c.post("/api/teste/telegram", json={}).json()["link"]
    payload = link.split("start=")[1]
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", payload)  # limite do Telegram
    webhooks.process_telegram(_upd(1, text=f"/start {payload}"))
    assert db.telegram_chat(p.phone) == str(CHAT)
    m = _ultimo(tg)
    assert "Eu olhei" in m["text"] and m["reply_markup"]["keyboard"][0][0]["text"] == "OI"  # abriu, já recebeu a análise
    tg.clear()
    webhooks.process_telegram(_upd(2, text="Oi"))
    assert "Eu olhei" in _ultimo(tg)["text"]
    assert any("Eu olhei" in t for t in _textos(c))  # o site mostra a mesma conversa


def _enviados(tg):
    return [x["json"]["text"] for x in tg if x["method"] == "sendMessage"]


@pytest.mark.parametrize("primeira", ["/start teste", "/start", "Oi", "bom dia"])
def test_primeira_mensagem_no_bot_ja_traz_a_analise_com_o_nome(tg, primeira):
    u = _upd(1, text=primeira)
    u["message"]["from"]["first_name"] = "Maria <b>"
    webhooks.process_telegram(u)
    ola, analise, aceite = _enviados(tg)
    assert ola.startswith("Olá, Maria!") and analise.startswith("Olá, Maria!") and "bom para a soja" in analise
    corpo, link = analise.split("\n\nCaso queira ver a análise aprofundada entre nesse link abaixo:\n")
    assert not any(x.isdigit() for x in corpo) and link.startswith("http") and "/r/" in link
    assert "Responda SIM" in aceite
    p = db.list_all()[0]
    assert not p.consent and p.state == "INICIO" and p not in db.list_active()  # sem aceite, nada é enviado depois


def test_depois_do_sim_escolhe_o_proprio_local(tg):
    for i, t in enumerate(["Oi", "SIM"]):
        webhooks.process_telegram(_upd(i, text=t))
    assert "Latitude e longitude" in _ultimo(tg)["text"]
    webhooks.process_telegram(_upd(3, text="-23.1998, -51.1736"))
    assert _ultimo(tg)["reply_markup"]["keyboard"][0][0]["text"] == "Soja"
    webhooks.process_telegram(_upd(4, text="Soja"))
    webhooks.process_telegram(_upd(5, text="Não sei"))
    assert "Eu olhei" in _ultimo(tg)["text"]


def test_reenvio_do_telegram_nao_repete_nem_duplica_a_conta(tg):
    for _ in range(2):
        webhooks.process_telegram(_upd(1, text="Oi"))
    assert len(db.list_all()) == 1 and len(_enviados(tg)) == 3


def test_criar_conta_pede_o_numero(tg):
    webhooks.process_telegram(_upd(1, text="Oi"))
    webhooks.process_telegram(_upd(2, text="CRIAR CONTA"))
    assert "request_contact" in str(tg[-1]["json"])


def test_oi_de_quem_ja_tem_lavoura_traz_a_analise_na_hora(tg):
    from app.models import Producer
    p = db.create_producer(Producer(phone=FONE, consent=True, state="ATIVO", name="Seu João Pereira"))
    db.link_telegram(FONE, str(CHAT))
    exemplo.aplicar(p.id)
    webhooks.process_telegram(_upd(1, text="Oi"))
    assert all(t.startswith("Olá, Seu João!") for t in _enviados(tg)) and "Eu olhei" in _enviados(tg)[-1]


def test_nome_no_formulario_do_teste_aparece_na_mensagem(c):
    c.post("/teste/entrar", data={"nome": "Ana http://golpe.com 123"})
    c.post("/api/teste/mensagem", json={"texto": "Oi"})
    assert all(t.startswith("Olá, Ana!") for t in _textos(c)) and "golpe" not in "".join(_textos(c))


def test_nenhuma_mensagem_de_relatorio_ou_aviso_usa_numero():
    from app.message import simples
    from app.message.templates import Report, render
    from app.models import SpatialStats, Viability
    from tests.test_message import todos_os_alertas
    for a in todos_os_alertas():
        corpo = render(a, "whatsapp", "pt").rsplit("\n", 1)[0]
        assert not any(x.isdigit() for x in corpo), corpo
    st = SpatialStats(area_ha=7, ndvi_mean=0.5, erosion_class="alto", weak_area_pct=40, weak_area_dir="N")
    for f in ("temp_media_c", "chuva_mm", "declive_pct", "argila_pct", "ph", "geadas_ciclo", "ndvi_regular", "dados"):
        for nota in (30, 60, 90):
            v = Viability(crop="cafe", score=nota, factors={f: 0.3}, limiting_factor=f, orientation="x", confidence="baixa")
            for pref in ("cafe", None):
                t = simples.relatorio(Report(ranking=[v], stats=st, crop_pref=pref, relations={"atencao_agua": True, "cena_antiga": True, "idade_cena_dias": 40}))
                assert not any(x.isdigit() for x in t) and "{" not in t and "None" not in t


def test_teste_nao_toma_o_lugar_da_conta_de_verdade(tg):
    db.link_telegram(FONE, str(CHAT))
    webhooks.process_telegram(_upd(1, text="/start teste"))
    assert db.telegram_phone(str(CHAT)) == FONE


def test_conta_de_teste_so_no_site_nao_usa_canal_de_envio(tg):
    p = teste.criar(True)
    assert deliver(p.id, p.phone, "whatsapp", "oi", kind="reply", sms_text="oi")["channel"] == "site" and tg == []


# ---------------------------------------------------------------- área de exemplo
def test_produtor_com_talhao_proprio_nao_recebe_o_exemplo():
    from app.models import Producer
    p = db.create_producer(Producer(phone=FONE, consent=True, state="ATIVO"))
    db.create_plot(p.id, "Meu", {"type": "Polygon", "coordinates": [[[-50, -20], [-49.99, -20], [-49.99, -19.99], [-50, -20]]]}, 50)
    assert not handle_message(FONE, "EXEMPLO").became_active and len(db.list_plots(p.id)) == 1


def test_cena_velha_volta_para_a_busca_normal(tmp_path):
    g = exemplo.area()["geometry"]
    cena = datetime.fromisoformat(json.loads((exemplo.PASTA / "meta.json").read_text())["scene_date"])
    assert exemplo.copiar_pacote(g, tmp_path / "a", cena + timedelta(days=30))
    assert not exemplo.copiar_pacote(g, tmp_path / "b", cena + timedelta(days=70))


# ---------------------------------------------------------------- o que um agente lê
def test_robots_sitemap_e_llms(c):
    assert "Sitemap:" in c.get("/robots.txt").text and "Disallow: /app" not in c.get("/robots.txt").text
    locs = re.findall(r"<loc>(.*?)</loc>", c.get("/sitemap.xml").text)
    for u in locs:
        r = c.get(u.replace("http://localhost:8000", ""))
        assert r.status_code == 200 and "noindex" not in r.text, u
    t = c.get("/llms.txt").text
    assert "EXEMPLO" in t and "-51.1736" in t and "futuro" in t


@pytest.mark.parametrize("pagina", ["index", "teste", "tutorial", "exemplo"])
def test_paginas_do_fluxo_dizem_tudo_sem_javascript(pagina):
    html = (WEB / f"{pagina}.html").read_text(encoding="utf-8")
    assert html.count("<h1") == 1 and 'name="description"' in html and "width=device-width" in html
    assert "/app/teste.html" in html and "Telegram" in html
    assert "<script>" not in html  # a CSP proíbe script dentro da página


def test_scripts_so_usam_elementos_que_existem():
    """A demo da home já parou inteira por causa de um id que tinha saído do HTML."""
    for pagina, scripts in {"index": ["index"], "tutorial": ["tutorial"], "mapa": ["mapa", "mapa-atalhos"], "meus": ["meus"], "cadastro": ["cadastro"]}.items():
        ids = set(re.findall(r'id="([^"]+)"', (WEB / f"{pagina}.html").read_text(encoding="utf-8")))
        for s in scripts:
            usados = set(re.findall(r'\$\("([^"]+)"\)', (WEB / "js" / f"{s}.js").read_text(encoding="utf-8")))
            assert usados <= ids, (pagina, usados - ids)
