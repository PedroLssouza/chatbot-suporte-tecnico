# Chatbot de Suporte Técnico com IA

Assistente virtual que resolve problemas de TI de empresas usando o Claude (Anthropic), com uma página de chat na web.

## O que ele faz

- **Resolve problemas de TI na conversa**: faz perguntas para entender o problema e guia o usuário passo a passo (Windows, rede, VPN, e-mail, impressoras, acessos).
- **Consulta os documentos da empresa**: busca em manuais, FAQs e procedimentos colocados na pasta `conhecimento/` (`.md`, `.txt` ou `.pdf`) e cita de qual documento tirou a orientação.
- **Lê prints e fotos**: o usuário pode anexar até 3 imagens por mensagem (📎, Ctrl+V ou arrastando) e a IA lê a mensagem de erro na tela.
- **Abre chamados**: quando não consegue resolver, ou quando o caso exige um técnico, registra um chamado para a equipe de suporte.
- **Login e limites de uso**: só usuários cadastrados acessam o chat; a equipe de suporte vê os chamados; há limite de mensagens por usuário e proteção contra tentativas repetidas de login.
- **Respostas em tempo real**: o texto aparece enquanto é gerado.

## Como rodar

Requisitos: Python 3.10 ou superior e uma chave da API da Anthropic (crie em https://platform.claude.com).

```powershell
# 1. Instalar as dependências
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# 2. Configurar a chave da API
copy .env.example .env              # Linux/macOS: cp .env.example .env
# edite o .env e preencha ANTHROPIC_API_KEY

# 3. Criar o primeiro usuário (a senha é pedida no terminal)
python -m app.auth criar --email voce@empresa.com --nome "Seu Nome" --papel suporte

# 4. Iniciar o servidor
uvicorn app.main:app --reload
```

Abra http://localhost:8000 e entre com o usuário criado.

Para cadastrar mais pessoas, use `python -m app.auth criar` com `--papel usuario` (só conversa) ou `--papel suporte` (também vê os chamados). Para colocar os documentos da sua empresa, salve-os na pasta `conhecimento/` e reinicie o servidor.
