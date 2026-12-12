"""O que um agente de IA ou um buscador lê antes de navegar: robots.txt, sitemap.xml e llms.txt.

O Firecrawl (e outros) descobre as páginas pelo sitemap, respeita o robots.txt e converte cada página em Markdown. O
llms.txt resume o produto e o passo a passo do teste em um só lugar. Nada aqui é escondido de quem usa o site: é o mesmo
conteúdo das páginas.
"""
from html import escape

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse, Response

from app import config, exemplo

router = APIRouter()
PAGINAS = [  # (caminho, título, o que tem)
    ("/", "Início", "o que é o BALK, o que o produtor ganha, como funciona, o que é real e o que é demonstração"),
    ("/app/exemplo.html", "Exemplo pronto", "análise real de uma área pública: satélite, solo, chuva, desnível, nota e mensagem"),
    ("/app/teste.html", "Começar o teste", "conta de teste com um clique, sem telefone, e-mail ou senha"),
    ("/app/tutorial.html", "Tutorial", "passo a passo no Telegram e a mesma conversa dentro do site"),
    ("/app/exemplo/relatorio.html", "Relatório completo do exemplo", "todos os dados, mapas e a conta da nota"),
    ("/app/produtor.html", "Para produtores", "como é para quem vai usar de verdade"),
    ("/app/privacidade.html", "Privacidade", "quais dados são usados e por quanto tempo"),
    ("/app/termos.html", "Termos de uso", "limites de uso da demonstração"),
]


@router.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
def robots():
    base = config.site_url()
    # links pessoais (relatório, histórico, mapa) ficam de fora dos buscadores; o resto do site é aberto a todos
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /h/\nDisallow: /m/\n\nSitemap: {base}/sitemap.xml\n")


@router.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
def sitemap():
    base = config.site_url()
    urls = "".join(f"<url><loc>{escape(base + path)}</loc></url>" for path, _, _ in PAGINAS)
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    + urls + "</urlset>", media_type="application/xml")


@router.api_route("/llms.txt", methods=["GET", "HEAD"], include_in_schema=False)
def llms():
    base, a = config.site_url(), exemplo.area()
    bot = config.telegram_bot_username()
    tg = f"https://t.me/{bot}?start=teste" if bot else f"{base}/app/tutorial.html"
    paginas = "\n".join(f"- [{t}]({base}{path}): {d}" for path, t, d in PAGINAS)
    return PlainTextResponse(f"""# BALK

> O BALK acompanha a lavoura por satélite, clima, solo e relevo e avisa o pequeno e médio produtor, no celular, o que fazer e quando. Hoje o uso é pelo Telegram. WhatsApp, SMS e outras plataformas virão no futuro.

Este texto resume as páginas do site. Não há conteúdo aqui que não esteja nelas.

## Como funciona o teste

1. Em {base}/app/teste.html, o botão "Começar o teste grátis" abre uma conta de teste. O nome é opcional. Não há telefone, e-mail ou senha.
2. O site abre o tutorial. O botão "Analisar a área de exemplo" mostra o primeiro resultado ali mesmo.
3. O botão "Abrir o BALK no Telegram" leva ao bot ({tg}). Ao tocar em Iniciar ou mandar "Oi", a análise chega na conversa.
4. Para olhar outro lugar, há três jeitos:
   - EXEMPLO: a área pronta;
   - latitude e longitude, por exemplo: {a['lat']}, {a['lon']};
   - MAPA: um link para desenhar o talhão.
5. Para um lugar novo, o bot pergunta a cultura (soja, milho, café, feijão, hortaliça ou "não sei") e a data do plantio (dd/mm ou "não sei").
6. A mensagem vem em palavras simples, sem números, com um link para a análise aprofundada (mapas, números e fontes).

A página do tutorial tem a mesma conversa, com o mesmo robô e a mesma análise, para quem não tem Telegram.

## Área de exemplo

- Lugar: {a['lugar']}
- Latitude e longitude: {a['lat']}, {a['lon']}
- Tamanho: {a['area_ha']} hectares
- Dados: satélite, solo, chuva e desnível reais, de fontes abertas
- {a['porque']}
- {a['aviso']}

## Páginas

{paginas}

## Limites

- O BALK orienta, não prescreve: não indica produto nem dose e não substitui um engenheiro agrônomo.
- As regras agronômicas tiveram uma verificação geral de uma professora de Engenharia Agronômica. Falta o parecer de cada regra e a validação no campo.
- Se uma fonte de dados não responder, outros locais podem usar dados de amostra, e o relatório avisa.
""", media_type="text/plain; charset=utf-8")
