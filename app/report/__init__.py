"""Relatório detalhado: página web (e arquivo para baixar) com os dados, os mapas e o porquê das conclusões.

Fluxo: service.analyze_producer -> explain.build (dados) -> db.create_report (token) -> link na mensagem.
As imagens são geradas de uma vez (primeiro relatório) ou na primeira visita (alertas) e ficam em work/{id}/report/{token}/.
"""
import json
import logging
import shutil
import threading
from pathlib import Path

from app import config
from app.report.explain import build  # noqa: F401
from app.report.images import render_all
from app.report.page import render_history, render_page  # noqa: F401


log = logging.getLogger("balk.report")
_desenho = threading.Lock()  # o matplotlib não aceita dois desenhos ao mesmo tempo, e o servidor gratuito tem pouco processador
_na_fila: set[str] = set()


def report_dir(producer_id: int, token: str) -> Path:
    return config.work_root() / str(producer_id) / "report" / token


def ensure_images(data: dict) -> Path:
    """Garante os PNGs do relatório no disco (gera se faltar) e devolve a pasta."""
    pid, token = data["_producer_id"], data["_token"]
    out = report_dir(pid, token)
    if images_ready(data):
        return out
    from app import db
    p = db.get_producer(pid)
    work = config.work_root() / str(data.get("work_key") or pid)
    has_layers = bool(data.get("legendas")) and (work / "red.tif").exists()
    rain = data.get("chuva_mes_mm")
    with _desenho:
        if not images_ready(data):  # outro pedido pode ter desenhado enquanto este esperava
            tmp = out.with_name(out.name + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            imgs = render_all(work if has_layers else None, p.lat if p else 0.0, p.lon if p else 0.0, data, tmp, rain,
                              data.get("poligono"))
            (tmp / "imagens.json").write_text(json.dumps(imgs, ensure_ascii=False), encoding="utf-8")
            shutil.rmtree(out, ignore_errors=True)
            tmp.replace(out)  # a pasta só aparece quando está completa
    return out


def images_ready(data: dict) -> bool:
    return (report_dir(data["_producer_id"], data["_token"]) / "imagens.json").exists()


def draw_in_background(data: dict) -> None:
    """Desenha os mapas sem prender quem espera: a mensagem sai antes, e a página abre com o texto e avisa que faltam os mapas."""
    token = data["_token"]
    if token in _na_fila or images_ready(data):
        return
    _na_fila.add(token)

    def run():
        try:
            ensure_images(data)
        except Exception:  # noqa: BLE001
            log.exception("falha ao gerar as imagens do relatório")
        finally:
            _na_fila.discard(token)

    threading.Thread(target=run, name="balk-mapas", daemon=True).start()


def load_images_meta(out: Path) -> list:
    f = out / "imagens.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
