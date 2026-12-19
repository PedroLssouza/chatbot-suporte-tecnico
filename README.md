# 🤖 Chatbot de Suporte Técnico com IA

Assistente virtual que atende funcionários e clientes de uma empresa e resolve problemas de TI na própria conversa: VPN que não conecta, impressora offline, Outlook pedindo senha, e-mail suspeito e muito mais. Quando não consegue resolver, ele abre um chamado para a equipe humana com tudo o que já foi tentado.

Feito em **Python + FastAPI**, usando o modelo **Claude** (Anthropic) e uma página de chat na web.

---

## ✨ Funcionalidades

### Para quem pede ajuda
- **Diagnóstico guiado**: o assistente faz perguntas para entender o problema (sistema operacional, mensagem de erro, desde quando acontece) e orienta em passos curtos e numerados, numa linguagem para leigos.
- **Envio de prints e fotos**: até 3 imagens por mensagem, pelo botão 📎, com **Ctrl+V** ou arrastando o arquivo para a janela. A IA lê a mensagem de erro na tela, códigos e luzes de status. Imagens grandes são reduzidas no navegador antes do envio.
- **Respostas em tempo real**: o texto aparece enquanto é gerado (streaming).
- **Abertura de chamado**: se o problema continuar, exigir acesso de administrador, troca de hardware ou envolver segurança (phishing, vírus), o assistente confirma o resumo e o contato e registra um chamado, mostrando o número na conversa.

### Para a empresa
- **Base de conhecimento própria**: o assistente consulta os manuais, FAQs e procedimentos da empresa (`.md`, `.txt` ou `.pdf`) antes de responder sobre sistemas internos e políticas, e informa de qual documento tirou a orientação. Para problemas genéricos de TI, usa o conhecimento geral do modelo.
- **Login e papéis**: só usuários cadastrados acessam o chat. Quem tem o papel `suporte` também vê os chamados.
- **Limites de uso**: limite de mensagens por usuário (por 10 minutos, por dia e por conversa), o que evita abuso e custos inesperados.
- **Segurança**: senhas guardadas com hash (scrypt), sessão em cookie `HttpOnly`, proteção contra força bruta no login, conversas isoladas por usuário e validação do conteúdo das imagens. O assistente é instruído a nunca pedir senhas.

---

## 🧠 Como funciona

```mermaid
flowchart LR
    U[Usuário no navegador] -- mensagem + prints --> S[Servidor FastAPI]
    S -- conversa --> C[Claude]
    C -- buscar_base_conhecimento --> K[(Documentos da empresa)]
    C -- abrir_chamado --> T[(Chamados - SQLite)]
    C -- resposta em streaming --> S
    S -- texto em tempo real --> U
```

1. O usuário faz login e descreve o problema, com prints se quiser.
2. O servidor envia a conversa ao Claude junto com duas **ferramentas** que ele pode usar:
   - `buscar_base_conhecimento`: procura os trechos mais relevantes nos documentos da pasta `conhecimento/` (busca por relevância BM25).
   - `abrir_chamado`: registra o chamado no banco, ligado ao usuário logado.
3. O Claude decide quando usar cada ferramenta, e a resposta volta para a tela em tempo real.

---

## 🛠️ Tecnologias

| Camada | Tecnologia |
|---|---|
| Modelo de IA | Claude Opus 5.5, via SDK oficial `anthropic` |
| Backend | Python, FastAPI, Uvicorn |
| Banco de dados | SQLite (usuários, sessões de login e chamados) |
| Busca nos documentos | BM25 implementado em Python puro; leitura de PDF com `pypdf` |
| Frontend | HTML, CSS e JavaScript puros, sem frameworks |

---

## 🚀 Como rodar

### Requisitos
- Python 3.10 ou superior
- Uma chave da API da Anthropic, que você cria em https://platform.claude.com (o uso é cobrado por consumo)

### Passo a passo

```powershell
# 1. Clonar o projeto
git clone https://github.com/PedroLssouza/chatbot-suporte-tecnico.git
cd chatbot-suporte-tecnico

# 2. Criar o ambiente virtual e instalar as dependências
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# 3. Configurar a chave da API
copy .env.example .env              # Linux/macOS: cp .env.example .env
# abra o .env e preencha ANTHROPIC_API_KEY

# 4. Criar o primeiro usuário (a senha é pedida no terminal, mínimo de 10 caracteres)
python -m app.auth criar --email voce@empresa.com --nome "Seu Nome" --papel suporte

# 5. Iniciar o servidor
uvicorn app.main:app --reload
```

Abra **http://localhost:8000** e entre com o usuário criado.

---

## ⚙️ Configuração

As opções ficam no arquivo `.env`:

| Variável | Padrão | O que faz |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Chave da API da Anthropic (obrigatória) |
| `EMPRESA_NOME` | `Empresa Exemplo` | Nome da empresa usado pelo assistente |
| `HORAS_LOGIN` | `12` | Quanto tempo o login dura |
| `COOKIE_SEGURO` | `0` | Use `1` em produção com HTTPS |
| `MSGS_POR_10MIN` | `20` | Mensagens por usuário a cada 10 minutos |
| `MSGS_POR_DIA` | `200` | Mensagens por usuário por dia |
| `MSGS_POR_CONVERSA` | `40` | Mensagens por conversa antes de pedir uma nova |
| `LOGINS_POR_15MIN` | `10` | Tentativas de login a cada 15 min, por IP e por e-mail |

---

## 👥 Gerenciando usuários

Não há cadastro aberto: a equipe de TI cria as contas pelo terminal.

```powershell
python -m app.auth criar --email ana@empresa.com --nome "Ana Souza"          # usuário comum
python -m app.auth criar --email ti@empresa.com --nome "TI" --papel suporte   # equipe de suporte
python -m app.auth listar                                                    # lista os usuários
python -m app.auth senha --email ana@empresa.com                             # troca a senha
python -m app.auth desativar --email ana@empresa.com                         # bloqueia o acesso
```

| Papel | Pode |
|---|---|
| `usuario` | Conversar com o assistente |
| `suporte` / `admin` | Conversar, ver os chamados e gerenciar a base de conhecimento |

---

## 📚 Adicionando os documentos da empresa

1. Coloque os arquivos (`.md`, `.txt` ou `.pdf`) na pasta `conhecimento/`. Subpastas também são lidas.
2. Reinicie o servidor, ou chame `POST /api/recarregar-base` logado como suporte.

A pasta já vem com três documentos de exemplo (VPN, impressoras, e-mail e senhas) de uma empresa fictícia, para testar. Substitua pelos documentos reais.

Dica: documentos com títulos claros e um problema por seção ("Erro X ao fazer Y") são encontrados com mais precisão.

---

## 🔌 Rotas da API

| Método e rota | Acesso | Descrição |
|---|---|---|
| `GET /` | logado | Página do chat |
| `GET /login` | público | Página de login |
| `POST /api/login` / `POST /api/logout` | público / logado | Entrar e sair |
| `GET /api/eu` | logado | Dados do usuário logado |
| `POST /api/chat` | logado | Envia mensagem e imagens; resposta em streaming (SSE) |
| `POST /api/nova-conversa/{sessao}` | logado | Limpa a conversa atual |
| `GET /api/chamados` | suporte | Lista os chamados |
| `POST /api/recarregar-base` | suporte | Relê a pasta `conhecimento/` |
| `GET /api/busca?q=...` | suporte | Testa a busca na base de conhecimento |

---

## 📁 Estrutura do projeto

```
chatbot-suporte-tecnico/
├── app/
│   ├── main.py          # servidor, rotas, login e limites de uso
│   ├── agent.py         # instruções do assistente, ferramentas e conversa com o Claude
│   ├── auth.py          # usuários, senhas e sessões; também é o comando de terminal
│   ├── knowledge.py     # leitura e busca nos documentos (BM25)
│   ├── tickets.py       # chamados
│   ├── limites.py       # controle de mensagens e tentativas por janela de tempo
│   ├── db.py            # banco SQLite
│   └── static/          # páginas de login e de chat
├── conhecimento/        # documentos da empresa (exemplos inclusos)
├── .env.example         # modelo de configuração
└── requirements.txt
```

O banco de dados é criado automaticamente em `dados/suporte.db` na primeira execução.

---

## ⚠️ Observações

- As conversas ficam na memória do servidor: reiniciar o servidor apaga as conversas em andamento. Usuários e chamados ficam salvos no banco.
- Para publicar na internet, use HTTPS e defina `COOKIE_SEGURO=1`.
- O assistente pode errar. Revise as orientações antes de adotá-lo com clientes reais, e mantenha a equipe humana acompanhando os chamados.
