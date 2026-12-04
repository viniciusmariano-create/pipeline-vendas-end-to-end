-- Schemas das camadas e tabelas de governança (persistem entre cargas).

CREATE SCHEMA IF NOT EXISTS bronze;      -- dado bruto, exatamente como veio da origem
CREATE SCHEMA IF NOT EXISTS silver;      -- dado tratado e padronizado
CREATE SCHEMA IF NOT EXISTS gold;        -- esquema estrela para consumo
CREATE SCHEMA IF NOT EXISTS governanca;  -- controle de carga, auditoria e linhagem

-- Uma linha por execução do pipeline
CREATE TABLE IF NOT EXISTS governanca.tb_controle_carga (
    carga_id        bigint       PRIMARY KEY,
    iniciado_em     timestamptz  NOT NULL DEFAULT now(),
    finalizado_em   timestamptz,
    status          text         NOT NULL DEFAULT 'EM_ANDAMENTO'
                                 CHECK (status IN ('EM_ANDAMENTO', 'SUCESSO', 'FALHA')),
    observacao      text
);

-- Linhas processadas por camada e tabela em cada carga (linhagem)
CREATE TABLE IF NOT EXISTS governanca.tb_linhas_por_tabela (
    carga_id  bigint  NOT NULL REFERENCES governanca.tb_controle_carga (carga_id),
    camada    text    NOT NULL CHECK (camada IN ('BRONZE', 'SILVER', 'GOLD')),
    tabela    text    NOT NULL,
    linhas    integer NOT NULL,
    PRIMARY KEY (carga_id, camada, tabela)
);

-- Quarentena e correções: nada é descartado nem corrigido sem deixar rastro
CREATE TABLE IF NOT EXISTS governanca.tb_auditoria_erros (
    id_erro         bigserial    PRIMARY KEY,
    carga_id        bigint       NOT NULL REFERENCES governanca.tb_controle_carga (carga_id),
    camada          text         NOT NULL,
    tabela_origem   text         NOT NULL,
    chave_registro  text,
    id_filial       smallint,                    -- NULL = erro de cadastro sem filial definida
    motivo          text         NOT NULL,
    severidade      text         NOT NULL CHECK (severidade IN ('CRITICO', 'AVISO')),
    acao            text         NOT NULL CHECK (acao IN ('QUARENTENA', 'CORRIGIDO', 'REMOVIDO')),
    detalhe         text,
    registro        jsonb,
    registrado_em   timestamptz  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_auditoria_carga ON governanca.tb_auditoria_erros (carga_id, motivo);
