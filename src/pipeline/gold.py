"""Camada Gold: esquema estrela construído em SQL a partir da Silver."""
from __future__ import annotations

import os

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .config import DIR_REF
from .db import executar_script, gravar_df

TABELAS_GOLD = ["dim_calendario", "dim_filial", "dim_canal", "dim_produto", "dim_cliente", "dim_vendedor",
                "dim_seguranca_rls", "fato_vendas", "fato_metas"]


def construir_gold(conn: Connection) -> dict[str, int]:
    """Recria a Gold e devolve as linhas por tabela."""
    executar_script(conn, "30_gold.sql")

    # regras de acesso (seed versionado); Diretoria não tem filial específica
    regras = pd.read_csv(DIR_REF / "seguranca_rls.csv", sep=";")
    regras["id_filial"] = regras["id_filial"].astype("Int16")
    gravar_df(regras, conn, "gold", "dim_seguranca_rls")

    executar_script(conn, "40_metricas.sql")
    executar_script(conn, "50_rls.sql", {"BI_USER": os.environ["BI_USER"]})
    return {t: conn.execute(text(f"SELECT count(*) FROM gold.{t}")).scalar() for t in TABELAS_GOLD}
