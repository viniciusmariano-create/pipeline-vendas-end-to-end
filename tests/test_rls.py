"""Testes do RLS: quem vê o quê, e o que acontece quando alguém tenta contornar."""
import pandas as pd
import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from src.pipeline.acesso import consultar_como
from src.pipeline.config import url_bi

pytestmark = pytest.mark.integracao

DIRETORIA = "diretoria@distribuidora.example"
SUDESTE = "gerente.sudeste@distribuidora.example"
SUL = "gerente.sul@distribuidora.example"
NORDESTE = "gerente.nordeste@distribuidora.example"
INTERINO = "gerente.interino@distribuidora.example"      # Sul e Nordeste
TABELAS_COM_FILIAL = ["fato_vendas", "fato_metas", "dim_vendedor", "dim_cliente", "dim_filial"]


@pytest.fixture(scope="module")
def bi(carga):
    eng = create_engine(url_bi())
    yield eng
    eng.dispose()


def _filiais(bi, email, tabela):
    df = consultar_como(email, f"SELECT DISTINCT id_filial FROM gold.{tabela}", engine=bi)
    return set(df.id_filial)


@pytest.mark.parametrize("tabela", TABELAS_COM_FILIAL)
def test_gerente_regional_ve_so_a_propria_filial_em_todas_as_tabelas(bi, tabela):
    assert _filiais(bi, SUDESTE, tabela) == {1}
    assert _filiais(bi, SUL, tabela) == {2}
    assert _filiais(bi, NORDESTE, tabela) == {3}


@pytest.mark.parametrize("tabela", TABELAS_COM_FILIAL)
def test_diretoria_ve_todas_as_filiais(bi, tabela):
    assert _filiais(bi, DIRETORIA, tabela) == {1, 2, 3}


def test_gerente_com_duas_filiais_ve_as_duas(bi):
    assert _filiais(bi, INTERINO, "fato_vendas") == {2, 3}


def test_email_comparado_sem_diferenciar_maiusculas(bi):
    assert _filiais(bi, SUL.upper(), "fato_vendas") == {2}


@pytest.mark.parametrize("email", [None, "", "intruso@outro.com", "sul"])
def test_sem_identidade_valida_nao_ve_nada(bi, email):
    for tabela in TABELAS_COM_FILIAL:
        assert _filiais(bi, email, tabela) == set()
    assert len(consultar_como(email, "SELECT * FROM gold.vw_resumo_mensal", engine=bi)) == 0


def test_as_partes_somam_o_todo(bi):
    sql = "SELECT sum(receita_liquida) AS t FROM gold.fato_vendas"
    total = consultar_como(DIRETORIA, sql, engine=bi).t[0]
    partes = sum(consultar_como(g, sql, engine=bi).t[0] for g in (SUDESTE, SUL, NORDESTE))
    assert partes == total


def test_filtro_da_aplicacao_nao_abre_outra_filial(bi):
    # o gerente do Sul pede explicitamente a filial 3: o banco responde vazio
    assert len(consultar_como(SUL, "SELECT * FROM gold.fato_vendas WHERE id_filial = 3", engine=bi)) == 0
    assert len(consultar_como(SUL, "SELECT * FROM gold.fato_vendas WHERE id_filial IN (1, 2, 3)", engine=bi)) > 0
    # nem por join, agregação, view ou função
    assert len(consultar_como(SUL, "SELECT * FROM gold.vw_resumo_mensal WHERE id_filial <> 2", engine=bi)) == 0
    por_funcao = consultar_como(SUL, "SELECT sum(receita_liquida) r FROM gold.fn_rentabilidade_produto('2000-01-01','2999-12-31')", engine=bi).r[0]
    so_sul = consultar_como(SUL, "SELECT sum(receita_liquida) r FROM gold.fato_vendas", engine=bi).r[0]
    assert por_funcao == so_sul


def test_views_e_funcao_herdam_o_rls_de_quem_consulta(bi):
    tot = consultar_como(DIRETORIA, "SELECT count(DISTINCT id_filial) n FROM gold.vw_resumo_mensal", engine=bi).n[0]
    sul = consultar_como(SUL, "SELECT count(DISTINCT id_filial) n FROM gold.vw_resumo_mensal", engine=bi).n[0]
    assert (tot, sul) == (3, 1)
    rec = consultar_como(SUL, "SELECT count(*) n FROM gold.vw_reconciliacao_margem", engine=bi).n[0]
    assert rec == 1


def test_identidade_nao_vaza_entre_conexoes_do_pool(carga):
    # uma única conexão reaproveitada: a identidade da Diretoria não pode "sobrar" para o próximo
    eng = create_engine(url_bi(), pool_size=1, max_overflow=0)
    try:
        assert len(consultar_como(DIRETORIA, "SELECT * FROM gold.dim_filial", engine=eng)) == 3
        assert len(consultar_como(None, "SELECT * FROM gold.dim_filial", engine=eng)) == 0
        assert len(consultar_como(SUL, "SELECT * FROM gold.dim_filial", engine=eng)) == 1
    finally:
        eng.dispose()


def test_papel_de_consumo_nao_le_a_tabela_de_regras(bi):
    with pytest.raises(pd.errors.DatabaseError) as e:        # o pandas embrulha o erro do driver
        consultar_como(SUL, "SELECT * FROM gold.dim_seguranca_rls", engine=bi)
    assert isinstance(e.value.__cause__.orig, psycopg.errors.InsufficientPrivilege)


def test_papel_de_consumo_so_le(bi):
    for comando in ("DELETE FROM gold.fato_vendas", "UPDATE gold.dim_filial SET filial = 'X'",
                    "INSERT INTO gold.dim_canal VALUES (9, 'X', 0)", "TRUNCATE gold.fato_metas",
                    "DROP TABLE gold.fato_vendas", "DELETE FROM governanca.tb_auditoria_erros"):
        with pytest.raises(DBAPIError) as e:
            with bi.begin() as conn:
                conn.execute(text(comando))
        assert isinstance(e.value.orig, psycopg.errors.InsufficientPrivilege), comando


def test_papel_de_consumo_nao_tem_como_ignorar_o_rls(bi):
    with bi.connect() as conn:
        super_, bypass = conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    assert (super_, bypass) == (False, False)


def test_dono_das_tabelas_usado_no_etl_nao_passa_pelo_rls(etl):
    # é o desenho: o ETL carrega tudo; só o papel de consumo é filtrado
    assert etl.execute(text("SELECT count(DISTINCT id_filial) FROM gold.fato_vendas")).scalar() == 3


def test_meu_acesso_descreve_o_que_o_usuario_enxerga(bi):
    dir_ = consultar_como(DIRETORIA, "SELECT * FROM gold.fn_meu_acesso()", engine=bi)
    assert dir_.perfil.tolist() == ["Diretoria"] and dir_.filial.tolist() == ["Todas"]
    interino = consultar_como(INTERINO, "SELECT * FROM gold.fn_meu_acesso()", engine=bi)
    assert interino.filial.tolist() == ["Nordeste", "Sul"]
    assert len(consultar_como("intruso@outro.com", "SELECT * FROM gold.fn_meu_acesso()", engine=bi)) == 0


def test_totais_da_carga_sao_so_da_diretoria(bi, carga):
    # contagem de linhas por camada descreve a carga inteira, então não é exibida a quem vê uma filial
    sql = f"SELECT count(*) n FROM governanca.tb_linhas_por_tabela WHERE carga_id = {carga['carga_id']}"
    assert consultar_como(DIRETORIA, sql, engine=bi).n[0] > 0
    for email in (SUL, INTERINO, "intruso@outro.com", None):
        assert consultar_como(email, sql, engine=bi).n[0] == 0


def test_auditoria_de_erros_tambem_respeita_a_filial(bi, carga):
    cid = carga["carga_id"]
    sql = f"SELECT DISTINCT id_filial FROM governanca.tb_auditoria_erros WHERE carga_id = {cid}"
    assert set(consultar_como(SUL, sql, engine=bi).id_filial.dropna()) == {2}
    todas = consultar_como(DIRETORIA, sql.replace("DISTINCT id_filial", "DISTINCT id_filial, 1 AS x"), engine=bi)
    assert set(todas.id_filial.dropna()) == {1, 2, 3}
    # erros de cadastro, sem filial, são vistos só pela Diretoria
    sem_filial = f"SELECT count(*) n FROM governanca.tb_auditoria_erros WHERE id_filial IS NULL AND carga_id = {cid}"
    assert consultar_como(SUL, sem_filial, engine=bi).n[0] == 0
    assert consultar_como(DIRETORIA, sem_filial, engine=bi).n[0] >= 0
