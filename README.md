# 🤖 Chatbot de Suporte Técnico com IA

Widget de chat que fica no canto de qualquer site: o visitante clica no botão, abre a conversa e um assistente de inteligência artificial resolve problemas de TI na hora, como VPN que não conecta, impressora offline, Outlook pedindo senha ou e-mail suspeito. Quando não consegue resolver, ele abre um chamado para a equipe humana, que acompanha tudo por um painel.

Feito em **Python + FastAPI + PostgreSQL**, usando o modelo **Claude** (Anthropic), com proteção de dados de acordo com a **LGPD**.

---

## ✨ Funcionalidades

### Widget para qualquer site
- **Botão flutuante no canto da página** que abre o chat numa janela. Basta colar uma linha de código no site.
- Personalizável: título, cor e lado da tela. No celular, o chat abre em tela cheia.
- Balão de convite ("Precisa de ajuda?") que aparece uma vez por visita.
- O chat roda isolado num iframe do servidor do chatbot: o site onde ele está não tem acesso às conversas.

### Atendimento
- **Diagnóstico guiado**: o assistente faz perguntas e orienta em passos curtos, numa linguagem para leigos.
- **Prints e fotos**: até 3 imagens por mensagem (📎, Ctrl+V ou arrastando). A IA lê a mensagem de erro na tela.
- **Documentos da empresa**: consulta manuais, FAQs e procedimentos (`.md`, `.txt`, `.pdf`) e cita a fonte.
- **Chamados**: quando precisa de um técnico, confirma o resumo e o contato e registra o chamado.
- **Conversa salva**: o visitante pode fechar a página e continuar depois de onde parou.
- **Respostas em tempo real** (streaming).

### Painel da equipe de suporte
- Lista de chamados por status e prioridade, com mudança de status (aberto, em andamento, resolvido, cancelado).
- Leitura da conversa que originou cada chamado.
- Atendimento de pedidos LGPD: localizar o titular pelo e-mail, exportar ou apagar os dados.
- Registro de auditoria (só administradores).

### Privacidade (LGPD) e segurança
- **Consentimento explícito**: antes de conversar, o visitante informa nome e e-mail e marca o aceite da Política de Privacidade. O sistema registra a data e a versão aceita, e pede um novo aceite quando a política muda.
- **Transparência**: aviso claro de que o atendimento é feito por IA, e uma política de privacidade pronta em `/privacidade` (modelo para revisar com o jurídico).
- **Direitos do titular**: o próprio visitante baixa os seus dados (acesso e portabilidade) ou apaga tudo (eliminação e revogação do consentimento) pelo menu do chat.
- **Minimização**: CPF, números de cartão e senhas digitados no chat são removidos automaticamente antes de serem guardados ou enviados à IA. O endereço IP nunca é guardado, só um hash irreversível.
- **Retenção automática**: conversas são apagadas após 90 dias sem uso e chamados encerrados são anonimizados após 365 dias (configurável).
- **Auditoria**: cada acesso da equipe a conversas e dados de titulares fica registrado.
- **Proteções técnicas**: senhas da equipe com hash scrypt, cookies `HttpOnly`/`SameSite`, cabeçalhos de segurança (CSP, HSTS, `frame-ancestors`), lista de sites autorizados a exibir o widget, limites de uso por visitante e por rede, bloqueio de força bruta no login, campo-armadilha contra robôs e validação real do conteúdo das imagens.

---

## 🧠 Como funciona

```mermaid
flowchart LR
    S[Site da empresa] -- widget.js --> W[Janela do chat]
    W -- mensagem + prints --> A[Servidor FastAPI]
    A -- conversa --> C[Claude]
    C -- buscar_base_conhecimento --> K[(Documentos)]
    C -- abrir_chamado --> P[(PostgreSQL)]
    A -- conversas, chamados, consentimentos --> P
    E[Painel da equipe] --> A
```

1. O site carrega o `widget.js`, que mostra o botão no canto da tela.
2. Ao clicar, abre a janela do chat. O visitante informa nome e e-mail e aceita a política.
3. O servidor envia a conversa ao Claude, que pode usar duas ferramentas: buscar nos documentos da empresa e abrir chamados.
4. A resposta volta em tempo real, e tudo fica salvo no PostgreSQL.

---

## 🛠️ Tecnologias

| Camada | Tecnologia |
|---|---|
| Modelo de IA | Claude Opus 5.5, via SDK oficial `anthropic` |
| Backend | Python, FastAPI, Uvicorn |
| Banco de dados | PostgreSQL 13 ou superior (`psycopg` 3) |
| Busca nos documentos | BM25 em Python puro; leitura de PDF com `pypdf` |
| Frontend | HTML, CSS e JavaScript puros (widget, chat e painel) |
| Publicação | Dockerfile pronto (Cloud Run, Render, Railway, Fly.io) |

---

## 🚀 Como rodar

### Requisitos
- Python 3.10 ou superior
- PostgreSQL 13 ou superior
- Uma chave da API da Anthropic, criada em https://platform.claude.com (o uso é cobrado por consumo). Para testar sem chave, use o [modo simulado](#rodar-sem-ia-modo-simulado).

### 1. Instalar

```powershell
git clone https://github.com/PedroLssouza/chatbot-suporte-tecnico.git
cd chatbot-suporte-tecnico
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

No Windows, se o `Activate.ps1` for bloqueado ("running scripts is disabled"), você pode usar o Python do ambiente diretamente, sem ativar: troque `python` por `.venv\Scripts\python.exe` nos comandos (por exemplo, `.venv\Scripts\python.exe -m uvicorn app.main:app --reload`). Outra opção é liberar scripts para o seu usuário com `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### 2. Criar o banco de dados

Com o PostgreSQL instalado, crie um usuário e um banco para o chatbot (troque a senha):

```powershell
psql -U postgres -c "CREATE ROLE chatbot LOGIN PASSWORD 'troque-esta-senha'" -c "CREATE DATABASE chatbot OWNER chatbot"
```

No Windows, se o comando `psql` não for encontrado, use o caminho completo, por exemplo `& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h localhost ...`. As tabelas são criadas automaticamente na primeira execução.

### 3. Configurar

```powershell
copy .env.example .env              # Linux/macOS: cp .env.example .env
```

No `.env`, preencha pelo menos:
- `ANTHROPIC_API_KEY`: sua chave da API.
- `DATABASE_URL`: `postgresql://chatbot:troque-esta-senha@localhost:5432/chatbot`
- `SEGREDO_APP`: gere com `python -c "import secrets; print(secrets.token_hex(32))"`
- `EMPRESA_NOME` e `ENCARREGADO_EMAIL`: aparecem no chat e na política de privacidade.

### 4. Criar o acesso da equipe e iniciar

```powershell
python -m app.auth criar --email voce@empresa.com --nome "Seu Nome" --papel admin
uvicorn app.main:app --reload
```

| Endereço | O que é |
|---|---|
| http://localhost:8000/demo | Página de demonstração com o widget no canto |
| http://localhost:8000/painel | Painel da equipe de suporte |
| http://localhost:8000/privacidade | Política de privacidade |

### Rodar sem IA (modo simulado)

Para testar o projeto sem chave da API e sem custo, coloque `IA_SIMULADA=1` no `.env`. No lugar da IA, um robô simples responde com o trecho mais relevante dos documentos da empresa e abre um chamado quando o visitante escreve "abrir chamado". O widget, o painel, a LGPD e os chamados funcionam normalmente; só as respostas são automáticas. O chat avisa que está no modo simulado.

---

## 🧪 Testes

Os testes cobrem o widget, as conversas, os chamados, os direitos LGPD, a retenção, o painel, os limites de uso e os cabeçalhos de segurança. A IA é simulada, então os testes **não gastam créditos da API**.

Eles usam um banco separado, cujo nome precisa terminar em `_teste`, porque todas as tabelas dele são apagadas a cada execução:

```powershell
psql -U chatbot -h localhost -d chatbot -c "CREATE DATABASE chatbot_teste"
pip install -r requirements-dev.txt
python -m pytest
```

Por padrão, os testes usam o mesmo servidor do `DATABASE_URL` com o banco `chatbot_teste`. Para usar outro, defina `TEST_DATABASE_URL`.

---

## 🌐 Colocando o widget no seu site

Cole antes de `</body>`, trocando o endereço pelo do seu servidor:

```html
<script src="https://SEU-SERVIDOR/widget.js"
        data-titulo="Suporte Minha Empresa"
        data-cor="#2457d6"
        defer></script>
```

| Atributo | Padrão | O que faz |
|---|---|---|
| `data-titulo` | `Suporte` | Título no topo do chat |
| `data-cor` | `#2457d6` | Cor do botão e do chat |
| `data-posicao` | `direita` | `direita` ou `esquerda` |
| `data-saudacao` | `Precisa de ajuda? Fale com a gente!` | Balão de convite (`""` para ocultar) |

Adicione o endereço do site em `SITES_PERMITIDOS` no `.env` (por exemplo, `https://www.minhaempresa.com.br`). Sem isso, o navegador bloqueia o chat.

---

## ⚙️ Configuração

Todas as opções ficam no `.env` (veja o `.env.example` comentado):

| Variável | Padrão | O que faz |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Chave da API da Anthropic |
| `DATABASE_URL` | — | Endereço do PostgreSQL |
| `SEGREDO_APP` | — | Segredo para anonimizar IPs (obrigatório em produção) |
| `EMPRESA_NOME` | `Empresa Exemplo` | Nome da empresa |
| `ENCARREGADO_EMAIL` | — | E-mail do encarregado de dados (DPO) |
| `POLITICA_VERSAO` | `2026-12-21` | Mude ao alterar a política: todos aceitam de novo |
| `RETENCAO_CONVERSAS_DIAS` | `90` | Dias sem uso até apagar conversas e visitantes |
| `RETENCAO_CHAMADOS_DIAS` | `365` | Dias até anonimizar chamados encerrados |
| `SITES_PERMITIDOS` | `http://localhost:8000` | Sites que podem exibir o widget |
| `PRODUCAO` | `0` | `1` em produção: cookies só por HTTPS, HSTS, `/docs` desligado |
| `CONFIAR_PROXY` | `0` | `1` atrás de proxy/balanceador, para ler o IP real |
| `MSGS_POR_10MIN` / `MSGS_POR_DIA` | `20` / `200` | Mensagens por visitante |
| `MSGS_POR_CONVERSA` | `40` | Mensagens por conversa |
| `MSGS_POR_10MIN_IP` | `60` | Mensagens por rede (IP) |
| `VISITANTES_POR_HORA_IP` | `10` | Novos atendimentos por rede por hora |
| `LOGINS_POR_15MIN` | `10` | Tentativas de login da equipe |

---

## 👥 Equipe de suporte

O painel é só para a equipe; as contas são criadas pelo terminal:

```powershell
python -m app.auth criar --email ti@empresa.com --nome "Equipe TI" --papel suporte
python -m app.auth listar
python -m app.auth senha --email ti@empresa.com       # troca a senha
python -m app.auth desativar --email ti@empresa.com   # bloqueia o acesso
```

| Papel | Pode |
|---|---|
| `suporte` | Ver e atualizar chamados, ler conversas, atender pedidos LGPD, recarregar a base |
| `admin` | Tudo isso e ver o registro de auditoria |

Senhas da equipe: mínimo de 12 caracteres, misturando letras com números ou símbolos.

---

## 📚 Documentos da empresa

Coloque os arquivos (`.md`, `.txt` ou `.pdf`) na pasta `conhecimento/` e use **Recarregar base** no painel (ou reinicie o servidor). A pasta já vem com três exemplos de uma empresa fictícia (VPN, impressoras, e-mail e senhas).

---

## ☁️ Publicando

O projeto tem um `Dockerfile` pronto. Uma combinação simples na região de São Paulo (bom para a LGPD):

- **Servidor**: Google Cloud Run, Render, Railway ou Fly.io.
- **Banco**: Cloud SQL para PostgreSQL, Supabase ou Neon.

Em produção, defina `PRODUCAO=1`, `CONFIAR_PROXY=1`, um `SEGREDO_APP` forte e o endereço real do site em `SITES_PERMITIDOS`.

---

## 📁 Estrutura do projeto

```
app/
├── main.py          # rotas: widget, chat, LGPD e painel
├── agent.py         # instruções do assistente, ferramentas e conversa com o Claude
├── config.py        # configurações do .env
├── db.py            # conexão com o PostgreSQL
├── schema.sql       # tabelas (criadas automaticamente)
├── visitantes.py    # visitantes, exportação e eliminação de dados
├── conversas.py     # conversas salvas
├── tickets.py       # chamados
├── auth.py          # login da equipe; também é o comando de terminal
├── lgpd.py          # mascaramento, retenção, auditoria e política
├── limites.py       # limites de uso
├── seguranca.py     # cabeçalhos de segurança HTTP
├── knowledge.py     # busca nos documentos
└── static/          # widget.js, chat, painel, política e página de demonstração
conhecimento/        # documentos da empresa
tests/               # testes automáticos (pytest)
Dockerfile
```

---

## ⚠️ Observações

- A política de privacidade em `app/static/privacidade.html` é um **modelo**: revise com um profissional jurídico e ajuste à realidade da sua empresa antes de usar com clientes.
- O assistente pode errar. Mantenha a equipe humana acompanhando os chamados.
- O e-mail informado pelo visitante não é verificado.
