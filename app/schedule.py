"""Análise periódica do talhão, na frequência que o produtor escolhe por mensagem.

- Padrão: uma análise por dia, às 5h (horário de Brasília). Cada análise termina avisando quando vem a próxima e como
  mudar a frequência.
- Por texto, o produtor escolhe: DIARIO, 2 DIAS, SEMANAL, MENSAL ou PAUSAR (só as análises; os alertas de geada,
  pulverização e colheita continuam, e SAIR continua cancelando tudo).
- Quem chama: a rota interna /jobs/reports (cron, n8n) ou, com BALK_SCHEDULER=1, o agendador deste processo, que também
  roda os alertas do dia às 6h05. Cada rotina roda uma vez por dia (job_runs), mesmo com o servidor reiniciando.
"""
import logging
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app import db

log = logging.getLogger("balk.schedule")

BRT = timezone(timedelta(hours=-3))  # o Brasil não tem horário de verão desde 2019
FREQS = (1, 2, 7, 30)
FREQ_NAME = {1: "todo dia", 2: "a cada 2 dias", 7: "uma vez por semana", 30: "uma vez por mês", 0: "pausada"}
NEXT_IN = {1: "amanhã", 2: "em 2 dias", 7: "daqui a uma semana", 30: "daqui a um mês"}
NEXT_IN_SMS = {1: "amanha", 2: "em 2 dias", 7: "em 1 semana", 30: "em 1 mes"}
SMS_MAX = 160


def report_hour() -> int:
    try:
        return min(23, max(0, int(os.getenv("REPORT_HOUR", "5"))))
    except ValueError:
        return 5


def now_brt() -> datetime:
    return datetime.now(BRT)


# ---- comandos por texto
_DAILY = {"diario", "diaria", "diariamente", "todo dia", "todos os dias", "voltar diario", "analise diaria"}
_WEEKLY = {"semanal", "semanalmente", "toda semana", "uma vez por semana", "1 vez por semana"}
_MONTHLY = {"mensal", "mensalmente", "todo mes", "uma vez por mes", "1 vez por mes"}
_PAUSE = {"pausar", "pausa", "parar analise", "parar analises", "sem analise", "sem analises", "pausar analise",
          "pausar analises", "desativar analise", "desativar analises"}


def parse_freq_command(t: str) -> Optional[int]:
    """Texto já normalizado (minúsculo, sem acento) -> 1, 2, 7, 30 ou 0 (pausar). None se não for um desses comandos.
    "2" sozinho continua sendo o pedido de ajuda; aqui só vale "2 DIAS"."""
    t = re.sub(r"\s+", " ", (t or "").strip(" .!"))
    if t in _DAILY:
        return 1
    if re.fullmatch(r"(a cada |de )?(2|dois) dias", t):
        return 2
    if t in _WEEKLY:
        return 7
    if t in _MONTHLY:
        return 30
    if t in _PAUSE:
        return 0
    return None


def freq_reply(every: int) -> str:
    h = report_hour()
    if every == 0:
        return ("Pronto: as análises periódicas estão pausadas. Os alertas importantes (geada, pulverização, colheita) "
                "continuam. Para voltar a receber a análise todo dia, responda DIARIO.")
    if every == 1:
        return (f"Pronto: você vai receber a análise todo dia, às {h}h. Prefere receber menos? Responda 2 DIAS, "
                "SEMANAL ou MENSAL.")
    return (f"Pronto: você vai receber a análise {FREQ_NAME[every]}, às {h}h. Os alertas importantes continuam. "
            "Para voltar a receber todo dia, responda DIARIO.")


def footer(every: int) -> str:
    h = report_hour()
    if every == 1:
        return (f"\n\nPróxima análise: amanhã, às {h}h. Prefere receber menos? Responda 2 DIAS, SEMANAL ou MENSAL "
                "(ou PAUSAR para parar as análises).")
    return f"\n\nPróxima análise: {NEXT_IN.get(every, f'em {every} dias')}, às {h}h. Para voltar a receber todo dia, responda DIARIO."


def sms_footer(every: int) -> str:
    """Sem acento (SMS em 7 bits cabe mais)."""
    h = report_hour()
    if every == 1:
        return f" Prox analise: amanha {h}h. Menos? Responda 2 DIAS, SEMANAL ou MENSAL"
    return f" Prox analise: {NEXT_IN_SMS.get(every, '')} {h}h. Todo dia? Responda DIARIO"


def add_footer(messages: list[dict], every: int, channel: str = "whatsapp") -> list[dict]:
    """Põe o aviso da próxima análise só na última mensagem (um relatório por talhão). Produtor de SMS recebe o aviso
    curto; a reserva por SMS de quem é do WhatsApp só leva o aviso se ainda couber em uma mensagem."""
    if not messages or every not in FREQS:
        return messages
    last = dict(messages[-1])
    last["text"] = last["text"] + (sms_footer(every) if channel == "sms" else footer(every))
    if last.get("sms_text") and len(last["sms_text"]) + len(sms_footer(every)) <= SMS_MAX:
        last["sms_text"] = last["sms_text"] + sms_footer(every)
    return messages[:-1] + [last]


def is_due(producer_id: int, today: date) -> bool:
    every = db.get_report_every(producer_id)
    if every not in FREQS:
        return False
    last = db.report_last_sent(producer_id)
    if not last:
        return True
    try:
        return (today - date.fromisoformat(last[:10])).days >= every
    except ValueError:
        return True


def run_periodic_reports(now: Optional[datetime] = None, errors: Optional[list] = None) -> list[dict]:
    """Para cada produtor ativo com análise vencida: analisa, envia um relatório por talhão (o último com o aviso da
    próxima) e marca o dia. Quem falha (clima fora do ar) é pulado e tenta no próximo dia."""
    from app.delivery import deliver
    from app.service import analyze_producer
    now = now or now_brt()
    today = now.date()
    sent = []
    for p in db.list_active():
        if not is_due(p.id, today):
            continue
        try:
            res = analyze_producer(p.id, full=True, now=now.replace(tzinfo=None))
        except Exception as e:  # noqa: BLE001
            log.exception("análise periódica falhou para o produtor %s", p.id)
            if errors is not None:
                errors.append({"producer_id": p.id, "erro": f"{type(e).__name__}: {e}"[:200]})
            continue
        reports = [m for m in res["messages"] if m["kind"] == "report" and not m.get("so_clima")]
        if not reports:
            continue
        ok = False
        for m in add_footer(reports, db.get_report_every(p.id), p.channel):
            r = deliver(p.id, p.phone, p.channel, m["text"], kind="report", type_="relatorio_periodico",
                        report_token=m.get("report_token") or res.get("report_token"), media_url=m.get("media_url"),
                        proactive=True, sms_text=m.get("sms_text"))
            ok = ok or r["ok"]
        if ok:
            db.mark_report_sent(p.id, today.isoformat())
        sent.append({"producer_id": p.id, "ok": ok, "talhoes": len(reports)})
    return sent


def mark_first_report(producer_id: int, now: Optional[datetime] = None) -> None:
    """A primeira análise (logo depois do cadastro) conta como a do dia: a próxima vem no dia seguinte."""
    db.mark_report_sent(producer_id, (now or now_brt()).date().isoformat())


# ---- agendador opcional dentro do processo (BALK_SCHEDULER=1)
def _tick(now: datetime) -> None:
    """Análises entre REPORT_HOUR e REPORT_HOUR+3 (tolera o servidor acordando atrasado); alertas entre 6h05 e 8h59.
    Fora da janela, a rotina do dia não roda: um servidor que sobe às 15h não dispara análises para todo mundo."""
    from app.service import run_daily
    day = now.date().isoformat()
    h = report_hour()
    if h <= now.hour < h + 3 and db.claim_job("relatorios", day):
        log.info("agendador: análises periódicas de %s", day)
        run_periodic_reports(now)
    if (now.hour, now.minute) >= (6, 5) and now.hour < 9 and db.claim_job("alertas", day):
        log.info("agendador: alertas do dia de %s", day)
        run_daily(now.replace(tzinfo=None))


def _loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            _tick(now_brt())
        except Exception:  # noqa: BLE001  (o agendador não pode morrer por uma falha de um dia)
            log.exception("agendador: falha")
        stop.wait(60)


_stop: Optional[threading.Event] = None


def start_scheduler() -> bool:
    """Liga o agendador se BALK_SCHEDULER=1. Um por processo; use um único worker do uvicorn."""
    global _stop
    if os.getenv("BALK_SCHEDULER", "").strip() not in ("1", "true", "sim") or _stop is not None:
        return False
    _stop = threading.Event()
    threading.Thread(target=_loop, args=(_stop,), name="balk-agendador", daemon=True).start()
    log.info("agendador ligado: análises às %sh e alertas às 6h05 (horário de Brasília)", report_hour())
    return True
