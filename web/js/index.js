const S = [
  {
    id: "pulv",
    t: "Hora de pulverizar",
    d: "Evita desperdício de defensivo com vento forte.",
    h: "05:45",
    m: "Olá, Seu João! Bom momento para pulverizar: hoje de manhã. O vento vai estar fraco e quase não há risco de chuva.",
    c: "alta",
    f: [
      ["Vento às 7h", "6 km/h", 0.4, 92, "Open-Meteo"],
      ["Umidade do ar", "68%", 0.25, 85, "Open-Meteo"],
      ["Temperatura", "22 °C", 0.2, 90, "Open-Meteo"],
      ["Chuva em 6 h", "0 mm", 0.15, 100, "Open-Meteo"],
    ],
    lim: "Vento depois das 10h",
  },
  {
    id: "gea",
    t: "Alerta de geada",
    d: "Protege hortaliças sensíveis antes do frio da madrugada.",
    h: "17:30",
    m: "Olá, Seu João! Pode gear amanhã de madrugada. Proteja as plantas mais sensíveis. O frio fica mais forte na parte baixa do terreno.",
    c: "alta",
    f: [
      ["Mínima prevista", "2 °C", 0.5, 95, "Open-Meteo"],
      ["Altitude do talhão", "820 m", 0.2, 70, "Copernicus DEM"],
      ["Céu limpo", "sim", 0.2, 90, "Open-Meteo"],
      ["Vento calmo", "3 km/h", 0.1, 100, "Open-Meteo"],
    ],
    lim: "Mínima prevista",
  },
  {
    id: "col",
    t: "Colheita e estrada",
    d: "Sincroniza a colheita e o transporte antes da chuva.",
    h: "06:10",
    m: "Olá, Seu João! Vem chuva forte na quarta-feira. Se puder, colha antes e leve a carga com a estrada seca.",
    c: "média",
    f: [
      ["Chuva prevista", "38 mm", 0.45, 88, "Open-Meteo"],
      ["Maturação (NDVI)", "0,72", 0.25, 75, "Sentinel-2"],
      ["Tempo de rota", "2 h 10", 0.2, 60, "OSRM"],
      ["Incerteza da previsão", "alta", 0.1, 40, "Open-Meteo"],
    ],
    lim: "Incerteza da previsão",
  },
  {
    id: "lav",
    t: "Olho na lavoura",
    d: "O satélite detecta uma área mais fraca que em outras safras.",
    h: "08:15",
    m: "Olá, Seu João! Dê uma olhada na lavoura nesta semana, do lado norte. Essa parte está mais fraca que o resto.",
    c: "vale conferir",
    f: [
      ["NDVI do canto norte", "0,41", 0.5, 55, "Sentinel-2"],
      ["NDVI médio do talhão", "0,68", 0.25, 80, "Sentinel-2"],
      ["Chuva dos últimos 15 dias", "12 mm", 0.15, 50, "Open-Meteo"],
      ["Declividade", "9%", 0.1, 70, "Copernicus DEM"],
    ],
    lim: "NDVI do canto norte",
  },
];

// Os botões, a primeira mensagem e a primeira conta já vêm no HTML: a página diz tudo mesmo sem JavaScript.
let cur = 0;
const $ = (i) => document.getElementById(i);
const botoes = [...$("scen").querySelectorAll("button")];

function bubble(txt, me, small) {
  const d = document.createElement("div");
  d.className = "msg" + (me ? " me" : "");
  d.textContent = txt;
  if (small) {
    const e = document.createElement("small");
    e.textContent = small;
    d.appendChild(e);
  }
  return d;
}

const br = (n, casas) => n.toFixed(casas).replace(".", ",");

function render() {
  const s = S[cur];
  botoes.forEach((b, i) => b.setAttribute("aria-pressed", String(i === cur)));
  $("tm").textContent = s.h;
  $("chat").replaceChildren(bubble(s.m, false, s.h + " · Responda 1 se vai fazer ou 2 para falar com o agrônomo"));
  $("rows").replaceChildren(...s.f.map(([fator, valor, peso, nota, fonte]) => {
    const tr = document.createElement("tr");
    for (const c of [fator, valor, String(peso).replace(".", ","), br(peso * nota, 1), fonte]) {
      const td = document.createElement("td");
      td.textContent = c;
      tr.appendChild(td);
    }
    return tr;
  }));
  const total = s.f.reduce((soma, f) => soma + f[2] * f[3], 0);
  $("tmeta").textContent = `Índice da janela: ${total.toFixed(0)} de 100 · Fator limitante: ${s.lim} · Confiança: ${s.c}. Valores de exemplo.`;
}

function reply(txt, ans) {
  $("chat").append(bubble(txt, true, "agora"), bubble(ans, false));
}

botoes.forEach((b, i) => b.addEventListener("click", () => { cur = i; render(); }));
$("r1").addEventListener("click", () => reply("1", "Anotado. Eu volto a avisar se algo mudar."));
$("r2").addEventListener("click", () => reply("2", "Certo. Um agrônomo vai entrar em contato. (Resposta simulada nesta demonstração.)"));
$("why").addEventListener("click", () => {
  const t = $("trace");
  t.hidden = !t.hidden;
  $("why").setAttribute("aria-expanded", String(!t.hidden));
  $("why").textContent = t.hidden ? "Mostrar a conta" : "Ocultar a conta";
});
render();
