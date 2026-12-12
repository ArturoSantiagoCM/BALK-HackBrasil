// Escolher o local SEM desenhar: área de exemplo ou latitude e longitude. Não depende do mapa (que precisa de WebGL):
// fala direto com a API, então funciona mesmo se o mapa não abrir. O servidor valida a geometria, como sempre.
import { api, ApiError, mostrarErro, limparErro } from "/app/js/api.js";

const $ = (id) => document.getElementById(id);
const num = (id) => Number($(id).value.trim().replace(",", "."));

function quadrado(lat, lon, ha) {
  const meio = Math.sqrt(ha * 10000) / 2, dLat = meio / 111320, dLon = meio / (111320 * Math.cos((lat * Math.PI) / 180));
  const r = (x) => Math.round(x * 1e7) / 1e7;
  const a = [r(lon - dLon), r(lat - dLat)], c = [r(lon + dLon), r(lat + dLat)];
  return { type: "Polygon", coordinates: [[a, [c[0], a[1]], c, [a[0], c[1]], a]] };
}

async function salvar(corpo) {
  limparErro($("erroAtalho"));
  $("okAtalho").classList.add("escondido");
  $("btnAreaExemplo").disabled = $("btnCoord").disabled = true;
  try {
    const r = await api("/plots", { method: "POST", body: corpo });
    const me = await api("/me");
    $("okAtalhoTxt").textContent = `Local salvo: ${corpo.name}. ` + (!r.relatorio_a_caminho ? "Ele entra na próxima análise."
      : me.teste && !me.telegram_ligado ? "A análise está sendo feita e aparece na conversa do tutorial." : "A análise está a caminho no seu Telegram.");
    $("okAtalhoLink").classList.toggle("escondido", !me.teste);
    $("okAtalho").classList.remove("escondido");
    document.dispatchEvent(new CustomEvent("balk:talhao-novo"));
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) { location.href = "/app/teste.html"; return; }
    mostrarErro($("erroAtalho"), e);
  } finally { $("btnAreaExemplo").disabled = $("btnCoord").disabled = false; }
}

$("btnAreaExemplo").addEventListener("click", async () => {
  try {
    const x = (await api("/config")).exemplo;
    await salvar({ name: x.nome, geometry: x.geometry, crop: x.cultura, planting_date: x.plantio });
  } catch (e) { mostrarErro($("erroAtalho"), e); }
});

$("formCoord").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const lat = num("coordLat"), lon = num("coordLon"), ha = num("coordHa");
  const vazio = !$("coordLat").value.trim() || !$("coordLon").value.trim();
  if (vazio || !Number.isFinite(lat) || !Number.isFinite(lon) || !(ha > 0)) {
    $("erroAtalho").textContent = "Preencha latitude, longitude e hectares com números. Exemplo: -23.1998, -51.1736 e 7.";
    $("erroAtalho").classList.remove("escondido");
    return;
  }
  salvar({ name: `Ponto ${lat.toFixed(4)}, ${lon.toFixed(4)}`, geometry: quadrado(lat, lon, ha), crop: $("coordCultura").value || null, planting_date: null });
});
