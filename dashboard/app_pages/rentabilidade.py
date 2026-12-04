"""Rentabilidade por produto: Curva ABC pela margem e os "falsos campeões" de venda."""
import numpy as np
import streamlit as st

import dados
from contexto import atual
from formatos import brl, num, pct

ctx = atual()

st.title("Rentabilidade e Curva ABC")
st.caption(f"{ctx.filial} · {ctx.periodo.lower()} · a classe é definida pela margem de contribuição, não pelo faturamento")

if ctx.sem_dados:
    st.warning("Este usuário não enxerga nenhuma linha. Sem cadastro de acesso, o banco responde vazio (falha fechada).",
               icon=":material/lock:")
    st.stop()

categoria = st.columns([1, 2])[0].selectbox("Categoria", ["Todas", *dados.categorias(ctx.email, ctx.carga)], key="categoria")
df = dados.produtos(ctx.email, ctx.carga, ctx.ini, ctx.fim, ctx.id_filial, None if categoria == "Todas" else categoria)
df = df[df.volume > 0].copy()
if df.empty:
    st.info("Nenhum produto vendido neste recorte.")
    st.stop()

media = df.margem.sum() / df.receita_liquida.sum()
limite_margem = 0.5 * media
limite_volume = float(df.volume.quantile(0.80))
falsos = df[df.falso_campeao]
classe_a = df[df.classe_abc == "A"]
margem_positiva = df.loc[df.margem > 0, "margem"].sum()

c1, c2, c3 = st.columns(3)
c1.metric("Produtos classe A", num(len(classe_a)), border=True,
          delta=f"{pct(classe_a.margem.sum() / margem_positiva)} da margem", delta_color="off", delta_arrow="off",
          help="Classe A: produtos que, ordenados pela margem, somam até 80% da margem positiva.")
c2.metric("Falsos campeões", num(len(falsos)), border=True,
          delta=f"{pct(falsos.receita_liquida.sum() / df.receita_liquida.sum())} da receita", delta_color="off", delta_arrow="off",
          help="Entre os 20% de maior volume, com margem % abaixo de metade da média do recorte.")
c3.metric("Margem média do recorte", pct(media), border=True,
          delta=f"piso de falso campeão: {pct(limite_margem)}", delta_color="off", delta_arrow="off",
          help="Margem de contribuição ÷ receita líquida de todos os produtos do recorte.")

# --- dispersão volume × margem % ---------------------------------------------------------------
df["grupo"] = np.where(df.falso_campeao, "Falso campeão", "Classe " + df.classe_abc)
graf = df.assign(**{
    "Produto": df.id_produto + " · " + df.descricao,
    "Volume": df.volume.map(num), "Margem %": df.margem_pct.map(pct),
    "Receita líquida": df.receita_liquida.map(brl), "Margem": df.margem.map(brl),
})
grupos = ["Classe A", "Classe B", "Classe C", "Falso campeão"]
# o vermelho é reservado ao falso campeão; A, B e C são tons da mesma família, do forte ao neutro
cores = {"Classe A": "#5B5BD6", "Classe B": "#A5A8EE", "Classe C": "#B9BAC6", "Falso campeão": "#DC2626"}
with st.container(border=True):
    st.header("Volume × margem % por produto")
    st.caption("O quadrante inferior direito concentra o que vende muito e rende pouco.")
    st.echarts_chart(
        {
            "legend": {"top": 0},
            "tooltip": {"trigger": "item"},
            "dataset": [{"source": graf}] + [
                {"transform": {"type": "filter", "config": {"dimension": "grupo", "=": g}}} for g in grupos
            ],
            "grid": {"left": 60, "right": 30, "top": 40},
            "xAxis": {"type": "log", "name": "Volume vendido (unidades, escala logarítmica)", "nameLocation": "middle",
                      "nameGap": 28, "min": "dataMin", "axisLabel": {"formatter": "compact"}},
            "yAxis": {"name": "Margem %", "axisLabel": {"formatter": "percent"}, "scale": True},
            "series": [
                {
                    "type": "scatter", "name": g, "datasetIndex": i + 1, "symbolSize": 16 if g == "Falso campeão" else 9,
                    "encode": {"x": "volume", "y": "margem_pct", "tooltip": ["Produto", "categoria", "Volume", "Margem %", "Receita líquida"]},
                    "itemStyle": {"color": cores[g]},
                    **({
                        "markLine": {"symbol": "none", "silent": True, "precision": 6,
                                     "lineStyle": {"color": "#71727F", "type": "dashed"}, "data": [
                            {"yAxis": limite_margem, "label": {"formatter": "50% da margem média"}},
                            {"xAxis": limite_volume, "label": {"formatter": "top 20% em volume"}},
                        ]},
                    } if g == "Classe A" else {}),
                }
                for i, g in enumerate(grupos)
            ],
        },
        alt=f"Dispersão de volume e margem percentual: {len(falsos)} falsos campeões vendem muito e ficam abaixo de "
            f"{pct(limite_margem)} de margem",
        height=420,
    )

# --- tabela ABC --------------------------------------------------------------------------------
st.header("Curva ABC por produto")
f1, f2 = st.columns([2, 1])
classes = f1.segmented_control("Classe", ["A", "B", "C"], selection_mode="multi", default=["A", "B", "C"], key="classes")
so_falsos = f2.toggle("Só falsos campeões", key="so_falsos")

tab = df[df.classe_abc.isin(classes or [])]
if so_falsos:
    tab = tab[tab.falso_campeao]
tab = tab.sort_values("rank_margem").assign(
    falso_campeao=lambda t: np.where(t.falso_campeao, "Sim", ""))[
    ["rank_margem", "classe_abc", "falso_campeao", "id_produto", "descricao", "volume",
     "rank_volume", "receita_liquida", "margem", "margem_pct", "perc_acumulado"]]
st.dataframe(
    tab, hide_index=True, height=420,
    alt="Produtos ordenados pela margem de contribuição, com classe ABC e indicação de falso campeão",
    column_config={
        "rank_margem": st.column_config.NumberColumn("# margem", format="%d", width=72),
        "classe_abc": st.column_config.TextColumn("Classe", width=62),
        "falso_campeao": st.column_config.TextColumn("Falso campeão", width=108),
        "id_produto": st.column_config.TextColumn("Código", width=68),
        "descricao": st.column_config.TextColumn("Produto"),
        "volume": st.column_config.NumberColumn("Volume", format="localized", width=76),
        "rank_volume": st.column_config.NumberColumn("# volume", format="%d", width=74),
        "receita_liquida": st.column_config.NumberColumn("Receita líquida", format="localized", width=112),
        "margem": st.column_config.NumberColumn("Margem", format="localized", width=88),
        "margem_pct": st.column_config.NumberColumn("Margem %", format="percent", width=82),
        "perc_acumulado": st.column_config.NumberColumn("% acum. margem", format="percent", width=124),
    },
)
st.caption(f"{num(len(tab))} de {num(len(df))} produtos. Valores em reais; margem % sobre a receita líquida do produto.")
