"""WhatsApp pela Twilio (Sandbox): envio, webhook com assinatura, demo pública e números fictícios. Sem rede: a API da
Twilio é trocada por uma função que só guarda o que seria enviado."""
import pytest
from fastapi.testclient import TestClient

from app import channels, config, security, webhooks
from app.channels import OUTBOX, TwilioWhatsAppChannel, get_channel
from app.delivery import deliver
from app.main import create_app

SID, TOKEN = "AC" + "1" * 32, "t" * 32
BASE = "https://balk-demo.exemplo.com.br"


@pytest.fixture
def twilio(monkeypatch):
    """Twilio configurada e a API trocada por uma lista; sem a espera de 3 s entre mensagens."""
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", SID)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("TWILIO_WHATSAPP_FROM", "+14155238886")
    monkeypatch.setenv("TWILIO_SANDBOX_JOIN", "join verde-campo")
    monkeypatch.setattr(TwilioWhatsAppChannel, "MIN_GAP_S", 0.0)
    channels.TWILIO_WA_ADDR.clear()
    sent = []

    class Resp:
        ok = True

        def __init__(self, n):
            self.n = n

        def raise_for_status(self):
            pass

        def json(self):
            return {"sid": f"SM{self.n}"}

    def fake_post(url, timeout=None, auth=None, data=None, **kw):
        sent.append({"url": url, "auth": auth, "data": dict(data)})
        return Resp(len(sent) - 1)

    monkeypatch.setattr(channels.requests, "post", fake_post)
    return sent


def test_remetente_ganha_o_prefixo_whatsapp(monkeypatch):
    monkeypatch.setenv("TWILIO_WHATSAPP_FROM", "+14155238886")
    assert config.twilio_whatsapp_from() == "whatsapp:+14155238886"
    monkeypatch.setenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    assert config.twilio_whatsapp_from() == "whatsapp:+14155238886"


def test_com_a_twilio_configurada_o_whatsapp_sai_por_ela_em_qualquer_modo(twilio):
    assert isinstance(get_channel("whatsapp"), TwilioWhatsAppChannel)
    assert get_channel("sms").name == "console"  # SMS continua no simulador (sem TWILIO_FROM e em modo simulado)


def test_o_openwa_tem_prioridade_sobre_a_twilio(twilio, monkeypatch):
    monkeypatch.setenv("OPENWA_URL", "http://gw.test:2785")
    monkeypatch.setenv("OPENWA_SESSION", "s1")
    monkeypatch.setenv("OPENWA_API_KEY", "k" * 20)
    assert get_channel("whatsapp").__class__.__name__ == "OpenWAChannel"


def test_envio_monta_o_pedido_da_twilio(twilio):
    mid = TwilioWhatsAppChannel().send("+5565999990000", "Oi", "https://x.test/mapa.png")
    assert mid == "SM0"
    p = twilio[0]
    assert p["url"] == f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Messages.json"
    assert p["auth"] == (SID, TOKEN)
    assert p["data"] == {"From": "whatsapp:+14155238886", "To": "whatsapp:+5565999990000", "Body": "Oi",
                         "MediaUrl": "https://x.test/mapa.png"}


def test_imagem_sem_https_nao_vai_porque_a_twilio_nao_alcanca(twilio):
    TwilioWhatsAppChannel().send("+5565999990000", "Oi", "http://localhost:8000/mapa.png")
    assert "MediaUrl" not in twilio[0]["data"]


def test_texto_longo_e_cortado_no_limite_da_twilio(twilio):
    TwilioWhatsAppChannel().send("+5565999990000", "a" * 2000)
    assert len(twilio[0]["data"]["Body"]) == 1600


def test_webhook_le_texto_e_guarda_o_endereco_sem_o_9_para_responder(twilio):
    msgs = webhooks.parse_twilio_whatsapp({"From": "whatsapp:+556599990000", "Body": "Oi", "MessageSid": "SMa"})
    assert len(msgs) == 1 and msgs[0].phone == "+5565999990000" and msgs[0].text == "Oi"
    TwilioWhatsAppChannel().send(msgs[0].phone, "Olá")
    assert twilio[0]["data"]["To"] == "whatsapp:+556599990000"  # responde no endereço exato de quem escreveu


def test_webhook_le_o_pin_de_localizacao():
    msgs = webhooks.parse_twilio_whatsapp({"From": "whatsapp:+5565999990000", "Body": "", "MessageSid": "SMb",
                                           "Latitude": "-12.54", "Longitude": "-55.72"})
    assert msgs[0].location == (-12.54, -55.72) and msgs[0].text == ""


def test_webhook_ignora_o_que_nao_e_whatsapp():
    assert webhooks.parse_twilio_whatsapp({"From": "+5565999990000", "Body": "Oi", "MessageSid": "SMc"}) == []
    assert webhooks.parse_twilio_whatsapp({"From": "whatsapp:+5565999990000", "Body": "Oi"}) == []


def _client(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    return TestClient(create_app())


def test_rota_do_webhook_confere_a_assinatura(twilio, monkeypatch):
    chamadas = []
    monkeypatch.setattr(webhooks, "process_whatsapp", lambda m: chamadas.append(m))
    c = _client(monkeypatch)
    form = {"From": "whatsapp:+5565999990000", "Body": "Oi", "MessageSid": "SMd"}
    r = c.post("/webhooks/twilio-whatsapp", data=form, headers={"X-Twilio-Signature": "errada"})
    assert r.status_code == 401 and chamadas == []
    sig = security.twilio_signature(BASE + "/webhooks/twilio-whatsapp", form, TOKEN)
    r = c.post("/webhooks/twilio-whatsapp", data=form, headers={"X-Twilio-Signature": sig})
    assert r.status_code == 200 and "<Response>" in r.text
    assert len(chamadas) == 1 and chamadas[0].text == "Oi"


def test_na_demo_sem_token_o_webhook_nao_aceita_nada(monkeypatch):
    monkeypatch.setenv("BALK_ENV", "demo")
    monkeypatch.setenv("BALK_API_KEY", "k" * 32)
    monkeypatch.setenv("BALK_AUTH_SECRET", "s" * 32)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    c = TestClient(create_app())
    r = c.post("/webhooks/twilio-whatsapp", data={"From": "whatsapp:+5565999990000", "Body": "Oi", "MessageSid": "SMe"})
    assert r.status_code == 503


DEMO = dict(BALK_ENV="demo", BALK_API_KEY="k" * 32, BALK_AUTH_SECRET="s" * 32, PUBLIC_BASE_URL=BASE, DATA_MODE="simulado")


def test_demo_aceita_o_whatsapp_do_sandbox(twilio, monkeypatch):
    for k, v in DEMO.items():
        monkeypatch.setenv(k, v)
    assert config.demo_problems() == []


@pytest.mark.parametrize("extra,trecho", [
    (dict(TWILIO_FROM="+15550001111"), "TWILIO_FROM"),
    (dict(TWILIO_WHATSAPP_FROM=""), "TWILIO_WHATSAPP_FROM"),
    (dict(TWILIO_AUTH_TOKEN=""), "TWILIO_AUTH_TOKEN"),
])
def test_demo_recusa_sms_real_ou_twilio_incompleta(twilio, monkeypatch, extra, trecho):
    for k, v in {**DEMO, **extra}.items():
        monkeypatch.setenv(k, v)
    assert any(trecho in p for p in config.demo_problems())


def test_numero_ficticio_nunca_sai_pela_twilio(twilio):
    OUTBOX.clear()
    r = deliver(None, "+5500900000001", "whatsapp", "aviso de exemplo", kind="alerta")
    assert r["ok"] and twilio == []  # nada foi para a Twilio
    assert OUTBOX[-1]["to"].endswith("5500900000001")  # foi para o simulador


def test_numero_real_sai_pela_twilio(twilio):
    r = deliver(None, "+5565999990000", "whatsapp", "Oi", kind="reply")
    assert r["ok"] and r["channel"] == "whatsapp" and twilio[0]["data"]["To"] == "whatsapp:+5565999990000"


def test_config_do_site_mostra_as_instrucoes_do_sandbox(twilio, monkeypatch):
    c = _client(monkeypatch)
    cfg = c.get("/api/config").json()
    assert cfg["whatsapp_sandbox"] == {"numero": "+1 415 523 8886", "frase": "join verde-campo",
                                       "link": "https://wa.me/14155238886?text=join%20verde-campo"}


def test_sem_a_frase_de_entrada_a_pagina_nao_mostra_o_sandbox(twilio, monkeypatch):
    monkeypatch.setenv("TWILIO_SANDBOX_JOIN", "")
    c = _client(monkeypatch)
    assert c.get("/api/config").json()["whatsapp_sandbox"] is None


def test_ready_mostra_o_whatsapp_pela_twilio(twilio, monkeypatch):
    monkeypatch.setenv("BALK_API_KEY", "k" * 32)
    c = _client(monkeypatch)
    r = c.get("/ready", headers={"X-API-Key": "k" * 32}).json()
    assert r["canais"]["whatsapp"] == "twilio"
