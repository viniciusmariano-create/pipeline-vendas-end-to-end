"""Fixtures: roda o pipeline inteiro, do zero, num banco de teste separado do banco de trabalho."""
from __future__ import annotations

import json
import os

import pytest

# Precisa vir antes de qualquer import de src.pipeline: o config lê o ambiente na hora de conectar.
os.environ["DB_NAME"] = "vendas_dw_teste"

from src.pipeline.config import DIR_RAW  # noqa: E402
from src.pipeline.db import engine_etl  # noqa: E402


@pytest.fixture(scope="session")
def carga():
    """Gera a base, recria o banco de teste e executa Bronze -> Silver -> Gold."""
    from src.pipeline.run_pipeline import executar, recriar_banco
    assert os.environ["DB_NAME"].endswith("_teste"), "os testes só podem recriar o banco de teste"
    resumo = executar(gerar=True, recriar=True)
    yield resumo
    recriar_banco()   # derruba o banco de teste ao final


@pytest.fixture(scope="session")
def manifesto() -> dict:
    """Contagem exata da sujeira que o gerador injetou (gabarito)."""
    return json.loads((DIR_RAW / "manifesto_geracao.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def etl(carga):
    """Conexão de leitura do dono. AUTOCOMMIT: nunca fica com transação aberta segurando locks,
    o que travaria o DROP SCHEMA da reexecução do pipeline."""
    eng = engine_etl()
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        yield conn
    eng.dispose()
