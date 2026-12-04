"""Testes de ponta a ponta das camadas Bronze e Silver, conferidos contra o gabarito do gerador."""
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integracao


def _n(conn, sql, **params):
    return conn.execute(text(sql), params).scalar()


def _auditoria(conn, carga_id, tabela, acao, motivo=None):
    return _n(conn, """SELECT count(*) FROM governanca.tb_auditoria_erros
                       WHERE carga_id = :c AND tabela_origem = :t AND acao = :a
                         AND (CAST(:m AS text) IS NULL OR motivo = :m)""",
              c=carga_id, t=tabela, a=acao, m=motivo)


# --- a conta fecha: nada some em silêncio -----------------------------------------------------
@pytest.mark.parametrize("bronze, silver", [
    ("erp_itens_pedido", "itens_pedido"),
    ("erp_pedidos", "pedidos"),
    ("erp_devolucoes", "devolucoes"),
])
def test_linhas_do_bronze_sao_silver_mais_quarentena_mais_removidas(etl, carga, bronze, silver):
    cid = carga["carga_id"]
    quarentena = _auditoria(etl, cid, bronze, "QUARENTENA")
    removidas = _auditoria(etl, cid, bronze, "REMOVIDO")
    assert carga["bronze"][bronze] == carga["silver"][silver] + quarentena + removidas


def test_bronze_preserva_o_conteudo_original(etl, carga):
    # preço vazio e formato de data de origem continuam como vieram
    assert _n(etl, "SELECT count(*) FROM bronze.erp_itens_pedido WHERE valor_unitario = ''") > 0
    assert _n(etl, "SELECT count(*) FROM bronze.erp_pedidos WHERE data_pedido ~ '^[0-9]{2}/[0-9]{2}/[0-9]{4}$'") > 0
    assert _n(etl, "SELECT count(*) FROM bronze.erp_pedidos WHERE data_pedido ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'") > 0
    assert _n(etl, "SELECT count(*) FROM bronze.metas WHERE meta_receita LIKE '%,%'") > 0


# --- o pipeline acha exatamente o que foi plantado --------------------------------------------
def test_duplicatas_removidas_batem_com_o_gerador(etl, carga, manifesto):
    cid = carga["carga_id"]
    assert _auditoria(etl, cid, "erp_itens_pedido", "REMOVIDO", "item_duplicado") == manifesto["itens_duplicados_total"]
    assert manifesto["itens_duplicados_total"] / manifesto["itens_unicos_total"] == pytest.approx(0.02, abs=0.001)


def test_historico_de_status_mantem_o_mais_recente(etl, carga, manifesto):
    cid = carga["carga_id"]
    assert (_auditoria(etl, cid, "erp_pedidos", "REMOVIDO", "pedido_status_anterior_substituido")
            == manifesto["pedidos_historico_total"])
    # no fluxo ABERTO -> FATURADO -> ENTREGUE, o status mantido tem que estar à frente do descartado.
    # (o histórico exportado sempre traz um status anterior, então "igual" também seria erro)
    fluxo = "CASE upper(trim({})) WHEN 'ABERTO' THEN 1 WHEN 'FATURADO' THEN 2 WHEN 'ENTREGUE' THEN 3 END"
    total, errados = etl.execute(text(f"""
        SELECT count(*), count(*) FILTER (WHERE {fluxo.format('p.status')} <= {fluxo.format("a.registro->>'status'")})
        FROM silver.pedidos p
        JOIN governanca.tb_auditoria_erros a ON a.chave_registro = p.num_pedido
         AND a.motivo = 'pedido_status_anterior_substituido' AND a.carga_id = :c"""),
        {"c": carga["carga_id"]}).one()
    # o histórico de um pedido que foi para a quarentena (data sem alternativa) não tem par na Silver
    em_quarentena = _n(etl, """
        SELECT count(*) FROM governanca.tb_auditoria_erros a
        WHERE a.carga_id = :c AND a.motivo = 'pedido_status_anterior_substituido'
          AND NOT EXISTS (SELECT 1 FROM silver.pedidos p WHERE p.num_pedido = a.chave_registro)""",
        c=carga["carga_id"])
    assert total + em_quarentena == manifesto["pedidos_historico_total"]
    assert errados == 0


def test_quarentena_de_itens_bate_com_o_gerador(etl, carga, manifesto):
    assert (_auditoria(etl, carga["carga_id"], "erp_itens_pedido", "QUARENTENA")
            == manifesto["itens_quarentena_esperados"])


def test_preco_negativo_ou_nulo_vai_para_quarentena_com_motivo(etl, carga, manifesto):
    cid = carga["carga_id"]
    nulo = _auditoria(etl, cid, "erp_itens_pedido", "QUARENTENA", "valor_unitario_nulo")
    nao_pos = _auditoria(etl, cid, "erp_itens_pedido", "QUARENTENA", "valor_unitario_nao_positivo")
    # alguns itens ruins estão em pedidos já bloqueados e levam o motivo do pedido
    assert nulo <= manifesto["n_preco_nulo"] and nao_pos <= manifesto["n_preco_negativo"]
    assert nulo + nao_pos >= 0.95 * (manifesto["n_preco_nulo"] + manifesto["n_preco_negativo"])
    sem_produto = _auditoria(etl, cid, "erp_itens_pedido", "QUARENTENA", "id_produto_nulo")
    assert 0.95 * manifesto["n_sem_produto"] <= sem_produto <= manifesto["n_sem_produto"]


def test_datas_invalidas_recuperaveis_sao_imputadas_e_registradas(etl, carga, manifesto):
    cid = carga["carga_id"]
    assert (_auditoria(etl, cid, "erp_pedidos", "CORRIGIDO", "data_pedido_invalida_imputada")
            == manifesto["n_pedidos_data_recuperavel"])
    assert _n(etl, "SELECT count(*) FROM silver.pedidos WHERE data_pedido_imputada") == manifesto["n_pedidos_data_recuperavel"]


def test_datas_irrecuperaveis_vao_para_quarentena_junto_com_os_itens(etl, carga, manifesto):
    cid = carga["carga_id"]
    assert (_auditoria(etl, cid, "erp_pedidos", "QUARENTENA", "data_pedido_invalida_sem_alternativa")
            == manifesto["n_pedidos_data_irrecuperavel"])
    assert _auditoria(etl, cid, "erp_itens_pedido", "QUARENTENA", "pedido_invalido_ou_ausente") > 0


def test_devolucao_sem_pedido_de_origem_vai_para_quarentena(etl, carga, manifesto):
    assert (_auditoria(etl, carga["carga_id"], "erp_devolucoes", "QUARENTENA", "item_origem_inexistente")
            == manifesto["devolucoes_orfas_total"])


def test_custo_ausente_usa_o_ultimo_conhecido_e_avisa(etl, carga):
    preenchidos = _n(etl, "SELECT count(*) FROM silver.custos_mensais WHERE preenchido")
    assert preenchidos > 0
    assert _auditoria(etl, carga["carga_id"], "custos_mensais", "CORRIGIDO") == preenchidos
    assert _n(etl, "SELECT count(*) FROM silver.custos_mensais") == 126 * 24    # grade completa


# --- a Silver não contém o que não pode conter ------------------------------------------------
def test_silver_sem_registros_criticos(etl):
    assert _n(etl, "SELECT count(*) FROM silver.itens_pedido WHERE valor_unitario IS NULL OR valor_unitario <= 0") == 0
    assert _n(etl, "SELECT count(*) FROM silver.itens_pedido WHERE id_produto IS NULL OR id_produto = ''") == 0
    assert _n(etl, "SELECT count(*) FROM silver.itens_pedido WHERE quantidade <= 0") == 0
    assert _n(etl, "SELECT count(*) FROM silver.pedidos WHERE data_pedido IS NULL") == 0


def test_silver_sem_chaves_duplicadas(etl):
    assert _n(etl, "SELECT count(*) FROM (SELECT 1 FROM silver.itens_pedido GROUP BY num_pedido, num_item HAVING count(*) > 1) x") == 0
    assert _n(etl, "SELECT count(*) FROM (SELECT 1 FROM silver.pedidos GROUP BY num_pedido HAVING count(*) > 1) x") == 0


def test_cnpj_e_cidade_padronizados(etl):
    assert _n(etl, "SELECT count(*) FROM silver.clientes WHERE cnpj !~ '^[0-9]{14}$'") == 0
    assert _n(etl, "SELECT count(*) FROM silver.clientes WHERE cnpj_formatado !~ '^[0-9]{2}[.][0-9]{3}[.][0-9]{3}/[0-9]{4}-[0-9]{2}$'") == 0
    assert _n(etl, "SELECT count(*) FROM silver.clientes c LEFT JOIN silver.ref_cidades r ON r.cidade = c.cidade WHERE r.cidade IS NULL") == 0
    assert _n(etl, "SELECT count(*) FROM silver.clientes WHERE razao_social <> trim(razao_social) OR razao_social ~ '  '") == 0


def test_canais_e_status_padronizados(etl):
    assert {r[0] for r in etl.execute(text("SELECT DISTINCT canal FROM silver.pedidos"))} == {
        "Representante", "E-commerce B2B", "Televendas"}
    assert {r[0] for r in etl.execute(text("SELECT DISTINCT status FROM silver.pedidos"))} <= {
        "ABERTO", "FATURADO", "ENTREGUE", "CANCELADO"}


def test_quarentena_guarda_o_registro_original_com_arquivo_e_linha(etl, carga):
    sem_origem = _n(etl, """SELECT count(*) FROM governanca.tb_auditoria_erros
                            WHERE carga_id = :c AND acao = 'QUARENTENA'
                              AND (registro->>'_arquivo_origem' IS NULL OR registro->>'_linha_origem' IS NULL)""",
                    c=carga["carga_id"])
    assert sem_origem == 0


# --- controle de carga ------------------------------------------------------------------------
def test_carga_registrada_com_linhas_por_camada(etl, carga):
    cid = carga["carga_id"]
    assert _n(etl, "SELECT status FROM governanca.tb_controle_carga WHERE carga_id = :c", c=cid) == "SUCESSO"
    camadas = {r[0] for r in etl.execute(text("SELECT DISTINCT camada FROM governanca.tb_linhas_por_tabela WHERE carga_id = :c"), {"c": cid})}
    assert camadas == {"BRONZE", "SILVER", "GOLD"}


def test_reexecucao_e_idempotente(etl, carga):
    from src.pipeline.run_pipeline import executar
    antes = carga["gold"]
    segunda = executar()
    assert segunda["carga_id"] != carga["carga_id"]
    assert segunda["gold"] == antes
    assert segunda["silver"] == carga["silver"]
    assert segunda["quarentena"] == carga["quarentena"]
