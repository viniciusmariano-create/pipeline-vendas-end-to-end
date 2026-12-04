"""Dashboard de vendas: Streamlit sobre a camada Gold, com RLS aplicado pelo próprio banco.

Execução (na raiz do projeto):  streamlit run dashboard/streamlit_app.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

import dados
from contexto import PERIODOS, Contexto, janela

RAIZ = Path(__file__).resolve().parents[1]
NAO_CADASTRADO = "intruso@outro.com"
ROTULO_PERIODO = {"Últimos 6 meses": "6", "Últimos 12 meses": "12", "Janela completa": "Tudo"}

st.set_page_config(page_title="Vendas | Pipeline End-to-End", page_icon=":material/monitoring:", layout="wide")


@st.cache_data(show_spinner=False)
def usuarios_de_demonstracao() -> dict[str, str]:
    regras = pd.read_csv(RAIZ / "data" / "referencia" / "seguranca_rls.csv", sep=";", encoding="utf-8")
    perfis = regras.groupby("email_usuario", sort=False).perfil.first().to_dict()
    return {**perfis, NAO_CADASTRADO: "sem cadastro de acesso"}


# --- identidade (simulação de login) -----------------------------------------------------------
usuarios = usuarios_de_demonstracao()
with st.sidebar:
    email = st.selectbox(
        "Entrar como",
        options=list(usuarios),
        format_func=lambda e: e.split("@")[0].replace(".", " ").capitalize(),
        key="usuario_email",
        help="Simula o login. O e-mail é enviado ao PostgreSQL em cada consulta e o RLS do banco "
             "decide quais filiais aparecem. Em produção, ele viria de um provedor de identidade (SSO).",
    )
    st.caption(f"Perfil: {usuarios[email].replace('_', ' ').lower()}")

carga = dados.ultima_carga(email)
if carga is None:
    st.error("Nenhuma carga concluída encontrada. Rode `python -m src.pipeline.run_pipeline` primeiro.")
    st.stop()
carga_id = int(carga["carga_id"])

acesso = dados.meu_acesso(email, carga_id)
perfil = acesso.perfil.iloc[0] if len(acesso) else None
primeiro, ultimo = dados.janela_de_dados(email, carga_id)
filiais = dados.filiais_visiveis(email, carga_id)

# --- filtros compartilhados --------------------------------------------------------------------
with st.sidebar:
    periodo = st.segmented_control("Período, em meses", list(PERIODOS), default="Últimos 12 meses", required=True,
                                   key="periodo", help="Meses fechados, terminando no último mês com dado.",
                                   format_func=lambda p: ROTULO_PERIODO[p])      # curtos para caber numa linha
    nomes = dict(zip(filiais.filial, filiais.id_filial))
    escolha = st.selectbox("Filial", ["Todas as que posso ver", *nomes], key="filial", disabled=len(nomes) < 2,
                           help="O filtro só restringe a tela. Quem decide o que pode ser visto é o RLS do banco.")

ini, fim, ini_ant, fim_ant = janela(periodo, primeiro, ultimo)
st.session_state["ctx"] = Contexto(
    email=email, carga=carga_id, perfil=perfil, ini=ini, fim=fim, ini_ant=ini_ant, fim_ant=fim_ant,
    id_filial=int(nomes[escolha]) if escolha in nomes else None,
    filial=escolha if escolha in nomes else ("Todas as filiais" if perfil == "Diretoria" else "Minhas filiais"),
    periodo=periodo,
)

with st.sidebar:
    st.caption(f"Carga {carga_id}. Dados sintéticos.")

pagina = st.navigation(
    [
        st.Page("app_pages/executiva.py", title="Visão executiva", icon=":material/dashboard:", default=True),
        st.Page("app_pages/rentabilidade.py", title="Rentabilidade e Curva ABC", icon=":material/stacked_line_chart:"),
        st.Page("app_pages/governanca.py", title="Governança e qualidade", icon=":material/verified_user:"),
    ]
)
pagina.run()
