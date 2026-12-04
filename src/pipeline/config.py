"""Configuração central: caminhos, conexões e o formato de exportação de cada filial."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DIR_RAW = RAIZ / "data" / "raw"
DIR_REF = RAIZ / "data" / "referencia"
DIR_SQL = RAIZ / "sql"

SEED = int(os.getenv("SEED", "42"))

# Janela de 24 meses da base sintética
PRIMEIRO_MES = "2024-12"
ULTIMO_MES = "2026-11"

# Cada filial exporta o ERP do seu jeito: separador, encoding, formato de data e decimal.
# O Bronze lê cada arquivo com o formato de origem; o Silver padroniza.
FORMATOS_FILIAL: dict[str, dict] = {
    "Sudeste": dict(
        id_filial=1, sigla="SE", sep=";", encoding="latin-1", decimal=",",
        fmt_data="%d/%m/%Y", fmt_datahora="%d/%m/%Y %H:%M:%S", data_zero="00/00/0000",
    ),
    "Sul": dict(
        id_filial=2, sigla="SU", sep=",", encoding="utf-8", decimal=".",
        fmt_data="%Y-%m-%d", fmt_datahora="%Y-%m-%dT%H:%M:%S", data_zero="0000-00-00",
    ),
    "Nordeste": dict(
        id_filial=3, sigla="NE", sep="|", encoding="latin-1", decimal=",",
        fmt_data="%d-%m-%Y", fmt_datahora="%d-%m-%Y %H:%M", data_zero="00-00-0000",
    ),
}
SIGLA_PARA_FILIAL = {v["sigla"]: nome for nome, v in FORMATOS_FILIAL.items()}


def _url(usuario: str, senha: str) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=usuario,
        password=senha,
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "vendas_dw"),
    )


def url_etl() -> URL:
    """Conexão do dono dos schemas (ETL). Ignora RLS."""
    return _url(os.environ["DB_USER"], os.environ["DB_PASSWORD"])


def url_bi() -> URL:
    """Conexão da camada de consumo (dashboard). Sem privilégio de dono, sujeita ao RLS."""
    return _url(os.environ["BI_USER"], os.environ["BI_PASSWORD"])
