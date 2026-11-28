-- Esquema do SQLite da plataforma. Datas em texto ISO 8601, sempre em UTC.
-- Decisões, eventos de decisão, passos, remarcações e avisos só recebem acréscimos (REGRAS, seção 4).

CREATE TABLE IF NOT EXISTS unidades (
    id            TEXT PRIMARY KEY,
    nome          TEXT NOT NULL,
    lat           REAL NOT NULL,
    lon           REAL NOT NULL,
    servicos      TEXT NOT NULL DEFAULT '[]',   -- JSON
    hora_abertura TEXT NOT NULL DEFAULT '07:00'
);

-- Cache do Fogo Cruzado (ou o dia histórico da Validação).
CREATE TABLE IF NOT EXISTS tiroteios (
    id            TEXT PRIMARY KEY,
    quando        TEXT NOT NULL,
    lat           REAL NOT NULL,
    lon           REAL NOT NULL,
    acao_policial INTEGER NOT NULL DEFAULT 0,
    vitimas       INTEGER NOT NULL DEFAULT 0,
    origem        TEXT NOT NULL,                -- ao_vivo (baixado), historico, sintetico
    recebido_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tiroteios_quando ON tiroteios (quando);

CREATE TABLE IF NOT EXISTS relatos (
    id         TEXT PRIMARY KEY,
    unidade_id TEXT NOT NULL,
    texto      TEXT NOT NULL,
    quando     TEXT NOT NULL,
    autor      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS relatos_unidade ON relatos (unidade_id, quando);

-- Agenda do dia. Dados FICTÍCIOS ("Paciente 12").
CREATE TABLE IF NOT EXISTS agenda (
    id         TEXT PRIMARY KEY,
    unidade_id TEXT NOT NULL,
    paciente   TEXT NOT NULL,
    tipo       TEXT NOT NULL,
    servico    TEXT NOT NULL,
    hora       TEXT NOT NULL,
    prioridade TEXT NOT NULL DEFAULT 'normal',
    microarea  TEXT NOT NULL DEFAULT '',
    lat        REAL,
    lon        REAL,
    status     TEXT NOT NULL DEFAULT 'agendado'
);

CREATE TABLE IF NOT EXISTS remarcacoes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    atendimento_id TEXT NOT NULL,
    execucao_id    TEXT NOT NULL,
    motivo         TEXT NOT NULL,
    criada_em      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS execucoes (
    id            TEXT PRIMARY KEY,
    gatilho       TEXT NOT NULL,                -- JSON do Gatilho
    unidade_id    TEXT NOT NULL,
    status        TEXT NOT NULL,
    resumo        TEXT NOT NULL DEFAULT '',
    metricas      TEXT,                         -- JSON
    criada_em     TEXT NOT NULL,
    finalizada_em TEXT
);

CREATE TABLE IF NOT EXISTS passos_agente (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    execucao_id TEXT NOT NULL,
    ordem       INTEGER NOT NULL,
    ferramenta  TEXT NOT NULL,
    entrada     TEXT NOT NULL,                  -- JSON
    saida       TEXT NOT NULL,
    duracao_ms  INTEGER NOT NULL,
    origem      TEXT,
    erro        INTEGER NOT NULL,
    criado_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS passos_execucao ON passos_agente (execucao_id, id);

-- A decisão como o agente registrou. Nunca muda.
CREATE TABLE IF NOT EXISTS decisoes (
    id           TEXT PRIMARY KEY,
    execucao_id  TEXT NOT NULL,
    unidade_id   TEXT NOT NULL,
    nivel_agente TEXT,
    status       TEXT NOT NULL,                 -- status com que nasceu
    dados        TEXT NOT NULL,                 -- JSON com todos os campos enviados pelo agente
    criada_em    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisoes_unidade ON decisoes (unidade_id, criada_em);

-- O que aconteceu depois: aprovar, mudar, descartar, substituir. O status atual é o do último evento.
CREATE TABLE IF NOT EXISTS decisoes_eventos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    decisao_id TEXT NOT NULL,
    status     TEXT NOT NULL,
    nivel      TEXT,                            -- nível que passou a valer, se mudou
    gerente    TEXT NOT NULL DEFAULT '',
    motivo     TEXT NOT NULL DEFAULT '',
    criado_em  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS eventos_decisao ON decisoes_eventos (decisao_id, id);

CREATE TABLE IF NOT EXISTS pendencias (
    id           TEXT PRIMARY KEY,
    execucao_id  TEXT NOT NULL,
    unidade_id   TEXT NOT NULL,
    motivo       TEXT NOT NULL,
    pergunta     TEXT NOT NULL,
    tool_use_id  TEXT NOT NULL,
    criada_em    TEXT NOT NULL,
    resposta     TEXT,
    gerente      TEXT,
    respondida_em TEXT
);

-- Estado de trabalho do agente para retomar depois de pedir_humano.
CREATE TABLE IF NOT EXISTS conversas (
    execucao_id   TEXT PRIMARY KEY,
    conversa      TEXT NOT NULL,                -- JSON
    atualizada_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS avisos (
    id          TEXT PRIMARY KEY,
    execucao_id TEXT NOT NULL,
    decisao_id  TEXT,
    unidade_id  TEXT,
    publico     TEXT,
    texto       TEXT NOT NULL,
    dados       TEXT NOT NULL,                  -- JSON com todos os campos enviados pelo agente
    envio       TEXT NOT NULL DEFAULT 'caixa_de_saida',
    criado_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS avisos_execucao ON avisos (execucao_id);

CREATE TABLE IF NOT EXISTS reavaliacoes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    unidade_id  TEXT NOT NULL,
    quando      TEXT NOT NULL,
    execucao_id TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'agendada',
    criada_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reavaliacoes_quando ON reavaliacoes (status, quando);

-- Resultado de cada backtest do agente (página Validação), com a hora em que rodou.
CREATE TABLE IF NOT EXISTS backtests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    executado_em TEXT NOT NULL,
    resultado    TEXT NOT NULL                  -- JSON devolvido por agente.backtest.rodar_agente
);

-- Link que vai no aviso ao paciente: abre a agenda para ele remarcar ou aceitar a clínica sugerida.
CREATE TABLE IF NOT EXISTS links_remarcacao (
    token               TEXT PRIMARY KEY,           -- aleatório, impossível de adivinhar
    atendimento_id      TEXT NOT NULL,
    aviso_id            TEXT NOT NULL,
    decisao_id          TEXT,
    unidade_origem_id   TEXT NOT NULL,
    unidade_sugerida_id TEXT,
    criado_em           TEXT NOT NULL,
    expira_em           TEXT NOT NULL                -- 48 horas depois; o link funciona uma vez
);

-- O que o paciente escolheu pelo link. Só acréscimo: a escolha mais recente é a que vale.
CREATE TABLE IF NOT EXISTS reagendamentos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    token          TEXT NOT NULL,
    atendimento_id TEXT NOT NULL,
    unidade_id     TEXT NOT NULL,
    data           TEXT NOT NULL,                   -- AAAA-MM-DD, horário de Brasília
    hora           TEXT NOT NULL,                   -- HH:MM
    criado_em      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reagendamentos_vaga ON reagendamentos (unidade_id, data, hora);
