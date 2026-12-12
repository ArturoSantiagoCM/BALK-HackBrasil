"""Mantém o servidor gratuito do Render acordado: um pedido a /health a cada 5 minutos, pelo endereço público.

O plano gratuito desliga o serviço depois de 15 minutos sem receber pedidos, e o primeiro acesso depois disso demora cerca
de 1 minuto. Liga sozinho no Render (que define RENDER_EXTERNAL_URL); BALK_KEEPALIVE=0 desliga. Só impede de dormir: quem
acorda um servidor que já dormiu ou caiu é o .github/workflows/keepalive.yml, que faz o mesmo pedido de fora.
"""
import logging
import os
import threading
from typing import Optional

import requests

log = logging.getLogger("balk.keepalive")
INTERVALO_S = 300
_stop: Optional[threading.Event] = None


def ping(base: str) -> bool:
    try:
        r = requests.get(f"{base}/health", timeout=30, headers={"User-Agent": "balk-keepalive"})
        if not r.ok:
            log.warning("keepalive: /health respondeu %s", r.status_code)
        return r.ok
    except requests.RequestException as e:
        log.warning("keepalive: sem resposta (%s)", type(e).__name__)
        return False


def _loop(base: str, stop: threading.Event) -> None:
    while not stop.wait(INTERVALO_S):
        ping(base)


def start() -> bool:
    global _stop
    base = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not base.startswith("https://") or os.getenv("BALK_KEEPALIVE", "1").strip() in ("0", "false", "nao") or _stop is not None:
        return False
    _stop = threading.Event()
    threading.Thread(target=_loop, args=(base, _stop), name="balk-keepalive", daemon=True).start()
    log.info("keepalive ligado: um pedido a /health a cada %s s", INTERVALO_S)
    return True
