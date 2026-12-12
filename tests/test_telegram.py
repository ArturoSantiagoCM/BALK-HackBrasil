"""Bot do Telegram no lugar do WhatsApp: vínculo número -> conversa, webhook com segredo, envio, demo pública e números
fictícios. Sem rede: a API do Telegram é trocada por uma função que só guarda o que seria enviado."""
import pytest
from fastapi.testclient import TestClient

from app import channels, config, db, webhooks
from app.channels import OUTBOX, TelegramChannel, get_channel
from app.delivery import deliver
from app.main import create_app

SEGREDO = "s" * 32
BASE = "https://balk-demo.exemplo.com.br"
CHAT, UID = 777001, 777001
FONE = "+5565999990000"


@pytest.fixture
def tg(monkeypatch):
    """Telegram configurado e a API trocada por uma lista de chamadas."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "BALK_demo_bot")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SEGREDO)
    calls = []

    class Resp:
        ok = True
        status_code = 200
        content = b"{}"

        def __init__(self, n):
            self.n = n

        def json(self):
            return {"ok": True, "result": {"message_id": self.n}}

    def fake_post(url, json=None, timeout=None, **kw):
        calls.append({"method": url.rsplit("/", 1)[1], "url": url, "json": json})
        return Resp(len(calls))

    monkeypatch.setattr(channels.requests, "post", fake_post)
    return calls


def _upd(n, **msg):
    base = {"chat": {"id": CHAT, "type": "private"}, "from": {"id": UID}}
    return {"update_id": n, "message": {**base, **msg}}


def test_com_o_token_o_whatsapp_sai_pelo_telegram(tg):
    assert isinstance(get_channel("whatsapp"), TelegramChannel)


def test_o_openwa_tem_prioridade(tg, monkeypatch):
    monkeypatch.setenv("OPENWA_URL", "http://gw.test:2785")
    monkeypatch.setenv("OPENWA_SESSION", "s1")
    monkeypatch.setenv("OPENWA_API_KEY", "k" * 20)
    assert get_channel("whatsapp").__class__.__name__ == "OpenWAChannel"


def test_sem_numero_vinculado_o_bot_pede_o_contato(tg):
    webhooks.process_telegram(_upd(1, text="/start site"))
    assert tg[-1]["method"] == "sendMessage"
    botao = tg[-1]["json"]["reply_markup"]["keyboard"][1][0]
    assert botao["request_contact"] is True and tg[-1]["json"]["chat_id"] == str(CHAT)


def test_contato_proprio_vincula_o_numero(tg):
    webhooks.process_telegram(_upd(2, contact={"phone_number": "556599990000", "user_id": UID}))
    assert db.telegram_chat(FONE) == str(CHAT)  # celular antigo sem o 9 vira o número com o 9
    assert db.telegram_phone(str(CHAT)) == FONE
    assert tg[-1]["json"]["reply_markup"] == {"remove_keyboard": True}


def test_contato_de_outra_pessoa_nao_vale(tg):
    webhooks.process_telegram(_upd(3, contact={"phone_number": "5565988887777", "user_id": 999}))
    assert db.telegram_chat("+5565988887777") is None
    assert "request_contact" in str(tg[-1]["json"])


def test_depois_do_vinculo_a_conversa_segue_o_fluxo_do_whatsapp(tg, monkeypatch):
    db.link_telegram(FONE, str(CHAT))
    recebidas = []
    monkeypatch.setattr(webhooks, "process_whatsapp", lambda m: recebidas.append(m) or [])
    webhooks.process_telegram(_upd(4, text="Oi"))
    webhooks.process_telegram(_upd(5, text="/start"))
    webhooks.process_telegram(_upd(6, location={"latitude": -12.54, "longitude": -55.72}))
    assert [m.text for m in recebidas] == ["Oi", "Oi", ""]
    assert recebidas[2].location == (-12.54, -55.72)
    assert {m.phone for m in recebidas} == {FONE} and recebidas[0].id == "tg-4"


def test_grupo_e_ignorado(tg):
    webhooks.process_telegram({"update_id": 7, "message": {"chat": {"id": -100, "type": "group"}, "from": {"id": UID},
                                                          "text": "Oi"}})
    assert tg == []


def test_conversa_real_do_comeco_ao_aceite(tg):
    db.link_telegram(FONE, str(CHAT))
    webhooks.process_telegram(_upd(8, text="Oi"))
    enviados = [c for c in tg if c["method"] == "sendMessage"]
    assert enviados and enviados[-1]["json"]["chat_id"] == str(CHAT)  # a resposta do cadastro foi pelo bot


def test_envio_para_numero_sem_vinculo_falha_sem_insistir(tg, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: (_ for _ in ()).throw(AssertionError("não deveria esperar")))
    r = deliver(None, "+5565911112222", "whatsapp", "código 123456", kind="codigo")
    assert not r["ok"] and "TelegramNotLinked" in r["error"] and tg == []


def test_envio_com_imagem_https(tg):
    db.link_telegram(FONE, str(CHAT))
    TelegramChannel().send(FONE, "Relatório", "https://x.test/mapa.png")
    assert [c["method"] for c in tg] == ["sendMessage", "sendPhoto"]
    assert tg[1]["json"] == {"chat_id": str(CHAT), "photo": "https://x.test/mapa.png"}


def test_numero_ficticio_nunca_sai_pelo_bot(tg):
    db.link_telegram("+5500900000001", str(CHAT))
    OUTBOX.clear()
    r = deliver(None, "+5500900000001", "whatsapp", "aviso de exemplo", kind="alerta")
    assert r["ok"] and tg == [] and OUTBOX[-1]["to"].endswith("5500900000001")


def _client(monkeypatch, **env):
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return TestClient(create_app())


def test_rota_confere_o_segredo(tg, monkeypatch):
    feitos = []
    monkeypatch.setattr(webhooks, "process_telegram", lambda u: feitos.append(u))
    c = _client(monkeypatch)
    assert c.post("/webhooks/telegram", json=_upd(9, text="Oi")).status_code == 401
    assert c.post("/webhooks/telegram", json=_upd(9, text="Oi"),
                  headers={"X-Telegram-Bot-Api-Secret-Token": "errado"}).status_code == 401
    r = c.post("/webhooks/telegram", json=_upd(9, text="Oi"), headers={"X-Telegram-Bot-Api-Secret-Token": SEGREDO})
    assert r.status_code == 200 and len(feitos) == 1


def test_na_demo_sem_segredo_a_rota_nao_aceita_nada(monkeypatch):
    c = _client(monkeypatch, BALK_ENV="demo", BALK_API_KEY="k" * 32, BALK_AUTH_SECRET="a" * 32)
    assert c.post("/webhooks/telegram", json=_upd(10, text="Oi")).status_code == 503


DEMO = dict(BALK_ENV="demo", BALK_API_KEY="k" * 32, BALK_AUTH_SECRET="a" * 32, PUBLIC_BASE_URL=BASE, DATA_MODE="simulado")


def test_demo_aceita_o_bot(tg, monkeypatch):
    for k, v in DEMO.items():
        monkeypatch.setenv(k, v)
    assert config.demo_problems() == []


def test_demo_recusa_bot_sem_segredo(tg, monkeypatch):
    for k, v in DEMO.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "curto")
    assert any("TELEGRAM_WEBHOOK_SECRET" in p for p in config.demo_problems())


def test_config_do_site_mostra_o_bot(tg, monkeypatch):
    cfg = _client(monkeypatch).get("/api/config").json()
    assert cfg["telegram"] == {"bot": "@BALK_demo_bot", "link": "https://t.me/BALK_demo_bot?start=site",
                               "link_teste": "https://t.me/BALK_demo_bot?start=teste"}


def test_sem_o_usuario_do_bot_a_pagina_nao_mostra_as_instrucoes(tg, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "")
    assert _client(monkeypatch).get("/api/config").json()["telegram"] is None


def test_ready_mostra_o_telegram(tg, monkeypatch):
    c = _client(monkeypatch, BALK_API_KEY="k" * 32)
    assert c.get("/ready", headers={"X-API-Key": "k" * 32}).json()["canais"]["whatsapp"] == "telegram"


def test_excluir_o_produtor_apaga_o_vinculo(tg):
    from app.models import Producer
    p = db.create_producer(Producer(phone=FONE, channel="whatsapp", consent=True))
    db.link_telegram(FONE, str(CHAT))
    db.delete_producer(p.id)
    assert db.telegram_chat(FONE) is None


def test_negrito_do_whatsapp_vira_html_e_o_resto_e_escapado():
    assert channels.telegram_html("*BALK · sua lavoura*\nNota <80> & alta") == "<b>BALK · sua lavoura</b>\nNota &lt;80&gt; &amp; alta"
