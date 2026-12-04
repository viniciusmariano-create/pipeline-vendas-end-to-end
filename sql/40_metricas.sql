-- Métricas de negócio sobre a Gold. As views usam security_invoker: quem consulta enxerga só o que o RLS permite.
--
--   Receita Bruta        = soma(quantidade x preço unitário)
--   Receita Líquida      = Receita Bruta - Descontos - Devoluções - Impostos
--   CMV                  = soma(quantidade x custo unitário vigente no mês)
--   Margem Contribuição  = Receita Líquida - CMV - Frete - Comissão
--   Atingimento de Meta  = Receita Líquida / Meta de Receita

-- Resumo mensal por filial, com meta e atingimento.
CREATE VIEW gold.vw_resumo_mensal WITH (security_invoker = true) AS
WITH v AS (
    SELECT date_trunc('month', id_data)::date AS mes, id_filial,
           sum(receita_bruta) AS receita_bruta, sum(desconto) AS desconto, sum(devolucao) AS devolucao,
           sum(imposto) AS imposto, sum(receita_liquida) AS receita_liquida, sum(cmv) AS cmv,
           sum(frete) AS frete, sum(comissao) AS comissao, sum(margem_contribuicao) AS margem_contribuicao
    FROM gold.fato_vendas
    GROUP BY 1, 2
), m AS (
    SELECT id_data AS mes, id_filial, sum(meta_receita) AS meta_receita
    FROM gold.fato_metas
    GROUP BY 1, 2
)
SELECT coalesce(v.mes, m.mes) AS mes, coalesce(v.id_filial, m.id_filial) AS id_filial,
       v.receita_bruta, v.desconto, v.devolucao, v.imposto, v.receita_liquida, v.cmv, v.frete, v.comissao,
       v.margem_contribuicao,
       v.margem_contribuicao / NULLIF(v.receita_liquida, 0) AS margem_pct,
       m.meta_receita,
       v.receita_liquida / NULLIF(m.meta_receita, 0) AS atingimento_meta
FROM v FULL JOIN m ON m.mes = v.mes AND m.id_filial = v.id_filial;

-- Rentabilidade por produto com Curva ABC pela MARGEM (não pelo faturamento).
-- Produto "falso campeão": está entre os 20% de maior volume, mas com margem % abaixo de metade da média.
-- Parâmetros opcionais (NULL = sem filtro). Executa com os privilégios de quem chama (RLS vale).
CREATE FUNCTION gold.fn_rentabilidade_produto(
    p_ini date, p_fim date, p_id_filial smallint DEFAULT NULL, p_categoria text DEFAULT NULL)
RETURNS TABLE (
    id_produto text, descricao text, categoria text, subcategoria text,
    volume numeric, receita_liquida numeric, margem numeric, margem_pct numeric,
    rank_volume integer, rank_margem integer, perc_margem numeric, perc_acumulado numeric,
    classe_abc text, falso_campeao boolean)
LANGUAGE sql STABLE AS $$
    WITH base AS (
        SELECT v.id_produto,
               sum(v.quantidade - v.quantidade_devolvida) AS volume,
               sum(v.receita_liquida) AS receita_liquida,
               sum(v.margem_contribuicao) AS margem
        FROM gold.fato_vendas v
        JOIN gold.dim_produto d ON d.id_produto = v.id_produto
        WHERE v.id_data BETWEEN p_ini AND p_fim
          AND (p_id_filial IS NULL OR v.id_filial = p_id_filial)
          AND (p_categoria IS NULL OR d.categoria = p_categoria)
        GROUP BY v.id_produto
    ), r AS (
        SELECT b.*, b.margem / NULLIF(b.receita_liquida, 0) AS margem_pct,
               rank() OVER (ORDER BY b.volume DESC)::int AS rank_volume,
               rank() OVER (ORDER BY b.margem DESC)::int AS rank_margem,
               cume_dist() OVER (ORDER BY b.volume DESC) AS cume_volume,
               sum(b.margem) FILTER (WHERE b.margem > 0) OVER () AS margem_positiva,
               sum(b.margem) OVER () / NULLIF(sum(b.receita_liquida) OVER (), 0) AS margem_pct_media
        FROM base b
    ), a AS (
        SELECT r.*,
               CASE WHEN r.margem > 0 THEN r.margem / r.margem_positiva END AS perc_margem,
               CASE WHEN r.margem > 0
                    THEN sum(r.margem) OVER (ORDER BY r.margem DESC ROWS UNBOUNDED PRECEDING) / r.margem_positiva
               END AS perc_acumulado
        FROM r
    )
    SELECT a.id_produto, d.descricao, d.categoria, d.subcategoria,
           a.volume, a.receita_liquida, a.margem, a.margem_pct,
           a.rank_volume, a.rank_margem, a.perc_margem, a.perc_acumulado,
           CASE WHEN a.margem <= 0 THEN 'C'
                WHEN a.perc_acumulado - a.perc_margem < 0.80 THEN 'A'
                WHEN a.perc_acumulado - a.perc_margem < 0.95 THEN 'B'
                ELSE 'C' END AS classe_abc,
           (a.cume_volume <= 0.20 AND a.margem_pct < 0.5 * a.margem_pct_media) AS falso_campeao
    FROM a JOIN gold.dim_produto d ON d.id_produto = a.id_produto
    ORDER BY a.margem DESC
$$;

-- Curva ABC de todo o período para quem consulta
CREATE VIEW gold.vw_curva_abc_produto WITH (security_invoker = true) AS
SELECT * FROM gold.fn_rentabilidade_produto('2000-01-01', '2999-12-31');

-- Reconciliação: a margem que cada filial declarava x a margem com a regra única.
-- Declarada = com o imposto e a devolução como a filial calculava. Padronizada = regra única da Gold.
CREATE VIEW gold.vw_reconciliacao_margem WITH (security_invoker = true) AS
WITH m AS (
    SELECT id_filial,
           sum(receita_bruta - desconto)                              AS base_venda,
           sum(imposto_declarado_filial)                              AS imposto_declarado,
           sum(imposto)                                               AS imposto_padrao,
           sum(devolucao_declarada_filial)                            AS devolucao_declarada,
           sum(devolucao)                                             AS devolucao_padrao,
           sum(receita_liquida)                                       AS liquida_padrao,
           sum(margem_contribuicao)                                   AS margem_padrao,
           sum(receita_bruta - desconto - devolucao_declarada_filial - imposto_declarado_filial)         AS liquida_declarada,
           sum(receita_bruta - desconto - devolucao_declarada_filial - imposto_declarado_filial
               - cmv - frete - comissao)                              AS margem_declarada
    FROM gold.fato_vendas
    GROUP BY id_filial
)
SELECT m.id_filial, f.filial, m.base_venda,
       m.imposto_declarado, m.imposto_padrao, m.devolucao_declarada, m.devolucao_padrao,
       m.liquida_declarada, m.liquida_padrao, m.margem_declarada, m.margem_padrao,
       m.margem_declarada / NULLIF(m.liquida_declarada, 0) AS margem_pct_declarada,
       m.margem_padrao / NULLIF(m.liquida_padrao, 0)       AS margem_pct_padrao
FROM m JOIN gold.dim_filial f ON f.id_filial = m.id_filial;
