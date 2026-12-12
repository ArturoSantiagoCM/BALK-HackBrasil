"""Conta de teste: entra no site com um clique e no Telegram com um link, SEM telefone, e-mail ou senha.

Feita para quem está avaliando (pessoa ou agente de IA). A conta usa um identificador inventado no lugar do telefone
("+00" + 14 dígitos, prefixo que não existe), nunca recebe SMS ou WhatsApp, não convida terceiros e é apagada sozinha.
O mesmo teste pode seguir pela conversa do site: é o mesmo robô e a mesma análise do bot do Telegram.
"""
import secrets
from datetime import datetime, timedelta
from typing import Optional

from app import config, db
from app.message.simples import nome_limpo
from app.models import Producer

ORIGEM = "teste"
ESCOPO = "tg-teste"
VALIDADE_DIAS = 7


def criar(consentiu: bool, nome: str = "") -> Producer:
    """`consentiu`: True quando a pessoa clicou em "Começar o teste" no site, com o texto do aceite ao lado do botão."""
    limpar()
    while True:
        phone = db.TEST_PREFIX + "".join(secrets.choice("0123456789") for _ in range(14))
        if db.get_producer_by_phone(phone) is None:
            break
    p = db.create_producer(Producer(phone=phone, channel="whatsapp", source=ORIGEM, name=nome_limpo(nome) or None, consent=consentiu,
                                    state="PEDE_LOCAL" if consentiu else "INICIO"))
    if consentiu:
        from app.ingest.conversation import PURPOSES
        db.record_consents(phone, p.id, PURPOSES, config.consent()["versao"], "site:teste")
    return p


def link_telegram(p: Producer) -> Optional[str]:
    """Link que abre o bot já ligado a esta conta de teste (vale enquanto a conta existir)."""
    bot = config.telegram_bot_username()
    if not (config.telegram_token() and bot):
        return None
    return f"https://t.me/{bot}?start=t_{db.create_link(p.id, ESCOPO, VALIDADE_DIAS)}"


def por_payload(payload: str) -> Optional[Producer]:
    """O que veio depois de /start: "t_<token>" abre a conta criada no site."""
    link = db.get_link(payload[2:], ESCOPO) if payload.startswith("t_") else None
    p = db.get_producer(link["producer_id"]) if link else None
    return p if p and db.is_test_phone(p.phone) else None


def limpar(now: Optional[datetime] = None) -> int:
    """Apaga as contas de teste vencidas, com tudo que é delas."""
    limite = ((now or datetime.now()) - timedelta(days=VALIDADE_DIAS)).isoformat(timespec="seconds")
    with db.connect() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM producers WHERE source=? AND phone LIKE ? AND created_at < ?",
                                            (ORIGEM, db.TEST_PREFIX + "%", limite)).fetchall()]
    for pid in ids:
        db.delete_producer(pid)
    return len(ids)
