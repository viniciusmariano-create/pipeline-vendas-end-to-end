-- Bronze: tudo como texto, sem nenhuma conversão. Cada linha guarda de onde veio.
-- As cargas se acumulam (histórico imutável); as camadas seguintes leem a carga desejada.

CREATE TABLE IF NOT EXISTS bronze.erp_pedidos (
    num_pedido text, data_pedido text, cod_cliente text, cod_vendedor text,
    canal text, filial text, status text, data_status text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.erp_itens_pedido (
    num_pedido text, num_item text, id_produto text, quantidade text,
    valor_unitario text, valor_desconto text, valor_imposto text, valor_frete text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.erp_devolucoes (
    num_devolucao text, data_devolucao text, num_pedido_origem text, num_item_origem text,
    quantidade_devolvida text, valor_devolvido text, motivo text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.clientes (
    cod_cliente text, cnpj text, razao_social text, segmento text, cidade text, uf text, filial text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.produtos (
    cod_produto text, descricao text, categoria text, subcategoria text, unidade text, situacao text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.custos_mensais (
    id_produto text, competencia text, custo_unitario text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.vendedores (
    cod_vendedor text, nome text, filial text, canal text, ativo text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);

CREATE TABLE IF NOT EXISTS bronze.metas (
    aba text, competencia text, cod_vendedor text, meta_receita text,
    _arquivo_origem text, _linha_origem integer, _carga_id bigint, _carregado_em timestamptz
);
