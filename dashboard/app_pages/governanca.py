"""Governança e qualidade: o que o usuário enxerga (RLS), quarentena, conciliação entre camadas e margem."""
import pandas as pd
import streamlit as st

import dados
from contexto import atual
from formatos import num, pct

ctx = atual()

st.title("Governança e qualidade")
st.caption("O que foi carregado, o que ficou em quarentena e quem pode ver o quê.")

carga = dados.ultima_carga(ctx.email)
diretoria = ctx.perfil == "Diretoria"

# --- acesso aplicado ---------------------------------------------------------------------------
acesso = dados.meu_acesso(ctx.email, ctx.carga)
visiveis = dados.linhas_visiveis(ctx.email, ctx.carga)
c1, c2, c3 = st.columns(3)
c1.metric("Perfil", (ctx.perfil or "Sem acesso").replace("_", " "), border=True,
          help="Vem de gold.dim_seguranca_rls, que o papel de leitura do dashboard não consegue ler diretamente.")
c2.metric("Filiais liberadas", ", ".join(acesso.filial) if len(acesso) else "Nenhuma", border=True)
c3.metric("Linhas de venda visíveis", num(visiveis), border=True,
          help="count(*) de gold.fato_vendas na sessão deste usuário, já filtrado pelo RLS do PostgreSQL.")
if ctx.perfil is None:
    st.warning("E-mail sem cadastro de acesso: o banco não devolve nenhuma linha. A regra falha fechada, "
               "e não aberta.", icon=":material/lock:")

# --- carga e conciliação entre camadas ---------------------------------------------------------
st.header("Última carga")
duracao = (carga["finalizado_em"] - carga["iniciado_em"]).total_seconds()
concluida = pd.Timestamp(carga["finalizado_em"])
if concluida.tzinfo is not None:                      # o banco guarda em UTC; a tela mostra o horário de Brasília
    concluida = concluida.tz_convert("America/Sao_Paulo")
st.markdown(f"**{str(carga['status']).capitalize()}** em {concluida:%d/%m/%Y às %H:%M} · "
            f"duração de {duracao:.0f} s · carga `{ctx.carga}`")

linhas = dados.linhas_por_camada(ctx.email, ctx.carga)
aud = dados.auditoria(ctx.email, ctx.carga)

if linhas.empty:
    st.info("Totais por camada descrevem a carga inteira e ficam restritos à Diretoria, assim como os erros de "
            "cadastro sem filial. A quarentena abaixo mostra só as filiais liberadas para você.",
            icon=":material/visibility_off:")
else:
    st.markdown("**Conciliação Bronze → Silver**: toda linha que entra sai na Silver ou fica registrada.")
    bronze = linhas[linhas.camada == "BRONZE"].set_index("tabela").linhas
    silver = linhas[linhas.camada == "SILVER"].set_index("tabela").linhas
    saiu = aud[aud.acao.isin(["QUARENTENA", "REMOVIDO"])].groupby("tabela_origem").registros.sum()
    rows = []
    for tabela, n_bronze in bronze.items():
        destino = tabela.removeprefix("erp_")
        n_silver = int(silver.get(destino, 0))
        n_saiu = int(saiu.get(tabela, 0))
        corrigidas = n_silver - (int(n_bronze) - n_saiu)       # linhas criadas por correção (ex.: custo de mês ausente)
        rows.append({"Origem (Bronze)": tabela, "Bronze": int(n_bronze), "Quarentena ou removidas": n_saiu,
                     "Criadas por correção": corrigidas, "Silver": n_silver,
                     "Confere": "Sim" if n_silver == int(n_bronze) - n_saiu + corrigidas else "Não"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, alt="Conciliação de linhas entre as camadas Bronze e Silver",
                 column_config={c: st.column_config.NumberColumn(format="localized")
                                for c in ("Bronze", "Quarentena ou removidas", "Criadas por correção", "Silver")})

# --- quarentena --------------------------------------------------------------------------------
MOTIVOS = {
    "pedido_status_anterior_substituido": "Status de pedido substituído",
    "item_duplicado": "Item duplicado",
    "valor_unitario_nao_positivo": "Preço zero ou negativo",
    "valor_unitario_nulo": "Preço nulo",
    "id_produto_nulo": "Produto nulo",
    "categoria_nao_reconhecida": "Categoria não reconhecida",
    "pedido_invalido_ou_ausente": "Pedido inválido ou ausente",
    "competencia_ausente_preenchida": "Custo de mês ausente preenchido",
    "data_pedido_invalida_sem_alternativa": "Data inválida, sem alternativa",
    "data_pedido_invalida_imputada": "Data inválida, imputada",
    "item_origem_inexistente": "Devolução sem item de origem",
}


def motivo_legivel(codigo: str) -> str:
    return MOTIVOS.get(codigo, codigo.replace("_", " ").capitalize())

st.header("Quarentena e correções")
if aud.empty:
    st.info("Nenhum registro de auditoria nas filiais liberadas para este usuário.")
else:
    esq, dir_ = st.columns([3, 2])
    with esq.container(border=True):
        legivel = aud.assign(motivo=aud.motivo.map(motivo_legivel))
        ordem = legivel.groupby("motivo").registros.sum().sort_values()
        por_motivo = (legivel.assign(severidade=legivel.severidade.map({"CRITICO": "Crítico", "AVISO": "Aviso"}))
                      .pivot_table(index="motivo", columns="severidade", values="registros", aggfunc="sum", fill_value=0)
                      .reindex(ordem.index).reset_index())
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "legend": {"top": 0},
                "dataset": {"source": por_motivo},
                "grid": {"left": 215, "right": 24, "top": 36},
                "xAxis": {"axisLabel": {"formatter": "compact"}},
                "yAxis": {"type": "category"},
                "series": [{"type": "bar", "stack": "t", "name": s, "encode": {"x": s, "y": "motivo"},
                            "itemStyle": {"color": cor}}
                           for s, cor in (("Crítico", "#DC2626"), ("Aviso", "#CA8A04")) if s in por_motivo],
            },
            alt="Registros por motivo: status antigos e duplicidades somam mais; os erros críticos vão para a quarentena",
            height=60 + 28 * aud.motivo.nunique(),
        )
    with dir_:
        resumo = aud.groupby("acao").registros.sum()
        st.metric("Em quarentena", num(resumo.get("QUARENTENA", 0)), border=True,
                  help="Registros críticos que não entram na Silver, guardados na auditoria com o motivo.")
        st.metric("Removidos (duplicidades e status antigos)", num(resumo.get("REMOVIDO", 0)), border=True)
        st.metric("Corrigidos ou imputados", num(resumo.get("CORRIGIDO", 0)), border=True)
    with st.expander("Detalhe por tabela de origem e motivo"):
        st.dataframe(aud, hide_index=True,
                     alt="Registros de auditoria por tabela, motivo, ação e severidade",
                     column_config={"tabela_origem": "Tabela de origem", "motivo": "Motivo", "acao": "Ação",
                                    "severidade": "Severidade",
                                    "registros": st.column_config.NumberColumn("Registros", format="localized")})

# --- reconciliação de margem -------------------------------------------------------------------
st.header("Reconciliação de margem")
rec = dados.reconciliacao(ctx.email, ctx.carga)
if rec.empty:
    st.info("Sem dados para reconciliar.")
else:
    st.caption("Margem de contribuição % como cada filial declarava (imposto e devolução do seu jeito) "
               "contra a margem com a regra única da Gold.")
    graf = rec.assign(**{"Declarada": rec.margem_pct_declarada.map(pct), "Padronizada": rec.margem_pct_padrao.map(pct),
                         "Diferença": ((rec.margem_pct_padrao - rec.margem_pct_declarada) * 100).map(
                             lambda v: f"{num(v, 1)} p.p.")})
    with st.container(border=True):
        st.echarts_chart(
            {
                "legend": {"top": 0},
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "dataset": {"source": graf},
                "xAxis": {"type": "category"},
                "yAxis": {"axisLabel": {"formatter": "percent"}},      # barras partem do zero, sem exagerar a diferença
                "series": [
                    {"type": "bar", "name": "Declarada pela filial",
                     "label": {"show": True, "position": "top", "formatter": "{@Declarada}"},
                     "encode": {"x": "filial", "y": "margem_pct_declarada", "tooltip": ["Declarada", "Diferença"]}},
                    {"type": "bar", "name": "Padronizada (regra única)",
                     "label": {"show": True, "position": "top", "formatter": "{@Padronizada}"},
                     "encode": {"x": "filial", "y": "margem_pct_padrao", "tooltip": ["Padronizada"]}},
                ],
            },
            alt="Margem declarada pelas filiais contra a margem padronizada; a diferença muda a comparação entre filiais",
            height=280,
        )

# --- linhagem ----------------------------------------------------------------------------------
with st.expander("Linhagem dos dados"):
    st.graphviz_chart(
        """digraph {
            rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#EEF", fontsize=11];
            erp [label="ERP por filial\\n(CSV, três formatos)"];
            apoio [label="Metas, produtos, clientes\\ne custos (xlsx/csv)"];
            bronze [label="Bronze\\ntexto + metadados de carga"];
            silver [label="Silver\\ntipada, deduplicada"];
            quar [label="governanca.tb_auditoria_erros\\n(quarentena e correções)", fillcolor="#FDE"];
            gold [label="Gold\\nesquema estrela + RLS"];
            dash [label="Dashboard\\n(papel só de leitura)"];
            erp -> bronze; apoio -> bronze; bronze -> silver; silver -> gold; gold -> dash;
            silver -> quar [style=dashed];
        }""",
        alt="Fluxo: ERP e arquivos de apoio, Bronze, Silver, Gold e dashboard, com a quarentena saindo da Silver",
    )
