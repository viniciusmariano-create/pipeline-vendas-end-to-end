"""Testes das regras financeiras da Gold, conferidas por cálculo independente a partir da Silver."""
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integracao


def _um(conn, sql, **p):
    return conn.execute(text(sql), p).scalar()


def _linha(conn, sql, **p):
    return conn.execute(text(sql), p).one()


# Recalcula direto da Silver, sem passar pela lógica da Gold
BASE_SILVER = """
    FROM silver.itens_pedido i
    JOIN silver.pedidos p ON p.num_pedido = i.num_pedido AND p.status IN ('FATURADO', 'ENTREGUE')
    JOIN silver.produtos pr ON pr.id_produto = i.id_produto
    JOIN silver.ref_aliquotas a ON a.categoria = pr.categoria
    JOIN silver.ref_canais c ON c.canal = p.canal
    JOIN silver.custos_mensais cm ON cm.id_produto = i.id_produto
                                 AND cm.competencia = date_trunc('month', p.data_pedido)::date"""


def test_receita_bruta_e_soma_de_quantidade_vezes_preco(etl):
    esperado = _um(etl, f"SELECT sum(round(i.quantidade * i.valor_unitario, 2)) {BASE_SILVER}")
    assert _um(etl, "SELECT sum(receita_bruta) FROM gold.fato_vendas") == esperado
    assert _um(etl, "SELECT sum(receita_bruta) FROM gold.fato_vendas WHERE tipo_movimento = 'DEVOLUCAO'") == 0


def test_cmv_usa_o_custo_vigente_no_mes_do_pedido(etl):
    esperado = _um(etl, f"SELECT sum(round(i.quantidade * cm.custo_unitario, 2)) {BASE_SILVER}")
    assert _um(etl, "SELECT sum(cmv) FROM gold.fato_vendas WHERE tipo_movimento = 'VENDA'") == esperado


def test_imposto_segue_a_regra_unica_e_nao_a_da_filial(etl):
    esperado = _um(etl, f"""SELECT sum(round(a.aliquota_imposto * (round(i.quantidade * i.valor_unitario, 2) - i.valor_desconto), 2))
                            {BASE_SILVER}""")
    assert _um(etl, "SELECT sum(imposto) FROM gold.fato_vendas WHERE tipo_movimento = 'VENDA'") == esperado
    # a mesma venda tem imposto diferente do declarado pela filial (é para isso que a regra única existe)
    assert _um(etl, "SELECT sum(imposto) - sum(imposto_declarado_filial) FROM gold.fato_vendas WHERE tipo_movimento = 'VENDA'") != 0


def test_comissao_e_percentual_do_canal_sobre_a_venda_sem_desconto(etl):
    esperado = _um(etl, f"""SELECT sum(round(c.comissao_pct * (round(i.quantidade * i.valor_unitario, 2) - i.valor_desconto), 2))
                            {BASE_SILVER}""")
    assert _um(etl, "SELECT sum(comissao) FROM gold.fato_vendas WHERE tipo_movimento = 'VENDA'") == esperado


def test_receita_liquida_e_margem_seguem_a_formula(etl):
    r = _linha(etl, """SELECT sum(receita_bruta), sum(desconto), sum(devolucao), sum(imposto), sum(receita_liquida),
                              sum(cmv), sum(frete), sum(comissao), sum(margem_contribuicao) FROM gold.fato_vendas""")
    bruta, desc, dev, imp, liq, cmv, frete, com, margem = r
    assert liq == bruta - desc - dev - imp
    assert margem == liq - cmv - frete - com


def test_devolucao_estorna_imposto_cmv_e_comissao(etl):
    r = _linha(etl, """SELECT count(*), min(devolucao), max(imposto), max(cmv), max(comissao), max(frete), max(receita_bruta)
                       FROM gold.fato_vendas WHERE tipo_movimento = 'DEVOLUCAO'""")
    n, min_dev, max_imp, max_cmv, max_com, max_frete, max_bruta = r
    assert n > 1000
    assert min_dev > 0                              # devolução entra como valor positivo a abater
    assert max_imp < 0 and max_cmv < 0 and max_com < 0   # e estorna o que foi reconhecido na venda
    assert max_frete == 0 and max_bruta == 0


def test_devolucao_fica_vinculada_a_um_pedido_anterior(etl):
    total, fora_de_ordem, fora_de_ordem_com_data_aproximada = etl.execute(text("""
        SELECT count(*), count(*) FILTER (WHERE d.id_data <= v.id_data),
               count(*) FILTER (WHERE d.id_data <= v.id_data AND p.data_pedido_imputada)
        FROM gold.fato_vendas d
        JOIN gold.fato_vendas v ON v.tipo_movimento = 'VENDA' AND v.num_pedido = d.num_pedido AND v.num_item = d.num_item
        JOIN silver.pedidos p ON p.num_pedido = d.num_pedido
        WHERE d.tipo_movimento = 'DEVOLUCAO'""")).one()
    assert total == _um(etl, "SELECT count(*) FROM gold.fato_vendas WHERE tipo_movimento = 'DEVOLUCAO'")
    # toda devolução tem a venda de origem, e só pode "anteceder" a venda quando a data do pedido foi
    # aproximada pelo primeiro status (imputação): nunca por erro na regra de vínculo
    assert fora_de_ordem == fora_de_ordem_com_data_aproximada
    assert fora_de_ordem <= 0.005 * total


def test_cancelados_e_abertos_nao_entram_na_receita(etl):
    assert _um(etl, """SELECT count(*) FROM gold.fato_vendas v JOIN silver.pedidos p USING (num_pedido)
                       WHERE p.status IN ('CANCELADO', 'ABERTO')""") == 0


def test_soma_das_filiais_fecha_com_o_total(etl):
    por_filial = _um(etl, "SELECT sum(receita_liquida) FROM gold.vw_resumo_mensal")
    assert por_filial == _um(etl, "SELECT sum(receita_liquida) FROM gold.fato_vendas")
    assert _um(etl, "SELECT sum(meta_receita) FROM gold.vw_resumo_mensal") == _um(etl, "SELECT sum(meta_receita) FROM gold.fato_metas")


def test_atingimento_e_receita_liquida_sobre_meta(etl):
    linhas = etl.execute(text("""SELECT receita_liquida, meta_receita, atingimento_meta
                                 FROM gold.vw_resumo_mensal WHERE meta_receita > 0 AND receita_liquida IS NOT NULL""")).all()
    assert len(linhas) >= 70
    for liq, meta, ating in linhas:
        assert float(ating) == pytest.approx(float(liq) / float(meta), rel=1e-9)


def test_meta_sem_venda_nao_gera_divisao_por_zero(etl):
    # DIVIDE(..., 0): meta zerada ou ausente vira nulo, nunca erro
    assert _um(etl, "SELECT count(*) FROM gold.vw_resumo_mensal WHERE meta_receita = 0 AND atingimento_meta IS NOT NULL") == 0


def test_fatos_so_apontam_para_datas_do_calendario(etl):
    assert _um(etl, """SELECT count(*) FROM gold.fato_vendas v LEFT JOIN gold.dim_calendario c USING (id_data)
                       WHERE c.id_data IS NULL""") == 0
    assert _um(etl, "SELECT count(*) FROM gold.fato_metas WHERE id_data <> date_trunc('month', id_data)::date") == 0


def test_granularidades_do_esquema_estrela(etl):
    # fato_vendas: 1 linha por item vendido; fato_metas: 1 por mês x vendedor
    assert _um(etl, """SELECT count(*) FROM (SELECT 1 FROM gold.fato_vendas WHERE tipo_movimento = 'VENDA'
                       GROUP BY num_pedido, num_item HAVING count(*) > 1) x""") == 0
    assert _um(etl, "SELECT count(*) FROM gold.fato_metas") == 24 * 24


# --- Curva ABC pela margem --------------------------------------------------------------------
def test_curva_abc_classifica_pela_margem(etl):
    abc = etl.execute(text("SELECT * FROM gold.vw_curva_abc_produto")).mappings().all()
    positivos = [r for r in abc if r["margem"] > 0]
    a = [r for r in abc if r["classe_abc"] == "A"]
    # A cobre cerca de 80% da margem positiva: o último A cruza a linha, o seguinte já passou
    cobertura_a = sum(r["margem"] for r in a) / sum(r["margem"] for r in positivos)
    assert 0.78 <= cobertura_a <= 0.86
    assert all(r["margem"] > 0 for r in abc if r["classe_abc"] in ("A", "B"))
    assert all(r["classe_abc"] == "C" for r in abc if r["margem"] <= 0)
    acumulado = [r["perc_acumulado"] for r in positivos]
    assert acumulado == sorted(acumulado) and acumulado[-1] == pytest.approx(1.0)


def test_abc_por_margem_difere_do_abc_por_faturamento(etl):
    # o objetivo da curva: produto que fatura muito e dá pouco lucro
    abc = etl.execute(text("SELECT id_produto, receita_liquida, classe_abc FROM gold.vw_curva_abc_produto")).all()
    por_faturamento = sorted(abc, key=lambda r: -r[1])[:30]
    assert any(r[2] != "A" for r in por_faturamento)


def test_falso_campeao_vende_muito_e_lucra_pouco(etl, manifesto):
    fc = etl.execute(text("SELECT * FROM gold.vw_curva_abc_produto WHERE falso_campeao")).mappings().all()
    media = float(_um(etl, "SELECT sum(margem_contribuicao) / sum(receita_liquida) FROM gold.fato_vendas"))
    n_produtos = _um(etl, "SELECT count(*) FROM gold.vw_curva_abc_produto")
    assert len(fc) >= 8
    for r in fc:
        assert r["rank_volume"] <= 0.20 * n_produtos
        assert float(r["margem_pct"]) < 0.5 * media
    # e quase todos são os que o gerador plantou
    acertos = len({r["id_produto"] for r in fc} & set(manifesto["falsos_campeoes"]))
    assert acertos / len(fc) >= 0.9


def test_funcao_de_rentabilidade_respeita_os_filtros(etl):
    tudo = _um(etl, "SELECT count(*) FROM gold.fn_rentabilidade_produto('2000-01-01', '2999-12-31')")
    so_embalagens = _um(etl, "SELECT count(*) FROM gold.fn_rentabilidade_produto('2000-01-01', '2999-12-31', NULL, 'Embalagens')")
    assert so_embalagens == 21 < tudo
    vol_ano = _um(etl, "SELECT sum(volume) FROM gold.fn_rentabilidade_produto('2025-01-01', '2025-12-31')")
    vol_sul = _um(etl, "SELECT sum(volume) FROM gold.fn_rentabilidade_produto('2025-01-01', '2025-12-31', 2::smallint)")
    assert 0 < vol_sul < vol_ano


# --- reconciliação de margem ------------------------------------------------------------------
def test_margem_declarada_pelas_filiais_diverge_da_padronizada(etl):
    linhas = etl.execute(text("""SELECT filial, margem_pct_declarada, margem_pct_padrao FROM gold.vw_reconciliacao_margem""")).all()
    assert len(linhas) == 3
    for filial, declarada, padrao in linhas:
        assert abs(declarada - padrao) > 0.001, f"{filial}: sem divergência para reconciliar"
    # com a regra única, as três filiais ficam comparáveis: o Nordeste (que não destacava parte do imposto)
    # é a que mais perde margem ao sair do cálculo próprio
    perda = {f: d - p for f, d, p in linhas}
    assert max(perda, key=perda.get) == "Nordeste"
