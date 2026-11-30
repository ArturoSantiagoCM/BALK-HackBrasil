import { api, mostrarErro, limparErro } from "/app/js/api.js";

const $ = (id) => document.getElementById(id);

// /app/cadastro.html?modo=entrar: o mesmo fluxo (código por SMS) serve para entrar; só o título muda
if (new URLSearchParams(location.search).get("modo") === "entrar") {
  const h1 = document.querySelector("main h1");
  if (h1) h1.textContent = "Entrar";
  document.title = "BALK: entrar";
}
let telefone = "";

async function carregar() {
  try {
    const cfg = await api("/config");
    $("t1").textContent = cfg.consentimento.dados_localizacao;
    $("t2").textContent = cfg.consentimento.mensagens;
    $("versao").textContent = "Texto de consentimento " + cfg.consentimento.versao + (cfg.consentimento.status ? " (" + cfg.consentimento.status + ")" : "") + ".";
    const tg = cfg.telegram;  // só existe quando o BALK fala pelo bot do Telegram (demonstração)
    if (tg) {
      $("telegram-bot").textContent = tg.bot;
      $("telegram-link").href = tg.link;
      $("telegram").classList.remove("escondido");
      $("tg-dica").classList.remove("escondido");
      document.querySelectorAll(".canal-nome").forEach((el) => { el.textContent = cfg.numero_sms ? "Telegram (ou por SMS, se você não abriu o bot)" : "Telegram"; });
      $("passo1-t").textContent = "1. Seu celular (o mesmo número do Telegram)";
    }
    if (cfg.numero_sms) {
      // o produtor precisa reconhecer o remetente e saber para onde responder (SAIR, MAPA, SEMANAL...)
      $("numeroBalk").textContent = (tg ? "Não usa Telegram? Os SMS do BALK chegam do número " : "Os SMS do BALK chegam do número ")
        + cfg.numero_sms + ". Salve esse contato: é para ele que você responde.";
      $("numeroBalk").classList.remove("escondido");
    }
  } catch (e) {
    mostrarErro($("erro1"), e);
  }
}

$("f1").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  limparErro($("erro1"));
  if (!$("c1").checked || !$("c2").checked) {
    mostrarErro($("erro1"), { msgs: [] });
    $("erro1").textContent = "Marque os dois itens para continuar. Eles são separados de propósito: você escolhe cada um.";
    return;
  }
  telefone = $("tel").value.trim();
  $("enviar").disabled = true;
  try {
    const r = await api("/signup/start", { method: "POST", body: { name: $("nome").value.trim(), phone: telefone, consent_dados: true, consent_mensagens: true } });
    $("passo1").classList.add("escondido");
    $("passo2").classList.remove("escondido");
    if (!r.enviado) {
      mostrarErro($("erro2"), { msgs: [] });
      $("erro2").textContent = "Não consegui enviar o código agora. Volte e tente de novo em alguns minutos.";
    }
    $("cod").focus();
  } catch (e) {
    mostrarErro($("erro1"), e);
  } finally {
    $("enviar").disabled = false;
  }
});

$("f2").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  limparErro($("erro2"));
  try {
    const r = await api("/signup/verify", { method: "POST", body: { phone: telefone, code: $("cod").value.trim() } });
    location.href = r.estado === "ATIVO" ? "/app/meus.html" : "/app/mapa.html";
  } catch (e) {
    mostrarErro($("erro2"), e);
  }
});

$("voltar").addEventListener("click", () => {
  $("passo2").classList.add("escondido");
  $("passo1").classList.remove("escondido");
  $("cod").value = "";
});

carregar();
