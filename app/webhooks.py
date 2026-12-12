"""Entrada de mensagens reais: WhatsApp Cloud API (Meta), SMS (Twilio) e, na demonstração, o gateway OpenWA (WhatsApp)
e o SMS Gateway for Android (SMS por um celular com chip). Valida a assinatura antes de qualquer coisa.

STATUS: a lógica de assinatura e de leitura do corpo é testada com cargas de exemplo no formato documentado da Meta e da
Twilio; NUNCA foi exercitada contra as plataformas de verdade (sem conta/chaves neste ambiente). Teste com o número de
teste da Meta e com a conta de teste da Twilio antes de qualquer uso.
"""
import logging
from dataclasses import dataclass
from typing import Optional
from xml.sax.saxutils import escape

from app import db, schedule, teste
from app.delivery import deliver
from app.ingest.conversation import TEST_CONSENT, handle_message, norm
from app.message import simples
from app.security import mask_phone
from app.service import analyze_producer

log = logging.getLogger("balk.webhooks")


@dataclass
class Incoming:
    id: str
    phone: str
    text: str
    location: Optional[tuple[float, float]] = None


def parse_meta_payload(payload: dict) -> list[Incoming]:
    """entry[].changes[].value.messages[]: texto, pin de localização e resposta de botão. Ignora status e mídia."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for m in change.get("value", {}).get("messages", []) or []:
                phone, mid, kind = m.get("from", ""), m.get("id", ""), m.get("type")
                if not phone or not mid:
                    continue
                if kind == "text":
                    out.append(Incoming(mid, phone, m.get("text", {}).get("body", "")))
                elif kind == "location":
                    loc = m.get("location", {})
                    if "latitude" in loc and "longitude" in loc:
                        out.append(Incoming(mid, phone, "", (float(loc["latitude"]), float(loc["longitude"]))))
                elif kind == "button":
                    out.append(Incoming(mid, phone, m.get("button", {}).get("text", "")))
                elif kind == "interactive":
                    it = m.get("interactive", {})
                    reply = it.get("button_reply") or it.get("list_reply") or {}
                    out.append(Incoming(mid, phone, reply.get("title", "")))
    return out


def process_whatsapp(msg: Incoming) -> list[dict]:
    """Uma mensagem recebida -> resposta (e relatório, se o cadastro fechou) enviados pelo canal do WhatsApp."""
    if db.seen_message(msg.id):  # a Meta reenvia o mesmo webhook se demorarmos: processa uma vez só
        return []
    reply = handle_message(msg.phone, msg.text, "whatsapp", location=msg.location)
    db.log_message(reply.producer_id, msg.phone, "in", "whatsapp", "texto" if msg.text else "localizacao",
                   msg.text or "(pin de localização)", provider_id=msg.id, state="received")  # o que chegou, sem o pin exato
    out = [{"text": reply.text, "media_url": None, "kind": "reply", "token": None}]
    # a resposta da conversa sai JÁ: a primeira análise (satélite, clima, solo) pode levar 1 minuto ou mais, e o produtor
    # não pode ficar sem retorno ("Cadastro pronto! Vou analisar...") enquanto as fontes respondem
    deliver(reply.producer_id, msg.phone, "whatsapp", reply.text, kind="reply")
    if reply.became_active:
        try:
            res = analyze_producer(reply.producer_id, full=True)
            reports = [{"text": m["text"], "media_url": m.get("media_url"), "kind": "report", "token": m.get("report_token") or res["report_token"],
                        "sms_text": m.get("sms_text")} for m in res["messages"] if m["kind"] == "report" and not m.get("so_clima")]
            p = db.get_producer(reply.producer_id)
            if p is None or p.consent:
                reports = schedule.add_footer(reports, db.get_report_every(reply.producer_id))
                if reports:
                    schedule.mark_first_report(reply.producer_id)
            else:  # demonstração antes do aceite: nada periódico; logo depois vem o pedido de aceite
                reports.append({"text": TEST_CONSENT, "media_url": None, "kind": "reply", "token": None})
        except Exception:  # noqa: BLE001  (clima fora do ar etc.: o cadastro vale; o relatório vem no próximo ciclo)
            log.exception("primeira análise falhou para %s", mask_phone(msg.phone))
            reports = [{"text": "Tive um problema para buscar os dados agora. Seu cadastro está feito e eu aviso assim que conseguir.",
                        "media_url": None, "kind": "reply", "token": None}]
        for m in reports:
            deliver(reply.producer_id, msg.phone, "whatsapp", m["text"], kind=m["kind"], report_token=m["token"],
                    media_url=m["media_url"], sms_text=m.get("sms_text"))
        out += reports
    for phone, text, channel in reply.notify:  # convite ao sucessor: mensagem para OUTRA pessoa, proativa (template)
        deliver(reply.producer_id, phone, channel, text, kind="convite", proactive=True, purpose="invite")
    return out


def parse_meta_statuses(payload: dict) -> list[tuple[str, str, Optional[str]]]:
    """entry[].changes[].value.statuses[]: (id da mensagem, estado, erro). Estados da Meta: sent, delivered, read, failed."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for s in change.get("value", {}).get("statuses", []) or []:
                if s.get("id") and s.get("status"):
                    errs = s.get("errors") or [{}]
                    out.append((s["id"], s["status"], errs[0].get("title") if s["status"] == "failed" else None))
    return out


def br_mobile(digits: str) -> str:
    """Celular do Brasil no formato com o 9: o WhatsApp de contas antigas manda 55 + DDD + 8 dígitos (sem o 9), e o site
    guarda o número digitado (com o 9). Sem isso, a mesma pessoa viraria dois cadastros. Fixo (começa com 2 a 5) fica igual."""
    d = "".join(c for c in digits if c.isdigit())
    if len(d) == 12 and d.startswith("55") and d[4] in "6789":
        return d[:4] + "9" + d[4:]
    return d


def parse_openwa(payload: dict) -> tuple[list[Incoming], list[tuple[str, str, Optional[str]]]]:
    """Corpo do webhook do OpenWA: {event, data}. message.received de conversa individual vira Incoming (texto ou pin);
    message.ack e message.failed atualizam o estado da mensagem enviada. Grupo, status, canal e as nossas mensagens
    (fromMe) são ignorados. Remetente só com id de privacidade (@lid) sem telefone é ignorado (não dá para saber quem é)."""
    event, data = payload.get("event"), payload.get("data") or {}
    msgs, statuses = [], []
    if event == "message.received":
        if data.get("fromMe") or data.get("isGroup") or data.get("kind", "individual") != "individual":
            return [], []
        sender = str(data.get("from") or "")
        phone = sender.split("@")[0] if sender.endswith("@c.us") else str(data.get("senderPhone") or "")
        mid = str(data.get("id") or "")
        if phone and mid:
            phone = br_mobile(phone)
            loc = data.get("location") or {}
            if "latitude" in loc and "longitude" in loc:
                msgs.append(Incoming(mid, phone, "", (float(loc["latitude"]), float(loc["longitude"]))))
            elif data.get("type") in ("chat", "text", None) or data.get("body"):
                msgs.append(Incoming(mid, phone, str(data.get("body") or "")))
    elif event in ("message.ack", "message.failed"):
        state = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed"}.get(str(data.get("status")))
        mid = data.get("messageId") or data.get("id")
        if mid and state:
            statuses.append((str(mid), state, "falha informada pelo OpenWA" if state == "failed" else None))
    return msgs, statuses


TG_ASK = ("Olá! Eu sou o BALK: avisos curtos de clima, satélite e colheita para a sua lavoura.\n\n"
          "Só quer experimentar? Toque em \"Testar sem número\" (ou escreva TESTE): não peço telefone nem senha.\n\n"
          "Para criar a sua conta, toque em \"Compartilhar meu número\". É o seu número que identifica a conta "
          "(é o mesmo do cadastro pelo site).")
TG_OWN = "Por segurança, compartilhe o SEU número pelo botão \"Compartilhar meu número\"."
TG_LINKED = ("Número confirmado.\n\nSe você está se cadastrando pelo site, volte lá e peça o código: ele chega aqui.\n"
             "Para se cadastrar por esta conversa, mande Oi.")


def process_telegram(update: dict) -> list[dict]:
    """Uma atualização do bot do Telegram. Conversa privada apenas. Sem número vinculado, pede o contato (o Telegram só
    mostra o telefone ao bot se a pessoa compartilhar); com número, segue o mesmo fluxo do WhatsApp."""
    from app.channels import TelegramChannel
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or "update_id" not in update:
        return []
    chat_id, uid = str(chat.get("id")), (msg.get("from") or {}).get("id")
    tg = TelegramChannel()
    contact = msg.get("contact")
    if contact:
        if not uid or contact.get("user_id") != uid:  # contato de outra pessoa não vale como identidade
            tg.ask_contact(chat_id, TG_OWN)
            return []
        phone = "+" + br_mobile(str(contact.get("phone_number") or ""))
        if len(phone) < 9:
            tg.ask_contact(chat_id, TG_OWN)
            return []
        db.link_telegram(phone, chat_id)
        tg.confirm_contact(chat_id, TG_LINKED)
        return []
    phone = db.telegram_phone(chat_id)
    nome = simples.nome_limpo(str((msg.get("from") or {}).get("first_name") or ""))
    text = str(msg.get("text") or "").strip()
    payload = text.split(maxsplit=1)[1].strip() if text.startswith("/start ") else ""
    if norm(text) == "criar conta" and (not phone or db.is_test_phone(phone)):
        tg.ask_contact(chat_id, TG_ASK)
        return []
    # chat novo que escreve qualquer coisa já entra no teste e recebe a análise; quem vem do cadastro do site ("site")
    # precisa compartilhar o número; quem já tem conta de verdade neste chat continua nela
    wants_test = payload == "teste" or payload.startswith("t_") or (not phone and bool(text) and payload != "site")
    if wants_test and (not phone or db.is_test_phone(phone)):
        return _telegram_test(update, chat_id, phone, payload, nome)
    if not phone:
        tg.ask_contact(chat_id, TG_ASK)
        return []
    if nome and (p := db.get_producer_by_phone(phone)) and not p.name:  # sem nome no cadastro: o do perfil do Telegram
        db.update_producer(p.id, name=nome)
    mid = f"tg-{update['update_id']}"
    loc = msg.get("location")
    if loc and "latitude" in loc and "longitude" in loc:
        return process_whatsapp(Incoming(mid, phone, "", (float(loc["latitude"]), float(loc["longitude"]))))
    if not text:
        return []
    if text.startswith("/start"):  # o botão Iniciar (ou o link t.me/...?start=...) vale como um "Oi"
        text = "Oi"
    return process_whatsapp(Incoming(mid, phone, text))


def _telegram_test(update: dict, chat_id: str, phone: Optional[str], payload: str, nome: str) -> list[dict]:
    """Abre (ou retoma) a conta de teste neste chat e responde como a um "Oi": a análise sai na primeira interação.
    Com o link do site, o aceite já foi dado lá; sem ele, sai a área de exemplo e o aceite é pedido em seguida."""
    p = teste.por_payload(payload) or (db.get_producer_by_phone(phone) if phone else None)
    if p is None:
        if db.seen_message(f"tg-novo-{update['update_id']}"):  # reenvio do Telegram: não abre uma segunda conta
            return []
        p = teste.criar(consentiu=False, nome=nome)
    elif nome and not p.name:
        db.update_producer(p.id, name=nome)
    db.link_telegram(p.phone, chat_id)
    if p.state not in ("INICIO", "ATIVO"):  # parou no meio (ou tinha saído): recomeça
        db.update_producer(p.id, state="PEDE_LOCAL" if p.consent else "INICIO", active=True)
    return process_whatsapp(Incoming(f"tg-{update['update_id']}", p.phone, "Oi"))


def parse_smsgate(payload: dict) -> list[Incoming]:
    """Corpo do webhook do SMS Gateway for Android: {event: "sms:received", payload: {messageId, message, phoneNumber}}."""
    if payload.get("event") != "sms:received":
        return []
    d = payload.get("payload") or {}
    phone, mid = str(d.get("phoneNumber") or ""), str(d.get("messageId") or "")
    if not phone or not mid:
        return []
    return [Incoming("smsgate-" + mid, br_mobile(phone), str(d.get("message") or ""))]


def process_sms(msg: Incoming) -> list[str]:
    """Um SMS recebido por um provedor que NÃO responde na própria requisição (o celular gateway): processa e envia as
    respostas pelo canal de SMS. Mesma lógica do /sms/inbound (cadastro, 1, 2, SAIR; ao ativar, o primeiro relatório)."""
    if db.seen_message(msg.id):  # o app do celular reenvia se não respondermos a tempo
        return []
    r = handle_message(msg.phone, msg.text, channel="sms")
    db.log_message(r.producer_id, msg.phone, "in", "sms", "texto", msg.text, provider_id=msg.id, state="received")
    texts = [(r.text, "reply")]
    deliver(r.producer_id, msg.phone, "sms", r.text, kind="reply")  # a resposta sai antes da análise, que pode demorar
    if r.became_active:
        try:
            res = analyze_producer(r.producer_id, full=True)
            msgs = [m for m in res["messages"] if m["kind"] == "report" and not m.get("so_clima")]
            msgs = schedule.add_footer(msgs, db.get_report_every(r.producer_id))
            reports = [(m["text"], "report") for m in msgs]
            if reports:
                schedule.mark_first_report(r.producer_id)
        except Exception:  # noqa: BLE001
            log.exception("primeira análise falhou para %s", mask_phone(msg.phone))
            reports = []
        for text, kind in reports:
            deliver(r.producer_id, msg.phone, "sms", text, kind=kind)
        texts += reports
    for phone, text, channel in r.notify:
        deliver(r.producer_id, phone, channel, text, kind="convite", proactive=True, purpose="invite")
    return [t for t, _ in texts]


def twiml(texts: list[str]) -> str:
    """Resposta que a Twilio entrega ao produtor como SMS."""
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(f"<Message>{escape(t)}</Message>" for t in texts) + "</Response>"
