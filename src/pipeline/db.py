"""Acesso ao PostgreSQL: engines, criação do banco/papéis e execução de scripts SQL."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import DIR_SQL, url_bi, url_etl


def engine_etl() -> Engine:
    return create_engine(url_etl(), pool_pre_ping=True)


def engine_bi() -> Engine:
    return create_engine(url_bi(), pool_pre_ping=True)


def garantir_banco() -> None:
    """Cria o database do projeto se ainda não existir (conecta no banco 'postgres')."""
    nome = os.getenv("DB_NAME", "vendas_dw")
    admin = create_engine(url_etl().set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        existe = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": nome}
        ).scalar()
        if not existe:
            conn.execute(text(f'CREATE DATABASE "{nome}"'))
    admin.dispose()


def garantir_papel_bi() -> None:
    """Cria o papel de consumo (sem privilégio de dono) ou atualiza a senha dele."""
    usuario = os.environ["BI_USER"]
    senha = os.environ["BI_PASSWORD"].replace("'", "''")
    eng = engine_etl()
    with eng.begin() as conn:
        existe = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": usuario}
        ).scalar()
        verbo = "ALTER" if existe else "CREATE"
        conn.exec_driver_sql(
            f"{verbo} ROLE {usuario} LOGIN PASSWORD '{senha}' "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
        )
    eng.dispose()


def executar_script(conn: Connection, nome_arquivo: str, variaveis: dict[str, str] | None = None) -> None:
    """Executa um arquivo de sql/ inteiro (vários comandos) dentro da transação atual.

    `variaveis` substitui tokens {{NOME}} por identificadores (validados, nunca valores livres).
    """
    caminho: Path = DIR_SQL / nome_arquivo
    sql = caminho.read_text(encoding="utf-8")
    for chave, valor in (variaveis or {}).items():
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", valor):
            raise ValueError(f"identificador inválido para {{{{{chave}}}}}: {valor!r}")
        sql = sql.replace("{{" + chave + "}}", valor)
    # o psycopg trata '%' como placeholder; nos scripts ele é sempre literal (comentários, LIKE)
    conn.exec_driver_sql(sql.replace("%", "%%"))


def gravar_df(df: pd.DataFrame, conn: Connection, schema: str, tabela: str, **kw) -> int:
    """Grava um DataFrame numa tabela já criada (append) e devolve a quantidade de linhas."""
    if df.empty:
        return 0
    df.to_sql(tabela, conn, schema=schema, if_exists="append", index=False,
              chunksize=10_000, **kw)
    return len(df)
