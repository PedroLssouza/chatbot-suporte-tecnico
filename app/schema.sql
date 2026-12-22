-- Esquema do banco (PostgreSQL 13+). Executado automaticamente ao iniciar o servidor.

-- Equipe de suporte (quem acessa o painel)
CREATE TABLE IF NOT EXISTS equipe (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    nome        TEXT NOT NULL,
    senha_hash  TEXT NOT NULL,
    papel       TEXT NOT NULL CHECK (papel IN ('suporte', 'admin')),
    ativo       BOOLEAN NOT NULL DEFAULT TRUE,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS logins_equipe (
    token_hash  TEXT PRIMARY KEY,
    usuario_id  BIGINT NOT NULL REFERENCES equipe(id) ON DELETE CASCADE,
    expira_em   TIMESTAMPTZ NOT NULL
);

-- Visitantes do site que conversam pelo widget (titulares de dados, na LGPD)
CREATE TABLE IF NOT EXISTS visitantes (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash           TEXT NOT NULL UNIQUE,
    nome                 TEXT NOT NULL,
    email                TEXT NOT NULL,
    consentimento_versao TEXT NOT NULL,
    consentimento_em     TIMESTAMPTZ NOT NULL,
    ip_hash              TEXT,
    origem               TEXT,
    criado_em            TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_acesso        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS visitantes_email ON visitantes (lower(email));
CREATE INDEX IF NOT EXISTS visitantes_ultimo_acesso ON visitantes (ultimo_acesso);

-- Conversas: guarda o histórico completo enviado ao modelo
CREATE TABLE IF NOT EXISTS conversas (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    visitante_id   UUID NOT NULL REFERENCES visitantes(id) ON DELETE CASCADE,
    mensagens      JSONB NOT NULL DEFAULT '[]',
    qtd_mensagens  INT NOT NULL DEFAULT 0,
    ocupada_ate    TIMESTAMPTZ,
    criada_em      TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizada_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversas_visitante ON conversas (visitante_id);
CREATE INDEX IF NOT EXISTS conversas_atualizada ON conversas (atualizada_em);

CREATE TABLE IF NOT EXISTS chamados (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    criado_em        TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    visitante_id     UUID REFERENCES visitantes(id) ON DELETE SET NULL,
    conversa_id      UUID REFERENCES conversas(id) ON DELETE SET NULL,
    titulo           TEXT NOT NULL,
    descricao        TEXT NOT NULL,
    passos_tentados  TEXT NOT NULL,
    prioridade       TEXT NOT NULL CHECK (prioridade IN ('baixa', 'media', 'alta', 'critica')),
    contato          TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'aberto'
                     CHECK (status IN ('aberto', 'em_andamento', 'resolvido', 'cancelado')),
    anonimizado      BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS chamados_status ON chamados (status, criado_em DESC);

-- Limites de uso (compartilhados entre servidores)
CREATE TABLE IF NOT EXISTS eventos_uso (
    chave  TEXT NOT NULL,
    em     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS eventos_uso_chave_em ON eventos_uso (chave, em);

-- Registro de quem acessou ou alterou dados pessoais (LGPD, art. 37)
CREATE TABLE IF NOT EXISTS auditoria (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id  BIGINT REFERENCES equipe(id) ON DELETE SET NULL,
    acao        TEXT NOT NULL,
    alvo        TEXT,
    detalhes    JSONB
);
CREATE INDEX IF NOT EXISTS auditoria_em ON auditoria (em DESC);
