"""Demo com o celular-ponte (SMS Gateway for Android): o único canal real liberado em BALK_ENV=demo.

O site manda o código por SMS, o produtor do site fica com o canal SMS, e os produtores fictícios (DDD 00) nunca saem
pelo chip. As chamadas ao app do celular são trocadas por respostas no formato documentado (nada sai de verdade).
"""
import pytest

from app import channels, config, db, schedule
from app.ingest.conversation import SMS_OK
from tests.test_seguranca import DEMO_ENV, _app

SMS_ENV = dict(SMSGATE_URL="https://api.sms-gate.app/3rdparty/v1", SMSGATE_USER="u", SMSGATE_PASSWORD="p",
               SMSGATE_WEBHOOK_KEY="chave-do-app")


class _Resp:
    status_code, ok = 200, True

    def json(self):
        return {"id": "sg-1"}

    def raise_for_status(self):
        pass


@pytest.fixture
def chip(monkeypatch):
    enviados = []

    def fake_post(url, json=None, auth=None, timeout=None, **kw):
        enviados.append(json)
        return _Resp()

    monkeypatch.setattr(channels.requests, "post", fake_post)
    monkeypatch.setattr("app.delivery.BACKOFF_S", 0)
    return enviados


def test_demo_sobe_com_o_celular_ponte(monkeypatch, chip):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV)
    assert c.get("/health").status_code == 200


@pytest.mark.parametrize("falta", ["SMSGATE_USER", "SMSGATE_PASSWORD", "SMSGATE_WEBHOOK_KEY"])
def test_demo_recusa_celular_ponte_incompleto(monkeypatch, falta):
    with pytest.raises(RuntimeError, match="BALK_ENV=demo com pendências"):
        _app(monkeypatch, **DEMO_ENV, **{**SMS_ENV, falta: ""})


def test_demo_continua_recusando_whatsapp_e_twilio(monkeypatch):
    for extra in (dict(OPENWA_URL="http://openwa:2785"), dict(TWILIO_ACCOUNT_SID="AC1")):
        with pytest.raises(RuntimeError, match="BALK_ENV=demo com pendências"):
            _app(monkeypatch, **DEMO_ENV, **SMS_ENV, **extra)


def test_canal_do_site(monkeypatch):
    assert config.site_channel() == "whatsapp"  # sem nada configurado: o simulador mostra como WhatsApp
    for k, v in SMS_ENV.items():
        monkeypatch.setenv(k, v)
    assert config.site_channel() == "sms"
    monkeypatch.setenv("OPENWA_URL", "http://openwa:2785")
    assert config.site_channel() == "whatsapp"  # havendo WhatsApp de verdade, ele tem preferência


def test_codigo_do_site_vai_por_sms_e_o_produtor_fica_no_sms(monkeypatch, chip):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV)
    r = c.post("/api/signup/start", json={"name": "Ana", "phone": "65 99999-0101", "consent_dados": True,
                                          "consent_mensagens": True})
    assert r.status_code == 200 and r.json()["canal"] == "sms"
    assert chip and chip[-1]["phoneNumbers"] == ["+5565999990101"]
    codigo = next(w for w in chip[-1]["textMessage"]["text"].split() if w.rstrip(".").isdigit() and len(w.rstrip(".")) == 6)
    r = c.post("/api/signup/verify", json={"phone": "65 99999-0101", "code": codigo.rstrip(".")})
    assert r.status_code == 200
    assert db.get_producer_by_phone("+5565999990101").channel == "sms"


def test_produtor_ficticio_nunca_sai_pelo_chip(monkeypatch, chip):
    for k, v in {**DEMO_ENV, **SMS_ENV}.items():
        monkeypatch.setenv(k, v)
    from app.delivery import deliver
    r = deliver(None, "+5500900000001", "sms", "teste", kind="reply")
    assert r["ok"] and chip == []  # foi para o console (simulador), não para o celular
    deliver(None, "+5565999990102", "sms", "teste", kind="reply")
    assert len(chip) == 1


def test_mensagens_do_sms_nao_mandam_para_o_whatsapp():
    assert "WhatsApp" not in SMS_OK and "MAPA" in SMS_OK and len(SMS_OK) <= 160


def test_produtor_de_sms_recebe_o_aviso_curto_da_proxima_analise():
    msgs = [{"text": "BALK: soja 78/100.", "sms_text": "BALK: soja 78/100."}]
    out = schedule.add_footer(msgs, 1, "sms")[0]["text"]
    assert "Prox analise: amanha" in out and "SEMANAL" in out and len(out) <= 160
    assert "DIARIO" in schedule.add_footer(msgs, 7, "sms")[0]["text"]


def test_simulador_da_demo_nao_usa_o_chip(monkeypatch, chip):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV)
    r = c.post("/simulate", json={"phone": "+5565999990103", "text": "oi", "channel": "sms"})
    assert r.status_code == 422 and "DDD 00" in r.text  # número de verdade: só pelo site
    r = c.post("/simulate", json={"phone": "+5500900000104", "text": "BALK soja 20/10 Sorriso MT", "channel": "sms"})
    assert r.status_code == 200
    c.post("/simulate", json={"phone": "+5500900000104", "text": "sim", "channel": "sms"})
    c.post("/simulate", json={"phone": "+5500900000104", "text": "SUCESSOR 65999990105", "channel": "sms"})
    c.post("/simulate/daily")
    assert chip == []  # nem o convite ao sucessor nem os alertas do botão saíram pelo celular


def test_console_only_desvia_qualquer_numero(monkeypatch, chip):
    for k, v in SMS_ENV.items():
        monkeypatch.setenv(k, v)
    from app.delivery import console_only, deliver
    with console_only():
        assert deliver(None, "+5565999990106", "sms", "x", kind="reply")["ok"]
    assert chip == []


# ---- Telegram + celular-ponte juntos (branch demo-telegram-sms)
TG_ENV = dict(TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_BOT_USERNAME="BALK_demo_bot", TELEGRAM_WEBHOOK_SECRET="s" * 30)


@pytest.fixture
def os_dois(monkeypatch):
    chamadas = []

    class R(_Resp):
        content = b"{}"

        def json(self):
            return {"ok": True, "result": {"message_id": 1}, "id": "sg-1"}

    def fake_post(url, json=None, auth=None, timeout=None, **kw):
        chamadas.append(("sms" if url.endswith("/message") else "telegram", json))
        return R()

    monkeypatch.setattr(channels.requests, "post", fake_post)
    monkeypatch.setattr("app.delivery.BACKOFF_S", 0)
    return chamadas


def test_demo_sobe_com_telegram_e_celular_ponte(monkeypatch, os_dois):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV, **TG_ENV)
    cfg = c.get("/api/config").json()
    assert cfg["telegram"]["bot"] == "@BALK_demo_bot" and cfg["canal"] == "whatsapp"


def test_quem_nao_abriu_o_bot_recebe_o_codigo_por_sms(monkeypatch, os_dois):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV, **TG_ENV)
    r = c.post("/api/signup/start", json={"name": "", "phone": "65 99999-0201", "consent_dados": True,
                                          "consent_mensagens": True})
    assert r.status_code == 200 and r.json()["enviado"] and r.json()["canal"] == "sms"
    assert [k for k, _ in os_dois] == ["sms"]


def test_quem_abriu_o_bot_recebe_pelo_telegram(monkeypatch, os_dois):
    c = _app(monkeypatch, **DEMO_ENV, **SMS_ENV, **TG_ENV)
    db.link_telegram("+5565999990202", "777")
    r = c.post("/api/signup/start", json={"name": "", "phone": "65 99999-0202", "consent_dados": True,
                                          "consent_mensagens": True})
    assert r.json()["canal"] == "whatsapp" and [k for k, _ in os_dois] == ["telegram"]
