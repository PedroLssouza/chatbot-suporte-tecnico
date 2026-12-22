"use strict";
document.getElementById("form").addEventListener("submit", async e => {
  e.preventDefault();
  const botao = document.getElementById("botao"), erro = document.getElementById("erro");
  botao.disabled = true;
  erro.textContent = "";
  try {
    const r = await fetch("/api/equipe/login", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({email: document.getElementById("email").value,
                            senha: document.getElementById("senha").value}),
    });
    if (r.ok) { location.href = "/painel"; return; }
    const d = (await r.json()).detail;
    erro.textContent = typeof d === "string" ? d : "Não foi possível entrar.";
  } catch { erro.textContent = "Falha de conexão com o servidor."; }
  botao.disabled = false;
});
