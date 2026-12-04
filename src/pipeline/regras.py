"""Regras de padronização da Silver. Funções puras (sem banco), cobertas por testes unitários."""
from __future__ import annotations

import re
import unicodedata

import pandas as pd

# --- texto ---------------------------------------------------------------------------------


def sem_acento(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", txt) if not unicodedata.combining(c))


def chave_texto(valor) -> str:
    """Minúsculas, sem acento, sem espaços repetidos. Base para comparar grafias diferentes."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return ""
    return re.sub(r"\s+", " ", sem_acento(str(valor)).lower()).strip()


def chave_alfanumerica(valor) -> str:
    """Só letras e números (ignora hífen, ponto e espaço): 'Tele-vendas' e 'TELEVENDAS' viram iguais."""
    return re.sub(r"[^a-z0-9]", "", chave_texto(valor))


def mapear(serie: pd.Series, dicionario: dict[str, str], chave=chave_alfanumerica) -> pd.Series:
    """Traduz grafias para o valor canônico. O que não está no dicionário vira NA (para auditar)."""
    return serie.map(lambda v: dicionario.get(chave(v)))


CANAIS = {
    "representante": "Representante", "rep": "Representante",
    "ecommerceb2b": "E-commerce B2B", "ecommerce": "E-commerce B2B",
    "televendas": "Televendas", "tele": "Televendas",
}
SEGMENTOS = {
    "varejo": "Varejo", "industria": "Indústria", "construcaocivil": "Construção Civil",
    "servicos": "Serviços", "revenda": "Revenda",
}
STATUS = {"aberto": "ABERTO", "faturado": "FATURADO", "entregue": "ENTREGUE", "cancelado": "CANCELADO"}


def dicionario_filiais(ref_filiais: pd.DataFrame) -> dict[str, str]:
    """Chaves aceitas para cada filial: nome, sigla do ERP e 'Fil. <nome>'."""
    d: dict[str, str] = {}
    for _, r in ref_filiais.iterrows():
        d[chave_alfanumerica(r.filial)] = r.filial
        d[chave_alfanumerica(r.sigla)] = r.filial
        d[chave_alfanumerica("fil " + r.filial)] = r.filial
    return d


def dicionario_categorias(categorias: list[str]) -> dict[str, str]:
    return {chave_alfanumerica(c): c for c in categorias}


# --- documentos e cidades ------------------------------------------------------------------


def limpar_cnpj(valor) -> str | None:
    """Mantém só os dígitos. Se tiver menos de 14 (zero à esquerda perdido), completa com zeros."""
    if valor is None or pd.isna(valor):
        return None
    digitos = re.sub(r"\D", "", str(valor))
    if not digitos or len(digitos) > 14:
        return None
    return digitos.zfill(14)


def formatar_cnpj(digitos: str | None) -> str | None:
    if not digitos or len(digitos) != 14:
        return None
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def dicionario_cidades(ref_cidades: pd.DataFrame) -> dict[str, tuple[str, str]]:
    return {chave_texto(r.cidade): (r.cidade, r.uf) for _, r in ref_cidades.iterrows()}


def normalizar_cidade(valor, dicionario: dict[str, tuple[str, str]]) -> tuple[str | None, str | None]:
    """Resolve 'SAO PAULO', 'sao paulo ', 'S. Paulo' e 'São  Paulo' para ('São Paulo', 'SP')."""
    chave = chave_texto(valor)
    chave = re.sub(r"^s\.\s*", "sao ", chave)     # abreviação 'S. Paulo'
    return dicionario.get(chave, (None, None))


# --- números e datas -----------------------------------------------------------------------


def parse_numero(serie: pd.Series, decimal: str) -> pd.Series:
    """Texto -> número, respeitando o separador decimal da origem. Vazio ou inválido vira NaN."""
    t = serie.astype("string").str.strip().replace("", pd.NA)
    if decimal == ",":
        t = t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(t, errors="coerce").astype("float64")


def parse_data(serie: pd.Series, formato: str) -> pd.Series:
    """Texto -> data. Datas impossíveis ('31/02/2025', '00/00/0000') viram NaT."""
    return pd.to_datetime(serie.astype("string").str.strip(), format=formato, errors="coerce")


FORMATOS_COMPETENCIA = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%Y", "%Y-%m")


def parse_competencia(serie: pd.Series) -> pd.Series:
    """Aceita '2025-01', '01/2025' e data completa; devolve o 1º dia do mês."""
    t = serie.astype("string").str.strip()
    out = pd.Series(pd.NaT, index=serie.index, dtype="datetime64[ns]")
    for fmt in FORMATOS_COMPETENCIA:
        out = out.fillna(pd.to_datetime(t, format=fmt, errors="coerce"))
    return out.dt.to_period("M").dt.to_timestamp()
