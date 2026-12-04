# Pipeline end-to-end de vendas: do dado sujo ao dashboard com acesso por filial

[![CI](https://github.com/viniciusmariano-create/pipeline-vendas-end-to-end/actions/workflows/ci.yml/badge.svg)](https://github.com/viniciusmariano-create/pipeline-vendas-end-to-end/actions/workflows/ci.yml)

Um dashboard bonito com dado sujo ou sem controle de acesso só espalha decisão errada mais rápido.
Este projeto monta o caminho inteiro de uma distribuidora B2B fictícia, de três filiais que exportam o
ERP cada uma do seu jeito até um dashboard em que cada gerente enxerga somente a sua filial.

**Tudo aqui é sintético**: empresa, clientes, CNPJs, e-mails e vendas são gerados por código
(`src/pipeline/gerar_dados.py`, com semente fixa), então a base é reproduzível.

## O problema simulado

- A diretoria não confia na margem: cada filial calcula imposto e devolução de um jeito.
- Os arquivos chegam em três formatos (separador, encoding, data e decimal diferentes) e cheios de
  sujeira: itens duplicados, preço negativo ou nulo, produto ausente, datas como `31/02` e `0000-00-00`,
  cidades escritas de vários jeitos, devoluções apontando para pedidos que não existem.
- Gerente regional não pode ver os números das outras filiais.

## O que o projeto entrega

| Camada | O que faz |
|---|---|
| **Bronze** | Guarda o arquivo como veio, tudo em texto, com arquivo, linha e carga de origem. |
| **Silver** | Tipa, padroniza e remove duplicatas. O que não pode entrar (preço inválido, produto nulo, pedido inexistente) vai para a **quarentena** com o motivo, em vez de quebrar a carga ou sumir em silêncio. |
| **Gold** | Esquema estrela com `fato_vendas` e `fato_metas` separadas, cinco dimensões e uma regra única de imposto para as três filiais. |
| **Métricas** | Receita líquida, CMV, margem de contribuição, atingimento de meta e **Curva ABC pela margem**, que expõe os "falsos campeões". |
| **Segurança** | RLS nativo do PostgreSQL: a regra vale no banco, não só na tela. |
| **Dashboard** | Streamlit em três páginas: visão executiva, rentabilidade e governança. |

```mermaid
flowchart LR
    subgraph origem["Origem (data/raw)"]
        E1["ERP Sudeste<br/>CSV ; latin-1"]
        E2["ERP Sul<br/>CSV , utf-8"]
        E3["ERP Nordeste<br/>CSV | latin-1"]
        E4["metas, produtos, clientes,<br/>vendedores e custos<br/>(xlsx e csv)"]
    end
    subgraph pg["PostgreSQL"]
        B[("Bronze<br/>texto bruto + metadados")]
        S[("Silver<br/>tipada e deduplicada")]
        G[("Gold<br/>esquema estrela")]
        Q[/"governanca.tb_auditoria_erros<br/>quarentena"/]
        R{{"RLS por filial<br/>(políticas nativas)"}}
    end
    D["Dashboard Streamlit<br/>papel bi_leitor"]
    E1 --> B
    E2 --> B
    E3 --> B
    E4 --> B
    B --> S
    S --> G
    S -. "erros e correções" .-> Q
    G --> R --> D
```

## Resultados da base sintética

Números de uma execução real do pipeline (semente 42, 24 meses, de dez/2024 a nov/2026):

- **49.470 linhas de item** chegam ao Bronze e **47.671** chegam à Silver. As 1.799 restantes estão todas
  na auditoria: 970 duplicadas, 242 sem preço, 242 com preço negativo ou zero, 193 sem produto e 152 de pedidos inválidos ou ausentes.
  Uma invariante testada garante a conta nas três tabelas do ERP (itens, pedidos e devoluções):
  `bronze = silver + quarentena + removidos`.
- A Gold tem **45.546 linhas em `fato_vendas`** (44.226 vendas e 1.320 devoluções) e 576 metas.
- A margem que as filiais declaravam **não é comparável** entre si. Com a regra única de imposto, a do
  Nordeste cai de 14,6% para 12,8% (declarada contra padronizada), o que muda a conversa sobre a filial.
- Pela Curva ABC com a margem, **45 produtos (classe A) concentram cerca de 80% da margem**. Entre os 20% que mais
  vendem, 10 têm margem abaixo da metade da média. No período completo, o Pallet plástico é o 1º em volume e o 92º em margem.

## Como rodar

Requisitos: Python 3.12 ou mais novo (testado com 3.14) e PostgreSQL 15 ou mais novo (testado com a 17;
as views usam `security_invoker`, que exige a 15). O `docker-compose.yml` sobe um PostgreSQL 17.

```bash
# 1. ambiente
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# 2. banco (opção A: Docker; opção B: um PostgreSQL seu, ajustando o .env)
cp .env.example .env              # troque as senhas
docker compose up -d

# 3. dados sintéticos + pipeline completo (Bronze, Silver, Gold, métricas e RLS), cerca de 15 s
python -m src.pipeline.run_pipeline --gerar

# 4. dashboard
streamlit run dashboard/streamlit_app.py

# 5. testes (usam um banco próprio, vendas_dw_teste, criado e removido sozinho)
pip install -r requirements-dev.txt
pytest
```

O usuário do `.env` precisa poder criar bancos e papéis, porque o pipeline cria o papel de leitura
`bi_leitor` e, nos testes, o banco `vendas_dw_teste`. Rodar de novo é seguro: cada carga reconstrói as
camadas em uma única transação e, se algo falhar, nada fica pela metade.

## Segurança por filial (RLS)

O dashboard conecta com o papel `bi_leitor`, que não é dono das tabelas, não ignora RLS e só lê. A cada consulta ele
informa o usuário na transação (`set_config('app.usuario_email', ..., true)`) e as políticas consultam
`gold.dim_seguranca_rls`:

| Perfil | Vê |
|---|---|
| Diretoria | todas as filiais |
| Gerente regional | só as filiais ligadas ao seu e-mail (uma ou mais) |
| E-mail ausente ou sem cadastro | nada (falha fechada) |

O filtro de filial da tela só restringe o que é mostrado: se alguém pedir uma filial que não pode ver,
o banco responde vazio. O `bi_leitor` também não consegue ler a própria tabela de regras (as funções
que a consultam são `SECURITY DEFINER`). Os testes em `tests/test_rls.py` cobrem esses casos, incluindo o
vazamento de identidade entre conexões do pool.

**Limite conhecido:** quem controla a sessão escolhe o e-mail. Aqui o seletor "Entrar como" simula o login.
Em produção, o e-mail viria de um provedor de identidade (SSO) validado pela aplicação, ou cada pessoa teria
o seu papel no banco.

## Decisões de projeto

- **Quarentena em vez de descarte.** Todo registro rejeitado ou corrigido fica em `governanca.tb_auditoria_erros`
  com o motivo, a severidade e o registro original em JSON.
- **Duas tabelas fato.** Venda e meta têm granularidades diferentes (item do pedido e mês por vendedor),
  então ficam separadas e se encontram só nas dimensões. A devolução é uma linha própria em `fato_vendas`,
  na data da devolução, que estorna imposto, CMV e comissão do item original.
- **Regra única.** Imposto é a alíquota da categoria sobre (bruta − desconto), igual nas três filiais. O que
  cada filial calculava continua guardado só para a reconciliação de margem.
- **Receita só de pedido faturado ou entregue.** Cancelados e abertos ficam fora.
- **Curva ABC pela margem, não pelo faturamento.** A classe A cobre os produtos que somam até 80% da margem positiva.
  Produto com margem zero ou negativa é classe C.
- **Dado de teste como gabarito.** O gerador grava `manifesto_geracao.json` com a contagem exata da sujeira
  injetada, e os testes conferem que o pipeline encontrou cada caso.

## Estrutura

```
src/pipeline/   gerar_dados, bronze, silver, gold, regras (funções puras), run_pipeline
sql/            esquemas, camadas, métricas (views e função de rentabilidade) e RLS
dashboard/      aplicativo Streamlit (3 páginas) e consultas
data/referencia seeds versionados: filiais, canais, alíquotas, cidades e regras de acesso
tests/          pytest: regras, qualidade, métricas, RLS e dashboard
docs/           arquitetura e dicionário de dados
powerbi/        medidas DAX e desenho do RLS para uma versão em Power BI (referência, não validada)
```

Documentação complementar: [arquitetura](docs/arquitetura.md) e [dicionário de dados](docs/dicionario_dados.md).

### Power BI

A entrega que roda e foi testada é o dashboard em Streamlit. A pasta [`powerbi/`](powerbi/) traz as medidas DAX
(incluindo a Curva ABC) e o RLS dinâmico com `USERPRINCIPALNAME()` para quem quiser montar a versão em Power BI.
Ela **não foi validada no Power BI Desktop**: as fórmulas espelham o SQL, mas precisam ser conferidas antes de uso.

## Limitações

- Os dados são sintéticos e a janela é de 24 meses: serve para demonstrar as técnicas, não para tirar
  conclusões de negócio.
- A carga é um **rebuild completo**, adequado a este volume. Com bases maiores, o passo seguinte seria
  carga incremental por data de pedido.
- O dashboard é em Streamlit. As cores e fontes do tema usam o Google Fonts, então o primeiro carregamento
  precisa de internet; sem ela, o navegador usa uma fonte padrão.
