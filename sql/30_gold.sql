-- Gold: esquema estrela pronto para consumo. Recriada a cada carga a partir da Silver.
--
-- Regras de negócio (uma só para as 3 filiais):
--   * Receita só de pedidos FATURADO ou ENTREGUE. CANCELADO e ABERTO não entram.
--   * Imposto = alíquota da categoria x (receita bruta - desconto). Substitui o cálculo de cada filial.
--   * CMV = quantidade x custo unitário vigente no mês do pedido.
--   * Comissão = % do canal x (receita bruta - desconto).
--   * Devolução entra como uma linha própria na data da devolução, valorizada pelo preço líquido
--     de desconto do item original, estornando imposto, CMV e comissão proporcionalmente.

DROP SCHEMA IF EXISTS gold CASCADE;
CREATE SCHEMA gold;

-- ---------------------------------------------------------------- dimensões
CREATE TABLE gold.dim_calendario (
    id_data          date PRIMARY KEY,
    ano              smallint NOT NULL,
    trimestre        smallint NOT NULL,
    mes              smallint NOT NULL,
    nome_mes         text     NOT NULL,
    ano_mes          text     NOT NULL,      -- 'AAAA-MM', ordena cronologicamente
    primeiro_dia_mes date     NOT NULL,
    dia              smallint NOT NULL,
    dia_semana       smallint NOT NULL,      -- 1 = segunda ... 7 = domingo
    nome_dia_semana  text     NOT NULL,
    eh_dia_util      boolean  NOT NULL
);
INSERT INTO gold.dim_calendario
SELECT d::date,
       extract(year FROM d), extract(quarter FROM d), extract(month FROM d),
       (ARRAY['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'])[extract(month FROM d)::int],
       to_char(d, 'YYYY-MM'), date_trunc('month', d)::date, extract(day FROM d),
       extract(isodow FROM d),
       (ARRAY['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'])[extract(isodow FROM d)::int],
       extract(isodow FROM d) < 6
FROM generate_series('2024-12-01'::date, '2026-12-31'::date, interval '1 day') AS d;

CREATE TABLE gold.dim_filial (
    id_filial smallint PRIMARY KEY,
    filial    text NOT NULL,
    sigla     text NOT NULL,
    regiao    text NOT NULL,
    uf_sede   char(2) NOT NULL
);
INSERT INTO gold.dim_filial SELECT id_filial, filial, sigla, regiao, uf_sede FROM silver.ref_filiais;

CREATE TABLE gold.dim_canal (
    id_canal     smallint PRIMARY KEY,
    canal        text NOT NULL,
    comissao_pct numeric(6,4) NOT NULL
);
INSERT INTO gold.dim_canal SELECT id_canal, canal, comissao_pct FROM silver.ref_canais;

CREATE TABLE gold.dim_produto (
    id_produto       text PRIMARY KEY,
    descricao        text NOT NULL,
    categoria        text NOT NULL,
    subcategoria     text NOT NULL,
    unidade          text NOT NULL,
    aliquota_imposto numeric(6,4) NOT NULL
);
INSERT INTO gold.dim_produto
SELECT p.id_produto, p.descricao, p.categoria, p.subcategoria, p.unidade, a.aliquota_imposto
FROM silver.produtos p JOIN silver.ref_aliquotas a ON a.categoria = p.categoria;

CREATE TABLE gold.dim_cliente (
    id_cliente      text PRIMARY KEY,
    cnpj_formatado  text,
    razao_social    text NOT NULL,
    segmento        text NOT NULL,
    cidade          text,
    uf              char(2),
    regiao          text NOT NULL,
    id_filial       smallint NOT NULL REFERENCES gold.dim_filial
);
INSERT INTO gold.dim_cliente
SELECT c.id_cliente, c.cnpj_formatado, c.razao_social, c.segmento, c.cidade, c.uf, f.regiao, c.id_filial
FROM silver.clientes c JOIN silver.ref_filiais f USING (id_filial);

CREATE TABLE gold.dim_vendedor (
    id_vendedor text PRIMARY KEY,
    nome        text NOT NULL,
    id_filial   smallint NOT NULL REFERENCES gold.dim_filial,
    id_canal    smallint NOT NULL REFERENCES gold.dim_canal,
    ativo       boolean NOT NULL
);
INSERT INTO gold.dim_vendedor
SELECT v.id_vendedor, v.nome, v.id_filial, c.id_canal, v.ativo
FROM silver.vendedores v JOIN silver.ref_canais c ON c.canal = v.canal;

-- Tabela de controle de acesso (consumida pelas políticas de RLS)
CREATE TABLE gold.dim_seguranca_rls (
    id_regra      serial PRIMARY KEY,
    email_usuario text NOT NULL,
    perfil        text NOT NULL CHECK (perfil IN ('Diretoria', 'Gerente_Regional')),
    id_filial     smallint REFERENCES gold.dim_filial,
    CHECK ((perfil = 'Diretoria' AND id_filial IS NULL) OR (perfil = 'Gerente_Regional' AND id_filial IS NOT NULL)),
    UNIQUE (email_usuario, id_filial)
);

-- ---------------------------------------------------------------- fatos
-- Granularidade: item do pedido (VENDA) ou item devolvido (DEVOLUCAO).
CREATE TABLE gold.fato_vendas (
    sk_venda       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo_movimento text NOT NULL CHECK (tipo_movimento IN ('VENDA', 'DEVOLUCAO')),
    num_pedido     text NOT NULL,              -- na devolução, é o pedido de origem
    num_item       integer NOT NULL,
    num_devolucao  text,
    id_data        date     NOT NULL REFERENCES gold.dim_calendario,
    id_produto     text     NOT NULL REFERENCES gold.dim_produto,
    id_cliente     text     NOT NULL REFERENCES gold.dim_cliente,
    id_vendedor    text     NOT NULL REFERENCES gold.dim_vendedor,
    id_filial      smallint NOT NULL REFERENCES gold.dim_filial,
    id_canal       smallint NOT NULL REFERENCES gold.dim_canal,
    quantidade             numeric(14,2) NOT NULL,
    quantidade_devolvida   numeric(14,2) NOT NULL,
    valor_unitario         numeric(14,4) NOT NULL,
    receita_bruta  numeric(16,2) NOT NULL,
    desconto       numeric(16,2) NOT NULL,
    devolucao      numeric(16,2) NOT NULL,
    imposto        numeric(16,2) NOT NULL,     -- negativo nas devoluções (estorno)
    custo_unitario numeric(14,4) NOT NULL,
    cmv            numeric(16,2) NOT NULL,     -- negativo nas devoluções (estorno)
    frete          numeric(16,2) NOT NULL,
    comissao       numeric(16,2) NOT NULL,     -- negativo nas devoluções (estorno)
    -- como a filial calculava, mantido só para a reconciliação de margem
    imposto_declarado_filial   numeric(16,2) NOT NULL,
    devolucao_declarada_filial numeric(16,2) NOT NULL,
    receita_liquida     numeric(16,2) GENERATED ALWAYS AS (receita_bruta - desconto - devolucao - imposto) STORED,
    margem_contribuicao numeric(16,2) GENERATED ALWAYS AS
        (receita_bruta - desconto - devolucao - imposto - cmv - frete - comissao) STORED
);

WITH item AS (
    SELECT i.num_pedido, i.num_item, i.id_produto, i.quantidade, i.valor_unitario, i.valor_desconto,
           i.valor_imposto_origem, i.valor_frete, i.id_filial,
           p.data_pedido, p.id_cliente, p.id_vendedor,
           a.aliquota_imposto, c.id_canal, c.comissao_pct, cm.custo_unitario,
           round(i.quantidade * i.valor_unitario, 2) AS bruta
    FROM silver.itens_pedido i
    JOIN silver.pedidos p        ON p.num_pedido = i.num_pedido
    JOIN silver.produtos pr      ON pr.id_produto = i.id_produto
    JOIN silver.ref_aliquotas a  ON a.categoria = pr.categoria
    JOIN silver.ref_canais c     ON c.canal = p.canal
    JOIN silver.custos_mensais cm ON cm.id_produto = i.id_produto
                                 AND cm.competencia = date_trunc('month', p.data_pedido)::date
    WHERE p.status IN ('FATURADO', 'ENTREGUE')
)
INSERT INTO gold.fato_vendas
    (tipo_movimento, num_pedido, num_item, num_devolucao, id_data, id_produto, id_cliente, id_vendedor,
     id_filial, id_canal, quantidade, quantidade_devolvida, valor_unitario, receita_bruta, desconto, devolucao,
     imposto, custo_unitario, cmv, frete, comissao, imposto_declarado_filial, devolucao_declarada_filial)
SELECT 'VENDA', num_pedido, num_item, NULL, data_pedido, id_produto, id_cliente, id_vendedor,
       id_filial, id_canal, quantidade, 0, valor_unitario, bruta, valor_desconto, 0,
       round(aliquota_imposto * (bruta - valor_desconto), 2),
       custo_unitario, round(quantidade * custo_unitario, 2), valor_frete,
       round(comissao_pct * (bruta - valor_desconto), 2),
       coalesce(valor_imposto_origem, 0), 0
FROM item
UNION ALL
SELECT 'DEVOLUCAO', it.num_pedido, it.num_item, d.num_devolucao, d.data_devolucao, it.id_produto, it.id_cliente,
       it.id_vendedor, it.id_filial, it.id_canal, 0, d.quantidade_devolvida, it.valor_unitario, 0, 0,
       round(d.quantidade_devolvida * (it.valor_unitario - it.valor_desconto / it.quantidade), 2),
       -round(it.aliquota_imposto * round(d.quantidade_devolvida * (it.valor_unitario - it.valor_desconto / it.quantidade), 2), 2),
       it.custo_unitario, -round(d.quantidade_devolvida * it.custo_unitario, 2), 0,
       -round(it.comissao_pct * round(d.quantidade_devolvida * (it.valor_unitario - it.valor_desconto / it.quantidade), 2), 2),
       0, coalesce(d.valor_devolvido_origem, 0)
FROM silver.devolucoes d
JOIN item it ON it.num_pedido = d.num_pedido_origem AND it.num_item = d.num_item_origem;

CREATE INDEX ix_fato_vendas_data    ON gold.fato_vendas (id_data);
CREATE INDEX ix_fato_vendas_produto ON gold.fato_vendas (id_produto);
CREATE INDEX ix_fato_vendas_filial  ON gold.fato_vendas (id_filial, id_data);
CREATE INDEX ix_fato_vendas_cliente ON gold.fato_vendas (id_cliente);

-- Granularidade: mês x filial x vendedor
CREATE TABLE gold.fato_metas (
    id_data      date     NOT NULL REFERENCES gold.dim_calendario,   -- 1º dia do mês
    id_filial    smallint NOT NULL REFERENCES gold.dim_filial,
    id_vendedor  text     NOT NULL REFERENCES gold.dim_vendedor,
    meta_receita numeric(16,2) NOT NULL,
    PRIMARY KEY (id_data, id_vendedor)
);
INSERT INTO gold.fato_metas SELECT competencia, id_filial, id_vendedor, meta_receita FROM silver.metas;

ANALYZE gold.fato_vendas;
