# Post do LinkedIn

Formato: carrossel em PDF (`carrossel/carrossel.pdf`, 8 slides, 1080×1350). Os PNGs estão em `carrossel/`.

## Texto

Um dashboard bonito com dado sujo ou sem controle de acesso só espalha decisão errada mais rápido.

Por isso montei, do zero, um pipeline de vendas de ponta a ponta para uma distribuidora B2B fictícia.

O cenário: 3 filiais exportando o ERP cada uma de um jeito (separador, encoding e data diferentes), itens duplicados, preço negativo, produto nulo, datas como 31/02 e uma diretoria que não confiava na margem, porque cada filial calculava imposto e devolução do seu jeito.

Três decisões que fizeram diferença:

1) Quarentena em vez de descarte
Dos 49.470 itens que chegaram, 1.799 ficaram fora da Silver. Nenhum sumiu em silêncio: cada um foi para uma tabela de auditoria com motivo, severidade e o registro original. Um teste confere a conta: Bronze = Silver + quarentena + removidos.

2) Duas tabelas fato e uma regra única
Venda (item do pedido) e meta (mês por vendedor) têm granularidades diferentes, então ficaram separadas e só se encontram nas dimensões. Com uma regra única de imposto, a margem do Nordeste caiu de 14,6% para 12,8%. Aí a comparação entre as filiais passou a fazer sentido.

3) Acesso por filial no banco, não só na tela
RLS nativo do PostgreSQL: o gerente do Sul vê só o Sul, a diretoria vê tudo e e-mail sem cadastro não vê nada. Se alguém pedir outra filial no filtro, o banco responde vazio. Validei com testes automatizados (pytest) e trocando de usuário no dashboard. No projeto o login é simulado por um seletor; em produção o e-mail viria de um SSO.

De bônus, a Curva ABC pela margem (e não pelo faturamento) mostrou o "falso campeão": o Pallet plástico é o 1º em volume e o 92º em margem.

Stack: PostgreSQL, Python (pandas e SQLAlchemy), Streamlit, pytest e GitHub Actions. Todos os dados são sintéticos.

Código, dicionário de dados e diagrama de arquitetura no primeiro comentário.

Qual regra de negócio você já viu cada área calcular de um jeito diferente?

#EngenhariaDeDados #SQL #PostgreSQL #Python #QualidadeDeDados #GovernançaDeDados

## Primeiro comentário

Repositório com o pipeline, os testes, o dicionário de dados e o diagrama de arquitetura: https://github.com/viniciusmariano-create/pipeline-vendas-end-to-end

O dashboard é em Streamlit. A pasta `powerbi/` traz as medidas DAX e o desenho do RLS para quem quiser montar a versão em Power BI (ainda não validada no Desktop).

## Texto alternativo dos slides

1. Capa com o título do post e a página Visão executiva do dashboard: receita líquida, margem de contribuição, atingimento de meta e gráficos mensais.
2. Fluxo do dado: três ERPs e planilhas entram no Bronze (49.470 linhas de item), passam pela Silver (47.671), com a quarentena ao lado, seguem para a Gold (45.546 linhas de venda) e chegam ao dashboard com RLS por filial.
3. Quarentena: 1.799 linhas de item ficaram fora da Silver, com gráfico de registros por motivo de erro.
4. Margem declarada pelas filiais contra a padronizada: Nordeste de 14,6% para 12,8%, Sudeste de 15,8% para 15,4% e Sul de 15,7% para 14,6%.
5. Mesma página para a Diretoria (receita líquida de R$ 34,55 mi, 45.546 linhas visíveis) e para o gerente do Sul (R$ 9,63 mi, 12.846 linhas visíveis), com a política CREATE POLICY do PostgreSQL que filtra as linhas por filial.
6. Dispersão de volume por margem percentual dos produtos, com os falsos campeões em vermelho no quadrante de alto volume e margem baixa.
7. Conteúdo do repositório, as tecnologias usadas e três números: 102 testes passando no CI, 10 motivos de erro auditados e 3 formatos de ERP padronizados.
8. Página pública do repositório no GitHub, com as pastas do projeto, e o aviso de que o link está nos comentários.
