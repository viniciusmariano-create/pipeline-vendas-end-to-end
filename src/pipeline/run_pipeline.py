"""Orquestrador do pipeline: Bronze -> Silver -> Gold, com controle de carga.

Uso:
    python -m src.pipeline.run_pipeline                # usa os arquivos de data/raw
    python -m src.pipeline.run_pipeline --gerar        # gera a base sintética antes
    python -m src.pipeline.run_pipeline --recriar      # apaga e recria o banco do zero
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from . import db
from .bronze import carregar_bronze
from .config import DIR_RAW, url_etl
from .gold import construir_gold
from .silver import transformar_silver


def _novo_carga_id() -> int:
    return int(datetime.now().strftime("%Y%m%d%H%M%S"))


def _registrar_linhas(conn: Connection, carga_id: int, camada: str, contagem: dict[str, int]) -> None:
    for tabela, linhas in contagem.items():
        conn.execute(
            text("INSERT INTO governanca.tb_linhas_por_tabela (carga_id, camada, tabela, linhas) "
                 "VALUES (:c, :camada, :t, :l)"),
            {"c": carga_id, "camada": camada, "t": tabela, "l": int(linhas)})


def recriar_banco() -> None:
    """Apaga o banco do projeto e cria de novo (usado para validar a execução do zero)."""
    nome = os.getenv("DB_NAME", "vendas_dw")
    admin = create_engine(url_etl().set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)'))
    admin.dispose()


def executar(gerar: bool = False, recriar: bool = False) -> dict:
    """Roda uma carga completa e devolve o resumo."""
    t0 = time.time()
    if gerar or not (DIR_RAW / "manifesto_geracao.json").exists():
        from .gerar_dados import gerar as gerar_base
        print("[0/4] gerando base sintética em data/raw ...")
        gerar_base()
    if recriar:
        recriar_banco()
    db.garantir_banco()
    db.garantir_papel_bi()

    eng = db.engine_etl()
    carga_id = _novo_carga_id()
    with eng.begin() as conn:
        db.executar_script(conn, "00_schemas.sql")
        conn.execute(text("INSERT INTO governanca.tb_controle_carga (carga_id) VALUES (:c)"), {"c": carga_id})

    resumo: dict = {"carga_id": carga_id}
    try:
        with eng.begin() as conn:
            print("[1/4] bronze ...")
            bronze = carregar_bronze(conn, carga_id)
            _registrar_linhas(conn, carga_id, "BRONZE", bronze)
            resumo["bronze"] = bronze

            print("[2/4] silver ...")
            silver = transformar_silver(conn, carga_id)
            _registrar_linhas(conn, carga_id, "SILVER", silver)
            resumo["silver"] = silver

            print("[3/4] gold ...")
            gold = construir_gold(conn)
            _registrar_linhas(conn, carga_id, "GOLD", gold)
            resumo["gold"] = gold

            resumo["quarentena"] = conn.execute(text(
                "SELECT count(*) FROM governanca.tb_auditoria_erros WHERE carga_id = :c AND acao = 'QUARENTENA'"),
                {"c": carga_id}).scalar()
    except Exception as exc:
        with eng.begin() as conn:
            conn.execute(text("UPDATE governanca.tb_controle_carga SET status = 'FALHA', finalizado_em = now(), "
                              "observacao = :o WHERE carga_id = :c"), {"o": str(exc)[:500], "c": carga_id})
        raise

    with eng.begin() as conn:
        conn.execute(text("UPDATE governanca.tb_controle_carga SET status = 'SUCESSO', finalizado_em = now() "
                          "WHERE carga_id = :c"), {"c": carga_id})
    resumo["segundos"] = round(time.time() - t0, 1)
    return resumo


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gerar", action="store_true", help="gera a base sintética antes de carregar")
    ap.add_argument("--recriar", action="store_true", help="apaga e recria o banco antes de carregar")
    a = ap.parse_args()
    r = executar(gerar=a.gerar, recriar=a.recriar)
    print("\nResumo da carga")
    for k, v in r.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
