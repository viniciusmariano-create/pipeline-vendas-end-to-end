"""Gera a base sintética de uma distribuidora B2B fictícia, com sujeira proposital.

Uso:
    python -m src.pipeline.gerar_dados [--itens 48500] [--seed 42]

Saída em data/raw/: arquivos que imitam exportações de ERP (um conjunto por filial, cada um
com separador, encoding, formato de data e decimal próprios), cadastros e planilhas de metas.
Também grava `manifesto_geracao.json` com a contagem exata da sujeira injetada, usada pelos
testes como gabarito do que o pipeline precisa detectar.

Todos os dados são fictícios. CNPJs e e-mails são sintéticos.
"""
from __future__ import annotations

import argparse
import json
import shutil
import unicodedata

import numpy as np
import pandas as pd

from .config import (DIR_RAW, DIR_REF, FORMATOS_FILIAL, PRIMEIRO_MES, SEED,
                     ULTIMO_MES)

MESES = pd.period_range(PRIMEIRO_MES, ULTIMO_MES, freq="M")
N_MESES = len(MESES)
FIM = MESES[-1].end_time.normalize()  # último dia da janela

# --- parâmetros do cenário -----------------------------------------------------------------
PESO_FILIAL = {1: 0.50, 2: 0.28, 3: 0.22}
PCT_FRETE = {1: 0.020, 2: 0.026, 3: 0.038}      # frete sobre a receita bruta, por filial
FATOR_META = {1: 0.98, 2: 0.93, 3: 1.10}        # >1 = meta mais ambiciosa (Nordeste fica abaixo)
PESO_CANAL = {"Representante": 0.55, "Televendas": 0.27, "E-commerce B2B": 0.18}
SAZONALIDADE = [0.92, 0.90, 1.00, 1.00, 1.03, 1.00, 1.00, 1.04, 1.04, 1.08, 1.15, 1.10]
CRESCIMENTO_MENSAL = 1.012

# taxas de sujeira (percentual sobre as linhas de item)
PCT_DUPLICADAS = 0.02
PCT_PRECO_RUIM = 0.01          # metade negativo, metade nulo
PCT_SEM_PRODUTO = 0.004
PCT_PEDIDO_DATA_INVALIDA = 0.006
PCT_PEDIDO_HISTORICO = 0.09    # pedidos exportados duas vezes (histórico de status)
PCT_DEVOLUCAO = 0.032
PCT_DEVOLUCAO_ORFA = 0.003

CATALOGO = {
    ("Ferramentas", "Manuais"): ["Alicate universal", "Chave de fenda", "Martelo de unha", "Serra manual",
                                  "Trena de aço", "Chave inglesa", "Formão"],
    ("Ferramentas", "Elétricas"): ["Furadeira de impacto", "Esmerilhadeira angular", "Parafusadeira",
                                    "Serra circular", "Lixadeira orbital", "Plaina elétrica", "Serra tico-tico"],
    ("Ferramentas", "Medição"): ["Paquímetro", "Nível a laser", "Multímetro", "Micrômetro",
                                  "Esquadro de aço", "Termômetro infravermelho", "Nível de bolha"],
    ("Elétrica", "Cabos e Fios"): ["Cabo flexível 2,5mm", "Cabo flexível 4mm", "Cabo flexível 6mm",
                                    "Fio rígido 1,5mm", "Cabo PP 3x2,5mm", "Cordão paralelo", "Cabo de rede Cat6"],
    ("Elétrica", "Disjuntores"): ["Disjuntor monopolar 20A", "Disjuntor bipolar 40A", "Disjuntor tripolar 63A",
                                   "Disjuntor DR 25A", "Quadro de distribuição", "DPS 275V", "Contator 25A"],
    ("Elétrica", "Iluminação"): ["Lâmpada LED 9W", "Lâmpada LED 15W", "Refletor LED 50W", "Painel LED 18W",
                                  "Luminária de emergência", "Fita LED 5m", "Plafon LED 24W"],
    ("Hidráulica", "Tubos e Conexões"): ["Tubo PVC 25mm", "Tubo PVC 50mm", "Tubo PVC 100mm",
                                          "Joelho 90 graus 25mm", "Luva de correr 50mm", "Tê 50mm", "Cola para PVC"],
    ("Hidráulica", "Registros"): ["Registro de gaveta", "Registro de esfera", "Válvula de retenção",
                                   "Torneira de jardim", "Registro de pressão", "Válvula de boia", "Sifão sanfonado"],
    ("Hidráulica", "Bombas"): ["Bomba periférica 1/2 cv", "Bomba centrífuga 1 cv", "Bomba submersa",
                                "Pressurizador", "Bomba de recalque", "Mini bomba d'água", "Kit boia automático"],
    ("EPI e Segurança", "Proteção Individual"): ["Capacete de segurança", "Luva de raspa", "Óculos de proteção",
                                                  "Protetor auricular", "Máscara PFF2", "Botina de segurança",
                                                  "Cinto paraquedista"],
    ("EPI e Segurança", "Sinalização"): ["Cone de sinalização", "Fita zebrada", "Placa de saída",
                                          "Sinalizador luminoso", "Tinta de demarcação", "Corrente plástica",
                                          "Cavalete de isolamento"],
    ("EPI e Segurança", "Combate a Incêndio"): ["Extintor ABC 4kg", "Extintor CO2 6kg", "Mangueira de incêndio",
                                                 "Hidrante de parede", "Detector de fumaça", "Manta corta-fogo",
                                                 "Placa fotoluminescente"],
    ("Limpeza Industrial", "Químicos"): ["Desengordurante 5L", "Detergente industrial 5L", "Desinfetante 5L",
                                          "Cloro 20L", "Removedor de ferrugem", "Limpa piso 5L", "Álcool 70% 5L"],
    ("Limpeza Industrial", "Utensílios"): ["Vassoura industrial", "Rodo 60cm", "Balde 20L", "Mop úmido",
                                            "Carrinho funcional", "Pá coletora", "Esponja multiuso"],
    ("Limpeza Industrial", "Descartáveis"): ["Papel toalha interfolhado", "Papel higiênico rolão",
                                              "Saco de lixo 100L", "Luva descartável", "Copo descartável 200ml",
                                              "Touca descartável", "Pano multiuso"],
    ("Embalagens", "Caixas"): ["Caixa de papelão 40x30", "Caixa de papelão 60x40", "Caixa organizadora",
                                "Caixa plástica vazada", "Caixa de arquivo", "Envelope plástico", "Caixa térmica"],
    ("Embalagens", "Fitas e Filmes"): ["Fita adesiva 48mm", "Fita de arquear", "Filme stretch 500mm",
                                        "Filme bolha", "Fita dupla face", "Fita crepe", "Etiqueta adesiva"],
    ("Embalagens", "Paletização"): ["Pallet PBR", "Cantoneira de papelão", "Fita de poliéster", "Selo de arquear",
                                     "Pallet plástico", "Filme stretch pré-esticado", "Protetor de quina"],
}
# categoria -> (custo mediano, quantidade típica por linha, unidade)
PERFIL_CATEGORIA = {
    "Ferramentas": (90, 6, "UN"), "Elétrica": (40, 30, "UN"), "Hidráulica": (55, 20, "UN"),
    "EPI e Segurança": (30, 24, "UN"), "Limpeza Industrial": (28, 18, "CX"), "Embalagens": (12, 60, "PC"),
}
NOMES = ["Carlos", "Mariana", "Rafael", "Juliana", "Bruno", "Camila", "Diego", "Fernanda", "Gustavo", "Helena",
         "Igor", "Larissa", "Marcelo", "Natália", "Otávio", "Patrícia", "Renato", "Sabrina", "Thiago", "Vanessa"]
SOBRENOMES = ["Silva", "Souza", "Oliveira", "Santos", "Lima", "Pereira", "Costa", "Ribeiro", "Almeida", "Carvalho",
              "Gomes", "Martins", "Rocha", "Barbosa", "Nogueira", "Araújo", "Cardoso", "Teixeira", "Moreira", "Dias"]
RAMOS = ["Comercial", "Distribuidora", "Construtora", "Indústria", "Metalúrgica", "Mecânica", "Auto Peças",
         "Depósito", "Ferragens", "Serviços"]
SEGMENTOS = ["Varejo", "Indústria", "Construção Civil", "Serviços", "Revenda"]
VARIANTES_CANAL = {
    "Representante": ["Representante", "REPRESENTANTE", "Rep.", "representante "],
    "E-commerce B2B": ["E-commerce B2B", "ECOMMERCE B2B", "e-commerce b2b", "Ecommerce B2B"],
    "Televendas": ["Televendas", "TELEVENDAS", "Tele-vendas", "televendas "],
}
VARIANTES_FILIAL = {
    "Sudeste": ["Sudeste", "SUDESTE", "SE", "Fil. Sudeste "],
    "Sul": ["Sul", "SUL", "SU", "sul "],
    "Nordeste": ["Nordeste", "NORDESTE", "NE", "nordeste "],
}


# --- utilitários ---------------------------------------------------------------------------
def _sem_acento(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", txt) if not unicodedata.combining(c))


def _escolher_variante(rng, valores: pd.Series, variantes: dict, p_primeira: float = 0.62) -> np.ndarray:
    """Troca cada valor canônico por uma variante suja, mantendo a forma canônica na maioria."""
    out = np.empty(len(valores), dtype=object)
    for canonico, lista in variantes.items():
        m = (valores == canonico).to_numpy()
        n = int(m.sum())
        if n:
            resto = (1 - p_primeira) / (len(lista) - 1)
            out[m] = rng.choice(lista, n, p=[p_primeira] + [resto] * (len(lista) - 1))
    return out


def _fmt_num(valores, decimal: str, casas: int = 2) -> pd.Series:
    s = pd.Series(np.asarray(valores, dtype="float64"))
    out = s.map(lambda v: "" if pd.isna(v) else f"{v:.{casas}f}")
    return out if decimal == "." else out.str.replace(".", decimal, regex=False)


def _dv_cnpj(base12: str) -> str:
    def dv(digitos: str, pesos: list[int]) -> int:
        r = sum(int(d) * p for d, p in zip(digitos, pesos)) % 11
        return 0 if r < 2 else 11 - r
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(base12, p1)
    d2 = dv(base12 + str(d1), [6] + p1)
    return f"{d1}{d2}"


def _formatar_cnpj(digitos: str, estilo: int) -> str:
    if estilo == 0:
        return digitos
    if estilo == 1:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return f"{digitos[:2]} {digitos[2:5]} {digitos[5:8]} {digitos[8:12]} {digitos[12:]}"


def _variante_cidade(nome: str, rng) -> str:
    r = rng.random()
    if r < 0.55:
        return nome
    if r < 0.70:
        return _sem_acento(nome).upper()
    if r < 0.82:
        return nome.lower() + " "
    if r < 0.90:
        return nome.replace(" ", "  ")
    if nome.startswith("São "):
        return "S. " + nome[4:]
    return _sem_acento(nome)


# --- cadastros -----------------------------------------------------------------------------
def _gerar_produtos(rng) -> pd.DataFrame:
    linhas = []
    for (cat, sub), nomes in CATALOGO.items():
        custo_med, q0, unid = PERFIL_CATEGORIA[cat]
        for nome in nomes:
            linhas.append(dict(
                descricao=nome, categoria=cat, subcategoria=sub, unidade=unid, qtd_tipica=q0,
                custo_base=custo_med * rng.lognormal(0, 0.55),
                markup=float(np.clip(rng.normal(0.78, 0.17), 0.48, 1.25)),
            ))
    prod = pd.DataFrame(linhas)
    prod.insert(0, "id_produto", [f"P{i + 1:04d}" for i in range(len(prod))])
    pop = rng.lognormal(0, 1.05, len(prod))
    prod["popularidade"] = pop / pop.sum()
    # "falso campeão": entre os mais vendidos, produtos de margem quase nula
    top = np.argsort(-pop)[:28]
    falsos = rng.choice(top, 12, replace=False)
    prod["falso_campeao"] = False
    prod.loc[falsos, "falso_campeao"] = True
    prod.loc[falsos, "markup"] = rng.uniform(0.36, 0.44, len(falsos))
    return prod


def _gerar_custos_e_precos(rng, prod: pd.DataFrame):
    t = np.arange(N_MESES)
    ruido = np.exp(rng.normal(0, 0.012, (len(prod), N_MESES)))
    custo = prod.custo_base.to_numpy()[:, None] * (1.004 ** t)[None, :] * ruido
    # a tabela de preços é reajustada a cada trimestre, com base no custo daquele mês
    preco = custo[:, 3 * (t // 3)] * (1 + prod.markup.to_numpy())[:, None]
    return custo, preco


def _gerar_vendedores(rng) -> pd.DataFrame:
    linhas = []
    for filial, f in FORMATOS_FILIAL.items():
        canais = ["Representante"] * 4 + ["Televendas"] * 2 + ["E-commerce B2B"] * 2
        for i, canal in enumerate(canais, start=1):
            nome = f"{rng.choice(NOMES)} {rng.choice(SOBRENOMES)}"
            linhas.append(dict(cod_vendedor=f"V-{f['sigla']}-{i:02d}", nome=nome, filial=filial,
                               id_filial=f["id_filial"], canal=canal, ativo="S"))
    v = pd.DataFrame(linhas)
    v.loc[v.sample(3, random_state=1).index, "ativo"] = "N"
    return v


def _gerar_clientes(rng, n: int = 900) -> pd.DataFrame:
    cidades = pd.read_csv(DIR_REF / "cidades.csv", sep=";")
    ids_filial = {nome: f["id_filial"] for nome, f in FORMATOS_FILIAL.items()}
    filiais = rng.choice(list(PESO_FILIAL), n, p=list(PESO_FILIAL.values()))
    linhas, usados = [], set()
    for i, fid in enumerate(filiais, start=1):
        nome_filial = next(k for k, v in ids_filial.items() if v == fid)
        c = cidades[cidades.filial == nome_filial].sample(1, random_state=int(rng.integers(1e9))).iloc[0]
        while True:
            base8 = str(rng.integers(10_000_000, 99_999_999))
            if base8 not in usados:
                usados.add(base8)
                break
        base12 = base8 + "0001"
        digitos = base12 + _dv_cnpj(base12)
        razao = f"{rng.choice(RAMOS)} {rng.choice(SOBRENOMES)} & {rng.choice(SOBRENOMES)} Ltda"
        linhas.append(dict(
            cod_cliente=f"C{i:05d}", cnpj_limpo=digitos, razao_social=razao,
            segmento=rng.choice(SEGMENTOS, p=[0.30, 0.22, 0.20, 0.13, 0.15]),
            cidade_canonica=c.cidade, uf=c.uf, filial=nome_filial, id_filial=fid,
            porte=float(rng.lognormal(0, 0.9)),
        ))
    return pd.DataFrame(linhas)


# --- vendas --------------------------------------------------------------------------------
def _gerar_vendas(rng, prod, preco, vend, cli, n_itens_alvo):
    aliq = pd.read_csv(DIR_REF / "aliquotas.csv", sep=";").set_index("categoria").aliquota_imposto

    # quantos pedidos para chegar perto do alvo de itens
    k = np.clip(1 + rng.poisson(2.4, int(n_itens_alvo / 2.5)), 1, 12)
    n_ped = int(np.searchsorted(np.cumsum(k), n_itens_alvo)) + 1
    k = k[:n_ped]

    t = np.arange(N_MESES)
    saz = np.array([SAZONALIDADE[m.month - 1] for m in MESES])
    p_mes = (CRESCIMENTO_MENSAL ** t) * saz
    mes_idx = rng.choice(N_MESES, n_ped, p=p_mes / p_mes.sum())
    id_filial = rng.choice(list(PESO_FILIAL), n_ped, p=list(PESO_FILIAL.values()))
    canal = rng.choice(list(PESO_CANAL), n_ped, p=list(PESO_CANAL.values()))

    cod_cliente = np.empty(n_ped, dtype=object)
    cod_vendedor = np.empty(n_ped, dtype=object)
    for fid in PESO_FILIAL:
        m = id_filial == fid
        c = cli[cli.id_filial == fid]
        cod_cliente[m] = rng.choice(c.cod_cliente.to_numpy(), int(m.sum()), p=(c.porte / c.porte.sum()).to_numpy())
        for cn in PESO_CANAL:
            mm = m & (canal == cn)
            v = vend[(vend.id_filial == fid) & (vend.canal == cn)].cod_vendedor.to_numpy()
            cod_vendedor[mm] = rng.choice(v, int(mm.sum()))

    # datas úteis dentro do mês
    inicio = np.array([MESES[i].start_time for i in mes_idx], dtype="datetime64[ns]")
    dias_mes = np.array([MESES[i].days_in_month for i in mes_idx])
    data = pd.to_datetime(inicio) + pd.to_timedelta(np.floor(rng.random(n_ped) * dias_mes), unit="D")
    dow = np.asarray(data.day_of_week)
    data = data + pd.to_timedelta(np.where(dow == 5, 2, np.where(dow == 6, 1, 0)), unit="D")
    data = pd.DatetimeIndex(data).where(data <= FIM, FIM)

    ped = pd.DataFrame(dict(mes_idx=data.to_period("M").map(lambda p: MESES.get_loc(p)).to_numpy(),
                            id_filial=id_filial, cod_cliente=cod_cliente, cod_vendedor=cod_vendedor,
                            canal=canal, data_pedido=data, n_itens=k))
    ped = ped.sort_values("data_pedido", kind="stable").reset_index(drop=True)
    sigla = ped.id_filial.map({f["id_filial"]: f["sigla"] for f in FORMATOS_FILIAL.values()})
    seq = ped.groupby([sigla, ped.data_pedido.dt.year]).cumcount() + 1
    ped["num_pedido"] = sigla + ped.data_pedido.dt.year.astype(str) + seq.astype(str).str.zfill(5)
    ped["filial"] = ped.id_filial.map({f["id_filial"]: n for n, f in FORMATOS_FILIAL.items()})

    # status final e data do último status
    dias = (FIM - ped.data_pedido).dt.days.to_numpy()
    u = rng.random(len(ped))
    status = np.where(
        dias > 45, np.where(u < 0.06, "CANCELADO", "ENTREGUE"),
        np.where(dias > 10,
                 np.select([u < 0.05, u < 0.10, u < 0.45], ["CANCELADO", "ABERTO", "FATURADO"], "ENTREGUE"),
                 np.select([u < 0.05, u < 0.55], ["CANCELADO", "ABERTO"], "FATURADO")))
    lag = np.select(
        [status == "ENTREGUE", status == "FATURADO", status == "CANCELADO"],
        [rng.integers(3, 13, len(ped)), rng.integers(1, 4, len(ped)), rng.integers(0, 5, len(ped))], 0)
    ped["status_final"] = status
    ds = ped.data_pedido + pd.to_timedelta(lag, unit="D") + pd.to_timedelta(rng.integers(8, 19, len(ped)), unit="h")
    ped["data_status_final"] = ds.clip(upper=FIM + pd.Timedelta(hours=23, minutes=59))

    # itens
    it = ped.loc[ped.index.repeat(ped.n_itens), ["num_pedido", "mes_idx", "id_filial", "canal", "status_final"]]
    it = it.reset_index(drop=True)
    it["num_item"] = it.groupby("num_pedido").cumcount() + 1
    n = len(it)
    pidx = rng.choice(len(prod), n, p=prod.popularidade.to_numpy())
    it["pidx"] = pidx
    it["id_produto"] = prod.id_produto.to_numpy()[pidx]
    it["quantidade"] = np.maximum(1, np.round(prod.qtd_tipica.to_numpy()[pidx] * rng.lognormal(0, 0.7, n))).astype(int)
    it["valor_unitario"] = np.round(preco[pidx, it.mes_idx.to_numpy()], 2)
    bruta = it.quantidade * it.valor_unitario
    pct = np.select(
        [it.canal == "Representante", it.canal == "Televendas"],
        [rng.uniform(0.03, 0.12, n), rng.uniform(0.02, 0.08, n)], rng.uniform(0.0, 0.05, n))
    pct = pct + (bruta > 5000) * 0.02
    desc = np.round(bruta * pct, 2)
    it["valor_desconto"] = desc

    # imposto: cada filial calcula do seu jeito (a Silver padroniza com uma regra única)
    imposto = np.select(
        [it.id_filial == 1, it.id_filial == 2],
        [0.19 * (bruta - desc), 0.17 * bruta],
        0.21 * (bruta - desc) * (rng.random(n) > 0.15))     # Nordeste: ~15% sem imposto destacado
    it["valor_imposto"] = np.round(imposto, 2)
    frete_pct = it.id_filial.map(PCT_FRETE).to_numpy()
    it["valor_frete"] = np.round(bruta * frete_pct * rng.uniform(0.7, 1.3, n), 2)
    it["categoria"] = prod.categoria.to_numpy()[pidx]
    it["bruta_limpa"] = bruta
    it["desc_limpo"] = desc
    return ped, it, aliq


def _injetar_sujeira_itens(rng, it: pd.DataFrame, ped: pd.DataFrame):
    n = len(it)
    perm = rng.permutation(n)
    n_preco = int(round(PCT_PRECO_RUIM * n))
    n_prod = int(round(PCT_SEM_PRODUTO * n))
    idx_preco, idx_prod = perm[:n_preco], perm[n_preco:n_preco + n_prod]
    metade = n_preco // 2
    it["valor_unitario_raw"] = it.valor_unitario.astype("float64")
    it.loc[it.index[idx_preco[:metade]], "valor_unitario_raw"] = -it.valor_unitario.iloc[idx_preco[:metade]].abs().to_numpy()
    it.loc[it.index[idx_preco[metade:]], "valor_unitario_raw"] = np.nan
    it["id_produto_raw"] = it.id_produto
    it.loc[it.index[idx_prod], "id_produto_raw"] = ""
    it["sujo"] = False
    it.loc[it.index[np.concatenate([idx_preco, idx_prod])], "sujo"] = True
    return dict(n_preco_negativo=int(metade), n_preco_nulo=int(n_preco - metade), n_sem_produto=int(n_prod))


def _sujar_datas_pedidos(rng, ped: pd.DataFrame) -> dict:
    """Escolhe pedidos com data inválida: metade recuperável (via data do status), metade não."""
    n_inv = max(6, int(round(PCT_PEDIDO_DATA_INVALIDA * len(ped))))
    escolhidos = rng.choice(len(ped), n_inv, replace=False)
    metade = n_inv // 2
    ped["data_invalida"] = False
    ped["data_irrecuperavel"] = False
    ped.loc[ped.index[escolhidos], "data_invalida"] = True
    ped.loc[ped.index[escolhidos[metade:]], "data_irrecuperavel"] = True
    return dict(n_pedidos_data_recuperavel=int(metade), n_pedidos_data_irrecuperavel=int(n_inv - metade))


def _gerar_devolucoes(rng, it: pd.DataFrame, ped: pd.DataFrame) -> pd.DataFrame:
    irrec = set(ped.loc[ped.data_irrecuperavel, "num_pedido"])
    ok = it[(~it.sujo) & (it.status_final != "CANCELADO") & (~it.num_pedido.isin(irrec))]
    qtd = int(round(PCT_DEVOLUCAO * len(ok)))
    esc = ok.sample(qtd, random_state=int(rng.integers(1e9)))
    data_ped = esc.num_pedido.map(ped.set_index("num_pedido").data_pedido)
    atraso = rng.integers(5, 76, len(esc))
    dev = pd.DataFrame(dict(
        num_pedido_origem=esc.num_pedido.to_numpy(), num_item_origem=esc.num_item.to_numpy(),
        id_filial=esc.id_filial.to_numpy(), data_devolucao=(data_ped.to_numpy() + pd.to_timedelta(atraso, unit="D")),
        quantidade_devolvida=np.maximum(1, np.round(esc.quantidade.to_numpy() * rng.uniform(0.2, 1.0, len(esc)))).astype(int),
        preco=esc.valor_unitario.to_numpy(), desc_unit=(esc.valor_desconto / esc.quantidade).to_numpy(),
    ))
    dev = dev[dev.data_devolucao <= FIM].reset_index(drop=True)
    # cada filial calcula o valor devolvido de um jeito
    liquido_unit = dev.preco - dev.desc_unit
    dev["valor_devolvido"] = np.select(
        [dev.id_filial == 1, dev.id_filial == 2],
        [dev.quantidade_devolvida * liquido_unit, dev.quantidade_devolvida * dev.preco],   # Sul ignora o desconto
        dev.quantidade_devolvida * liquido_unit * 0.88)                                    # Nordeste devolve líquido de imposto
    dev["motivo"] = rng.choice(["Avaria no transporte", "Produto divergente", "Pedido em duplicidade",
                                "Cliente desistiu", "Prazo de entrega"], len(dev))
    # devoluções que apontam para um pedido que não existe
    n_orf = max(2, int(round(PCT_DEVOLUCAO_ORFA * len(dev))))
    orf = rng.choice(len(dev), n_orf, replace=False)
    dev["orfa"] = False
    dev.loc[dev.index[orf], "orfa"] = True
    sig = dev.id_filial.map({f["id_filial"]: f["sigla"] for f in FORMATOS_FILIAL.values()})
    dev.loc[dev.orfa, "num_pedido_origem"] = (sig[dev.orfa] + "2099" + pd.Series(range(n_orf), index=dev.index[dev.orfa]).astype(str).str.zfill(5)).to_numpy()
    seq = dev.groupby("id_filial").cumcount() + 1
    dev["num_devolucao"] = "DV" + sig + seq.astype(str).str.zfill(6)
    return dev


def _gerar_metas(rng, it: pd.DataFrame, ped: pd.DataFrame, vend: pd.DataFrame) -> pd.DataFrame:
    base = it[it.status_final != "CANCELADO"].copy()
    base["cod_vendedor"] = base.num_pedido.map(ped.set_index("num_pedido").cod_vendedor)
    liq = (base.bruta_limpa - base.desc_limpo) * 0.78       # aproximação da receita líquida
    base["liq"] = liq
    realizado = base.groupby(["mes_idx", "cod_vendedor"]).liq.sum()
    linhas = []
    for _, v in vend.iterrows():
        media_v = realizado.xs(v.cod_vendedor, level="cod_vendedor").mean() if v.cod_vendedor in realizado.index.get_level_values(1) else 50_000
        for m in range(N_MESES):
            r = realizado.get((m, v.cod_vendedor), media_v)
            linhas.append(dict(cod_vendedor=v.cod_vendedor, filial=v.filial, id_filial=v.id_filial, mes_idx=m,
                               meta=round(float(r * FATOR_META[v.id_filial] * rng.uniform(0.9, 1.1)), 2)))
    return pd.DataFrame(linhas)


# --- exportação ----------------------------------------------------------------------------
def _exportar_filial(rng, filial: str, f: dict, ped, it, dev) -> dict:
    sg = f["sigla"]
    cont = {}
    # pedidos: linha final + histórico de status em parte dos pedidos
    p = ped[ped.id_filial == f["id_filial"]].copy()
    final = p.assign(status=p.status_final, data_status=p.data_status_final)
    hist = p[p.status_final.isin(["ENTREGUE", "FATURADO"]) & (rng.random(len(p)) < PCT_PEDIDO_HISTORICO)].copy()
    hist["status"] = np.where(hist.status_final == "ENTREGUE", "FATURADO", "ABERTO")
    hist["data_status"] = (hist.data_pedido + pd.to_timedelta(np.where(hist.status_final == "ENTREGUE", rng.integers(1, 3, len(hist)), 0), unit="D")
                           + pd.to_timedelta(rng.integers(6, 8, len(hist)), unit="h"))
    todos = pd.concat([final, hist], ignore_index=True)
    out = pd.DataFrame(dict(
        num_pedido=todos.num_pedido,
        data_pedido=todos.data_pedido.dt.strftime(f["fmt_data"]),
        cod_cliente=todos.cod_cliente, cod_vendedor=todos.cod_vendedor,
        canal=_escolher_variante(rng, todos.canal, VARIANTES_CANAL),
        filial=_escolher_variante(rng, todos.filial, VARIANTES_FILIAL),
        status=[s if r < 0.7 else (s.title() if r < 0.9 else s.lower() + " ")
                for s, r in zip(todos.status, rng.random(len(todos)))],
        data_status=todos.data_status.dt.strftime(f["fmt_datahora"]),
    ))
    inv = todos.data_invalida.to_numpy()
    irr = todos.data_irrecuperavel.to_numpy()
    ano = todos.data_pedido.dt.year.astype(str)
    fake = []
    for y, escolha in zip(ano, rng.integers(0, 2, len(todos))):
        if escolha == 1:
            fake.append(f["data_zero"])
        elif filial == "Sul":
            fake.append(f"{y}-02-31")
        elif filial == "Sudeste":
            fake.append(f"31/02/{y}")
        else:
            fake.append(f"31-02-{y}")
    out.loc[inv, "data_pedido"] = np.array(fake, dtype=object)[inv]
    out.loc[irr, "data_status"] = "N/D"
    out = out.sample(frac=1, random_state=int(rng.integers(1e9))).reset_index(drop=True)   # ordem embaralhada
    out.to_csv(DIR_RAW / f"erp_{filial.lower()}_pedidos.csv", sep=f["sep"], encoding=f["encoding"], index=False)
    cont["pedidos_linhas"] = len(out)
    cont["pedidos_unicos"] = len(p)
    cont["pedidos_historico"] = len(hist)

    # itens
    x = it[it.id_filial == f["id_filial"]].reset_index(drop=True)
    itens = pd.DataFrame(dict(
        num_pedido=x.num_pedido, num_item=x.num_item.astype(str), id_produto=x.id_produto_raw,
        quantidade=x.quantidade.astype(str),
        valor_unitario=_fmt_num(x.valor_unitario_raw, f["decimal"]),
        valor_desconto=_fmt_num(x.valor_desconto, f["decimal"]),
        valor_imposto=_fmt_num(x.valor_imposto, f["decimal"]),
        valor_frete=_fmt_num(x.valor_frete, f["decimal"]),
    ))
    n_dup = int(round(PCT_DUPLICADAS * len(itens)))
    dups = itens.iloc[rng.choice(len(itens), n_dup, replace=False)]
    itens = pd.concat([itens, dups], ignore_index=True).sample(frac=1, random_state=int(rng.integers(1e9))).reset_index(drop=True)
    itens.to_csv(DIR_RAW / f"erp_{filial.lower()}_itens.csv", sep=f["sep"], encoding=f["encoding"], index=False)
    cont["itens_linhas"] = len(itens)
    cont["itens_unicos"] = len(x)
    cont["itens_duplicados"] = n_dup

    # devoluções
    d = dev[dev.id_filial == f["id_filial"]].reset_index(drop=True)
    devs = pd.DataFrame(dict(
        num_devolucao=d.num_devolucao, data_devolucao=d.data_devolucao.dt.strftime(f["fmt_data"]),
        num_pedido_origem=d.num_pedido_origem, num_item_origem=d.num_item_origem.astype(str),
        quantidade_devolvida=d.quantidade_devolvida.astype(str),
        valor_devolvido=_fmt_num(d.valor_devolvido, f["decimal"]), motivo=d.motivo,
    ))
    devs.to_csv(DIR_RAW / f"erp_{filial.lower()}_devolucoes.csv", sep=f["sep"], encoding=f["encoding"], index=False)
    cont["devolucoes"] = len(devs)
    cont["devolucoes_orfas"] = int(d.orfa.sum())
    return cont


def _exportar_cadastros(rng, prod, custo, vend, cli, metas):
    # produtos (Excel), com categoria escrita de formas diferentes
    p = pd.DataFrame(dict(**{"Cód. Produto": prod.id_produto, "Descrição": prod.descricao,
                             "Categoria": prod.categoria, "Subcategoria": prod.subcategoria,
                             "Unidade": prod.unidade, "Situação": "Ativo"}))
    r = rng.random(len(p))
    p["Categoria"] = np.where(r < 0.08, p.Categoria.str.upper(), np.where(r < 0.16, p.Categoria.str.lower() + " ", p.Categoria))
    p.to_excel(DIR_RAW / "produtos.xlsx", index=False, sheet_name="Produtos")

    # custos mensais (CSV), com ~3% das competências ausentes e dois formatos de competência
    linhas = []
    for i, pid in enumerate(prod.id_produto):
        for t, per in enumerate(MESES):
            linhas.append((pid, t, per.strftime("%Y-%m"), per.strftime("%m/%Y"), custo[i, t]))
    c = pd.DataFrame(linhas, columns=["id_produto", "t", "iso", "br", "custo"])
    # ~3% das competências ausentes (nunca a primeira, que serve de ponto de partida)
    c = c[(c.t == 0) | (rng.random(len(c)) > 0.03)].reset_index(drop=True)
    comp = np.where(rng.random(len(c)) < 0.35, c.br, c.iso)
    pd.DataFrame(dict(id_produto=c.id_produto.to_numpy(), competencia=comp,
                      custo_unitario=_fmt_num(c.custo.to_numpy(), ",").to_numpy())
                 ).to_csv(DIR_RAW / "custos_mensais.csv", sep=";", encoding="latin-1", index=False)
    n_custos = len(c)

    # vendedores
    v = vend[["cod_vendedor", "nome", "filial", "canal", "ativo"]].copy()
    r = rng.random(len(v))
    v["nome"] = np.where(r < 0.2, v.nome.str.upper(), np.where(r < 0.35, "  " + v.nome + " ", v.nome))
    v.to_csv(DIR_RAW / "vendedores.csv", sep=";", encoding="latin-1", index=False)

    # clientes
    cc = cli.copy()
    estilo = rng.choice([0, 1, 2], len(cc), p=[0.55, 0.35, 0.10])
    cnpj = [_formatar_cnpj(d, e) for d, e in zip(cc.cnpj_limpo, estilo)]
    r = rng.random(len(cc))
    razao = np.where(r < 0.12, cc.razao_social.str.upper(), np.where(r < 0.22, cc.razao_social + "  ", cc.razao_social))
    seg = np.where(rng.random(len(cc)) < 0.2, cc.segmento.str.lower() + " ", cc.segmento)
    pd.DataFrame(dict(
        cod_cliente=cc.cod_cliente, cnpj=cnpj, razao_social=razao, segmento=seg,
        cidade=[_variante_cidade(c, rng) for c in cc.cidade_canonica], uf=cc.uf,
        filial=_escolher_variante(rng, cc.filial, VARIANTES_FILIAL),
    )).to_csv(DIR_RAW / "clientes.csv", sep=";", encoding="latin-1", index=False)

    # metas (Excel): uma aba por filial, cabeçalho na linha 3, cada aba com um formato
    with pd.ExcelWriter(DIR_RAW / "metas.xlsx", engine="openpyxl") as xw:
        for filial in FORMATOS_FILIAL:
            m = metas[metas.filial == filial]
            comp = [MESES[i].start_time for i in m.mes_idx]
            if filial == "Sudeste":
                df = pd.DataFrame({"Competência": comp, "Cód. Vendedor": m.cod_vendedor, "Meta Receita (R$)": m.meta})
            elif filial == "Sul":
                df = pd.DataFrame({"Competência": [d.strftime("%m/%Y") for d in comp], "Cód. Vendedor": m.cod_vendedor,
                                   "Meta Receita (R$)": m.meta})
            else:
                df = pd.DataFrame({"Competência": [d.strftime("%Y-%m") for d in comp], "Cód. Vendedor": m.cod_vendedor,
                                   "Meta Receita (R$)": [f"{x:.2f}".replace(".", ",") for x in m.meta]})
            df.to_excel(xw, sheet_name=filial, startrow=2, index=False)
            xw.sheets[filial]["A1"] = f"Metas de receita - {filial} - planejamento comercial"
    return n_custos


def gerar(n_itens: int = 48_500, seed: int = SEED) -> dict:
    rng = np.random.default_rng(seed)
    if DIR_RAW.exists():
        shutil.rmtree(DIR_RAW)
    DIR_RAW.mkdir(parents=True)

    prod = _gerar_produtos(rng)
    custo, preco = _gerar_custos_e_precos(rng, prod)
    vend = _gerar_vendedores(rng)
    cli = _gerar_clientes(rng)
    ped, it, _ = _gerar_vendas(rng, prod, preco, vend, cli, n_itens)

    sujeira = _injetar_sujeira_itens(rng, it, ped)
    sujeira.update(_sujar_datas_pedidos(rng, ped))
    ped = ped.reset_index(drop=True)
    dev = _gerar_devolucoes(rng, it, ped)
    metas = _gerar_metas(rng, it, ped, vend)

    manifesto = dict(seed=seed, janela=[PRIMEIRO_MES, ULTIMO_MES], produtos=len(prod), clientes=len(cli),
                     vendedores=len(vend), falsos_campeoes=prod.loc[prod.falso_campeao, "id_produto"].tolist(),
                     **sujeira, por_filial={})
    for filial, f in FORMATOS_FILIAL.items():
        manifesto["por_filial"][filial] = _exportar_filial(rng, filial, f, ped, it, dev)
    manifesto["custos_linhas"] = _exportar_cadastros(rng, prod, custo, vend, cli, metas)

    irrec = set(ped.loc[ped.data_irrecuperavel, "num_pedido"])
    quarentena = it[it.sujo | it.num_pedido.isin(irrec)]
    manifesto["itens_quarentena_esperados"] = int(len(quarentena))
    manifesto["itens_linhas_total"] = sum(v["itens_linhas"] for v in manifesto["por_filial"].values())
    manifesto["itens_unicos_total"] = sum(v["itens_unicos"] for v in manifesto["por_filial"].values())
    manifesto["itens_duplicados_total"] = sum(v["itens_duplicados"] for v in manifesto["por_filial"].values())
    manifesto["pedidos_unicos_total"] = sum(v["pedidos_unicos"] for v in manifesto["por_filial"].values())
    manifesto["pedidos_historico_total"] = sum(v["pedidos_historico"] for v in manifesto["por_filial"].values())
    manifesto["devolucoes_total"] = sum(v["devolucoes"] for v in manifesto["por_filial"].values())
    manifesto["devolucoes_orfas_total"] = sum(v["devolucoes_orfas"] for v in manifesto["por_filial"].values())
    (DIR_RAW / "manifesto_geracao.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifesto


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--itens", type=int, default=48_500, help="itens de pedido únicos (antes das duplicatas)")
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args()
    m = gerar(a.itens, a.seed)
    print(json.dumps({k: v for k, v in m.items() if k != "falsos_campeoes"}, ensure_ascii=False, indent=2))
