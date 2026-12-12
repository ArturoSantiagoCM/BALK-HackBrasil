"""Mensagem do produtor em linguagem simples (português): chama pelo nome, recomenda e NÃO usa números.

Pensada para quem lê pouco: frases curtas, palavras do dia a dia. Os números, os mapas e a conta ficam no relatório do
link. Aqui não se decide nada: só se escreve, com outras palavras, o que as regras (viability e alerts) já decidiram.
Única exceção aos números: o "Responda 1 / 2" dos avisos, que é um botão e não um dado.
"""
import re
from typing import Optional

from app.models import Alert

LINK = "Caso queira ver a análise aprofundada entre nesse link abaixo:"
CULTURA = {"soja": "a soja", "milho": "o milho", "cafe": "o café", "feijao": "o feijão", "hortalica": "a hortaliça"}
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
LADO = {"N": "do lado norte", "NE": "do lado nordeste", "E": "do lado leste", "SE": "do lado sudeste", "S": "do lado sul",
        "SO": "do lado sudoeste", "O": "do lado oeste", "NO": "do lado noroeste", "C": "no meio"}
TRATO = {"seu", "dona", "sr", "sra", "sr.", "sra.", "dr", "dra", "dr.", "dra."}
CUIDADO = {  # (fator, acima/abaixo do ideal) -> o que acontece e o que fazer
    ("chuva_mm", "acima"): "Nessa época costuma chover mais do que {c} gosta. Cuide para a água não ficar parada na terra.",
    ("chuva_mm", "abaixo"): "Nessa época costuma chover menos do que {c} precisa. Se puder, prepare a irrigação.",
    ("temp_media_c", "acima"): "Nessa época faz mais calor do que {c} gosta. Vale pensar em plantar em outra época.",
    ("temp_media_c", "abaixo"): "Nessa época faz mais frio do que {c} gosta. Vale pensar em plantar em outra época.",
    ("declive_pct", None): "O terreno é inclinado, e a chuva pode levar a terra embora. Plante acompanhando as curvas do terreno.",
    ("argila_pct", None): "A terra pode não ser a melhor para essa planta. Vale fazer uma análise de solo.",
    ("ph", None): "A terra pode precisar de correção. Faça uma análise de solo antes de decidir.",
    ("geadas_ciclo", None): "Nessa época costuma gear na região. Vale pensar em plantar em outra época.",
    ("ndvi_regular", None): "A lavoura não está igual em todo lugar. Dê uma volta para ver as partes mais fracas.",
}


def nome_limpo(nome: Optional[str]) -> str:
    """Nome escrito pela pessoa -> só letras (sem link, símbolo ou quebra de linha), curto. Vazio se não sobrar nada."""
    partes = re.findall(r"[^\W\d_]+(?:['’.-][^\W\d_]+)*\.?", re.sub(r"\S*(?:://|www\.|@)\S*", " ", nome or ""))
    return " ".join(partes)[:40].strip()


def como_chamar(nome: Optional[str]) -> str:
    """'Maria Aparecida da Silva' -> 'Maria'; 'Seu João Pereira' -> 'Seu João'."""
    p = nome_limpo(nome).split()
    if not p:
        return ""
    return " ".join(p[:2]) if p[0].lower() in TRATO and len(p) > 1 else p[0]


def saudar(texto: str, nome: Optional[str]) -> str:
    n = como_chamar(nome)
    return f"Olá, {n}!\n{texto}" if n else f"Olá!\n{texto}"


def _cuidado(v, fora: Optional[dict]) -> Optional[str]:
    if v.factors.get(v.limiting_factor, 0) >= 0.8:
        return None
    f = v.limiting_factor
    t = CUIDADO.get((f, (fora or {}).get(f))) or CUIDADO.get((f, None))
    if t is None:
        t = {"chuva_mm": "A chuva dessa época não é a ideal para essa planta. Fique de olho na água.",
             "temp_media_c": "O clima dessa época não é o ideal para essa planta. Vale pensar em outra época."}.get(
                 f, "Faltam informações para dizer com certeza.")
    return t.format(c=CULTURA.get(v.crop, "a planta"))


def _lista(nomes: list) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


def relatorio(rep) -> str:
    """O relatório do talhão em poucas frases: como está, o que cuidar e quanta certeza há."""
    onde = "a lavoura de exemplo" if rep.exemplo else f"o talhão {rep.plot_name}" if rep.plot_name else "a sua lavoura"
    ordem = sorted(rep.ranking, key=lambda v: -v.score)
    melhor = ordem[0]
    minha = next((v for v in rep.ranking if v.crop == rep.crop_pref), None) if rep.crop_pref else None
    foco = minha or melhor
    linhas = [f"Eu olhei {onde} pelo satélite, junto com o clima e a terra."]
    if minha:
        c = CULTURA[minha.crop]
        if minha.score >= 70:
            linhas.append(f"Boa notícia: esse lugar é bom para {c}.")
        elif minha.score >= 50:
            linhas.append(f"Dá para plantar {c} nesse lugar, mas é preciso cuidado.")
        else:
            linhas.append(f"Esse lugar não é bom para {c}. Pense bem antes de plantar.")
        if melhor.crop != minha.crop and melhor.score - minha.score >= 10:
            linhas.append(f"Para esse lugar, {CULTURA[melhor.crop]} combina mais.")
    else:
        empate = [CULTURA[v.crop] for v in ordem if melhor.score - v.score < 5]
        if melhor.score < 50:
            linhas.append("Nenhuma das plantas que eu conheço combina bem com esse lugar agora.")
        else:
            linhas.append(f"O que mais combina com esse lugar: {_lista(empate)}.")
    r, s = rep.relations or {}, rep.stats
    cuidados = []
    if (t := _cuidado(foco, rep.fora)):
        cuidados.append(t)
    if r.get("atencao_agua"):
        cuidados.append("A lavoura está com pouca água e a chuva que vem não resolve. Fique de olho.")
    if s is not None and s.erosion_class == "alto" and foco.limiting_factor != "declive_pct":
        cuidados.append("A chuva forte pode levar a terra embora. Proteja o chão com palha ou plantas.")
    if s is not None and s.weak_area_pct is not None and s.weak_area_pct >= 25 and s.weak_area_dir:
        cuidados.append(f"Tem uma parte mais fraca {LADO.get(s.weak_area_dir, 'da lavoura')}. Comece a olhar por ali.")
    if cuidados:
        t = " ".join(cuidados[:2])
        linhas.append("O que eu recomendo: " + t[0].lower() + t[1:])
    else:
        linhas.append("O que eu recomendo: siga cuidando como está. Não vi problema agora.")
    if rep.sem_clima:
        linhas.append("Hoje eu não consegui ver a previsão do tempo.")
    if r.get("cena_antiga"):
        linhas.append("A foto do satélite não é recente, então confira no campo.")
    elif foco.confidence == "baixa":
        linhas.append("Não tenho muita certeza, então confira no campo.")
    linhas.append("Na dúvida, fale com um engenheiro agrônomo.")
    return "\n".join(linhas)


SEM_IMAGEM = ("Hoje não consegui uma foto boa da sua lavoura, porque o satélite não enxerga bem com nuvem. "
              "Amanhã eu tento de novo. Enquanto isso, só aviso sobre o clima.")


def clima(dias: list) -> str:
    """Quem informou só o município: o tempo dos próximos dias, sem números."""
    chuva, vento, frio = sum(d["chuva_mm"] for d in dias), max(d["vento_kmh"] for d in dias), min(d["tmin"] for d in dias)
    linhas = ["Olhei o clima do seu município para os próximos dias."]
    linhas.append("Vem bastante chuva. Adiante o que não pode molhar." if chuva >= 30 else
                  "Deve chover um pouco." if chuva >= 3 else "Quase não deve chover.")
    if vento >= 30:
        linhas.append("Vem vento forte. Evite pulverizar nessa hora.")
    if frio <= 4:
        linhas.append("Vai fazer muito frio. Proteja as plantas mais sensíveis.")
    linhas.append("Para eu olhar a sua lavoura pelo satélite, mande a sua localização ou responda MAPA.")
    return "\n".join(linhas)


def _parte_do_dia(h) -> str:
    h = int(h)
    return "de madrugada" if h < 5 else "de manhã" if h < 12 else "de tarde" if h < 18 else "de noite"


def _quando(ev: dict, campo: str = "inicio_h") -> str:
    d = ev.get("dia_offset")
    dia = "hoje" if d == 0 else "amanhã" if d == 1 else DIAS[ev["weekday"]] if ev.get("weekday") is not None else "nos próximos dias"
    return f"{dia} {_parte_do_dia(ev[campo])}" if ev.get(campo) not in (None, "") else dia


def alerta(a: Alert) -> tuple[str, str]:
    """(o que fazer, por quê), sem números. O horário exato está no relatório do link."""
    ev, modo = a.evidence, a.evidence.get("modo")
    if a.type == "pulverizacao":
        if modo == "agora":
            return f"Bom momento para pulverizar: {_quando(ev)}.", "O vento vai estar fraco e quase não há risco de chuva."
        if modo == "adiar":
            return f"Espere para pulverizar. O melhor momento é {_quando(ev)}.", "Antes disso, o vento ou a chuva atrapalham."
        return "Evite pulverizar nos próximos dias.", "O vento espalha e a chuva lava o que você aplicar."
    if a.type == "geada":
        porque = "O frio fica mais forte na parte baixa do terreno." if modo == "relevo" else "Vai fazer muito frio nessa hora."
        return f"Pode gear {_quando(ev)}. Proteja as plantas mais sensíveis.", porque
    if a.type == "estresse":
        if modo == "localizado":
            lado = LADO.get(ev.get("direcao"), "da lavoura")
            return f"Dê uma olhada na lavoura nesta semana, {lado}.", "Essa parte está mais fraca que o resto."
        return "Dê uma olhada na lavoura nesta semana.", "As plantas estão mais fracas do que o normal para a época."
    if modo == "janela":
        return f"Bom momento para colher: a partir de {_quando(ev)}.", "O tempo deve ficar seco."
    return "Espere um pouco para colher.", "Vem chuva nos próximos dias, e colher molhado faz perder mais."
