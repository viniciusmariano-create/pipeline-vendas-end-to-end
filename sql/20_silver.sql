-- Silver: dado tipado, padronizado e sem duplicatas. Recriada a cada carga a partir do Bronze.
-- As chaves primárias são a garantia final de que a deduplicação funcionou.

DROP SCHEMA IF EXISTS silver CASCADE;
CREATE SCHEMA silver;

-- Referências (seeds versionados em data/referencia)
CREATE TABLE silver.ref_filiais   (id_filial smallint PRIMARY KEY, filial text NOT NULL, sigla text NOT NULL,
                                   regiao text NOT NULL, uf_sede char(2) NOT NULL);
CREATE TABLE silver.ref_canais    (id_canal smallint PRIMARY KEY, canal text NOT NULL, comissao_pct numeric(6,4) NOT NULL);
CREATE TABLE silver.ref_aliquotas (categoria text PRIMARY KEY, aliquota_imposto numeric(6,4) NOT NULL);
CREATE TABLE silver.ref_cidades   (cidade text PRIMARY KEY, uf char(2) NOT NULL, filial text NOT NULL);

CREATE TABLE silver.clientes (
    id_cliente text PRIMARY KEY,
    cnpj char(14), cnpj_formatado text,
    razao_social text NOT NULL, segmento text NOT NULL,
    cidade text, uf char(2),
    id_filial smallint NOT NULL REFERENCES silver.ref_filiais
);

CREATE TABLE silver.produtos (
    id_produto text PRIMARY KEY,
    descricao text NOT NULL, categoria text NOT NULL, subcategoria text NOT NULL, unidade text NOT NULL
);

-- Custo vigente por produto e mês (competências ausentes são preenchidas com o último custo conhecido)
CREATE TABLE silver.custos_mensais (
    id_produto text NOT NULL REFERENCES silver.produtos,
    competencia date NOT NULL,
    custo_unitario numeric(14,4) NOT NULL,
    preenchido boolean NOT NULL,
    PRIMARY KEY (id_produto, competencia)
);

CREATE TABLE silver.vendedores (
    id_vendedor text PRIMARY KEY, nome text NOT NULL,
    id_filial smallint NOT NULL REFERENCES silver.ref_filiais,
    canal text NOT NULL, ativo boolean NOT NULL
);

CREATE TABLE silver.pedidos (
    num_pedido text PRIMARY KEY,
    data_pedido date NOT NULL,
    data_pedido_imputada boolean NOT NULL,        -- true = data veio do 1º status, não do campo original
    id_cliente text NOT NULL REFERENCES silver.clientes,
    id_vendedor text NOT NULL REFERENCES silver.vendedores,
    id_filial smallint NOT NULL REFERENCES silver.ref_filiais,
    canal text NOT NULL, status text NOT NULL, data_status timestamp
);

CREATE TABLE silver.itens_pedido (
    num_pedido text NOT NULL REFERENCES silver.pedidos,
    num_item integer NOT NULL,
    id_produto text NOT NULL REFERENCES silver.produtos,
    quantidade numeric(14,2) NOT NULL CHECK (quantidade > 0),
    valor_unitario numeric(14,4) NOT NULL CHECK (valor_unitario > 0),   -- a quarentena garante
    valor_desconto numeric(14,2) NOT NULL,
    valor_imposto_origem numeric(14,2),                                 -- imposto como a filial calculou
    valor_frete numeric(14,2) NOT NULL,
    id_filial smallint NOT NULL REFERENCES silver.ref_filiais,
    PRIMARY KEY (num_pedido, num_item)
);

CREATE TABLE silver.devolucoes (
    num_devolucao text PRIMARY KEY,
    data_devolucao date NOT NULL,
    num_pedido_origem text NOT NULL, num_item_origem integer NOT NULL,
    quantidade_devolvida numeric(14,2) NOT NULL CHECK (quantidade_devolvida > 0),
    valor_devolvido_origem numeric(14,2),                               -- como a filial calculou
    motivo text, id_filial smallint NOT NULL REFERENCES silver.ref_filiais,
    FOREIGN KEY (num_pedido_origem, num_item_origem) REFERENCES silver.itens_pedido
);

CREATE TABLE silver.metas (
    competencia date NOT NULL,
    id_vendedor text NOT NULL REFERENCES silver.vendedores,
    id_filial smallint NOT NULL REFERENCES silver.ref_filiais,
    meta_receita numeric(14,2) NOT NULL,
    PRIMARY KEY (competencia, id_vendedor)
);
