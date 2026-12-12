// Tutorial: liga o teste ao Telegram e mostra a mesma conversa dentro do site (para quem não tem o Telegram à mão).
import { api, ApiError, el, mostrarErro, limparErro } from "/app/js/api.js";

const $ = (id) => document.getElementById(id);
let ultimo = 0, timer = null, ocupado = false, esperas = 0;

function comLinks(texto) {  // endereços viram links; o resto é texto puro (nada vira HTML)
  const out = [];
  for (const parte of texto.replace(/\*/g, "").split(/(https?:\/\/\S+)/)) {
    if (/^https?:\/\//.test(parte)) {
      const nome = /\/r\//.test(parte) ? "Abrir o relatório" : /\/m\//.test(parte) ? "Abrir o mapa" : parte;
      out.push(el("a", { href: parte, target: "_blank", rel: "noopener", text: nome }));
    } else if (parte) out.push(document.createTextNode(parte));
  }
  return out;
}

function balao(m) {
  const b = el("div", { class: "balao" + (m.de === "voce" ? " meu" : "") }, el("strong", { class: "quem", text: m.de === "voce" ? "Você" : "BALK" }));
  b.append(el("div", { class: "fala" }, ...comLinks(m.texto)));
  return b;
}

function desenhar(d) {
  const box = $("mensagens");
  if (!ultimo && !box.childElementCount && d.estado !== "ATIVO") box.append(balao({ de: "balk", texto: d.saudacao }));
  for (const m of d.mensagens) { ultimo = Math.max(ultimo, m.id); box.append(balao(m)); }
  if (d.mensagens.length) box.scrollTop = box.scrollHeight;
  ocupado = d.ocupado;
  esperas = ocupado ? esperas + 1 : 0;
  $("situacao").textContent = !ocupado ? "" : esperas > 12 ? "Buscando as imagens de satélite. Pode levar até 2 minutos." : "O BALK está respondendo.";
  for (const b of [$("btnEnviar"), $("btnExemplo")]) b.disabled = ocupado;
  const r = $("respostas");
  r.replaceChildren();
  if (!ocupado) for (const t of d.respostas) {
    const b = el("button", { class: "btn sec peq", type: "button", text: t });
    b.addEventListener("click", () => enviar(t));
    r.append(b);
  }
}

async function atualizar() {
  clearTimeout(timer);
  try { desenhar(await api("/teste?depois=" + ultimo)); } catch (e) { mostrarErro($("erroMsg"), e); }
  timer = setTimeout(atualizar, ocupado ? 1500 : 8000);  // devagar quando parado: só para mostrar o que chegar pelo Telegram
}

async function enviar(texto) {
  if (!texto || ocupado) return;
  limparErro($("erroMsg"));
  ocupado = true;
  $("btnEnviar").disabled = $("btnExemplo").disabled = true;
  $("situacao").textContent = "O BALK está respondendo.";
  try {
    await api("/teste/mensagem", { method: "POST", body: { texto } });
    $("texto").value = "";
  } catch (e) { mostrarErro($("erroMsg"), e); }
  await atualizar();
}

async function iniciar() {
  api("/config").then((cfg) => {  // o nome do bot vem do servidor; sem sessão, o link público do teste
    if (!cfg.telegram) return;
    $("nomeBot").textContent = cfg.telegram.bot;
    if (!$("linkTelegram").dataset.conta) $("linkTelegram").href = cfg.telegram.link_teste;
  }).catch(() => {});
  let d;
  try { d = await api("/teste"); } catch (e) {
    if (e instanceof ApiError && e.status === 403) { $("semSessao").classList.add("escondido"); $("contaReal").classList.remove("escondido"); }
    return;  // sem sessão: a página já mostra o botão de entrar
  }
  $("semSessao").classList.add("escondido");
  $("comSessao").classList.remove("escondido");
  $("conversaVazia").classList.add("escondido");
  $("conversaAtiva").classList.remove("escondido");
  desenhar(d);
  timer = setTimeout(atualizar, ocupado ? 1500 : 8000);
  $("btnExemplo").addEventListener("click", () => { enviar("EXEMPLO"); $("conversa").scrollIntoView(); });
  $("formMsg").addEventListener("submit", (ev) => { ev.preventDefault(); enviar($("texto").value.trim()); });
  try {
    const r = await api("/teste/telegram", { method: "POST", body: {} });
    if (r.link) { $("linkTelegram").dataset.conta = "1"; $("linkTelegram").href = r.link; $("dicaSim").classList.add("escondido"); }
  } catch (e) { /* o link público do teste continua valendo */ }
}

iniciar();
