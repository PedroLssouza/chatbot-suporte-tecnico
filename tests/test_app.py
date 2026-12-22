"""Testes do chatbot: widget, conversas, chamados, LGPD, painel, limites e segurança."""

from __future__ import annotations

import base64
import json
import struct
import zlib

import pytest

from app import auth, config, conversas, db, lgpd
from conftest import ferramenta, mensagem, pensamento, texto

CPF_VALIDO = "529.982.247-25"


# --- Utilitários --------------------------------------------------------------------

def novo_visitante(c, nome="Ana Souza", email="ana@exemplo.com") -> dict:
    r = c.post("/api/visitantes", json={"nome": nome, "email": email, "aceite_politica": True,
                                        "politica_versao": config.POLITICA_VERSAO,
                                        "origem": "http://localhost:8000"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def eventos(r) -> list[dict]:
    return [json.loads(l[6:]) for l in r.text.split("\n\n") if l.startswith("data: ")]


def conversar(c, h, mensagem_="minha VPN não conecta", conversa_id=None, **extra):
    corpo = {"mensagem": mensagem_, **extra}
    if conversa_id:
        corpo["conversa_id"] = conversa_id
    return c.post("/api/chat", headers=h, json=corpo)


def id_conversa(r) -> str:
    return next(e["id"] for e in eventos(r) if e["tipo"] == "conversa")


def png() -> str:
    linha = b"\x00" + b"\xff\x00\x00" * 2

    def bloco(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    bruto = (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
             + bloco(b"IDAT", zlib.compress(linha * 2)) + bloco(b"IEND", b""))
    return base64.b64encode(bruto).decode()


def equipe(c, papel="suporte", email="ti@empresa.com"):
    auth.criar_usuario(email, "Equipe TI", "senha-forte-123", papel)
    r = c.post("/api/equipe/login", json={"email": email, "senha": "senha-forte-123"})
    assert r.status_code == 200


# --- Páginas e cabeçalhos de segurança --------------------------------------------------

def test_cabecalhos_de_seguranca(cliente):
    chat = cliente.get("/chat")
    assert "frame-ancestors 'self' http://localhost:8000" in chat.headers["content-security-policy"]
    painel = cliente.get("/painel/login")
    assert painel.headers["x-frame-options"] == "DENY"
    assert cliente.get("/api/config").headers["cache-control"] == "no-store"
    assert "{{" not in cliente.get("/privacidade").text


# --- Identificação e consentimento -------------------------------------------------------

@pytest.mark.parametrize("mudanca, codigo", [
    ({"aceite_politica": False}, 400),
    ({"website": "http://spam"}, 400),          # armadilha para robôs
    ({"email": "nao-e-email"}, 400),
    ({"politica_versao": "antiga"}, 409),
    ({"nome": "A"}, 422),
])
def test_cadastro_rejeita_dados_invalidos(cliente, mudanca, codigo):
    corpo = {"nome": "Ana", "email": "ana@exemplo.com", "aceite_politica": True,
             "politica_versao": config.POLITICA_VERSAO, **mudanca}
    assert cliente.post("/api/visitantes", json=corpo).status_code == codigo


def test_consentimento_registrado_e_ip_anonimizado(cliente):
    novo_visitante(cliente)
    with db.conexao() as con:
        v = con.execute("SELECT * FROM visitantes").fetchone()
    assert v["consentimento_versao"] == config.POLITICA_VERSAO and v["consentimento_em"]
    assert v["ip_hash"] and "." not in v["ip_hash"]  # não é o IP em texto
    assert v["origem"] == "http://localhost:8000"


def test_sem_token_ou_token_falso(cliente):
    assert cliente.get("/api/eu").status_code == 401
    assert cliente.get("/api/eu", headers={"Authorization": "Bearer falso"}).status_code == 401


def test_nova_versao_da_politica_exige_novo_aceite(cliente, monkeypatch):
    h = novo_visitante(cliente)
    monkeypatch.setattr(config, "POLITICA_VERSAO", "2027-01-01")
    assert cliente.get("/api/eu", headers=h).status_code == 428
    assert cliente.post("/api/visitantes/reconsentir", headers=h).status_code == 200
    assert cliente.get("/api/eu", headers=h).status_code == 200


# --- Conversa ----------------------------------------------------------------------------

def test_conversa_completa_com_busca_na_base(cliente, claude):
    claude.respostas = [
        mensagem([pensamento(), texto("Vou consultar a documentação."),
                  ferramenta("buscar_base_conhecimento", {"consulta": "vpn credenciais"})], "tool_use"),
        mensagem([texto("Confira usuário e senha do e-mail (fonte: vpn.md).")]),
    ]
    h = novo_visitante(cliente)
    r = conversar(cliente, h, f"Minha VPN dá credenciais inválidas. Meu CPF é {CPF_VALIDO}")
    ev = eventos(r)
    tipos = [e["tipo"] for e in ev]
    assert tipos[0] == "conversa" and tipos[-1] == "fim"
    assert "ferramenta" in tipos
    assert any(e["tipo"] == "aviso" and "CPF" in e["texto"] for e in ev)

    # O CPF não chega à IA
    enviado = json.dumps(claude.chamadas[0]["messages"], ensure_ascii=False)
    assert CPF_VALIDO not in enviado and "[CPF removido]" in enviado
    # Identificação do visitante como mensagem de sistema
    assert claude.chamadas[0]["messages"][1]["role"] == "system"
    assert "Ana Souza" in claude.chamadas[0]["messages"][1]["content"]
    # A segunda chamada recebe o resultado da busca na base
    resultado = claude.chamadas[1]["messages"][-1]["content"][0]
    assert resultado["type"] == "tool_result" and "vpn.md" in resultado["content"]

    # Histórico salvo no banco, com o bloco de raciocínio intacto e sem o CPF
    cid = id_conversa(r)
    salvo = conversas.obter(cid)
    papeis = [m["role"] for m in salvo["mensagens"]]
    assert papeis == ["user", "system", "assistant", "user", "assistant"]
    assert salvo["mensagens"][2]["content"][0] == {"type": "thinking", "thinking": "",
                                                   "signature": "assinatura-xyz"}
    assert CPF_VALIDO not in json.dumps(salvo["mensagens"], ensure_ascii=False)
    assert salvo["qtd_mensagens"] == 1 and salvo["ocupada_ate"] is None

    # Continuação: histórico anterior é reenviado, sem nova mensagem de sistema
    claude.respostas = [mensagem([texto("Resolvido?")])]
    conversar(cliente, h, "funcionou!", conversa_id=cid)
    enviadas = claude.chamadas[-1]["messages"]
    assert len(enviadas) == 6 and sum(m["role"] == "system" for m in enviadas) == 1

    # Transcrição legível para o widget
    t = cliente.get(f"/api/conversas/{cid}", headers=h).json()["mensagens"]
    assert [m["papel"] for m in t] == ["visitante", "assistente", "visitante", "assistente"]
    assert "Vou consultar a documentação." in t[1]["texto"] and "vpn.md" in t[1]["texto"]


def test_abrir_chamado_pela_ferramenta(cliente, claude):
    entrada = {"titulo": "Impressora offline", "descricao": "IMP-ANDAR2 offline",
               "passos_tentados": "Reiniciou", "prioridade": "media", "contato": "ana@exemplo.com"}
    claude.respostas = [mensagem([ferramenta("abrir_chamado", entrada)], "tool_use"),
                        mensagem([texto("Chamado aberto.")])]
    h = novo_visitante(cliente)
    r = conversar(cliente, h, "abre um chamado")
    numero = next(e["numero"] for e in eventos(r) if e["tipo"] == "chamado")
    with db.conexao() as con:
        ch = con.execute("SELECT * FROM chamados WHERE id = %s", (numero,)).fetchone()
    assert ch["titulo"] == "Impressora offline" and str(ch["conversa_id"]) == id_conversa(r)
    assert ch["visitante_id"] is not None


def test_ferramenta_com_entrada_invalida_nao_abre_chamado(cliente, claude):
    claude.respostas = [mensagem([ferramenta("abrir_chamado", {"titulo": "x"})], "tool_use"),
                        mensagem([texto("Preciso do seu contato.")])]
    conversar(cliente, novo_visitante(cliente), "abre um chamado")
    erro = claude.chamadas[1]["messages"][-1]["content"][0]
    assert erro["is_error"] is True
    with db.conexao() as con:
        assert con.execute("SELECT count(*) AS n FROM chamados").fetchone()["n"] == 0


def test_resposta_incompleta_nao_e_salva(cliente, claude):
    claude.respostas = [mensagem([ferramenta("abrir_chamado", {"titulo": "cortado"})], "max_tokens")]
    r = conversar(cliente, novo_visitante(cliente))
    salvo = conversas.obter(id_conversa(r))
    assert salvo["mensagens"] == [] and salvo["qtd_mensagens"] == 0
    assert salvo["ocupada_ate"] is None  # a conversa foi liberada


def test_visitante_nao_acessa_conversa_de_outro(cliente, claude):
    cid = id_conversa(conversar(cliente, novo_visitante(cliente)))
    outro = novo_visitante(cliente, "Bruno", "bruno@exemplo.com")
    assert cliente.get(f"/api/conversas/{cid}", headers=outro).status_code == 404
    assert conversar(cliente, outro, "oi", conversa_id=cid).status_code == 404


def test_duas_respostas_ao_mesmo_tempo_sao_bloqueadas(cliente, claude):
    h = novo_visitante(cliente)
    cid = id_conversa(conversar(cliente, h))
    assert conversas.reservar(cid)
    assert conversar(cliente, h, "oi", conversa_id=cid).status_code == 409
    conversas.liberar(cid)
    assert conversar(cliente, h, "oi", conversa_id=cid).status_code == 200


def test_imagens(cliente, claude):
    h = novo_visitante(cliente)
    r = conversar(cliente, h, "veja o erro", imagens=[{"media_type": "image/png", "dados": png()}])
    blocos = claude.chamadas[0]["messages"][0]["content"]
    assert r.status_code == 200 and blocos[0]["type"] == "image" and blocos[1]["type"] == "text"
    falsa = base64.b64encode(b"nao sou imagem").decode()
    assert conversar(cliente, h, "x", imagens=[{"media_type": "image/png", "dados": falsa}]).status_code == 400
    assert conversar(cliente, h, "x", imagens=[{"media_type": "image/png", "dados": png()}] * 4).status_code == 422
    assert conversar(cliente, h, "").status_code == 400


# --- Limites de uso ------------------------------------------------------------------------

def test_limite_por_conversa(cliente, claude):
    h = novo_visitante(cliente)
    cid = id_conversa(conversar(cliente, h))
    for _ in range(3):
        assert conversar(cliente, h, "mais", conversa_id=cid).status_code == 200
    r = conversar(cliente, h, "mais uma", conversa_id=cid)
    assert r.status_code == 429 and "longa" in r.json()["detail"]


def test_limite_de_mensagens_por_visitante(cliente, claude):
    h = novo_visitante(cliente)
    for _ in range(6):
        assert conversar(cliente, h).status_code == 200
    r = conversar(cliente, h)
    assert r.status_code == 429 and "10 min" in r.json()["detail"]


def test_limite_de_novos_visitantes_por_rede(cliente):
    for i in range(config.VISITANTES_POR_HORA_IP):
        novo_visitante(cliente, email=f"v{i}@exemplo.com")
    r = cliente.post("/api/visitantes", json={"nome": "Robo", "email": "r@exemplo.com",
                                              "aceite_politica": True,
                                              "politica_versao": config.POLITICA_VERSAO})
    assert r.status_code == 429


# --- Direitos do titular (LGPD) --------------------------------------------------------------

def test_titular_exporta_e_apaga_os_proprios_dados(cliente, claude):
    entrada = {"titulo": "VPN", "descricao": "não conecta", "passos_tentados": "nada",
               "prioridade": "alta", "contato": "ana@exemplo.com"}
    claude.respostas = [mensagem([ferramenta("abrir_chamado", entrada)], "tool_use"),
                        mensagem([texto("Aberto.")])]
    h = novo_visitante(cliente)
    cid = id_conversa(conversar(cliente, h))

    dados = cliente.get("/api/meus-dados", headers=h)
    assert "attachment" in dados.headers["content-disposition"]
    d = dados.json()
    assert d["titular"]["email"] == "ana@exemplo.com"
    assert len(d["conversas"]) == 1 and len(d["chamados"]) == 1
    assert "ip_hash" not in d["titular"]

    assert cliente.delete("/api/meus-dados", headers=h).status_code == 200
    assert cliente.get("/api/eu", headers=h).status_code == 401
    assert conversas.obter(cid) is None
    with db.conexao() as con:
        ch = con.execute("SELECT * FROM chamados").fetchone()
        acoes = [a["acao"] for a in con.execute("SELECT acao FROM auditoria")]
    assert ch["anonimizado"] and ch["contato"] == "[removido]" and ch["visitante_id"] is None
    assert "titular_exportou_dados" in acoes and "titular_apagou_dados" in acoes


def test_retencao_automatica(cliente, claude):
    entrada = {"titulo": "T", "descricao": "D", "passos_tentados": "P", "prioridade": "baixa",
               "contato": "c@exemplo.com"}
    # Visitante antigo sem chamado aberto: some. Visitante antigo com chamado aberto: fica.
    h1 = novo_visitante(cliente, "Antigo", "antigo@exemplo.com")
    conversar(cliente, h1)
    claude.respostas = [mensagem([ferramenta("abrir_chamado", entrada)], "tool_use"),
                        mensagem([texto("ok")])]
    h2 = novo_visitante(cliente, "ComChamado", "chamado@exemplo.com")
    conversar(cliente, h2)
    with db.conexao() as con:
        con.execute("UPDATE visitantes SET ultimo_acesso = now() - interval '400 days'")
        con.execute("UPDATE conversas SET atualizada_em = now() - interval '400 days'")
    resultado = lgpd.aplicar_retencao()
    assert resultado["conversas_apagadas"] == 2 and resultado["visitantes_apagados"] == 1

    with db.conexao() as con:
        con.execute("UPDATE chamados SET status = 'resolvido', atualizado_em = now() - interval '400 days'")
    assert lgpd.aplicar_retencao()["chamados_anonimizados"] == 1
    with db.conexao() as con:
        ch = con.execute("SELECT * FROM chamados").fetchone()
    assert ch["anonimizado"] and ch["contato"] == "[anonimizado]"


def test_mascaramento():
    assert lgpd.mascarar(f"cpf {CPF_VALIDO}")[0] == "cpf [CPF removido]"
    assert lgpd.mascarar("4111 1111 1111 1111")[1] == ["cartão"]
    assert lgpd.mascarar("senha: Abc@1234")[0] == "senha: [senha removida]"
    assert lgpd.mascarar("minha senha é teste123")[0] == "minha senha é [senha removida]"
    # Não confunde códigos de erro ou números quaisquer
    for t in ("erro 0x80070005", "código 12345678901", "pedido 123.456.789-00", "IP 192.168.0.1"):
        assert lgpd.mascarar(t) == (t, [])


# --- Painel da equipe --------------------------------------------------------------------------

def test_painel_exige_login(cliente):
    assert cliente.get("/api/equipe/chamados").status_code == 401
    assert cliente.get("/painel", follow_redirects=False).headers["location"] == "/painel/login"
    auth.criar_usuario("ti@empresa.com", "TI", "senha-forte-123")
    r = cliente.post("/api/equipe/login", json={"email": "ti@empresa.com", "senha": "errada"})
    assert r.status_code == 401


def test_painel_fluxo_completo(cliente, claude):
    entrada = {"titulo": "Outlook", "descricao": "pede senha", "passos_tentados": "reiniciou",
               "prioridade": "critica", "contato": "ana@exemplo.com"}
    claude.respostas = [mensagem([ferramenta("abrir_chamado", entrada)], "tool_use"),
                        mensagem([texto("Aberto.")])]
    h = novo_visitante(cliente)
    conversar(cliente, h)

    equipe(cliente)
    r = cliente.post("/api/equipe/login", json={"email": "ti@empresa.com", "senha": "senha-forte-123"})
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    chamados = cliente.get("/api/equipe/chamados?status=aberto").json()
    assert len(chamados) == 1 and chamados[0]["visitante_nome"] == "Ana Souza"
    cid = chamados[0]["id"]

    assert cliente.patch(f"/api/equipe/chamados/{cid}", json={"status": "em_andamento"}).status_code == 200
    assert cliente.patch(f"/api/equipe/chamados/{cid}", json={"status": "inventado"}).status_code == 422
    assert cliente.get("/api/equipe/chamados?status=aberto").json() == []

    conversa = cliente.get(f"/api/equipe/conversas/{chamados[0]['conversa_id']}").json()
    assert conversa["mensagens"][0]["papel"] == "visitante"

    titulares = cliente.get("/api/equipe/titulares?email=ANA@exemplo.com").json()
    assert len(titulares) == 1 and titulares[0]["chamados"] == 1
    vid = titulares[0]["id"]
    assert cliente.get(f"/api/equipe/titulares/{vid}/dados").json()["titular"]["nome"] == "Ana Souza"
    assert cliente.get("/api/equipe/auditoria").status_code == 403  # só admin
    assert cliente.delete(f"/api/equipe/titulares/{vid}").status_code == 200
    assert cliente.get(f"/api/equipe/titulares?email=ana@exemplo.com").json() == []

    cliente.post("/api/equipe/logout")
    equipe(cliente, "admin", "chefe@empresa.com")
    acoes = {a["acao"] for a in cliente.get("/api/equipe/auditoria").json()}
    assert {"login", "chamado_status", "viu_conversa", "buscou_titular", "exportou_titular",
            "apagou_titular"} <= acoes


def test_bloqueio_de_forca_bruta(cliente):
    codigos = [cliente.post("/api/equipe/login", json={"email": "x@empresa.com", "senha": "e"}).status_code
               for _ in range(config.LOGINS_POR_15MIN + 1)]
    assert codigos[-1] == 429 and set(codigos[:-1]) == {401}


def test_senhas_fracas_da_equipe():
    for fraca in ("curta1", "abcdefghijklmn", "12345678901234"):
        with pytest.raises(ValueError):
            auth.criar_usuario("x@empresa.com", "X", fraca)


# --- Modo simulado (sem IA) --------------------------------------------------------------------

def test_modo_simulado_responde_com_a_base(cliente, claude, monkeypatch):
    monkeypatch.setattr(config, "IA_SIMULADA", True)
    assert cliente.get("/api/config").json()["ia_simulada"] is True
    r = conversar(cliente, novo_visitante(cliente), "impressora aparece offline")
    resposta = "".join(e["texto"] for e in eventos(r) if e["tipo"] == "texto")
    assert "impressoras.md" in resposta and "Modo simulado" in resposta
    assert claude.chamadas == []  # a IA não foi chamada
    salvo = conversas.obter(id_conversa(r))
    assert salvo["mensagens"][-1]["role"] == "assistant" and salvo["qtd_mensagens"] == 1


def test_modo_simulado_abre_chamado(cliente, claude, monkeypatch):
    monkeypatch.setattr(config, "IA_SIMULADA", True)
    h = novo_visitante(cliente)
    cid = id_conversa(conversar(cliente, h, "minha VPN não conecta"))
    r = conversar(cliente, h, "quero abrir chamado", conversa_id=cid)
    numero = next(e["numero"] for e in eventos(r) if e["tipo"] == "chamado")
    with db.conexao() as con:
        ch = con.execute("SELECT * FROM chamados WHERE id = %s", (numero,)).fetchone()
    assert ch["titulo"] == "minha VPN não conecta" and ch["contato"] == "ana@exemplo.com"
    assert claude.chamadas == []
