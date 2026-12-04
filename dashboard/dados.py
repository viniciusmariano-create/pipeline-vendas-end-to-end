"""Consultas do dashboard.

Toda consulta usa o papel de leitura (sem privilégio de dono) com a identidade do usuário na
transação, então o RLS do banco decide o que cada pessoa enxerga. O e-mail e o id da carga fazem
parte da chave de cache: o resultado de um usuário nunca é servido a outro, e uma nova carga do
pipeline invalida o cache sozinha.
"""
from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.pipeline.acesso import consultar_como  # noqa: E402
from src.pipeline.db import engine_bi  # noqa: E402


@st.cache_resource
def _engine():
    return engine_bi()


def _q(email: str, sql: str, params: dict | None = None) -> pd.DataFrame:
    df = consultar_como(email, sql, params, engine=_engine())
    for c in df.columns:     # numeric do PostgreSQL chega como Decimal: converter para float evita erro nas contas
        if df[c].dtype == object and df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = pd.to_numeric(df[c].astype(float), errors="coerce")
    return df


def _filial(id_filial: int | None) -> tuple[str, dict]:
    return (" AND id_filial = :f", {"f": id_filial}) if id_filial else ("", {})


# --- contexto ---------------------------------------------------------------------------------
@st.cache_data(ttl=30, show_spinner=False)
def ultima_carga(email: str) -> dict | None:
    df = _q(email, """SELECT carga_id, iniciado_em, finalizado_em, status
                      FROM governanca.tb_controle_carga WHERE status = 'SUCESSO'
                      ORDER BY carga_id DESC LIMIT 1""")
    return None if df.empty else df.iloc[0].to_dict()


@st.cache_data(ttl="1h", show_spinner=False)
def filiais_visiveis(email: str, carga: int) -> pd.DataFrame:
    return _q(email, "SELECT id_filial, filial FROM gold.dim_filial ORDER BY id_filial")


@st.cache_data(ttl="1h", show_spinner=False)
def janela_de_dados(email: str, carga: int) -> tuple[date | None, date | None]:
    df = _q(email, "SELECT min(id_data) AS primeiro, max(id_data) AS ultimo FROM gold.fato_vendas")
    return df.primeiro[0], df.ultimo[0]


@st.cache_data(ttl="1h", show_spinner=False)
def meu_acesso(email: str, carga: int) -> pd.DataFrame:
    return _q(email, "SELECT email_usuario, perfil, filial FROM gold.fn_meu_acesso()")


# --- visão executiva --------------------------------------------------------------------------
@st.cache_data(ttl="1h", show_spinner=False)
def resumo(email: str, carga: int, ini: date, fim: date, id_filial: int | None) -> dict:
    filtro, p = _filial(id_filial)
    v = _q(email, f"""SELECT coalesce(sum(receita_bruta), 0) AS receita_bruta, coalesce(sum(receita_liquida), 0) AS receita_liquida,
                             coalesce(sum(cmv), 0) AS cmv, coalesce(sum(margem_contribuicao), 0) AS margem
                      FROM gold.fato_vendas WHERE id_data BETWEEN :ini AND :fim{filtro}""",
           {"ini": ini, "fim": fim, **p}).iloc[0]
    meta = _q(email, f"SELECT coalesce(sum(meta_receita), 0) AS meta FROM gold.fato_metas "
                     f"WHERE id_data BETWEEN :ini AND :fim{filtro}", {"ini": ini, "fim": fim, **p}).meta[0]
    liq, margem = float(v.receita_liquida), float(v.margem)
    return dict(receita_bruta=float(v.receita_bruta), receita_liquida=liq, margem=margem, meta=float(meta),
                margem_pct=margem / liq if liq else None, atingimento=liq / float(meta) if meta else None)


@st.cache_data(ttl="1h", show_spinner=False)
def mensal(email: str, carga: int, ini: date, fim: date, id_filial: int | None) -> pd.DataFrame:
    filtro, p = _filial(id_filial)
    df = _q(email, f"""SELECT mes, sum(receita_bruta) AS receita_bruta, sum(receita_liquida) AS receita_liquida,
                              sum(margem_contribuicao) AS margem, sum(meta_receita) AS meta_receita
                       FROM gold.vw_resumo_mensal WHERE mes BETWEEN :ini AND :fim{filtro}
                       GROUP BY mes ORDER BY mes""", {"ini": ini, "fim": fim, **p})
    df["margem_pct"] = df.margem / df.receita_liquida
    df["atingimento"] = df.receita_liquida / df.meta_receita.where(df.meta_receita > 0)
    return df


@st.cache_data(ttl="1h", show_spinner=False)
def por_filial(email: str, carga: int, ini: date, fim: date) -> pd.DataFrame:
    return _q(email, """WITH v AS (SELECT id_filial, sum(receita_liquida) AS liq, sum(margem_contribuicao) AS margem
                                   FROM gold.fato_vendas WHERE id_data BETWEEN :ini AND :fim GROUP BY id_filial),
                             m AS (SELECT id_filial, sum(meta_receita) AS meta
                                   FROM gold.fato_metas WHERE id_data BETWEEN :ini AND :fim GROUP BY id_filial)
                        SELECT f.filial, v.liq AS receita_liquida, m.meta AS meta_receita,
                               v.liq / NULLIF(m.meta, 0) AS atingimento, v.margem / NULLIF(v.liq, 0) AS margem_pct
                        FROM v JOIN m USING (id_filial) JOIN gold.dim_filial f USING (id_filial)
                        ORDER BY f.filial""", {"ini": ini, "fim": fim})


@st.cache_data(ttl="1h", show_spinner=False)
def por_canal(email: str, carga: int, ini: date, fim: date, id_filial: int | None) -> pd.DataFrame:
    filtro, p = _filial(id_filial)
    return _q(email, f"""SELECT c.canal, sum(v.receita_liquida) AS receita_liquida,
                                sum(v.margem_contribuicao) / NULLIF(sum(v.receita_liquida), 0) AS margem_pct
                         FROM gold.fato_vendas v JOIN gold.dim_canal c USING (id_canal)
                         WHERE v.id_data BETWEEN :ini AND :fim{filtro.replace('id_filial', 'v.id_filial')}
                         GROUP BY c.canal ORDER BY 2 DESC""", {"ini": ini, "fim": fim, **p})


# --- rentabilidade e curva ABC ----------------------------------------------------------------
@st.cache_data(ttl="1h", show_spinner=False)
def produtos(email: str, carga: int, ini: date, fim: date, id_filial: int | None, categoria: str | None) -> pd.DataFrame:
    df = _q(email, """SELECT * FROM gold.fn_rentabilidade_produto(
                          :ini, :fim, CAST(:f AS smallint), CAST(:cat AS text))""",
            {"ini": ini, "fim": fim, "f": id_filial, "cat": categoria})
    for c in ("volume", "receita_liquida", "margem", "margem_pct", "perc_margem", "perc_acumulado"):
        df[c] = pd.to_numeric(df[c])
    return df


@st.cache_data(ttl="1h", show_spinner=False)
def categorias(email: str, carga: int) -> list[str]:
    return _q(email, "SELECT DISTINCT categoria FROM gold.dim_produto ORDER BY 1").categoria.tolist()


# --- governança -------------------------------------------------------------------------------
@st.cache_data(ttl="5m", show_spinner=False)
def linhas_por_camada(email: str, carga: int) -> pd.DataFrame:
    return _q(email, "SELECT camada, tabela, linhas FROM governanca.tb_linhas_por_tabela WHERE carga_id = :c", {"c": carga})


@st.cache_data(ttl="5m", show_spinner=False)
def auditoria(email: str, carga: int) -> pd.DataFrame:
    return _q(email, """SELECT tabela_origem, motivo, acao, severidade, count(*) AS registros
                        FROM governanca.tb_auditoria_erros WHERE carga_id = :c
                        GROUP BY 1, 2, 3, 4 ORDER BY registros DESC""", {"c": carga})


@st.cache_data(ttl="5m", show_spinner=False)
def linhas_visiveis(email: str, carga: int) -> int:
    return int(_q(email, "SELECT count(*) AS n FROM gold.fato_vendas").n[0])


@st.cache_data(ttl="5m", show_spinner=False)
def reconciliacao(email: str, carga: int) -> pd.DataFrame:
    df = _q(email, """SELECT filial, margem_pct_declarada, margem_pct_padrao, imposto_declarado, imposto_padrao
                      FROM gold.vw_reconciliacao_margem ORDER BY filial""")
    for c in df.columns[1:]:
        df[c] = pd.to_numeric(df[c])
    return df
