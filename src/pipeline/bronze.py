"""Camada Bronze: lê cada arquivo no formato da origem e grava como texto, sem alterar o conteúdo.

O que muda em relação ao arquivo: só ganha colunas de controle (_arquivo_origem, _linha_origem,
_carga_id, _carregado_em), para sempre ser possível rastrear de onde cada linha veio.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy.engine import Connection

from .config import DIR_RAW, FORMATOS_FILIAL
from .db import executar_script, gravar_df

COLUNAS = {
    "erp_pedidos": ["num_pedido", "data_pedido", "cod_cliente", "cod_vendedor", "canal", "filial", "status",
                    "data_status"],
    "erp_itens_pedido": ["num_pedido", "num_item", "id_produto", "quantidade", "valor_unitario", "valor_desconto",
                         "valor_imposto", "valor_frete"],
    "erp_devolucoes": ["num_devolucao", "data_devolucao", "num_pedido_origem", "num_item_origem",
                       "quantidade_devolvida", "valor_devolvido", "motivo"],
    "clientes": ["cod_cliente", "cnpj", "razao_social", "segmento", "cidade", "uf", "filial"],
    "produtos": ["cod_produto", "descricao", "categoria", "subcategoria", "unidade", "situacao"],
    "custos_mensais": ["id_produto", "competencia", "custo_unitario"],
    "vendedores": ["cod_vendedor", "nome", "filial", "canal", "ativo"],
    "metas": ["aba", "competencia", "cod_vendedor", "meta_receita"],
}
RENOMEAR_EXCEL = {
    "Cód. Produto": "cod_produto", "Descrição": "descricao", "Categoria": "categoria",
    "Subcategoria": "subcategoria", "Unidade": "unidade", "Situação": "situacao",
    "Competência": "competencia", "Cód. Vendedor": "cod_vendedor", "Meta Receita (R$)": "meta_receita",
}


def _csv(caminho: Path, sep: str, encoding: str) -> pd.DataFrame:
    # dtype=str e sem conversão de nulos: o que está no arquivo é o que vai para o banco
    return pd.read_csv(caminho, sep=sep, encoding=encoding, dtype=str,
                       keep_default_na=False, na_filter=False)


def _com_controle(df: pd.DataFrame, arquivo: str, carga_id: int, agora: datetime) -> pd.DataFrame:
    df = df.copy()
    df["_arquivo_origem"] = arquivo
    df["_linha_origem"] = range(2, len(df) + 2)       # linha 1 é o cabeçalho
    df["_carga_id"] = carga_id
    df["_carregado_em"] = agora
    return df


def carregar_bronze(conn: Connection, carga_id: int) -> dict[str, int]:
    """Carrega todos os arquivos de data/raw. Devolve as linhas gravadas por tabela."""
    executar_script(conn, "10_bronze.sql")
    agora = datetime.now(timezone.utc)
    lotes: dict[str, list[pd.DataFrame]] = {t: [] for t in COLUNAS}

    for filial, f in FORMATOS_FILIAL.items():
        for entidade, tabela in (("pedidos", "erp_pedidos"), ("itens", "erp_itens_pedido"),
                                 ("devolucoes", "erp_devolucoes")):
            arq = DIR_RAW / f"erp_{filial.lower()}_{entidade}.csv"
            lotes[tabela].append(_com_controle(_csv(arq, f["sep"], f["encoding"]), arq.name, carga_id, agora))

    for tabela, arq in (("clientes", "clientes.csv"), ("custos_mensais", "custos_mensais.csv"),
                        ("vendedores", "vendedores.csv")):
        lotes[tabela].append(_com_controle(_csv(DIR_RAW / arq, ";", "latin-1"), arq, carga_id, agora))

    prod = pd.read_excel(DIR_RAW / "produtos.xlsx", dtype=str, keep_default_na=False).rename(columns=RENOMEAR_EXCEL)
    lotes["produtos"].append(_com_controle(prod, "produtos.xlsx", carga_id, agora))

    # metas: uma aba por filial; o título ocupa as duas primeiras linhas e o cabeçalho fica na 3ª
    for aba, df in pd.read_excel(DIR_RAW / "metas.xlsx", sheet_name=None, header=2,
                                 dtype=str, keep_default_na=False).items():
        df = df.rename(columns=RENOMEAR_EXCEL)
        df.insert(0, "aba", aba)
        lotes["metas"].append(_com_controle(df, f"metas.xlsx#{aba}", carga_id, agora))

    contagem = {}
    meta = ["_arquivo_origem", "_linha_origem", "_carga_id", "_carregado_em"]
    for tabela, partes in lotes.items():
        df = pd.concat(partes, ignore_index=True)[COLUNAS[tabela] + meta]
        contagem[tabela] = gravar_df(df, conn, "bronze", tabela)
    return contagem
