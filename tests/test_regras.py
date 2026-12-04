"""Testes unitários das regras de padronização (sem banco)."""
import pandas as pd
import pytest

from src.pipeline import regras

CIDADES = pd.DataFrame({"cidade": ["São Paulo", "Ribeirão Preto", "Caxias do Sul"], "uf": ["SP", "SP", "RS"]})
DIC_CIDADES = regras.dicionario_cidades(CIDADES)


@pytest.mark.parametrize("grafia", ["São Paulo", "SAO PAULO", "sao paulo ", "São  Paulo", "S. Paulo", "Sao Paulo"])
def test_cidade_com_grafias_diferentes_vira_uma_so(grafia):
    assert regras.normalizar_cidade(grafia, DIC_CIDADES) == ("São Paulo", "SP")


def test_cidade_desconhecida_nao_e_inventada():
    assert regras.normalizar_cidade("Atlântida", DIC_CIDADES) == (None, None)


@pytest.mark.parametrize("bruto, esperado", [
    ("12345678000195", "12345678000195"),
    ("12.345.678/0001-95", "12345678000195"),
    ("12 345 678 0001 95", "12345678000195"),
    ("2345678000195", "02345678000195"),        # zero à esquerda perdido na exportação
    ("123", "00000000000123"),
])
def test_cnpj_so_digitos_com_14_posicoes(bruto, esperado):
    assert regras.limpar_cnpj(bruto) == esperado


@pytest.mark.parametrize("bruto", [None, "", "sem cnpj", "123456789012345678"])
def test_cnpj_invalido_vira_nulo(bruto):
    assert regras.limpar_cnpj(bruto) is None


def test_formatar_cnpj():
    assert regras.formatar_cnpj("12345678000195") == "12.345.678/0001-95"
    assert regras.formatar_cnpj(None) is None


def test_numero_respeita_o_decimal_da_origem():
    s = pd.Series(["1234,56", "0,5", "", "abc", "-10,00"])
    assert regras.parse_numero(s, ",").tolist()[:2] == [1234.56, 0.5]
    assert regras.parse_numero(s, ",").isna().tolist() == [False, False, True, True, False]
    assert regras.parse_numero(pd.Series(["1234.56", "-3.2"]), ".").tolist() == [1234.56, -3.2]


def test_datas_impossiveis_viram_nat():
    s = pd.Series(["15/03/2025", "31/02/2025", "00/00/0000", "N/D", ""])
    out = regras.parse_data(s, "%d/%m/%Y")
    assert out.notna().tolist() == [True, False, False, False, False]
    assert out.iloc[0] == pd.Timestamp("2025-03-15")


def test_competencia_aceita_os_tres_formatos_e_devolve_o_dia_1():
    s = pd.Series(["2025-03", "03/2025", "2025-03-01 00:00:00", "13/2025", ""])
    out = regras.parse_competencia(s)
    assert out.iloc[:3].tolist() == [pd.Timestamp("2025-03-01")] * 3
    assert out.iloc[3:].isna().all()


def test_canais_com_grafias_diferentes():
    s = pd.Series(["Representante", "REPRESENTANTE", "Rep.", "representante ", "ECOMMERCE B2B",
                   "e-commerce b2b", "Tele-vendas", "televendas ", "Fax"])
    out = regras.mapear(s, regras.CANAIS)
    assert out.iloc[:4].eq("Representante").all()
    assert out.iloc[4:6].eq("E-commerce B2B").all()
    assert out.iloc[6:8].eq("Televendas").all()
    assert pd.isna(out.iloc[8])


def test_filiais_aceita_sigla_nome_e_prefixo():
    ref = pd.DataFrame({"filial": ["Sudeste", "Sul"], "sigla": ["SE", "SU"]})
    d = regras.dicionario_filiais(ref)
    out = regras.mapear(pd.Series(["SE", "Fil. Sudeste ", "SUL", "su", "Norte"]), d)
    assert out.tolist()[:4] == ["Sudeste", "Sudeste", "Sul", "Sul"]
    assert pd.isna(out.iloc[4])
