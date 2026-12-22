/*
 * Widget de chat de suporte. Para usar em qualquer site, cole antes de </body>:
 *
 *   <script src="https://SEU-SERVIDOR/widget.js" data-titulo="Suporte" data-cor="#2457d6" defer></script>
 *
 * Opções (atributos data-*):
 *   data-titulo    título no topo do chat            (padrão: "Suporte")
 *   data-cor       cor principal, em hexadecimal      (padrão: #2457d6)
 *   data-posicao   "direita" ou "esquerda"            (padrão: direita)
 *   data-saudacao  balão de convite ("" para ocultar) (padrão: "Precisa de ajuda? Fale com a gente!")
 *
 * O chat roda dentro de um iframe do próprio servidor do chatbot: o site não tem acesso às
 * conversas, e o site precisa estar autorizado em SITES_PERMITIDOS no servidor.
 */
(function () {
  "use strict";
  if (window.__suporteWidget) return;
  window.__suporteWidget = true;

  var script = document.currentScript;
  if (!script) return;
  var base = new URL(script.src, location.href).origin;
  var d = script.dataset;
  var cor = /^#[0-9a-f]{3,8}$/i.test(d.cor || "") ? d.cor : "#2457d6";
  var titulo = (d.titulo || "Suporte").slice(0, 60);
  var lado = d.posicao === "esquerda" ? "left" : "right";
  var saudacao = d.saudacao === undefined ? "Precisa de ajuda? Fale com a gente!" : d.saudacao.slice(0, 120);

  var host = document.createElement("div");
  host.setAttribute("data-suporte-widget", "");
  var raiz = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

  var estilo = document.createElement("style");
  estilo.textContent = [
    ":host{all:initial}",
    ".botao{position:fixed;bottom:20px;" + lado + ":20px;width:60px;height:60px;border-radius:50%;",
    "  border:0;background:" + cor + ";color:#fff;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.25);",
    "  display:flex;align-items:center;justify-content:center;z-index:2147483646;transition:transform .2s}",
    ".botao:hover{transform:scale(1.06)} .botao:focus-visible{outline:3px solid #fff;outline-offset:2px}",
    ".botao svg{width:28px;height:28px}",
    ".painel{position:fixed;bottom:92px;" + lado + ":20px;width:380px;height:min(620px,calc(100vh - 112px));",
    "  border-radius:16px;overflow:hidden;box-shadow:0 12px 40px rgba(0,0,0,.25);background:#fff;",
    "  z-index:2147483647;opacity:0;transform:translateY(12px);pointer-events:none;",
    "  transition:opacity .2s,transform .2s}",
    ".painel.aberto{opacity:1;transform:none;pointer-events:auto}",
    ".painel iframe{width:100%;height:100%;border:0;display:block}",
    ".convite{position:fixed;bottom:34px;" + lado + ":92px;max-width:240px;background:#fff;color:#1d2330;",
    "  font:14px/1.4 system-ui,-apple-system,'Segoe UI',sans-serif;padding:10px 30px 10px 14px;",
    "  border-radius:12px;box-shadow:0 6px 20px rgba(0,0,0,.18);z-index:2147483646;cursor:pointer}",
    ".convite button{position:absolute;top:4px;right:6px;border:0;background:none;font-size:16px;",
    "  cursor:pointer;color:#6b7280;padding:2px}",
    "@media (max-width:480px){.painel{inset:0;width:100%;height:100%;border-radius:0;bottom:0}",
    "  .painel.aberto ~ .botao{display:none}}",
  ].join("\n");

  var icones = {
    chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
    fechar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  };

  var painel = document.createElement("div");
  painel.className = "painel";
  painel.setAttribute("role", "dialog");
  painel.setAttribute("aria-label", titulo);

  var botao = document.createElement("button");
  botao.className = "botao";
  botao.type = "button";
  botao.setAttribute("aria-label", "Abrir chat de " + titulo);
  botao.setAttribute("aria-expanded", "false");
  botao.innerHTML = icones.chat;

  var iframe = null;
  var aberto = false;

  function abrir() {
    if (!iframe) {
      iframe = document.createElement("iframe");
      iframe.title = titulo;
      iframe.allow = "clipboard-write";
      iframe.referrerPolicy = "strict-origin-when-cross-origin";
      iframe.src = base + "/chat?" + new URLSearchParams({
        titulo: titulo, cor: cor, origem: location.origin,
      }).toString();
      painel.appendChild(iframe);
    }
    aberto = true;
    painel.classList.add("aberto");
    botao.innerHTML = icones.fechar;
    botao.setAttribute("aria-label", "Fechar chat");
    botao.setAttribute("aria-expanded", "true");
    removerConvite();
    try { iframe.contentWindow.postMessage({ tipo: "suporte:aberto" }, base); } catch (e) {}
  }

  function fechar() {
    aberto = false;
    painel.classList.remove("aberto");
    botao.innerHTML = icones.chat;
    botao.setAttribute("aria-label", "Abrir chat de " + titulo);
    botao.setAttribute("aria-expanded", "false");
    botao.focus();
  }

  botao.addEventListener("click", function () { aberto ? fechar() : abrir(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && aberto) fechar(); });
  window.addEventListener("message", function (e) {
    if (e.origin !== base || !e.data || typeof e.data !== "object") return;
    if (e.data.tipo === "suporte:fechar") fechar();
  });

  // Balão de convite: aparece uma vez por sessão de navegação, depois de alguns segundos.
  var convite = null;
  function removerConvite() {
    if (convite) { convite.remove(); convite = null; }
    try { sessionStorage.setItem("suporte_convite_visto", "1"); } catch (e) {}
  }
  var jaViu = false;
  try { jaViu = sessionStorage.getItem("suporte_convite_visto") === "1"; } catch (e) {}
  if (saudacao && !jaViu) {
    setTimeout(function () {
      if (aberto) return;
      convite = document.createElement("div");
      convite.className = "convite";
      convite.textContent = saudacao;
      var x = document.createElement("button");
      x.type = "button";
      x.setAttribute("aria-label", "Dispensar");
      x.textContent = "×";
      x.addEventListener("click", function (e) { e.stopPropagation(); removerConvite(); });
      convite.appendChild(x);
      convite.addEventListener("click", abrir);
      raiz.appendChild(convite);
    }, 4000);
  }

  raiz.appendChild(estilo);
  raiz.appendChild(painel);
  raiz.appendChild(botao);
  (document.body || document.documentElement).appendChild(host);
})();
