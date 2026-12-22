"use strict";
// Painel da equipe. Todo texto vindo do banco entra via textContent (nunca innerHTML),
// porque chamados e conversas contêm texto escrito por visitantes e pela IA.

const $ = id => document.getElementById(id);

function el(tag, props = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e) e[k] = v;
    else e.setAttribute(k, v);
  }
  for (const f of filhos) if (f != null) e.append(f instanceof Node ? f : String(f));
  return e;
}

async function api(caminho, opcoes = {}) {
  const headers = {};
  if (opcoes.json !== undefined) {
    headers["Content-Type"] = "application/json";
    opcoes.body = JSON.stringify(opcoes.json);
  }
  const r = await fetch(caminho, {...opcoes, headers});
  if (r.status === 401) { location.href = "/painel/login"; throw new Error("login"); }
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    try { const d = (await r.json()).detail; if (typeof d === "string") msg = d; } catch {}
    alert(msg);
    throw new Error(msg);
  }
  return r;
}

const data = s => s ? new Date(s).toLocaleString("pt-BR", {dateStyle: "short", timeStyle: "short"}) : "—";
const ROTULO_STATUS = {aberto: "Aberto", em_andamento: "Em andamento", resolvido: "Resolvido", cancelado: "Cancelado"};

// --- Abas -------------------------------------------------------------------------
const carregar = {chamados: carregarChamados, auditoria: carregarAuditoria};
$("abas").addEventListener("click", e => {
  const aba = e.target.dataset.aba;
  if (!aba) return;
  for (const b of $("abas").querySelectorAll("button")) b.classList.toggle("ativa", b === e.target);
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== `aba-${aba}`;
  carregar[aba]?.();
});

// --- Chamados -----------------------------------------------------------------------
async function carregarChamados() {
  const status = $("filtro-status").value;
  const r = await api(`/api/equipe/chamados${status ? `?status=${status}` : ""}`);
  const lista = await r.json();
  const alvo = $("lista-chamados");
  alvo.replaceChildren();
  if (!lista.length) return alvo.append(el("div", {class: "vazio"}, "Nenhum chamado aqui."));
  for (const c of lista) alvo.append(cartaoChamado(c));
}

function cartaoChamado(c) {
  const seletor = el("select", {"aria-label": "Status", onchange: async e => {
    await api(`/api/equipe/chamados/${c.id}`, {method: "PATCH", json: {status: e.target.value}});
    carregarChamados();
  }});
  for (const [valor, rotulo] of Object.entries(ROTULO_STATUS)) {
    seletor.append(el("option", {value: valor, selected: valor === c.status}, rotulo));
  }
  const quem = c.visitante_nome ? `${c.visitante_nome} <${c.visitante_email}>` : "titular removido";
  return el("div", {class: "chamado"},
    el("div", {class: "topo"},
      el("span", {class: `etiqueta p-${c.prioridade}`}, c.prioridade),
      el("h3", {}, `#${c.id} · ${c.titulo}`),
      el("div", {class: "acoes-linha"},
        c.conversa_id ? el("button", {type: "button", onclick: () => abrirConversa(c.conversa_id, c.id)}, "Ver conversa") : null,
        seletor)),
    el("p", {class: "meta"}, `${quem} · aberto em ${data(c.criado_em)}`,
      c.anonimizado ? " · dados anonimizados" : ""),
    el("details", {},
      el("summary", {}, "Detalhes"),
      el("dl", {},
        el("dt", {}, "Descrição"), el("dd", {}, c.descricao),
        el("dt", {}, "Já tentado"), el("dd", {}, c.passos_tentados),
        el("dt", {}, "Contato"), el("dd", {}, c.contato),
        el("dt", {}, "Atualizado"), el("dd", {}, data(c.atualizado_em)))));
}

async function abrirConversa(id, chamado) {
  const r = await api(`/api/equipe/conversas/${id}`);
  const c = await r.json();
  $("dialogo-titulo").textContent = `Conversa do chamado #${chamado}`;
  const corpo = $("dialogo-corpo");
  corpo.replaceChildren();
  for (const m of c.mensagens) {
    corpo.append(el("div", {class: `fala ${m.papel}`},
      m.imagens ? el("small", {}, `📷 ${m.imagens} imagem(ns)`) : null, m.texto));
  }
  if (!c.mensagens.length) corpo.append(el("p", {}, "Conversa vazia."));
  $("dialogo").showModal();
}
$("dialogo-fechar").onclick = () => $("dialogo").close();
$("filtro-status").onchange = carregarChamados;
$("atualizar").onclick = carregarChamados;

// --- Titulares (LGPD) ----------------------------------------------------------------
$("form-titular").addEventListener("submit", async e => {
  e.preventDefault();
  const email = $("email-titular").value.trim();
  const r = await api(`/api/equipe/titulares?email=${encodeURIComponent(email)}`);
  const lista = await r.json();
  const alvo = $("lista-titulares");
  alvo.replaceChildren();
  if (!lista.length) return alvo.append(el("div", {class: "vazio"}, "Nenhum dado encontrado para esse e-mail."));
  const tabela = el("table", {}, el("tr", {},
    ...["Nome", "E-mail", "Primeiro acesso", "Último acesso", "Conversas", "Chamados", ""].map(t => el("th", {}, t))));
  for (const t of lista) {
    tabela.append(el("tr", {class: "linha"},
      el("td", {}, t.nome), el("td", {}, t.email), el("td", {}, data(t.criado_em)),
      el("td", {}, data(t.ultimo_acesso)), el("td", {}, t.conversas), el("td", {}, t.chamados),
      el("td", {},
        el("button", {type: "button", onclick: () => exportar(t.id)}, "Exportar"), " ",
        el("button", {type: "button", class: "perigo", onclick: () => apagar(t)}, "Apagar"))));
  }
  alvo.append(tabela);
});

async function exportar(id) {
  const r = await api(`/api/equipe/titulares/${id}/dados`);
  const url = URL.createObjectURL(await r.blob());
  const a = el("a", {href: url, download: `titular-${id}.json`});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function apagar(t) {
  if (!confirm(`Apagar todos os dados de ${t.nome} (${t.email})? Conversas serão excluídas e ` +
               "chamados ficarão anonimizados. Esta ação não pode ser desfeita.")) return;
  await api(`/api/equipe/titulares/${t.id}`, {method: "DELETE"});
  $("form-titular").requestSubmit();
}

// --- Auditoria -------------------------------------------------------------------------
async function carregarAuditoria() {
  const r = await api("/api/equipe/auditoria");
  const lista = await r.json();
  const tabela = el("table", {}, el("tr", {}, ...["Quando", "Quem", "Ação", "Alvo", "Detalhes"].map(t => el("th", {}, t))));
  for (const a of lista) {
    tabela.append(el("tr", {},
      el("td", {}, data(a.em)), el("td", {}, a.usuario || "sistema/titular"), el("td", {}, a.acao),
      el("td", {}, el("code", {}, a.alvo || "")), el("td", {}, el("code", {}, a.detalhes ? JSON.stringify(a.detalhes) : ""))));
  }
  $("lista-auditoria").replaceChildren(tabela);
}

// --- Base de conhecimento ---------------------------------------------------------------
$("recarregar").onclick = async () => {
  const r = await api("/api/equipe/base/recarregar", {method: "POST"});
  $("resultado-base").textContent = `Base recarregada: ${(await r.json()).trechos_indexados} trechos indexados.`;
};

// --- Sessão -----------------------------------------------------------------------------
$("sair").onclick = async () => {
  await fetch("/api/equipe/logout", {method: "POST"});
  location.href = "/painel/login";
};

(async () => {
  const eu = await (await api("/api/equipe/eu")).json();
  $("nome").textContent = eu.nome;
  if (eu.papel === "admin") $("botao-auditoria").hidden = false;
  carregarChamados();
})();
