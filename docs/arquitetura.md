# Arquitetura

## Fluxo de uma carga

`python -m src.pipeline.run_pipeline` executa tudo em **uma única transação**: se qualquer etapa falhar,
o banco volta ao estado anterior e a carga fica registrada como `FALHA` em `governanca.tb_controle_carga`.

```mermaid
sequenceDiagram
    participant O as run_pipeline
    participant B as Bronze
    participant S as Silver
    participant G as Gold
    participant A as governanca
    O->>A: abre a carga (EM_ANDAMENTO)
    O->>B: lê CSV/XLSX no formato de cada filial e grava como texto
    O->>S: tipa, padroniza e remove duplicatas
    S-->>A: quarentena e correções (tb_auditoria_erros)
    O->>G: dimensões, fatos e colunas calculadas
    O->>G: views de métricas, RLS e privilégios do bi_leitor
    O->>A: linhas por camada e status SUCESSO
```

| Etapa | Código | Responsabilidade |
|---|---|---|
| Geração | `src/pipeline/gerar_dados.py` | Base sintética com sujeira proposital e gabarito em `manifesto_geracao.json` |
| Bronze | `src/pipeline/bronze.py`, `sql/10_bronze.sql` | Ingestão sem alterar o conteúdo, com `_arquivo_origem`, `_linha_origem`, `_carga_id`, `_carregado_em` |
| Silver | `src/pipeline/silver.py`, `src/pipeline/regras.py`, `sql/20_silver.sql` | Tipagem, padronização, deduplicação e quarentena |
| Gold | `src/pipeline/gold.py`, `sql/30_gold.sql` | Esquema estrela e regras de negócio |
| Métricas | `sql/40_metricas.sql` | Views e função de rentabilidade com Curva ABC |
| Segurança | `sql/50_rls.sql` | Políticas de RLS, funções de identidade e privilégios |

## Camadas

**Bronze** guarda o dado como chegou: tudo em texto, uma tabela por arquivo de origem, mais colunas de controle.
Se uma regra da Silver mudar, dá para reprocessar sem pedir o arquivo de novo.

**Silver** é o único lugar onde se decide o que é erro. Regras principais:

- Itens duplicados (mesmo pedido e item exportados mais de uma vez) viram uma linha só, e a remoção é auditada.
- Pedido exportado com histórico de status fica com o status mais recente; os anteriores são auditados.
- Preço nulo, zero ou negativo, `id_produto` nulo e pedido ausente vão para **quarentena** e não entram.
- Data inválida (`31/02`, `0000-00-00`) é imputada com a data do primeiro status quando existe; sem alternativa, o pedido vai para quarentena.
- CNPJ sem formatação, cidades com grafias diferentes, canais e segmentos escritos de vários jeitos são padronizados por dicionários em `regras.py` e pela tabela de cidades de referência.
- Mês de custo ausente herda o último custo conhecido e fica marcado (`preenchido`).
- Devolução que aponta para um item inexistente vai para quarentena.

**Gold** só recebe dado que passou pela Silver. A regra de negócio é uma só para as três filiais
(veja o [dicionário de dados](dicionario_dados.md)).

## Esquema estrela

```mermaid
erDiagram
    dim_calendario ||--o{ fato_vendas : id_data
    dim_calendario ||--o{ fato_metas : id_data
    dim_produto ||--o{ fato_vendas : id_produto
    dim_cliente ||--o{ fato_vendas : id_cliente
    dim_vendedor ||--o{ fato_vendas : id_vendedor
    dim_vendedor ||--o{ fato_metas : id_vendedor
    dim_filial ||--o{ fato_vendas : id_filial
    dim_filial ||--o{ fato_metas : id_filial
    dim_filial ||--o{ dim_cliente : id_filial
    dim_filial ||--o{ dim_vendedor : id_filial
    dim_canal ||--o{ fato_vendas : id_canal
    dim_canal ||--o{ dim_vendedor : id_canal
    dim_filial ||--o{ dim_seguranca_rls : id_filial

    fato_vendas {
        bigint sk_venda PK
        text tipo_movimento "VENDA ou DEVOLUCAO"
        text num_pedido
        int num_item
        numeric receita_bruta
        numeric receita_liquida "calculada"
        numeric margem_contribuicao "calculada"
    }
    fato_metas {
        date id_data "1o dia do mes"
        text id_vendedor
        numeric meta_receita
    }
    dim_seguranca_rls {
        text email_usuario
        text perfil "Diretoria ou Gerente_Regional"
        smallint id_filial
    }
```

As duas tabelas fato têm granularidades diferentes (item do pedido; mês por vendedor) e **não se ligam entre si**:
quem as une são as dimensões. Todos os relacionamentos são 1:N, sem muitos-para-muitos.
`dim_seguranca_rls` não se relaciona com os fatos por chave: ela é consultada pelas políticas de RLS.

## Segurança em camadas

```mermaid
flowchart LR
    U["Usuário escolhido<br/>no dashboard"] --> C["consultar_como(email)<br/>set_config na transação"]
    C --> P["Política RLS na tabela<br/>id_filial IN fn_filiais_permitidas()"]
    P --> F[("fato_vendas<br/>fato_metas<br/>dim_cliente, dim_vendedor, dim_filial")]
    P -.-> R["dim_seguranca_rls<br/>(só via função SECURITY DEFINER)"]
```

- O papel `bi_leitor` não é superusuário, não tem `BYPASSRLS`, só tem `SELECT` e não lê `dim_seguranca_rls`.
- As views de métricas usam `security_invoker = true`, então herdam o RLS de quem consulta. A função
  `fn_rentabilidade_produto` não é `SECURITY DEFINER`, pelo mesmo motivo.
- A identidade vale só dentro da transação (`set_config(..., true)`): não "sobra" para a próxima consulta que
  reaproveitar a conexão do pool. Um teste cobre isso com um pool de uma única conexão.
- O dono das tabelas (usado pelo ETL) não passa pelo RLS: sem `FORCE ROW LEVEL SECURITY`, é o desenho.
- Auditoria: o gerente vê os erros da sua filial. Erros de cadastro, sem filial, e os totais de linhas por
  camada (que descrevem a carga inteira) ficam só com a Diretoria.

## Dashboard

`dashboard/streamlit_app.py` guarda o seletor de usuário e os filtros, monta um contexto (usuário, carga,
período, filial) e navega entre as três páginas em `dashboard/app_pages/`. Toda consulta passa por
`dashboard/dados.py`, que usa o papel de leitura com a identidade do usuário. O e-mail e o id da carga entram na
chave do cache: o resultado de uma pessoa nunca é servido a outra, e uma carga nova invalida o cache sozinha.
