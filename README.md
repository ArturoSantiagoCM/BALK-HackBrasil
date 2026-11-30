# BALK

**Satélite, clima e solo transformados em orientação agronômica curta, no celular do pequeno e médio produtor.**
Sem aplicativo e sem hardware na fazenda. O produtor se cadastra, desenha o talhão no mapa uma vez e passa a receber
uma análise diária e os avisos que exigem decisão: geada, hora boa de pulverizar, lavoura com sinal de estresse,
colheita e melhor hora de saída da carga.

> O sistema **orienta e não prescreve**: sem produto e sem dose. Todo relatório traz o aviso *"Estimativa orientativa
> a partir de dados de satélite e clima. Não substitui um engenheiro agrônomo."*

## Entrega no Hack Brasil 2026

| | |
|---|---|
| **Trilha** | Logística & automação (o BALK automatiza o fluxo de informação do campo: dados abertos → análise → mensagem → resposta do produtor → equipe e cooperativa) |
| **Demo (sem instalar nada)** | <https://balk-demo.onrender.com> |
| **Vídeo (até 3 min)** | [link do vídeo] |
| **Repositório** | <https://github.com/ArturoSantiagoCM/BALK-HackBrasil> (branch `main`) |

**Como o júri testa, em 5 minutos:**
1. **No navegador:** abra a demo. Na página inicial, a seção *Demonstração* mostra o que o produtor recebe e a conta
   de cada recomendação. O **simulador completo** (`/demo/index.html`) tem dois celulares na tela e os painéis da
   equipe e da cooperativa. Nada é enviado de verdade.
2. **No seu celular, pelo Telegram:** em *Criar conta*, abra o bot do BALK no Telegram, toque em **Iniciar** e em
   **Compartilhar meu número**. Volte ao site, peça o código (chega no bot), desenhe um talhão e conclua. O relatório
   do talhão chega no bot, com o mapa e o link do relatório completo. Responda **SEMANAL** e depois **DIARIO** para
   ver a troca de frequência.
3. **Sem Telegram, por SMS:** peça o código no site com o seu número, sem abrir o bot. Ele chega por SMS, do número
   do BALK que aparece na página de cadastro. Os relatórios e as análises também chegam por SMS, e você responde por
   SMS (SEMANAL, DIARIO, SAIR). Também dá para se cadastrar só por SMS: mande `BALK soja 20/10 Sorriso MT` para esse
   número e responda SIM.
4. **Pela conversa no Telegram:** mande **Oi** para o bot e faça o cadastro respondendo às perguntas (pin de
   localização, cultura, data do plantio).

O servidor gratuito dorme depois de 15 minutos sem acesso: o primeiro acesso pode levar cerca de 1 minuto.

### Canais de mensagem: o que está na entrega e o que vem depois

| Canal | Estado | Detalhe |
|---|---|---|
| **Telegram** (bot oficial) | **Funcionando na demo pública** | Canal principal da demo. Faz tudo o que o WhatsApp faria: cadastro pela conversa, código do site, relatório com mapa, análise diária, avisos e respostas 1/2. É o canal da demonstração porque o júri consegue testar no próprio celular, sem chip e sem custo |
| **WhatsApp** | **Próximo passo** | O produto é pensado para o WhatsApp. O código fala com a API oficial da Meta (WhatsApp Cloud API, com templates aprovados) e com o OpenWA, um gateway para testes. Com o OpenWA, funcionou num computador da equipe com um número de teste (aparece no vídeo). Falta uma conta da Meta com número verificado e templates aprovados |
| **SMS** | **Funcionando na demo pública** | Para quem não tem internet ou não usa Telegram: mensagem de até 160 caracteres, sem acento. Na demo, sai de um **celular-ponte**: um Android da equipe, com chip e o app SMS Gateway for Android. Quem não abriu o bot recebe por SMS, e o SMS é a reserva do bot. **Próximo passo:** um provedor de SMS nacional, com número próprio do BALK, no lugar do celular-ponte (o código já fala com a Twilio) |

Os três canais usam a mesma conversa e as mesmas mensagens: trocar de canal não muda a lógica.

### O que é real e o que é simulado na demo pública

| Peça | Na demo |
|---|---|
| Site, cadastro com código, mapa dos talhões, minha área, histórico | Real |
| Bot do Telegram (código, relatório, avisos, respostas, frequência da análise) | Real |
| SMS pelo celular-ponte (código, relatório, avisos, respostas, cadastro por SMS) | Real. Se o celular da equipe estiver desligado ou sem sinal, o SMS atrasa ou não chega |
| Simulador | Só aceita números fictícios (DDD 00) e nunca usa o chip: ninguém consegue disparar SMS para terceiros pela demo |
| Análise às 5h e alertas às 6h05 (agendador interno, `BALK_SCHEDULER=1`) | Real |
| Cálculo da nota, alertas, silêncio, mensagens, relatório com a conta | Real |
| Dados de satélite, relevo, solo e clima | **Amostra** (`DATA_MODE=simulado`), para responder rápido e sem falha externa. A leitura real (Sentinel-2, Copernicus DEM, SoilGrids e Open-Meteo) foi rodada em 27/11/2026, num talhão de 39 ha em Sorriso (MT), com 63 a 79 s por talhão. Ver [`docs/CERTIFICACAO_MVP.md`](docs/CERTIFICACAO_MVP.md), seção 5 |
| Produtores da cooperativa de exemplo | Fictícios (DDD 00, que não existe). Nunca saem por canal real |
| Regras agronômicas | De referências públicas, **em revisão** por agrônomos ([`docs/VALIDACAO_REGRAS.md`](docs/VALIDACAO_REGRAS.md)) |

## O problema

Só 19,9% dos estabelecimentos rurais brasileiros recebem assistência técnica, e cerca de 72% não têm internet na
propriedade (IBGE, Censo Agropecuário 2017). O produtor decide plantio, pulverização e colheita sem dado do próprio
terreno. O BALK leva essa informação ao canal de mensagem que ele já usa, e só quando há algo a decidir.

## Como funciona

```
cadastro (mensagem, site ou CSV da cooperativa) ──> talhão (pin, município ou desenho no mapa)
  ──> dados abertos do local: Sentinel-2, Copernicus DEM, SoilGrids, Open-Meteo
  ──> motor espacial (relevo, NDVI/NDMI/NDRE, zonas, área fraca, erosão, baixada x geada)
  ──> nota de viabilidade (0 a 100, fator limitante) e alertas (pulverização, geada, estresse, colheita)
  ──> silêncio (no máximo 2 avisos por semana, horário quieto) ──> mensagem curta + relatório detalhado com a conta
  ──> resposta do produtor (1 = vou fazer, 2 = falar com agrônomo) ──> equipe, métricas e previsão da cooperativa
```

- **Análise periódica:** uma análise por talhão às 5h (horário de Brasília). O produtor escolhe a frequência
  respondendo **DIARIO**, **2 DIAS**, **SEMANAL**, **MENSAL** ou **PAUSAR**. Os avisos importantes continuam.
- **Ao cadastrar um talhão,** a análise dele sai na hora.
- **Logística (M7):** melhor hora de saída da carga, rota, frete estimado e previsão de recebimento da cooperativa.

### Arquitetura

FastAPI decide, o motor espacial calcula, os canais só entregam. Toda a lógica é testável sem rede.

| Pasta | Módulo |
|---|---|
| `app/ingest/` | M1: cadastro pela conversa (máquina de estados), SMS em uma linha, CSV da cooperativa |
| `app/data/` | M2: clima (Open-Meteo), histórico de 5 anos, recortes Sentinel-2, DEM e SoilGrids, dados de amostra |
| `app/geo/`, `app/engine/` | M3: motor espacial próprio (relevo de Horn, TPI, índices, zonas, área fraca) e mapa PNG |
| `app/viability/` | M4: nota trapezoidal por fator, ranking de 3 culturas, fator limitante, confiança |
| `app/alerts/` | M5: pulverização (Delta T), geada, estresse (z-score do NDVI), colheita; silêncio |
| `app/message/` | M6: textos fixos em pt/es/en, SMS de até 160 caracteres, validador, IA de redação opcional |
| `app/logistics/` | M7: rota (OSRM), melhor hora de saída, frete, previsão da cooperativa |
| `app/schedule.py` | Análise periódica, comandos de frequência e agendador interno |
| `app/channels.py`, `app/delivery.py`, `app/webhooks.py` | Canais (Telegram, WhatsApp da Meta, OpenWA, Twilio, celular-ponte, console), entrega com repetição e reserva, webhooks assinados |
| `app/auth.py`, `app/site_api.py`, `web/` | Site: código de 6 dígitos (sem senha), mapa para desenhar talhões, minha área, histórico por safra |
| `app/report/` | Relatório detalhado do link: dados, mapas, a conta da nota e o porquê de cada aviso |
| `demo/` | Simulador web e a cooperativa de exemplo (`coop.csv`, 5 produtores fictícios) |
| `n8n/` | Fluxos opcionais (gerados por script, não importados num n8n real) |

Limiares só em `rules.yaml` e `crops.yaml`, sempre com a fonte. Contratos em `app/models.py`.

## Rodar na sua máquina (Python 3.12)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATA_MODE = "simulado"
uvicorn app.main:app --reload
```

Linux ou macOS: `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && DATA_MODE=simulado uvicorn app.main:app --reload`

Abra <http://localhost:8000> (site), <http://localhost:8000/demo/index.html> (simulador) e <http://localhost:8000/docs> (API).
Sem `BALK_ENV`, o servidor roda em modo de desenvolvimento: liga o simulador e rotas de teste. Em servidor, use
`BALK_ENV=demo` (demonstração pública) ou `BALK_ENV=production`; nos dois, o BALK se recusa a subir sem chave, segredo e https.

- **Testes:** `python -m pytest -q` (mais de 360 testes, cerca de 3 minutos, dados simulados e banco temporário).
- **Modos de dados (`DATA_MODE`):** `simulado` (offline), `real` (APIs abertas) e `auto` (tenta real e cai para cache).
- **Variáveis:** copie `.env.example` para `.env`. Nunca versione o `.env`.

## Documentação

| Documento | Para quê |
|---|---|
| [`docs/GUIA_PROGRAMADORES.md`](docs/GUIA_PROGRAMADORES.md) | Como cada parte funciona, como testar e adaptar, a decisão sobre o QGIS |
| [`docs/CANAIS_REAIS.md`](docs/CANAIS_REAIS.md) | Ligar os canais de verdade: o bot do Telegram e o celular-ponte de SMS (os da entrega) e o OpenWA |
| [`docs/OPERACAO.md`](docs/OPERACAO.md) | Colocar em produção (Meta, provedor de SMS, servidor, rotinas), com checklist |
| [`docs/CERTIFICACAO_MVP.md`](docs/CERTIFICACAO_MVP.md) | O que foi conferido de ponta a ponta, inclusive a rodada com dados reais |
| [`docs/VALIDACAO_REGRAS.md`](docs/VALIDACAO_REGRAS.md) | O que a pesquisa confirmou de cada regra agronômica |
| [`docs/BACKTEST.md`](docs/BACKTEST.md) | Geada e chuva contra o histórico real |

## Limites assumidos

- **Não é tempo real de satélite.** O Sentinel-2 passa a cada poucos dias; o clima é horário.
- **Regras em revisão.** Foram conferidas na web (Embrapa, MAPA/ZARC, FAO, ADAPAR, ANTT) e o que não achou fonte está
  marcado como premissa. Isso não é validação por agrônomo.
- **Resolução de 10 m:** talhões pequenos têm margem de erro maior, e a confiança cai.
- **Cadastro só por município** dá o centro da cidade: o produtor recebe o clima dos próximos dias e os avisos de clima, até mandar o pin de localização ou desenhar o talhão (aí vem a análise da lavoura).
- Frete, velocidade, caminhão e produtividade por cultura são premissas em `rules.yaml` e `crops.yaml`.
- Open-Meteo gratuito e OSRM público servem ao hackathon, não à venda.
- Um processo e SQLite. No Render gratuito o banco não é persistente: reiniciar o servidor apaga os cadastros (os
  produtores de exemplo são recarregados).

## Estado de cada parte

| Parte | Estado |
|---|---|
| Cadastro, dados, motor espacial, nota, alertas, silêncio, mensagens, relatório, logística | Implementados e cobertos por testes automáticos (dados simulados) |
| Site (código, mapa, vários talhões, minha área, histórico por safra) | Testado e conferido no navegador |
| Bot do Telegram | Testado e em uso na demo pública |
| Análise periódica e comandos de frequência | Testados |
| Dados reais de satélite, relevo, solo e clima | Rodados em 27/11/2026; o teste achou e corrigiu três falhas (`docs/CERTIFICACAO_MVP.md`) |
| WhatsApp pelo OpenWA | Funcionou num computador da equipe com um número de teste |
| WhatsApp da Meta e SMS pela Twilio | Código e assinaturas testados com cargas de exemplo; **nunca** usados com contas reais |
| SMS pelo celular-ponte | Testado e em uso na demo pública |
| Backtest de geada e chuva | 1.530 noites em 5 pontos: geada com 67% de precisão e 80% de recall contra reanálise, não contra estação |
| Motor QGIS opcional, Docker, n8n | Não testados. Nenhum código do QGIS está no repositório (GPL): os métodos foram reimplementados |
| IA de redação | Opcional; sem chave, usa o texto fixo |

## Regulamento do Hack Brasil 2026

- **Repositório:** público, criado em 25/11/2026, depois da abertura (item 6.1), sem fork e sem histórico importado.
  Fica público pelo menos até 15/12/2026 (6.7).
- **Congelamento:** de 30/11/2026, 23h59, até a final, nenhum commit neste repositório (8.4).
- **Código de terceiros:** só bibliotecas de navegador com licenças permissivas, listadas em
  [`web/vendor/LICENSES.md`](web/vendor/LICENSES.md) (6.5). Gateways e o QGIS são usados como ferramentas externas,
  sem código no repositório.
- **IA:** a equipe usou assistentes de IA para programar e escrever (permitido pelo item 6.4). O guia de como foi feito
  está em `docs/GUIA_PROGRAMADORES.md`, seção 9, e em `CLAUDE.md`.
- **Dados pessoais (6.9):** a demo não expõe dados de terceiros. Os produtores de exemplo são fictícios; quem se
  cadastra informa o próprio número e pode apagar a conta em *Minha área*. Consentimentos versionados em `consent.yaml`.
  O simulador não envia SMS para números de verdade, e o pedido de código tem limite por número e por acesso.
- **Demo sem instalação (7.4)** e **no ar durante a avaliação (7.3):** site no Render, mantido acordado por um ping a
  cada 10 minutos.

## Licença

MIT ([`LICENSE`](LICENSE)). As bibliotecas em `web/vendor/` mantêm as próprias licenças.
