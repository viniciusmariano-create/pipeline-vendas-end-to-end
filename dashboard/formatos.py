"""Formatação em pt-BR para os textos do dashboard (milhar com ponto, decimal com vírgula)."""
from __future__ import annotations

import pandas as pd

MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _ptbr(texto: str) -> str:
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def num(v: float | None, casas: int = 0) -> str:
    if v is None or pd.isna(v):
        return "—"
    return _ptbr(f"{v:,.{casas}f}")


def brl(v: float | None, compacto: bool = True) -> str:
    if v is None or pd.isna(v):
        return "—"
    a = abs(v)
    if compacto:
        if a >= 1e9:
            return f"R$ {num(v / 1e9, 2)} bi"
        if a >= 1e6:
            return f"R$ {num(v / 1e6, 2)} mi"
        if a >= 1e3:
            return f"R$ {num(v / 1e3, 0)} mil"
    return f"R$ {num(v, 0)}"


def pct(v: float | None, casas: int = 1) -> str:
    if v is None or pd.isna(v):
        return "—"
    return f"{num(v * 100, casas)}%"


def variacao(atual: float | None, anterior: float | None) -> str | None:
    """Variação percentual entre períodos, como texto para o delta do st.metric."""
    if atual is None or anterior in (None, 0) or pd.isna(atual) or pd.isna(anterior):
        return None
    v = atual / anterior - 1
    return f"{'+' if v >= 0 else '-'}{num(abs(v) * 100, 1)}%"


def pontos(atual: float | None, anterior: float | None) -> str | None:
    """Diferença em pontos percentuais (para margem e atingimento)."""
    if atual is None or anterior is None or pd.isna(atual) or pd.isna(anterior):
        return None
    d = (atual - anterior) * 100
    return f"{'+' if d >= 0 else '-'}{num(abs(d), 1)} p.p."


def mes_label(d) -> str:
    d = pd.Timestamp(d)
    return f"{MESES_ABREV[d.month - 1]}/{str(d.year)[2:]}"
