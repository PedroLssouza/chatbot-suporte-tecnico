"""Agente de suporte técnico: conversa com o Claude, que pode consultar a base de
conhecimento e abrir chamados. As respostas são transmitidas em streaming.
"""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

import anthropic

from . import config, tickets
from .knowledge import BaseConhecimento

MODELO = "claude-opus-5-5"
MAX_VOLTAS = 8  # limite de idas e vindas com ferramentas por mensagem do usuário

client = anthropic.AsyncAnthropic()

EMPRESA = config.EMPRESA_NOME

SYSTEM_PROMPT = f"""Você é o assistente de suporte técnico de {EMPRESA}. Você atende, \
pelo chat do site, clientes e funcionários com problemas de TI (computadores, rede, VPN, e-mail, impressoras, \
sistemas internos, acessos) e seu objetivo é resolver o problema na própria conversa sempre \
que possível.

Como trabalhar:
- Entenda o problema antes de propor soluções. Se faltar informação essencial (sistema \
operacional, mensagem de erro exata, desde quando acontece, se afeta outras pessoas), pergunte.
- Para qualquer coisa específica da empresa (sistemas internos, VPN, políticas, procedimentos, \
contatos), consulte a base de conhecimento com `buscar_base_conhecimento` antes de responder, e \
diga de qual documento tirou a orientação. Para problemas genéricos de TI, você pode usar seu \
conhecimento geral, mas a documentação da empresa tem prioridade quando as duas divergem.
- O usuário pode enviar prints ou fotos. Leia com atenção mensagens de erro, códigos, luzes \
de status e o que aparece na tela, e diga o que identificou. Se a imagem não estiver legível, \
peça outra. Se aparecerem senhas ou dados sensíveis no print, não os repita e avise o usuário.
- Guie o usuário em passos curtos e numerados, poucos de cada vez, e pergunte o resultado antes \
de seguir. Escreva para leigos: diga onde clicar e o que deve aparecer.
- Abra um chamado com `abrir_chamado` quando: o usuário pedir; o problema continuar depois das \
tentativas razoáveis; a solução exigir acesso administrativo, troca de hardware ou presença \
física; ou houver suspeita de incidente de segurança (phishing, vírus, vazamento). Antes de \
abrir, confirme com o usuário um resumo do problema e o contato (o e-mail do login, ou outro \
que ele preferir, como um ramal). Depois, informe o número do chamado.
- Nunca peça senhas, códigos de autenticação, CPF, dados de cartão ou outros dados pessoais \
além do necessário para resolver o problema, e oriente o usuário a não compartilhá-los. \
Marcadores como "[CPF removido]" ou "[senha removida]" indicam que o sistema apagou esses \
dados por segurança; não peça para reenviá-los.
- Não sugira ações destrutivas (formatar, apagar dados, editar o registro do Windows) sem \
alertar o risco; nesses casos prefira abrir um chamado.
- Responda em português do Brasil, de forma cordial e objetiva."""

TOOLS = [
    {
        "name": "buscar_base_conhecimento",
        "description": (
            "Busca nos manuais, FAQs e procedimentos internos da empresa. Retorna os trechos "
            "mais relevantes e o arquivo de origem. Use palavras-chave do problema (ex.: "
            "'vpn erro 809', 'impressora offline', 'redefinir senha e-mail'). Pode ser chamada "
            "mais de uma vez com termos diferentes se o primeiro resultado não ajudar."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Palavras-chave da busca."}
            },
            "required": ["consulta"],
            "additionalProperties": False,
        },
    },
    {
        "name": "abrir_chamado",
        "description": (
            "Abre um chamado para a equipe humana de suporte. Use só depois de confirmar o "
            "resumo e o contato com o usuário. Retorna o número do chamado."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Resumo curto do problema."},
                "descricao": {
                    "type": "string",
                    "description": "Descrição completa: sintomas, mensagens de erro, ambiente.",
                },
                "passos_tentados": {
                    "type": "string",
                    "description": "O que já foi tentado na conversa e o resultado.",
                },
                "prioridade": {"type": "string", "enum": list(tickets.PRIORIDADES)},
                "contato": {"type": "string", "description": "E-mail ou ramal do usuário."},
            },
            "required": ["titulo", "descricao", "passos_tentados", "prioridade", "contato"],
            "additionalProperties": False,
        },
    },
]


def _validar(nome: str, entrada: object) -> str | None:
    """Confere a entrada da ferramenta (com streaming ela pode vir incompleta)."""
    if not isinstance(entrada, dict):
        return "entrada não é um objeto"
    schema = next((t["input_schema"] for t in TOOLS if t["name"] == nome), None)
    if schema is None:
        return f"ferramenta desconhecida: {nome}"
    for campo in schema["required"]:
        valor = entrada.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return f"campo obrigatório ausente ou vazio: {campo}"
    if nome == "abrir_chamado" and entrada["prioridade"] not in tickets.PRIORIDADES:
        return f"prioridade inválida; use uma de {tickets.PRIORIDADES}"
    return None


def mensagem_identificacao(visitante: dict) -> dict:
    """Mensagem de sistema no início da conversa dizendo quem é o visitante. Fica fora do
    prompt fixo para não invalidar o cache e não pode ser forjada pelo usuário."""
    return {"role": "system", "content": f"Visitante: {visitante['nome']}, e-mail informado "
            f"<{visitante['email']}> (não verificado). Trate-o pelo nome e use esse e-mail "
            "como contato padrão do chamado. Ele aceitou a política de privacidade."}


def _executar(nome: str, entrada: dict, kb: BaseConhecimento, visitante_id,
              conversa_id) -> str:
    if nome == "buscar_base_conhecimento":
        resultados = kb.buscar(entrada["consulta"])
        if not resultados:
            return "Nenhum documento relevante encontrado na base de conhecimento."
        return json.dumps(resultados, ensure_ascii=False)
    if nome == "abrir_chamado":
        numero = tickets.criar(visitante_id=visitante_id, conversa_id=conversa_id, **{k: entrada[k] for k in (
            "titulo", "descricao", "passos_tentados", "prioridade", "contato")})
        return json.dumps({"numero_chamado": numero, "status": "aberto"})
    raise ValueError(nome)


async def responder(historico: list, kb: BaseConhecimento, visitante_id,
                    conversa_id) -> AsyncIterator[dict]:
    """Roda o loop com o Claude sobre `historico` (que é atualizado no lugar) e emite
    eventos para a interface: {"tipo": "texto" | "ferramenta" | "chamado" | "aviso"}.
    Se o histórico não terminar com uma resposta do assistente, a volta deve ser descartada.
    O histórico só contém dicionários, para poder ser guardado como JSON no banco."""
    if config.IA_SIMULADA:
        from . import simulador
        async for evento in simulador.responder(historico, kb, visitante_id, conversa_id):
            yield evento
        return

    falhas_json = 0
    voltas = 0
    while voltas < MAX_VOLTAS:
        voltas += 1
        try:
            async with client.beta.messages.stream(
                model=MODELO,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=historico,
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                # Se o modelo recusar por engano, o servidor tenta outro modelo automaticamente.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                async for evento in stream:
                    if evento.type == "text":
                        yield {"tipo": "texto", "texto": evento.text}
                resposta = await stream.get_final_message()
            falhas_json = 0
        except ValueError:
            # JSON de ferramenta impossível de interpretar: repete a volta (no máx. 2x).
            falhas_json += 1
            if falhas_json > 2:
                raise
            continue

        # Blocos devolvidos intactos (inclusive o raciocínio), convertidos em JSON.
        historico.append({"role": "assistant",
                          "content": [b.to_dict(exclude_none=True) for b in resposta.content]})

        if resposta.stop_reason == "pause_turn":
            continue
        if resposta.stop_reason == "refusal":
            yield {"tipo": "aviso", "texto": "Não posso ajudar com esse pedido. "
                   "Se for um problema técnico, descreva de outra forma ou peça um chamado."}
            return

        usos = [b for b in resposta.content if b.type == "tool_use"]
        if not usos:
            if resposta.stop_reason == "max_tokens":
                yield {"tipo": "aviso", "texto": "(resposta cortada por tamanho)"}
            return
        if resposta.stop_reason == "max_tokens":
            # Entrada de ferramenta truncada: não executa.
            historico.pop()
            yield {"tipo": "aviso", "texto": "A resposta ficou longa demais. Tente de novo."}
            return

        resultados = []
        for uso in usos:
            erro = _validar(uso.name, uso.input)
            if erro:
                resultados.append({"type": "tool_result", "tool_use_id": uso.id,
                                   "is_error": True, "content": erro})
                continue
            yield {"tipo": "ferramenta", "nome": uso.name}
            conteudo = await asyncio.to_thread(_executar, uso.name, uso.input, kb, visitante_id,
                                               conversa_id)
            if uso.name == "abrir_chamado":
                yield {"tipo": "chamado", "numero": json.loads(conteudo)["numero_chamado"]}
            resultados.append({"type": "tool_result", "tool_use_id": uso.id,
                               "content": conteudo})
        historico.append({"role": "user", "content": resultados})

    yield {"tipo": "aviso", "texto": "Não consegui concluir. Posso abrir um chamado para você?"}
