"""Contexto compartilhado entre as páginas: quem está logado, que carga, que período e que filial."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

PERIODOS = {"Últimos 6 meses": 6, "Últimos 12 meses": 12, "Janela completa": None}


@dataclass(frozen=True)
class Contexto:
    email: str
    carga: int
    perfil: str | None          # None = e-mail sem cadastro de acesso
    ini: date | None
    fim: date | None
    ini_ant: date | None        # período imediatamente anterior, do mesmo tamanho (None se não couber)
    fim_ant: date | None
    id_filial: int | None
    filial: str
    periodo: str

    @property
    def sem_dados(self) -> bool:
        return self.ini is None

    @property
    def comparacao(self) -> str | None:
        n = PERIODOS.get(self.periodo)
        return f"vs. {n} meses anteriores" if n and self.ini_ant else None


def janela(periodo: str, primeiro: date | None, ultimo: date | None):
    """(ini, fim, ini_ant, fim_ant) em meses fechados, terminando no último mês com dado."""
    if primeiro is None or ultimo is None:
        return None, None, None, None
    fim_p = pd.Period(ultimo, "M")
    ini_p = pd.Period(primeiro, "M")
    n = PERIODOS[periodo]
    if n is None:
        return ini_p.start_time.date(), fim_p.end_time.date(), None, None
    ini = max(fim_p - (n - 1), ini_p)
    ant_ini, ant_fim = fim_p - (2 * n - 1), fim_p - n
    tem_anterior = ant_ini >= ini_p
    return (ini.start_time.date(), fim_p.end_time.date(),
            ant_ini.start_time.date() if tem_anterior else None,
            ant_fim.end_time.date() if tem_anterior else None)


def atual() -> Contexto:
    return st.session_state["ctx"]
