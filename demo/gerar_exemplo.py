"""Gera web/exemplo.html e web/exemplo/ (relatório, mapas e dados) a partir da área de exemplo.

Uso: DATA_MODE=real python -m demo.gerar_exemplo
Usa um banco temporário e a previsão do tempo do momento. Falha (não grava nada) se algum dado vier simulado.
"""
import csv
import json
import os
import shutil
import tempfile
from datetime import datetime
from html import escape as esc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _n(v, casas=1) -> str:
    return f"{v:.{casas}f}".replace(".", ",")


def _tr(*cels) -> str:
    return "          <tr>" + "".join(f'<td data-r="{esc(r)}">{esc(str(v))}</td>' for r, v in cels) + "</tr>"


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    os.environ.update(BALK_DB=str(tmp / "ex.db"), BALK_WORK=str(tmp / "work"), USE_AI_POLISH="0")
    from app import db, exemplo, report
    from app.models import Producer
    from app.service import analyze_producer
    a = exemplo.area()
    p = db.create_producer(Producer(phone="+5500900000000", consent=True, name="Maria"))
    exemplo.aplicar(p.id)
    res = analyze_producer(p.id, full=True)
    d = db.get_report(res["report_token"])
    if d.get("simulado") or d["clima"]["fonte"] == "simulado":
        raise SystemExit("Algum dado veio simulado: nada foi gravado. Rode com DATA_MODE=real e internet.")
    img = report.ensure_images(d)
    d["imagens"] = report.load_images_meta(img)
    out = ROOT / "web" / "exemplo"
    shutil.rmtree(out, ignore_errors=True)
    (out / "img").mkdir(parents=True)
    for f in img.glob("*.png"):
        shutil.copyfile(f, out / "img" / f.name)
    link = "/app/exemplo/relatorio.html"
    html = report.render_page(d, img, "/app/exemplo/img")
    html = html.replace("noindex,nofollow", "index,follow").replace("<main>", '<main><p><a href="/app/exemplo.html">Voltar ao exemplo</a> · '
                                                                    '<a href="/app/teste.html">Começar o teste</a></p>', 1)
    html = html.replace('/app/exemplo/baixar">', '/app/exemplo/relatorio.html" download>')
    (out / "relatorio.html").write_text(html, encoding="utf-8")
    publico = {k: v for k, v in d.items() if k not in {"_producer_id", "_token", "_expires_at", "work_key"}}
    (out / "dados.json").write_text(json.dumps(publico, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / "clima.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(d["clima_horas"][0]), delimiter=";")
        w.writeheader()
        w.writerows(d["clima_horas"])

    s, c = d["estatisticas"], next(x for x in d["culturas"] if x["crop"] == a["cultura"])
    cena = datetime.fromisoformat(s["scene_date"]).strftime("%d/%m/%Y")
    horas = d["clima"]["horas"]
    chuva_ano = sum(m["rain"] for m in d["clima_mensal"].values())
    r = ("O que o BALK olhou", "O que encontrou", "Fonte")
    linhas = [
        ("Vigor da vegetação (NDVI)", f"{_n(s['ndvi_mean'], 2)} em média, de 0 a 1; imagem de {cena}", "Satélite Sentinel-2, 10 m"),
        ("Umidade da vegetação (NDMI)", f"{_n(s['ndmi_mean'], 2)}: {s['moisture_class']}", "Satélite Sentinel-2, 20 m"),
        ("Solo", f"{_n(s['clay_pct'], 0)}% de argila e pH {_n(s['ph'])}", "SoilGrids, estimativa de 250 m"),
        ("Desnível do terreno", f"{_n(s['slope_mean_pct'])}% em média e {_n(s['slope_max_pct'])}% no máximo", "Copernicus DEM, 30 m"),
        ("Altitude", f"{_n(s['elevation_m'], 0)} metros", "Copernicus DEM, 30 m"),
        ("Risco de erosão", {"medio": "médio"}.get(s["erosion_class"], s["erosion_class"]), "Cálculo do BALK com relevo, chuva, solo e vegetação"),
        ("Chuva histórica", f"{_n(chuva_ano, 0)} mm por ano, média de 5 anos", "Open-Meteo (ERA5)"),
        ("Previsão para 72 horas", f"{_n(min(h['temp'] for h in horas), 0)} a {_n(max(h['temp'] for h in horas), 0)} °C, "
                                  f"{_n(sum(h['rain_mm'] for h in horas))} mm de chuva e vento de até {_n(max(h['wind_kmh'] for h in horas), 0)} km/h", "Open-Meteo"),
    ]
    fr = ("Fator", "Valor na área", "Faixa ideal", "Nota do fator", "Peso")
    fatores = [(f["nome"], "sem dado" if f["valor"] is None else f"{_n(f['valor'], 1 if f['valor'] >= 1 or not f['valor'] else 2)} {f['unidade']}".strip(),
                f"{f['faixa']['b']:g} a {f['faixa']['c']:g}".replace(".", ","), "" if f["nota"] is None else _n(f["nota"], 2), _n(f["peso"], 2))
               for f in c["fatores"]]
    rel = next(m["text"] for m in res["messages"] if m["kind"] == "report").replace(res["report_url"], "(link)")
    vals = {"AREA": _n(a["area_ha"]), "LUGAR": a["lugar"], "MENSAGEM": rel, "NOTA": f"{c['nota']} de 100", "LIMITANTE": c["limitante_nome"].lower(),
            "GERADO": datetime.fromisoformat(d["gerado_em"]).strftime("%d/%m/%Y"), "CENA": cena, "DECLIVE": _n(s["slope_mean_pct"]) + "%",
            "LAT": a["lat"], "LON": a["lon"], "PORQUE": a["porque"], "AVISO": a["aviso"]}
    page = (exemplo.PASTA / "pagina.html").read_text(encoding="utf-8")
    page = page.replace("@@LINHAS@@", "\n".join(_tr(*zip(r, x)) for x in linhas)).replace("@@FATORES@@", "\n".join(_tr(*zip(fr, x)) for x in fatores))
    for k, v in vals.items():
        page = page.replace(f"@@{k}@@", esc(str(v)))
    if "@@" in page:
        raise SystemExit("Sobrou campo sem preencher no molde.")
    (ROOT / "web" / "exemplo.html").write_text(page, encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    print("ok:", link, "nota", c["nota"])


if __name__ == "__main__":
    main()
