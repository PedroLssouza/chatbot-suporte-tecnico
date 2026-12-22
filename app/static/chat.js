"use strict";
// Chat do widget (roda dentro do iframe aberto pelo widget.js).

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const LADO_MAX = 1568, BYTES_MAX = 3.5 * 1024 * 1024;
const TIPOS = ["image/png", "image/jpeg", "image/webp", "image/gif"];
let config = {max_imagens: 3};
let anexos = [];
let enviando = false;

// --- Aparência vinda do widget --------------------------------------------------
const cor = params.get("cor");
if (/^#[0-9a-f]{3,8}$/i.test(cor || "")) document.documentElement.style.setProperty("--cor", cor);
$("titulo").textContent = (params.get("titulo") || "Suporte").slice(0, 60);
const origem = params.get("origem") || (document.referrer ? new URL(document.referrer).origin : null);
const dentroDoWidget = window.parent !== window;
if (!dentroDoWidget) $("btn-fechar").hidden = true;
$("btn-fechar").onclick = () => window.parent.postMessage({tipo: "suporte:fechar"}, "*");

// --- Armazenamento (pode estar bloqueado em alguns navegadores) ---------------------
const memoria = {};
const guardar = {
  ler: k => { try { return localStorage.getItem(k); } catch { return memoria[k] ?? null; } },
  gravar: (k, v) => { try { localStorage.setItem(k, v); } catch { memoria[k] = v; } },
  apagar: k => { try { localStorage.removeItem(k); } catch {} delete memoria[k]; },
};
const token = () => guardar.ler("suporte_token");
const conversaAtual = () => guardar.ler("suporte_conversa");

async function api(caminho, opcoes = {}) {
  const headers = {...(opcoes.headers || {})};
  if (token()) headers.Authorization = `Bearer ${token()}`;
  if (opcoes.json !== undefined) {
    headers["Content-Type"] = "application/json";
    opcoes.body = JSON.stringify(opcoes.json);
  }
  return fetch(caminho, {...opcoes, headers});
}

async function detalhe(resp) {
  try {
    const d = (await resp.json()).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return "Confira os dados informados.";
  } catch {}
  return `Erro ${resp.status}.`;
}

function mostrar(tela) {
  for (const t of ["inicio", "reconsentir", "chat"]) $(`tela-${t}`).hidden = t !== tela;
  $("btn-menu").hidden = tela !== "chat";
  if (tela === "chat") $("entrada").focus();
  if (tela === "inicio") $("nome").focus();
}

function sairDaSessao() {
  guardar.apagar("suporte_token");
  guardar.apagar("suporte_conversa");
  $("mensagens").innerHTML = "";
  mostrar("inicio");
}

// --- Início ---------------------------------------------------------------------
async function iniciar() {
  try { config = await (await fetch("/api/config")).json(); } catch {}
  document.querySelectorAll(".empresa").forEach(e => e.textContent = config.empresa || "nossa empresa");
  document.querySelectorAll(".retencao").forEach(e => e.textContent = config.retencao_dias ?? 90);
  if (config.ia_simulada) {
    document.querySelector("header small").textContent = "Modo simulado · sem IA";
    document.querySelector(".rodape").textContent = "🧪 Modo simulado: respostas automáticas, sem IA.";
  }
  if (!token()) return mostrar("inicio");
  const r = await api("/api/eu");
  if (r.status === 428) return mostrar("reconsentir");
  if (!r.ok) return sairDaSessao();
  const eu = await r.json();
  mostrar("chat");
  if (conversaAtual() && await carregarConversa(conversaAtual())) return;
  saudar(eu.nome);
}

function saudar(nome) {
  $("mensagens").innerHTML = "";
  adicionar("msg bot", `<p>Olá, ${escapar(nome.split(" ")[0])}! Descreva o problema que está ` +
    "enfrentando: o que aconteceu, a mensagem de erro (se houver) e desde quando. Se tiver um " +
    "print da tela, pode enviar também (📎, Ctrl+V ou arrastando a imagem).</p>");
}

async function carregarConversa(id) {
  const r = await api(`/api/conversas/${encodeURIComponent(id)}`);
  if (!r.ok) { guardar.apagar("suporte_conversa"); return false; }
  const c = await r.json();
  $("mensagens").innerHTML = "";
  for (const m of c.mensagens) {
    if (m.papel === "visitante") {
      const img = m.imagens ? `<span class="anexo-txt">📷 ${m.imagens} imagem(ns) enviada(s)</span>` : "";
      adicionar("msg usuario", img + escapar(m.texto));
    } else {
      adicionar("msg bot", markdown(m.texto));
    }
  }
  return c.mensagens.length > 0;
}

$("form-inicio").addEventListener("submit", async e => {
  e.preventDefault();
  const erro = $("erro-inicio"), botao = $("btn-iniciar");
  erro.textContent = "";
  const nome = $("nome").value.trim(), email = $("email").value.trim();
  if (nome.length < 2) { erro.textContent = "Informe seu nome."; return $("nome").focus(); }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email)) { erro.textContent = "Informe um e-mail válido."; return $("email").focus(); }
  if (!$("aceite").checked) { erro.textContent = "É preciso aceitar a Política de Privacidade para continuar."; return; }
  botao.disabled = true;
  try {
    const r = await api("/api/visitantes", {method: "POST", json: {
      nome, email, aceite_politica: true, politica_versao: config.politica_versao,
      origem, website: $("website").value,
    }});
    if (!r.ok) { erro.textContent = await detalhe(r); return; }
    const d = await r.json();
    guardar.gravar("suporte_token", d.token);
    guardar.apagar("suporte_conversa");
    mostrar("chat");
    saudar(d.nome);
  } catch { erro.textContent = "Falha de conexão. Tente novamente."; }
  finally { botao.disabled = false; }
});

$("btn-reconsentir").addEventListener("click", async () => {
  const erro = $("erro-reconsentir");
  if (!$("aceite-novo").checked) { erro.textContent = "Marque a caixa para aceitar a nova política."; return; }
  const r = await api("/api/visitantes/reconsentir", {method: "POST"});
  if (!r.ok) return sairDaSessao();
  iniciar();
});

// --- Menu ---------------------------------------------------------------------------
const menu = $("menu");
$("btn-menu").onclick = e => {
  e.stopPropagation();
  menu.hidden = !menu.hidden;
  $("btn-menu").setAttribute("aria-expanded", String(!menu.hidden));
};
document.addEventListener("click", () => { menu.hidden = true; });
menu.addEventListener("click", async e => {
  const acao = e.target.dataset.acao;
  if (!acao) return;
  menu.hidden = true;
  if (acao === "nova") {
    guardar.apagar("suporte_conversa");
    const r = await api("/api/eu");
    saudar(r.ok ? (await r.json()).nome : "");
  } else if (acao === "baixar") {
    const r = await api("/api/meus-dados");
    if (!r.ok) return adicionar("status aviso", escapar(await detalhe(r)));
    const url = URL.createObjectURL(await r.blob());
    const a = Object.assign(document.createElement("a"), {href: url, download: "meus-dados.json"});
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } else if (acao === "apagar") {
    if (!confirm("Apagar seus dados e todas as suas conversas? Esta ação não pode ser desfeita. " +
                 "Chamados já abertos ficam sem seus dados pessoais.")) return;
    const r = await api("/api/meus-dados", {method: "DELETE"});
    if (!r.ok) return adicionar("status aviso", escapar(await detalhe(r)));
    sairDaSessao();
    $("erro-inicio").textContent = "Seus dados foram apagados.";
  }
});

// --- Mensagens ----------------------------------------------------------------------
const NOMES_FERRAMENTAS = {
  buscar_base_conhecimento: "🔎 Consultando a base de conhecimento...",
  abrir_chamado: "🎫 Abrindo chamado...",
};

function escapar(s) {
  return String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

// Markdown mínimo: blocos de código, `código`, **negrito** e parágrafos (sempre escapado).
function markdown(texto) {
  return texto.split(/```[^\n]*\n?/).map((parte, i) => {
    if (i % 2 === 1) return `<pre><code>${escapar(parte)}</code></pre>`;
    return escapar(parte)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .split(/\n{2,}/).filter(p => p.trim())
      .map(p => `<p>${p.replace(/\n/g, "<br>")}</p>`).join("");
  }).join("");
}

function adicionar(classe, html) {
  const el = document.createElement("div");
  el.className = classe;
  el.innerHTML = html;
  $("mensagens").appendChild(el);
  $("mensagens").scrollTop = $("mensagens").scrollHeight;
  return el;
}

// --- Imagens ------------------------------------------------------------------------
function paraBase64(blob) {
  return new Promise((ok, falha) => {
    const r = new FileReader();
    r.onload = () => ok(r.result.split(",")[1]);
    r.onerror = falha;
    r.readAsDataURL(blob);
  });
}

async function prepararImagem(arquivo) {
  const url = URL.createObjectURL(arquivo);
  const img = new Image();
  await new Promise((ok, falha) => { img.onload = ok; img.onerror = falha; img.src = url; });
  const escala = Math.min(1, LADO_MAX / Math.max(img.width, img.height));
  if (TIPOS.includes(arquivo.type) && escala === 1 && arquivo.size <= BYTES_MAX) {
    return {media_type: arquivo.type, dados: await paraBase64(arquivo), url};
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(img.width * escala);
  canvas.height = Math.round(img.height * escala);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise(ok => canvas.toBlob(ok, "image/jpeg", 0.9));
  return {media_type: "image/jpeg", dados: await paraBase64(blob), url: URL.createObjectURL(blob)};
}

async function anexar(arquivos) {
  if ($("tela-chat").hidden) return;
  for (const arq of arquivos) {
    if (!arq.type.startsWith("image/")) continue;
    if (anexos.length >= config.max_imagens) {
      adicionar("status aviso", `Envie no máximo ${config.max_imagens} imagens por mensagem.`);
      break;
    }
    try { anexos.push(await prepararImagem(arq)); }
    catch { adicionar("status aviso", "Não consegui ler uma das imagens."); }
  }
  desenharAnexos();
}

function desenharAnexos() {
  const $anexos = $("anexos");
  $anexos.innerHTML = "";
  anexos.forEach((a, i) => {
    const d = document.createElement("div");
    const img = Object.assign(document.createElement("img"), {src: a.url, alt: "anexo"});
    const x = Object.assign(document.createElement("button"), {type: "button", title: "Remover", textContent: "×"});
    x.onclick = () => { anexos.splice(i, 1); desenharAnexos(); };
    d.append(img, x);
    $anexos.appendChild(d);
  });
}

$("clipe").onclick = () => $("arquivo").click();
$("arquivo").onchange = e => { anexar([...e.target.files]); e.target.value = ""; };
$("entrada").addEventListener("paste", e => {
  const imgs = [...e.clipboardData.files].filter(f => f.type.startsWith("image/"));
  if (imgs.length) { e.preventDefault(); anexar(imgs); }
});
const $app = $("app");
let profundidade = 0;
$app.addEventListener("dragenter", e => { e.preventDefault(); if ($("tela-chat").hidden) return; profundidade++; $app.classList.add("arrastando"); });
$app.addEventListener("dragleave", () => { if (--profundidade <= 0) { profundidade = 0; $app.classList.remove("arrastando"); } });
$app.addEventListener("dragover", e => e.preventDefault());
$app.addEventListener("drop", e => {
  e.preventDefault(); profundidade = 0; $app.classList.remove("arrastando");
  anexar([...e.dataTransfer.files]);
});

// --- Envio ----------------------------------------------------------------------------
async function enviar(mensagem, imagens) {
  const html = imagens.map(a => `<img src="${a.url}" alt="anexo">`).join("") + escapar(mensagem);
  adicionar("msg usuario", html);
  enviando = true;
  $("enviar").disabled = true;
  let bolha = null, texto = "", status = adicionar("status", "Digitando...");
  const limparStatus = () => { if (status) { status.remove(); status = null; } };

  try {
    const resp = await api("/api/chat", {method: "POST", json: {
      conversa_id: conversaAtual(), mensagem,
      imagens: imagens.map(({media_type, dados}) => ({media_type, dados})),
    }});
    if (resp.status === 401) { sairDaSessao(); return; }
    if (resp.status === 428) { mostrar("reconsentir"); return; }
    if (resp.status === 404) guardar.apagar("suporte_conversa");
    if (!resp.ok) { limparStatus(); adicionar("status aviso", escapar(await detalhe(resp))); return; }

    const leitor = resp.body.getReader();
    const dec = new TextDecoder();
    let buffer = "";
    while (true) {
      const {value, done} = await leitor.read();
      if (done) break;
      buffer += dec.decode(value, {stream: true});
      const eventos = buffer.split("\n\n");
      buffer = eventos.pop();
      for (const bruto of eventos) {
        if (!bruto.startsWith("data: ")) continue;
        const ev = JSON.parse(bruto.slice(6));
        if (ev.tipo === "conversa") {
          guardar.gravar("suporte_conversa", ev.id);
        } else if (ev.tipo === "texto") {
          limparStatus();
          if (!bolha) { bolha = adicionar("msg bot", ""); texto = ""; }
          texto += ev.texto;
          bolha.innerHTML = markdown(texto);
          $("mensagens").scrollTop = $("mensagens").scrollHeight;
        } else if (ev.tipo === "ferramenta") {
          limparStatus();
          bolha = null;
          status = adicionar("status", NOMES_FERRAMENTAS[ev.nome] || "Trabalhando...");
        } else if (ev.tipo === "chamado") {
          limparStatus();
          adicionar("chamado", `✅ Chamado <strong>#${Number(ev.numero)}</strong> aberto para a equipe de suporte.`);
        } else if (ev.tipo === "aviso" || ev.tipo === "erro") {
          limparStatus();
          adicionar("status aviso", escapar(ev.texto));
        }
      }
    }
  } catch {
    adicionar("status aviso", "Falha de conexão com o servidor. Tente novamente.");
  } finally {
    limparStatus();
    enviando = false;
    $("enviar").disabled = false;
    $("entrada").focus();
  }
}

$("form-chat").addEventListener("submit", e => {
  e.preventDefault();
  const m = $("entrada").value.trim();
  if ((!m && !anexos.length) || enviando) return;
  const imagens = anexos;
  anexos = [];
  desenharAnexos();
  $("entrada").value = "";
  $("entrada").style.height = "auto";
  enviar(m, imagens);
});
$("entrada").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("form-chat").requestSubmit(); }
});
$("entrada").addEventListener("input", () => {
  const t = $("entrada");
  t.style.height = "auto";
  t.style.height = t.scrollHeight + "px";
});
window.addEventListener("message", e => {
  if (e.data && e.data.tipo === "suporte:aberto" && !$("tela-chat").hidden) $("entrada").focus();
});

iniciar();
