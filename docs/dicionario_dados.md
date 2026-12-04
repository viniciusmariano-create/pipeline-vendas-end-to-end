# Dicionário de dados

Dados sintéticos de uma distribuidora fictícia. Valores monetários em reais.

## Regras e métricas

| Métrica | Definição | Onde está |
|---|---|---|
| Receita bruta | `quantidade × valor_unitario` | `gold.fato_vendas.receita_bruta` |
| Desconto | Desconto do item, como veio da origem | `fato_vendas.desconto` |
| Devolução | Valor devolvido, ao preço líquido de desconto do item original | `fato_vendas.devolucao` |
| Imposto | `alíquota da categoria × (receita bruta − desconto)`. Estornado nas devoluções | `fato_vendas.imposto` |
| **Receita líquida** | `receita bruta − desconto − devolução − imposto` | coluna calculada `fato_vendas.receita_liquida` |
| CMV | `quantidade × custo unitário vigente no mês do pedido`. Estornado nas devoluções | `fato_vendas.cmv` |
| Frete | Frete do item, como veio da origem | `fato_vendas.frete` |
| Comissão | `% do canal × (receita bruta − desconto)`. Estornada nas devoluções | `fato_vendas.comissao` |
| **Margem de contribuição** | `receita líquida − CMV − frete − comissão` | coluna calculada `fato_vendas.margem_contribuicao` |
| Margem de contribuição % | `margem de contribuição ÷ receita líquida` | `vw_resumo_mensal.margem_pct` |
| **Atingimento de meta** | `receita líquida ÷ meta de receita`. Meta zerada ou ausente dá nulo, nunca erro | `vw_resumo_mensal.atingimento_meta` |
| **Curva ABC** | Produtos ordenados pela margem. A: acumulado antes do produto abaixo de 80% da margem positiva; B: abaixo de 95%; C: o resto. Margem ≤ 0 é C | `fn_rentabilidade_produto` |
| Falso campeão | Entre os 20% de maior volume, com margem % abaixo de metade da média do recorte | `fn_rentabilidade_produto.falso_campeao` |

Só entram na receita pedidos com status `FATURADO` ou `ENTREGUE`. `CANCELADO` e `ABERTO` ficam de fora.

## Gold (`gold`)

### Dimensões

| Tabela | Coluna | Descrição |
|---|---|---|
| `dim_calendario` | `id_data` (PK) | Data. Cobre dez/2024 a dez/2026 |
| | `ano`, `trimestre`, `mes`, `nome_mes`, `ano_mes`, `primeiro_dia_mes`, `dia` | Partes da data. `ano_mes` (`AAAA-MM`) ordena cronologicamente |
| | `dia_semana`, `nome_dia_semana`, `eh_dia_util` | 1 = segunda a 7 = domingo. Dia útil é de segunda a sexta, sem feriados |
| `dim_filial` | `id_filial` (PK), `filial`, `sigla`, `regiao`, `uf_sede` | Sudeste, Sul e Nordeste |
| `dim_canal` | `id_canal` (PK), `canal`, `comissao_pct` | Representante, E-commerce B2B e Televendas |
| `dim_produto` | `id_produto` (PK), `descricao`, `categoria`, `subcategoria`, `unidade` | Catálogo de 126 produtos em 6 categorias |
| | `aliquota_imposto` | Alíquota da categoria, usada na regra única de imposto |
| `dim_cliente` | `id_cliente` (PK), `cnpj_formatado`, `razao_social`, `segmento`, `cidade`, `uf`, `regiao` | Cidade e UF padronizadas |
| | `id_filial` (FK) | Filial que atende o cliente |
| `dim_vendedor` | `id_vendedor` (PK), `nome`, `ativo` | |
| | `id_filial` (FK), `id_canal` (FK) | Filial e canal em que atua |
| `dim_seguranca_rls` | `id_regra` (PK), `email_usuario`, `perfil`, `id_filial` | Regras de acesso. `Diretoria` não tem filial; `Gerente_Regional` exige uma. Um e-mail pode ter várias filiais |

### Fatos

**`fato_vendas`**: uma linha por item vendido (`tipo_movimento = 'VENDA'`) ou item devolvido (`'DEVOLUCAO'`).

| Coluna | Descrição |
|---|---|
| `sk_venda` (PK) | Chave substituta |
| `tipo_movimento` | `VENDA` ou `DEVOLUCAO`. A devolução é uma linha própria, na data da devolução |
| `num_pedido`, `num_item` | Pedido e item. Na devolução, apontam para o item de origem |
| `num_devolucao` | Número da devolução (nulo nas vendas) |
| `id_data`, `id_produto`, `id_cliente`, `id_vendedor`, `id_filial`, `id_canal` | Chaves das dimensões |
| `quantidade`, `quantidade_devolvida` | Unidades vendidas ou devolvidas na linha |
| `valor_unitario`, `custo_unitario` | Preço praticado e custo vigente no mês |
| `receita_bruta`, `desconto`, `devolucao`, `imposto`, `cmv`, `frete`, `comissao` | Componentes da margem. Imposto, CMV e comissão são negativos nas devoluções (estorno) |
| `receita_liquida`, `margem_contribuicao` | Colunas calculadas e armazenadas |
| `imposto_declarado_filial`, `devolucao_declarada_filial` | Como a filial calculava, guardado só para a reconciliação de margem |

**`fato_metas`**: uma linha por mês e vendedor. Chave `(id_data, id_vendedor)`; `id_data` é o primeiro dia do mês.
Colunas: `id_filial`, `meta_receita`.

### Views e funções

| Objeto | O que entrega |
|---|---|
| `vw_resumo_mensal` | Por mês e filial: componentes da margem, `margem_pct`, `meta_receita` e `atingimento_meta` |
| `fn_rentabilidade_produto(p_ini, p_fim, p_id_filial, p_categoria)` | Por produto no recorte: volume, receita líquida, margem, ranks, % acumulado, `classe_abc` e `falso_campeao` |
| `vw_curva_abc_produto` | A função acima aplicada a todo o período |
| `vw_reconciliacao_margem` | Por filial: imposto e margem % declarados contra os padronizados |
| `fn_usuario_atual()`, `fn_eh_diretoria()`, `fn_filiais_permitidas()`, `fn_meu_acesso()` | Identidade e acesso usados pelas políticas de RLS e pela página de governança |

## Governança (`governanca`)

| Tabela | Descrição |
|---|---|
| `tb_controle_carga` | Uma linha por execução: `carga_id`, `iniciado_em`, `finalizado_em`, `status` (`EM_ANDAMENTO`, `SUCESSO`, `FALHA`) e `observacao` |
| `tb_linhas_por_tabela` | Linhas por camada e tabela em cada carga (linhagem). Visível só para a Diretoria |
| `tb_auditoria_erros` | Quarentena e correções. Colunas: `carga_id`, `camada`, `tabela_origem`, `chave_registro`, `id_filial` (nulo em erro de cadastro), `motivo`, `severidade` (`CRITICO` ou `AVISO`), `acao` (`QUARENTENA`, `CORRIGIDO` ou `REMOVIDO`), `detalhe` e `registro` (JSON com o original) |

### Motivos de auditoria

| Motivo | Ação | Severidade |
|---|---|---|
| `item_duplicado` | Removido | Aviso |
| `pedido_status_anterior_substituido` | Removido | Aviso |
| `valor_unitario_nulo`, `valor_unitario_nao_positivo` | Quarentena | Crítico |
| `id_produto_nulo` | Quarentena | Crítico |
| `pedido_invalido_ou_ausente` | Quarentena | Crítico |
| `data_pedido_invalida_sem_alternativa` | Quarentena | Crítico |
| `data_pedido_invalida_imputada` | Corrigido | Aviso |
| `competencia_ausente_preenchida` | Corrigido | Aviso |
| `item_origem_inexistente` (devolução) | Quarentena | Crítico |

## Bronze e Silver

**Bronze** (`bronze`): uma tabela por arquivo de origem (`erp_pedidos`, `erp_itens_pedido`, `erp_devolucoes`,
`clientes`, `produtos`, `custos_mensais`, `vendedores`, `metas`), todas as colunas em texto, mais
`_arquivo_origem`, `_linha_origem`, `_carga_id` e `_carregado_em`.

**Silver** (`silver`): as mesmas entidades tipadas, com chaves primárias, estrangeiras e `CHECK` (`quantidade > 0`,
`valor_unitario > 0`), mais as referências `ref_filiais`, `ref_canais`, `ref_aliquotas` e `ref_cidades`, carregadas
de `data/referencia/`. Em `pedidos`, `data_pedido_imputada` indica que a data veio do primeiro status.
Em `custos_mensais`, `preenchido` indica custo herdado de um mês anterior.
