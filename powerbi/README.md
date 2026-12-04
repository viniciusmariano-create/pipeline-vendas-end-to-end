# Versão Power BI (referência)

> **Status: não validada no Power BI Desktop.** O dashboard que roda neste projeto é o do Streamlit
> (`dashboard/`). Esta pasta traz o que seria necessário para montar a mesma análise no Power BI. As fórmulas
> espelham as regras do SQL, mas ninguém abriu o Power BI Desktop para conferi-las. Quem validar pode remover esta
> marca.

| Arquivo | O que tem |
|---|---|
| [`medidas.dax`](medidas.dax) | Receita bruta, receita líquida, CMV, margem de contribuição, atingimento de meta, Curva ABC pela margem e falso campeão |
| [`rls.md`](rls.md) | Desenho do RLS dinâmico com `USERPRINCIPALNAME()` e como testar |

## Conexão

1. *Obter dados → PostgreSQL*, no modo **Importação**.
2. Carregue do esquema `gold`: `fato_vendas`, `fato_metas`, `dim_calendario`, `dim_produto`, `dim_cliente`,
   `dim_vendedor`, `dim_filial`, `dim_canal` e `dim_seguranca_rls`.
3. Para a página de governança, carregue também `governanca.tb_controle_carga` e `governanca.tb_auditoria_erros`.
4. Use um usuário de leitura, nunca o dono do esquema.

No PostgreSQL, o RLS nativo só filtra quando a sessão informa o usuário (`set_config`), o que o conector padrão do
Power BI não faz. Por isso, no Power BI, a regra é refeita no modelo (veja `rls.md`).

## Modelo

Esquema estrela como no [diagrama de arquitetura](../docs/arquitetura.md): relações 1:N, filtro em um só sentido,
sem muitos-para-muitos. Marque `dim_calendario` como tabela de datas.

## Páginas sugeridas

As mesmas três do Streamlit:

1. **Visão executiva**: cartões de Receita Líquida, Margem de Contribuição % e Atingimento de Meta; colunas de
   Receita Líquida e linha de Meta por `dim_calendario[ano_mes]`; segmentação por filial e período.
2. **Rentabilidade e Curva ABC**: dispersão com `Volume Líquido` no eixo X, `Margem de Contribuição %` no Y,
   `dim_produto[descricao]` em detalhes e `Classe ABC` na legenda; tabela com produto, `Classe ABC` e `Falso Campeão`.
3. **Governança e qualidade**: última carga e quarentena por motivo (de `tb_auditoria_erros`) e a tabela de acesso do usuário atual.
