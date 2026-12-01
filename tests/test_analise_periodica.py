"""Análise periódica: relatório ao cadastrar o talhão, análise às 5h na frequência escolhida por mensagem."""
from datetime import date, datetime, timedelta

import pytest

from app import db, schedule, site_api
from app.channels import OUTBOX
from app.ingest.conversation import IDLE, handle_message, handle_sms
from app.models import Producer
from tests.test_site import LAT, LON, TEL_N, entrar
from tests.test_talhoes import quadrado

BRT = schedule.BRT


@pytest.fixture(autouse=True)
def limpo(monkeypatch):
    OUTBOX.clear()
    site_api.report_limiter_site.reset()
    monkeypatch.setattr("app.delivery.BACKOFF_S", 0)


def _ativo(phone="+5565999990700", channel="whatsapp", plots=1):
    p = db.create_producer(Producer(phone=phone, channel=channel, consent=True, active=True, state="ATIVO", lat=LAT, lon=LON,
                                    location_precision="ponto", crop="soja", planting_date="2026-10-20", source="site"))
    for i in range(plots):
        db.create_plot(p.id, f"T{i + 1}", quadrado(LAT, LON + i * 0.004, 250), 6.0, "soja", "2026-10-20")
    return db.get_producer(p.id)


def _relatorios(phone):
    alvo = db.norm_phone(phone)
    return [m for m in OUTBOX if m["to"] == alvo and "/100" in m["text"]]


# ---------------------------------------------------------------- comandos por texto
@pytest.mark.parametrize("texto,esperado", [
    ("diario", 1), ("diária", 1), ("todo dia", 1), ("2 dias", 2), ("a cada 2 dias", 2), ("dois dias", 2),
    ("semanal", 7), ("SEMANALMENTE", 7), ("mensal", 30), ("pausar", 0), ("parar análises", 0),
    ("2", None), ("1", None), ("oi", None), ("sair", None), ("historico", None)])
def test_reconhece_os_comandos_de_frequencia(texto, esperado):
    from app.ingest.conversation import norm
    assert schedule.parse_freq_command(norm(texto)) == esperado


def test_produtor_muda_a_frequencia_e_volta_ao_diario_pelo_whatsapp():
    p = _ativo()
    assert db.get_report_every(p.id) == 1  # padrão: todo dia
    r = handle_message(p.phone, "SEMANAL")
    assert db.get_report_every(p.id) == 7 and "uma vez por semana" in r.text and "DIARIO" in r.text
    r = handle_message(p.phone, "Diário")
    assert db.get_report_every(p.id) == 1 and "todo dia" in r.text and "SEMANAL" in r.text
    r = handle_message(p.phone, "pausar")
    assert db.get_report_every(p.id) == 0 and "pausadas" in r.text and "DIARIO" in r.text
    assert "agrônomo" in handle_message(p.phone, "2").text and db.get_report_every(p.id) == 0


def test_comando_de_frequencia_tambem_vale_por_sms():
    p = _ativo(phone="+5565999990701", channel="sms")
    handle_sms(p.phone, "mensal")
    assert db.get_report_every(p.id) == 30


def test_resposta_padrao_ensina_os_comandos():
    assert "DIARIO" in IDLE and "SEMANAL" in IDLE and "SAIR" in IDLE


# ---------------------------------------------------------------- aviso da próxima análise
def test_rodape_diario_oferece_outros_periodos_e_os_outros_oferecem_voltar_ao_diario():
    d = schedule.footer(1)
    assert "amanhã" in d and "5h" in d and "2 DIAS" in d and "SEMANAL" in d and "MENSAL" in d
    for every, quando in [(2, "em 2 dias"), (7, "semana"), (30, "mês")]:
        f = schedule.footer(every)
        assert quando in f and "DIARIO" in f


def test_rodape_so_na_ultima_mensagem_e_sms_respeita_160():
    msgs = [{"text": "a", "sms_text": "x" * 100}, {"text": "b", "sms_text": "y" * 150}]
    out = schedule.add_footer(msgs, 1)
    assert out[0]["text"] == "a" and "Próxima análise" in out[1]["text"]
    assert out[1]["sms_text"] == "y" * 150  # não cabe: fica como estava
    curto = schedule.add_footer([{"text": "c", "sms_text": "z" * 50}], 7)
    assert len(curto[0]["sms_text"]) <= 160 and "DIARIO" in curto[0]["sms_text"]


# ---------------------------------------------------------------- ao cadastrar
def test_primeiro_cadastro_pelo_site_manda_analise_com_aviso_da_proxima():
    c = entrar()
    r = c.post("/api/plots", json={"name": "A", "geometry": quadrado(LAT, LON, 300), "crop": "soja", "planting_date": "2026-10-20"})
    assert r.json()["relatorio_a_caminho"] is True  # confirmou o local: a análise sai na hora, sem "Concluir" nem "Oi"
    textos = [m["text"] for m in _relatorios(TEL_N)]
    assert len(textos) == 1 and "Próxima análise: amanhã" in textos[0]
    OUTBOX.clear()
    c.post("/api/finish", json={})
    assert _relatorios(TEL_N) == []  # o "Concluir" não repete o relatório
    p = db.get_producer_by_phone(TEL_N)
    assert db.report_last_sent(p.id) == schedule.now_brt().date().isoformat()  # a de hoje já foi


def test_talhao_novo_de_quem_ja_esta_ativo_recebe_analise_so_desse_talhao():
    c = entrar()
    c.post("/api/plots", json={"name": "Velho", "geometry": quadrado(LAT, LON, 300), "crop": "soja", "planting_date": "2026-10-20"})
    r = c.post("/api/plots", json={"name": "Novo", "geometry": quadrado(LAT, LON + 0.05, 300)})
    assert r.json()["relatorio_a_caminho"] is True  # o 1º talhão já ativou a conta: o novo recebe a análise dele
    c.post("/api/finish", json={})
    OUTBOX.clear()
    r = c.post("/api/plots", json={"name": "Terceiro", "geometry": quadrado(LAT, LON + 0.1, 300), "crop": "milho"})
    assert r.status_code == 200 and r.json()["relatorio_a_caminho"] is True
    textos = [m["text"] for m in _relatorios(TEL_N)]
    assert len(textos) == 1 and "Terceiro" in textos[0] and "Próxima análise" in textos[0]


def test_talhao_novo_respeita_o_limite_diario_de_relatorios():
    c = entrar()
    c.post("/api/plots", json={"name": "A", "geometry": quadrado(LAT, LON, 300)})
    c.post("/api/finish", json={})  # 1º envio do dia
    enviou = [c.post("/api/plots", json={"name": f"N{i}", "geometry": quadrado(LAT, LON + 0.05 * (i + 1), 300)})
              .json()["relatorio_a_caminho"] for i in range(3)]
    assert enviou == [True, True, False]  # o talhão é salvo do mesmo jeito
    assert len(c.get("/api/plots").json()["talhoes"]) == 4


def test_cadastro_pelo_whatsapp_manda_a_primeira_analise_com_o_aviso(monkeypatch):
    from app import webhooks
    monkeypatch.setattr(webhooks, "deliver", lambda *a, **k: {"ok": True, "channel": "whatsapp"})
    tel = "5565999990702"
    for t in ("oi", "sim"):
        webhooks.process_whatsapp(webhooks.Incoming(f"m-{t}", tel, t))
    webhooks.process_whatsapp(webhooks.Incoming("m-loc", tel, "", location=(LAT, LON)))
    webhooks.process_whatsapp(webhooks.Incoming("m-crop", tel, "soja"))
    out = webhooks.process_whatsapp(webhooks.Incoming("m-date", tel, "20/10"))
    reports = [m for m in out if m["kind"] == "report"]
    assert reports and "Próxima análise: amanhã" in reports[-1]["text"]
    assert db.report_last_sent(db.get_producer_by_phone(tel).id)


# ---------------------------------------------------------------- às 5h
def test_analise_periodica_respeita_a_frequencia_de_cada_um():
    diario, semanal, pausado = _ativo("+5565999990710"), _ativo("+5565999990711"), _ativo("+5565999990712")
    db.set_report_every(semanal.id, 7)
    db.set_report_every(pausado.id, 0)
    dia1 = datetime(2026, 11, 27, 5, 0, tzinfo=BRT)
    feitos = {e["producer_id"] for e in schedule.run_periodic_reports(dia1)}
    assert feitos == {diario.id, semanal.id}  # nunca recebeu: o semanal também recebe a primeira
    assert "Próxima análise: amanhã" in _relatorios(diario.phone)[-1]["text"]
    assert "daqui a uma semana" in _relatorios(semanal.phone)[-1]["text"] and "DIARIO" in _relatorios(semanal.phone)[-1]["text"]
    assert _relatorios(pausado.phone) == []
    assert schedule.run_periodic_reports(dia1) == []  # rodar de novo no mesmo dia não duplica
    dia2 = dia1 + timedelta(days=1)
    assert {e["producer_id"] for e in schedule.run_periodic_reports(dia2)} == {diario.id}
    dia8 = dia1 + timedelta(days=7)
    assert {e["producer_id"] for e in schedule.run_periodic_reports(dia8)} == {diario.id, semanal.id}


def test_varios_talhoes_aviso_so_no_ultimo():
    p = _ativo("+5565999990720", plots=2)
    schedule.run_periodic_reports(datetime(2026, 11, 27, 5, 0, tzinfo=BRT))
    textos = [m["text"] for m in _relatorios(p.phone)]
    assert len(textos) == 2 and "Próxima análise" not in textos[0] and "Próxima análise" in textos[1]


def test_quem_saiu_nao_recebe():
    p = _ativo("+5565999990730")
    handle_message(p.phone, "sair")
    assert schedule.run_periodic_reports(datetime(2026, 11, 27, 5, 0, tzinfo=BRT)) == []


def test_falha_de_um_produtor_nao_para_os_outros(monkeypatch):
    a, b = _ativo("+5565999990740"), _ativo("+5565999990741")
    import app.service as service
    real = service.analyze_producer

    def quebra(pid, **kw):
        if pid == a.id:
            raise RuntimeError("clima fora do ar")
        return real(pid, **kw)
    monkeypatch.setattr(service, "analyze_producer", quebra)
    erros = []
    feitos = schedule.run_periodic_reports(datetime(2026, 11, 27, 5, 0, tzinfo=BRT), errors=erros)
    assert [e["producer_id"] for e in feitos] == [b.id] and erros[0]["producer_id"] == a.id
    assert db.report_last_sent(a.id) is None  # tenta de novo no próximo dia


def test_rota_interna_de_relatorios_precisa_da_chave(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("BALK_API_KEY", "chave-de-teste-com-24-caracteres")
    c = TestClient(app)
    assert c.post("/jobs/reports").status_code in (401, 403)
    _ativo("+5565999990750")
    r = c.post("/jobs/reports", headers={"X-API-Key": "chave-de-teste-com-24-caracteres"})
    assert r.status_code == 200 and len(r.json()["enviados"]) == 1


# ---------------------------------------------------------------- agendador
def test_agendador_roda_uma_vez_por_dia_e_so_na_janela(monkeypatch):
    chamadas = []
    monkeypatch.setattr(schedule, "run_periodic_reports", lambda now=None, errors=None: chamadas.append(("rel", now.hour)))
    monkeypatch.setattr("app.service.run_daily", lambda now=None, errors=None: chamadas.append(("alertas", now.hour)))
    d = datetime(2026, 11, 27, 4, 59, tzinfo=BRT)
    schedule._tick(d)
    assert chamadas == []
    schedule._tick(d.replace(hour=5, minute=0))
    schedule._tick(d.replace(hour=5, minute=1))
    assert chamadas == [("rel", 5)]
    schedule._tick(d.replace(hour=6, minute=5))
    schedule._tick(d.replace(hour=7, minute=0))
    assert chamadas == [("rel", 5), ("alertas", 6)]
    schedule._tick(datetime(2026, 11, 28, 15, 0, tzinfo=BRT))  # servidor acordou às 15h: não dispara nada
    assert len(chamadas) == 2


def test_agendador_desligado_por_padrao(monkeypatch):
    monkeypatch.delenv("BALK_SCHEDULER", raising=False)
    assert schedule.start_scheduler() is False
