"""Área de exemplo: um talhão pronto, em campo de pesquisa público, para o primeiro teste sem precisar do mapa.

Satélite (Sentinel-2), relevo (Copernicus DEM) e solo (SoilGrids) são dados REAIS, baixados uma vez pelo próprio BALK e
guardados em demo/area_exemplo/: a resposta sai em segundos e não depende de serviço externo. O clima continua vindo da
previsão do momento. A data da cena aparece no relatório, como em qualquer outra área.
"""
import json
import shutil
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app import config, db

PASTA = config.ROOT / "demo" / "area_exemplo"
IDADE_MAX_DIAS = 55  # cena mais velha que isso (o limite de uso é 60 dias): volta a valer a busca normal de imagens
NOMES = {"exemplo", "1 exemplo", "area exemplo", "area de exemplo", "usar exemplo", "usar area de exemplo", "usar a area de exemplo"}


@lru_cache(maxsize=1)
def area() -> dict:
    return json.loads((PASTA / "area.json").read_text(encoding="utf-8"))


def publico() -> dict:
    """O que o site mostra: sem a tabela de clima."""
    return {k: v for k, v in area().items() if k != "clima_mensal"}


def eh_pedido(texto_normalizado: str) -> bool:
    return texto_normalizado.strip(" .!") in NOMES


def copiar_pacote(polygon: Optional[dict], destino: Path, now: datetime) -> bool:
    """Se `polygon` é a área de exemplo, usa o pacote guardado. False = não é a área, ou a cena já está velha."""
    if not polygon or polygon.get("coordinates") != area()["geometry"]["coordinates"]:
        return False
    meta = json.loads((PASTA / "meta.json").read_text(encoding="utf-8"))
    if (now - datetime.fromisoformat(meta["scene_date"])).days > IDADE_MAX_DIAS:
        return False
    destino.mkdir(parents=True, exist_ok=True)
    for f in PASTA.glob("*.tif"):
        shutil.copyfile(f, destino / f.name)
    meta["created"] = now.isoformat(timespec="seconds")
    (destino / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return True


def aplicar(producer_id: int, aceitou: bool = True) -> dict:
    """`aceitou=False`: só prepara a área para uma análise de demonstração; o estado e o aceite da pessoa não mudam.
    Cadastra a área de exemplo como talhão do produtor e deixa o cadastro pronto para analisar."""
    a = area()
    if config.data_mode() != "simulado":  # histórico de clima já conhecido: não gasta uma consulta de 10 s
        key = f"clim:{a['lat']:.2f}:{a['lon']:.2f}:5"
        if not db.cache_get(key, max_age_s=30 * 86400):
            db.cache_set(key, a["clima_mensal"])
    geometry = a["geometry"]
    plot = next((x for x in db.list_plots(producer_id) if x["geojson"] == geometry), None)
    if plot is None:
        plot = db.create_plot(producer_id, a["nome"], geometry, a["area_ha"], a["cultura"], a["plantio"])
    db.update_producer(producer_id, lat=a["lat"], lon=a["lon"], location_precision="ponto", crop=a["cultura"],
                       planting_date=a["plantio"], **({"state": "ATIVO", "active": True, "consent": True} if aceitou else {}))
    return plot
