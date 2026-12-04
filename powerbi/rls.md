# RLS dinâmico no Power BI (referência)

> **Status: não validado no Power BI Desktop.** Este desenho espelha a regra que o projeto aplica de verdade
> no PostgreSQL (`sql/50_rls.sql`) e que é testada em `tests/test_rls.py`. Antes de publicar, teste com
> *Exibir como* e confira os totais contra o dashboard em Streamlit.

## Regra

| Perfil | Vê |
|---|---|
| Diretoria | todas as filiais |
| Gerente regional | só as filiais ligadas ao seu e-mail em `dim_seguranca_rls` (uma ou mais) |
| E-mail sem cadastro | nada |

## Modelo

Importe `dim_seguranca_rls` **sem relacioná-la a nenhuma tabela** e oculte-a na visão de relatório. As relações são
todas 1:N, com filtro em um só sentido:

- `dim_calendario[id_data]` → `fato_vendas[id_data]` e `fato_metas[id_data]` (marque como tabela de datas)
- `dim_filial[id_filial]` → `fato_vendas[id_filial]` e `fato_metas[id_filial]`
- `dim_produto`, `dim_cliente`, `dim_canal` e `dim_vendedor` → `fato_vendas`; `dim_vendedor` → `fato_metas`

Não relacione `dim_filial` com `dim_cliente` nem com `dim_vendedor`: isso criaria dois caminhos até
`fato_vendas` (direto e passando pela dimensão), e o Power BI desativaria um deles. Em vez disso, o papel filtra
essas duas dimensões pela própria coluna `id_filial` (abaixo).

## Papel `Acesso por filial`

Em *Modelagem → Gerenciar funções*, crie o papel e informe um filtro DAX por tabela:

**`dim_seguranca_rls`** (cada pessoa só enxerga as próprias regras):

```dax
[email_usuario] = USERPRINCIPALNAME ()
```

**`dim_filial`**:

```dax
COUNTROWS (
    FILTER (
        dim_seguranca_rls,
        dim_seguranca_rls[email_usuario] = USERPRINCIPALNAME ()
            && ( dim_seguranca_rls[perfil] = "Diretoria"
                 || dim_seguranca_rls[id_filial] = dim_filial[id_filial] )
    )
) > 0
```

**`dim_cliente`** e **`dim_vendedor`** (mesma lógica, com a coluna `id_filial` da própria tabela):

```dax
COUNTROWS (
    FILTER (
        dim_seguranca_rls,
        dim_seguranca_rls[email_usuario] = USERPRINCIPALNAME ()
            && ( dim_seguranca_rls[perfil] = "Diretoria"
                 || dim_seguranca_rls[id_filial] = dim_cliente[id_filial] )
    )
) > 0
```

A filtragem em `dim_filial` desce para `fato_vendas` e `fato_metas` pelas relações. Quem não está em
`dim_seguranca_rls` não passa em nenhum filtro e vê tudo vazio (falha fechada).

## Como testar

1. Em *Modelagem → Exibir como*, marque o papel e **Outro usuário**, e digite o e-mail (por exemplo `gerente.sul@distribuidora.example`).
2. O Gerente Sul deve ver só a filial Sul, e a receita líquida total deve bater com a página do Streamlit
   para o mesmo usuário.
3. `diretoria@distribuidora.example` deve ver as três filiais. `gerente.interino@distribuidora.example` deve ver Sul e Nordeste.
4. Um e-mail fora da tabela deve ver tudo vazio.
5. Some a receita líquida dos três gerentes: deve ser igual à da Diretoria.

## Cuidados

- O RLS do Power BI vale para quem **consome** o relatório no serviço. Quem tem permissão de edição no conjunto de
  dados (membro, colaborador ou administrador do workspace) não passa pelo RLS.
- Em modo de importação, o dado de todas as filiais está dentro do arquivo `.pbix`. Compartilhe o relatório
  publicado, não o arquivo.
- No PostgreSQL, a regra vale no banco e vale para qualquer cliente. No Power BI, vale só dentro do modelo.
