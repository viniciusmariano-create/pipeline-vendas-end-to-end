"""Camada Silver: limpa, padroniza e valida o Bronze.

Princípios:
  * Nada é descartado em silêncio. Cada linha que não entra na Silver deixa uma linha em
    governanca.tb_auditoria_erros, com o motivo, a ação e o registro original (arquivo e linha).
  * Registro crítico (sem produto, preço <= 0, sem pedido válido) vai para QUARENTENA: a carga
    segue, o erro fica visível e o número não contamina a Gold.
  * Correção automática (data imputada, custo preenchido) é permitida, mas sempre registrada.
  * Vale a conta: linhas do Bronze = linhas na Silver + quarentena + removidas (duplicatas).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from . import regras
from .config import DIR_REF, FORMATOS_FILIAL, PRIMEIRO_MES, ULTIMO_MES
from .db import executar_script, gravar_df

# metas.xlsx: cada aba foi preenchida por uma filial, com decimal próprio
DECIMAL_METAS = {"Sudeste": ".", "Sul": ".", "Nordeste": ","}
ID_FILIAL = {nome: f["id_filial"] for nome, f in FORMATOS_FILIAL.items()}


class Auditor:
    """Acumula as linhas de auditoria de uma carga e grava tudo de uma vez."""

    def __init__(self, carga_id: int):
        self.carga_id = carga_id
        self._partes: list[pd.DataFrame] = []

    def registrar(self, tabela: str, motivo: str, bruto: pd.DataFrame, chave: pd.Series, *,
                  severidade: str, acao: str, id_filial: pd.Series | None = None,
                  detalhe: pd.Series | str | None = None) -> None:
        if bruto.empty:
            return
        registros = json.loads(bruto.drop(columns=["_carregado_em"], errors="ignore")
                               .to_json(orient="records", date_format="iso", default_handler=str))
        self._partes.append(pd.DataFrame({
            "carga_id": self.carga_id, "camada": "SILVER", "tabela_origem": tabela,
            "chave_registro": chave.astype(str).to_numpy(),
            "id_filial": (id_filial.astype("Int16").to_numpy(dtype=object, na_value=None)
                          if id_filial is not None else None),
            "motivo": motivo, "severidade": severidade, "acao": acao,
            "detalhe": (detalhe.to_numpy() if isinstance(detalhe, pd.Series) else detalhe),
            "registro": registros,
        }))

    def gravar(self, conn: Connection) -> int:
        if not self._partes:
            return 0
        df = pd.concat(self._partes, ignore_index=True)
        return gravar_df(df, conn, "governanca", "tb_auditoria_erros", dtype={"registro": JSONB})


def _ler(conn: Connection, tabela: str, carga_id: int) -> pd.DataFrame:
    return pd.read_sql(
        text(f"SELECT * FROM bronze.{tabela} WHERE _carga_id = :c ORDER BY _arquivo_origem, _linha_origem"),
        conn, params={"c": carga_id})


def _filial_do_arquivo(arquivo: pd.Series) -> pd.Series:
    """'erp_sudeste_itens.csv' -> 'Sudeste'."""
    return arquivo.str.extract(r"erp_([a-z]+)_")[0].str.title()


def _por_filial(b: pd.DataFrame, filial: pd.Series, func) -> pd.Series:
    """Aplica `func(trecho, formato_da_filial)` a cada filial e devolve na ordem original."""
    partes = [func(b[filial == nome], f) for nome, f in FORMATOS_FILIAL.items() if (filial == nome).any()]
    return pd.concat(partes).reindex(b.index)


def _motivo(condicoes: list[tuple[pd.Series, str]]) -> pd.Series:
    """Primeiro motivo verdadeiro por linha (a ordem da lista é a precedência)."""
    idx = condicoes[0][0].index
    return pd.Series(np.select([c for c, _ in condicoes], [m for _, m in condicoes], default=""),
                     index=idx, dtype="object")


def _quarentenar(aud: Auditor, tabela: str, bruto: pd.DataFrame, motivos: pd.Series, chave: pd.Series,
                 id_filial: pd.Series | None) -> pd.Series:
    """Registra cada motivo na auditoria e devolve a máscara das linhas em quarentena."""
    bloqueado = motivos != ""
    for motivo in motivos[bloqueado].unique():
        m = motivos == motivo
        aud.registrar(tabela, motivo, bruto[m], chave[m], severidade="CRITICO", acao="QUARENTENA",
                      id_filial=None if id_filial is None else id_filial[m])
    return bloqueado


def transformar_silver(conn: Connection, carga_id: int) -> dict[str, int]:
    """Lê a carga do Bronze, grava a Silver e a auditoria. Devolve as linhas por tabela da Silver."""
    executar_script(conn, "20_silver.sql")
    aud = Auditor(carga_id)
    saida: dict[str, int] = {}

    # --- referências ------------------------------------------------------------------------
    ref = {n: pd.read_csv(DIR_REF / f"{n}.csv", sep=";", encoding="utf-8")
           for n in ("filiais", "canais", "aliquotas", "cidades")}
    for nome, df in ref.items():
        gravar_df(df, conn, "silver", f"ref_{nome}")
    dic_filial = regras.dicionario_filiais(ref["filiais"])
    dic_cat = regras.dicionario_categorias(ref["aliquotas"].categoria.tolist())
    dic_cidade = regras.dicionario_cidades(ref["cidades"])

    # --- produtos ---------------------------------------------------------------------------
    b = _ler(conn, "produtos", carga_id)
    cat = regras.mapear(b.categoria, dic_cat)
    motivos = _motivo([(cat.isna(), "categoria_nao_reconhecida"), (b.cod_produto.str.strip() == "", "id_produto_nulo")])
    bloq = _quarentenar(aud, "produtos", b, motivos, b.cod_produto, None)
    prod = pd.DataFrame(dict(
        id_produto=b.cod_produto.str.strip(), descricao=b.descricao.str.strip(), categoria=cat,
        subcategoria=b.subcategoria.str.strip(), unidade=b.unidade.str.strip().str.upper()))[~bloq]
    saida["produtos"] = gravar_df(prod.drop_duplicates("id_produto"), conn, "silver", "produtos")
    ids_produto = set(prod.id_produto)

    # --- clientes ---------------------------------------------------------------------------
    b = _ler(conn, "clientes", carga_id)
    filial_nome = regras.mapear(b.filial, dic_filial)
    seg = regras.mapear(b.segmento, regras.SEGMENTOS)
    cidade_uf = b.cidade.map(lambda v: regras.normalizar_cidade(v, dic_cidade))
    cidade = cidade_uf.map(lambda t: t[0])
    cnpj = b.cnpj.map(regras.limpar_cnpj)
    motivos = _motivo([(filial_nome.isna(), "filial_nao_reconhecida"), (seg.isna(), "segmento_nao_reconhecido")])
    bloq = _quarentenar(aud, "clientes", b, motivos, b.cod_cliente, None)
    sem_cidade = cidade.isna() & ~bloq
    aud.registrar("clientes", "cidade_nao_reconhecida", b[sem_cidade], b.cod_cliente[sem_cidade],
                  severidade="AVISO", acao="CORRIGIDO", detalhe="mantida a grafia informada, sem normalizar")
    sem_cnpj = cnpj.isna() & ~bloq
    aud.registrar("clientes", "cnpj_invalido", b[sem_cnpj], b.cod_cliente[sem_cnpj],
                  severidade="AVISO", acao="CORRIGIDO", detalhe="CNPJ gravado como nulo")
    cli = pd.DataFrame(dict(
        id_cliente=b.cod_cliente.str.strip(), cnpj=cnpj, cnpj_formatado=cnpj.map(regras.formatar_cnpj),
        razao_social=b.razao_social.str.replace(r"\s+", " ", regex=True).str.strip().str.title(),
        segmento=seg,
        cidade=cidade.where(cidade.notna(), b.cidade.str.strip().str.title()),
        uf=cidade_uf.map(lambda t: t[1]).where(cidade.notna(), b.uf.str.strip().str.upper()),
        id_filial=filial_nome.map(ID_FILIAL)))[~bloq]
    saida["clientes"] = gravar_df(cli, conn, "silver", "clientes")
    ids_cliente = set(cli.id_cliente)

    # --- vendedores -------------------------------------------------------------------------
    b = _ler(conn, "vendedores", carga_id)
    filial_nome = regras.mapear(b.filial, dic_filial)
    canal = regras.mapear(b.canal, regras.CANAIS)
    motivos = _motivo([(filial_nome.isna(), "filial_nao_reconhecida"), (canal.isna(), "canal_nao_reconhecido")])
    bloq = _quarentenar(aud, "vendedores", b, motivos, b.cod_vendedor, None)
    vend = pd.DataFrame(dict(
        id_vendedor=b.cod_vendedor.str.strip(), nome=b.nome.str.strip().str.title(),
        id_filial=filial_nome.map(ID_FILIAL), canal=canal,
        ativo=b.ativo.str.strip().str.upper() == "S"))[~bloq]
    saida["vendedores"] = gravar_df(vend, conn, "silver", "vendedores")
    filial_do_vendedor = vend.set_index("id_vendedor").id_filial

    # --- custos mensais: grade produto x mês, preenchendo as competências ausentes ----------
    b = _ler(conn, "custos_mensais", carga_id)
    comp = regras.parse_competencia(b.competencia)
    custo = regras.parse_numero(b.custo_unitario, ",")
    motivos = _motivo([(comp.isna(), "competencia_invalida"), (custo.isna() | (custo <= 0), "custo_invalido"),
                       (~b.id_produto.str.strip().isin(ids_produto), "produto_inexistente")])
    bloq = _quarentenar(aud, "custos_mensais", b, motivos, b.id_produto + "|" + b.competencia, None)
    c = pd.DataFrame(dict(id_produto=b.id_produto.str.strip(), competencia=comp, custo=custo))[~bloq]
    c = c.drop_duplicates(["id_produto", "competencia"], keep="last")
    meses = pd.period_range(PRIMEIRO_MES, ULTIMO_MES, freq="M").to_timestamp()
    grade = c.pivot(index="id_produto", columns="competencia", values="custo").reindex(
        index=sorted(ids_produto), columns=meses)
    faltou = grade.isna()
    grade = grade.ffill(axis=1).bfill(axis=1)
    longo = grade.stack().rename("custo_unitario").reset_index()
    longo.columns = ["id_produto", "competencia", "custo_unitario"]
    longo["preenchido"] = faltou.stack().to_numpy()
    preenchidos = longo[longo.preenchido]
    aud.registrar("custos_mensais", "competencia_ausente_preenchida",
                  preenchidos[["id_produto", "competencia"]].assign(competencia=lambda d: d.competencia.dt.strftime("%Y-%m")),
                  preenchidos.id_produto + "|" + preenchidos.competencia.dt.strftime("%Y-%m"),
                  severidade="AVISO", acao="CORRIGIDO", detalhe="usado o último custo conhecido do produto")
    longo["competencia"] = longo.competencia.dt.date
    saida["custos_mensais"] = gravar_df(longo, conn, "silver", "custos_mensais")

    # --- pedidos ----------------------------------------------------------------------------
    b = _ler(conn, "erp_pedidos", carga_id)
    fil_arq = _filial_do_arquivo(b._arquivo_origem)
    data_ped = _por_filial(b, fil_arq, lambda t, f: regras.parse_data(t.data_pedido, f["fmt_data"]))
    data_sta = _por_filial(b, fil_arq, lambda t, f: regras.parse_data(t.data_status, f["fmt_datahora"]))
    status = regras.mapear(b.status, regras.STATUS)
    primeiro_status = data_sta.groupby(b.num_pedido).transform("min")

    # pedido exportado mais de uma vez (histórico de status): vale o status mais recente
    ordem = pd.DataFrame(dict(n=b.num_pedido, d=data_sta, l=b._linha_origem)).sort_values(["n", "d", "l"], na_position="first")
    antigo = pd.Series(False, index=b.index)
    antigo[ordem.index[ordem.duplicated("n", keep="last")]] = True
    aud.registrar("erp_pedidos", "pedido_status_anterior_substituido", b[antigo], b.num_pedido[antigo],
                  severidade="AVISO", acao="REMOVIDO", id_filial=fil_arq[antigo].map(ID_FILIAL),
                  detalhe=("status " + b.status[antigo].str.strip() + " substituído por um mais recente"))

    k = ~antigo
    b, fil_arq, data_ped, data_sta, status, primeiro_status = (x[k] for x in (b, fil_arq, data_ped, data_sta, status, primeiro_status))
    id_fil = fil_arq.map(ID_FILIAL)
    canal = regras.mapear(b.canal, regras.CANAIS)
    imputada = data_ped.isna() & primeiro_status.notna()
    aud.registrar("erp_pedidos", "data_pedido_invalida_imputada", b[imputada], b.num_pedido[imputada],
                  severidade="AVISO", acao="CORRIGIDO", id_filial=id_fil[imputada],
                  detalhe="data do pedido substituída pela data do primeiro status registrado")
    data_final = data_ped.fillna(primeiro_status.dt.normalize())
    motivos = _motivo([
        (data_final.isna(), "data_pedido_invalida_sem_alternativa"),
        (canal.isna(), "canal_nao_reconhecido"), (status.isna(), "status_nao_reconhecido"),
        (~b.cod_cliente.str.strip().isin(ids_cliente), "cliente_inexistente"),
        (~b.cod_vendedor.str.strip().isin(filial_do_vendedor.index), "vendedor_inexistente")])
    bloq = _quarentenar(aud, "erp_pedidos", b, motivos, b.num_pedido, id_fil)
    ped = pd.DataFrame(dict(
        num_pedido=b.num_pedido.str.strip(), data_pedido=data_final.dt.date, data_pedido_imputada=imputada,
        id_cliente=b.cod_cliente.str.strip(), id_vendedor=b.cod_vendedor.str.strip(), id_filial=id_fil,
        canal=canal, status=status, data_status=data_sta))[~bloq]
    saida["pedidos"] = gravar_df(ped, conn, "silver", "pedidos")
    pedidos_ok = set(ped.num_pedido)

    # --- itens de pedido --------------------------------------------------------------------
    b = _ler(conn, "erp_itens_pedido", carga_id)
    fil_arq = _filial_do_arquivo(b._arquivo_origem)
    id_fil = fil_arq.map(ID_FILIAL)
    chave_item = b.num_pedido.str.strip() + "#" + b.num_item.str.strip()
    chave_vazia = (b.num_pedido.str.strip() == "") | (b.num_item.str.strip() == "")
    # chave em branco não é duplicata: segue para a validação e cai na quarentena
    dup = b.assign(_k=chave_item).duplicated("_k", keep="first") & ~chave_vazia
    aud.registrar("erp_itens_pedido", "item_duplicado", b[dup], chave_item[dup], severidade="AVISO",
                  acao="REMOVIDO", id_filial=id_fil[dup], detalhe="linha idêntica já presente na carga")
    k = ~dup
    b, fil_arq, id_fil, chave_item = b[k], fil_arq[k], id_fil[k], chave_item[k]

    num_item = pd.to_numeric(b.num_item.str.strip(), errors="coerce")
    qtd = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.quantidade, f["decimal"]))
    unit = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.valor_unitario, f["decimal"]))
    desc = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.valor_desconto, f["decimal"]))
    imp = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.valor_imposto, f["decimal"]))
    frete = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.valor_frete, f["decimal"]))
    id_prod = b.id_produto.str.strip()
    motivos = _motivo([
        (num_item.isna(), "num_item_invalido"),
        (~b.num_pedido.str.strip().isin(pedidos_ok), "pedido_invalido_ou_ausente"),
        (id_prod == "", "id_produto_nulo"),
        (~id_prod.isin(ids_produto), "produto_inexistente"),
        (unit.isna(), "valor_unitario_nulo"),
        (unit <= 0, "valor_unitario_nao_positivo"),
        (qtd.isna() | (qtd <= 0), "quantidade_invalida"),
        (desc.isna() | frete.isna(), "valor_desconto_ou_frete_invalido")])
    bloq = _quarentenar(aud, "erp_itens_pedido", b, motivos, chave_item, id_fil)
    itens = pd.DataFrame(dict(
        num_pedido=b.num_pedido.str.strip(), num_item=num_item, id_produto=id_prod, quantidade=qtd,
        valor_unitario=unit, valor_desconto=desc, valor_imposto_origem=imp, valor_frete=frete,
        id_filial=id_fil))[~bloq]
    itens["num_item"] = itens.num_item.astype(int)
    saida["itens_pedido"] = gravar_df(itens, conn, "silver", "itens_pedido")

    # --- devoluções -------------------------------------------------------------------------
    b = _ler(conn, "erp_devolucoes", carga_id)
    fil_arq = _filial_do_arquivo(b._arquivo_origem)
    id_fil = fil_arq.map(ID_FILIAL)
    sem_chave = b.num_devolucao.str.strip() == ""
    dup = b.duplicated("num_devolucao", keep="first") & ~sem_chave
    aud.registrar("erp_devolucoes", "devolucao_duplicada", b[dup], b.num_devolucao[dup], severidade="AVISO",
                  acao="REMOVIDO", id_filial=id_fil[dup])
    k = ~dup
    b, fil_arq, id_fil = b[k], fil_arq[k], id_fil[k]
    data_dev = _por_filial(b, fil_arq, lambda t, f: regras.parse_data(t.data_devolucao, f["fmt_data"]))
    qtd = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.quantidade_devolvida, f["decimal"]))
    val = _por_filial(b, fil_arq, lambda t, f: regras.parse_numero(t.valor_devolvido, f["decimal"]))
    item_dev = pd.to_numeric(b.num_item_origem.str.strip(), errors="coerce")
    vendido = itens.set_index(["num_pedido", "num_item"]).quantidade
    chave = pd.MultiIndex.from_arrays([b.num_pedido_origem.str.strip(), item_dev.fillna(-1).astype(int)])
    qtd_vendida = pd.Series(vendido.reindex(chave).to_numpy(), index=b.index)
    motivos = _motivo([
        (b.num_devolucao.str.strip() == "", "num_devolucao_nulo"),
        (data_dev.isna(), "data_devolucao_invalida"),
        (qtd_vendida.isna(), "item_origem_inexistente"),
        (qtd.isna() | (qtd <= 0), "quantidade_devolvida_invalida"),
        (qtd > qtd_vendida, "quantidade_devolvida_maior_que_vendida")])
    bloq = _quarentenar(aud, "erp_devolucoes", b, motivos, b.num_devolucao, id_fil)
    devs = pd.DataFrame(dict(
        num_devolucao=b.num_devolucao.str.strip(), data_devolucao=data_dev.dt.date,
        num_pedido_origem=b.num_pedido_origem.str.strip(), num_item_origem=item_dev, quantidade_devolvida=qtd,
        valor_devolvido_origem=val, motivo=b.motivo.str.strip(), id_filial=id_fil))[~bloq]
    devs["num_item_origem"] = devs.num_item_origem.astype(int)
    saida["devolucoes"] = gravar_df(devs, conn, "silver", "devolucoes")

    # --- metas ------------------------------------------------------------------------------
    b = _ler(conn, "metas", carga_id)
    comp = regras.parse_competencia(b.competencia)
    meta = pd.concat([regras.parse_numero(b.meta_receita[b.aba == a], dec) for a, dec in DECIMAL_METAS.items()]).reindex(b.index)
    vid = b.cod_vendedor.str.strip()
    dup = pd.DataFrame(dict(c=comp, v=vid)).duplicated(keep="last")
    aud.registrar("metas", "meta_duplicada", b[dup], vid[dup] + "|" + b.competencia[dup], severidade="AVISO",
                  acao="REMOVIDO", detalhe="mantida a última linha da competência")
    b, comp, meta, vid = b[~dup], comp[~dup], meta[~dup], vid[~dup]
    motivos = _motivo([(comp.isna(), "competencia_invalida"), (meta.isna() | (meta < 0), "meta_invalida"),
                       (~vid.isin(filial_do_vendedor.index), "vendedor_inexistente")])
    bloq = _quarentenar(aud, "metas", b, motivos, vid + "|" + b.competencia, None)
    metas = pd.DataFrame(dict(competencia=comp.dt.date, id_vendedor=vid,
                              id_filial=vid.map(filial_do_vendedor), meta_receita=meta))[~bloq]
    saida["metas"] = gravar_df(metas, conn, "silver", "metas")

    aud.gravar(conn)
    return saida
