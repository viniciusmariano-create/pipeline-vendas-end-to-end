"""Consulta ao banco como um usuário final, com o RLS aplicado.

O e-mail é informado com set_config(..., is_local => true): vale só dentro da transação.
Assim, uma conexão devolvida ao pool nunca carrega a identidade do usuário anterior.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from .db import engine_bi


def consultar_como(email: str | None, sql: str, params: dict | None = None,
                   engine: Engine | None = None) -> pd.DataFrame:
    """Executa `sql` com a identidade `email`. Sem e-mail (ou desconhecido), o RLS devolve vazio."""
    eng = engine or engine_bi()
    with eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.usuario_email', :e, true)"), {"e": email or ""})
        return pd.read_sql(text(sql), conn, params=params)
