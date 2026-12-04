"""Visão executiva: receita líquida, margem e atingimento de meta."""
import pandas as pd
import streamlit as st

import dados
from contexto import atual
from formatos import brl, mes_label, num, pct, pontos, variacao

ctx = atual()

st.title("Visão executiva")
st.caption(f"{ctx.filial} · {ctx.periodo.lower()} · receita reconhecida em pedidos faturados ou entregues")

if ctx.sem_dados:
    st.warning("Este usuário não enxerga nenhuma linha. Sem cadastro de acesso, o banco responde vazio (falha fechada).",
               icon=":material/lock:")
    st.stop()

atu = dados.resumo(ctx.email, ctx.carga, ctx.ini, ctx.fim, ctx.id_filial)
ant = dados.resumo(ctx.email, ctx.carga, ctx.ini_ant, ctx.fim_ant, ctx.id_filial) if ctx.ini_ant else None
mensal = dados.mensal(ctx.email, ctx.carga, ctx.ini, ctx.fim, ctx.id_filial)
delta = ctx.comparacao

# --- indicadores -------------------------------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
c1.metric("Receita líquida", brl(atu["receita_liquida"]), border=True,
          delta=variacao(atu["receita_liquida"], ant and ant["receita_liquida"]), delta_description=delta,
          chart_data=mensal.receita_liquida.tolist(), chart_type="line",
          help="Receita bruta − descontos − devoluções − impostos (regra única de imposto por categoria).")
c2.metric("Margem de contribuição", brl(atu["margem"]), border=True,
          delta=variacao(atu["margem"], ant and ant["margem"]), delta_description=delta,
          chart_data=mensal.margem.tolist(), chart_type="line",
          help="Receita líquida − CMV − frete − comissão.")
c3.metric("Margem de contribuição %", pct(atu["margem_pct"]), border=True,
          delta=pontos(atu["margem_pct"], ant and ant["margem_pct"]), delta_description=delta,
          chart_data=mensal.margem_pct.fillna(0).tolist(), chart_type="line",
          help="Margem de contribuição sobre a receita líquida.")
c4.metric("Atingimento da meta", pct(atu["atingimento"]), border=True,
          delta=pontos(atu["atingimento"], ant and ant["atingimento"]), delta_description=delta,
          chart_data=mensal.atingimento.fillna(0).tolist(), chart_type="line",
          help=f"Receita líquida ÷ meta de receita ({brl(atu['meta'])} no período).")

# --- evolução mensal ---------------------------------------------------------------------------
graf = pd.DataFrame({
    "Mês": mensal.mes.map(mes_label),
    "receita_liquida": mensal.receita_liquida,
    "meta_receita": mensal.meta_receita,
    "margem_pct": mensal.margem_pct,
    "Receita líquida": mensal.receita_liquida.map(brl),
    "Meta": mensal.meta_receita.map(brl),
    "Atingimento": mensal.atingimento.map(pct),
    "Margem %": mensal.margem_pct.map(pct),
})
esq, dir_ = st.columns([3, 2])
with esq.container(border=True):
    st.subheader("Receita líquida × meta")
    st.echarts_chart(
        {
            "legend": {"top": 0},
            "tooltip": {"trigger": "axis"},
            "dataset": {"source": graf},
            "xAxis": {"type": "category"},
            "yAxis": {"axisLabel": {"formatter": "compact"}},
            "series": [
                {"type": "bar", "name": "Receita líquida",
                 "encode": {"x": "Mês", "y": "receita_liquida", "tooltip": ["Receita líquida", "Atingimento"]}},
                {"type": "line", "name": "Meta", "symbol": "circle", "symbolSize": 6,
                 "encode": {"x": "Mês", "y": "meta_receita", "tooltip": ["Meta"]}},
            ],
        },
        alt=f"Receita líquida mensal contra a meta, atingimento de {pct(atu['atingimento'])} no período",
        height=320,
    )
with dir_.container(border=True):
    st.subheader("Margem de contribuição %")
    media = atu["margem_pct"]
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis"},
            "dataset": {"source": graf},
            "xAxis": {"type": "category"},
            "yAxis": {"scale": True, "axisLabel": {"formatter": "percent"}},
            "series": [{
                "type": "line", "name": "Margem %", "symbol": "circle", "symbolSize": 6,
                "encode": {"x": "Mês", "y": "margem_pct", "tooltip": ["Margem %"]},
                "markLine": {"symbol": "none", "data": [{"yAxis": media, "name": "Média do período"}],
                             "label": {"formatter": f"média {pct(media)}", "position": "insideEndTop"}},
            }],
        },
        alt=f"Margem de contribuição mensal em torno da média de {pct(media)}",
        height=320,
    )

# --- cortes ------------------------------------------------------------------------------------
filiais = dados.por_filial(ctx.email, ctx.carga, ctx.ini, ctx.fim)
comparar_filiais = ctx.id_filial is None and len(filiais) > 1      # com uma só filial, o corte por filial não diz nada
if comparar_filiais:
    esq, dir_ = st.columns(2)
    with esq.container(border=True):
        st.subheader("Atingimento da meta por filial")
        filiais = filiais.sort_values("atingimento", ascending=False)
        fi = filiais.assign(**{
            "Atingimento": filiais.atingimento.map(pct), "Margem %": filiais.margem_pct.map(pct),
            "Receita líquida": filiais.receita_liquida.map(brl), "Meta": filiais.meta_receita.map(brl),
        })
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "dataset": {"source": fi},
                "grid": {"left": 90},
                "xAxis": {"axisLabel": {"formatter": "percent"}, "max": max(1.1, float(fi.atingimento.max()) + 0.05)},
                "yAxis": {"type": "category", "inverse": True},
                "series": [{
                    "type": "bar", "name": "Atingimento",
                    "encode": {"x": "atingimento", "y": "filial",
                               "tooltip": ["Atingimento", "Receita líquida", "Meta", "Margem %"]},
                    "label": {"show": True, "position": "right", "formatter": "{@Atingimento}"},
                    "markLine": {"symbol": "none", "data": [{"xAxis": 1}], "label": {"formatter": "meta"}},
                }],
            },
            alt="Atingimento da meta por filial, comparado com a linha de 100%",
            height=220,
        )
else:
    dir_ = st.container()

canais = dados.por_canal(ctx.email, ctx.carga, ctx.ini, ctx.fim, ctx.id_filial)
with dir_.container(border=True):
    st.subheader("Receita líquida e margem por canal")
    ca = canais.assign(**{"Receita líquida": canais.receita_liquida.map(brl), "Margem %": canais.margem_pct.map(pct)})
    st.echarts_chart(
        {
            "legend": {"top": 0},
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "dataset": {"source": ca},
            "xAxis": {"type": "category"},
            "yAxis": [{"axisLabel": {"formatter": "compact"}},
                      {"axisLabel": {"formatter": "percent"}, "splitLine": {"show": False}, "scale": True}],
            "series": [
                {"type": "bar", "name": "Receita líquida",
                 "encode": {"x": "canal", "y": "receita_liquida", "tooltip": ["Receita líquida", "Margem %"]}},
                # só marcadores: canais não têm ordem, então ligar os pontos com uma linha sugeriria tendência
                {"type": "line", "name": "Margem %", "yAxisIndex": 1, "symbol": "diamond", "symbolSize": 12,
                 "lineStyle": {"width": 0},
                 "encode": {"x": "canal", "y": "margem_pct", "tooltip": ["Margem %"]}},
            ],
        },
        alt="Receita líquida por canal de venda, com a margem percentual de cada canal",
        height=220,
    )

st.caption(
    "Margem de contribuição = receita líquida − CMV (custo vigente no mês) − frete − comissão do canal. "
    "O imposto segue uma regra única por categoria, no lugar do cálculo de cada filial."
)
