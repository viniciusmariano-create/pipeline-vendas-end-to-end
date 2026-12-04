-- Segurança em nível de linha (RLS) nativa do PostgreSQL.
--
-- Modelo: a aplicação conecta com o papel {{BI_USER}} (sem privilégio de dono) e informa o usuário final
-- na transação com  set_config('app.usuario_email', '<email>', true).  Cada política consulta
-- gold.dim_seguranca_rls para saber quais filiais aquele e-mail pode ver.
--   * Diretoria         -> todas as filiais
--   * Gerente_Regional  -> somente as filiais vinculadas ao e-mail (uma ou mais)
--   * e-mail ausente ou desconhecido -> nenhuma linha (falha fechada)
--
-- Limite conhecido: quem controla a sessão pode escolher o e-mail. Em produção, o e-mail deve vir de um
-- provedor de identidade (SSO) validado pela aplicação, ou cada pessoa deve ter o seu papel no banco.

-- Funções de identidade. As que leem a tabela de regras são SECURITY DEFINER para que o papel de leitura
-- não precise (nem possa) ler gold.dim_seguranca_rls diretamente.
CREATE FUNCTION gold.fn_usuario_atual() RETURNS text
LANGUAGE sql STABLE
AS $$ SELECT lower(nullif(current_setting('app.usuario_email', true), '')) $$;

CREATE FUNCTION gold.fn_eh_diretoria() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, gold
AS $$
    SELECT EXISTS (SELECT 1 FROM gold.dim_seguranca_rls s
                   WHERE lower(s.email_usuario) = gold.fn_usuario_atual() AND s.perfil = 'Diretoria')
$$;

CREATE FUNCTION gold.fn_filiais_permitidas() RETURNS SETOF smallint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, gold
AS $$
    SELECT f.id_filial FROM gold.dim_filial f
    WHERE gold.fn_eh_diretoria()
       OR EXISTS (SELECT 1 FROM gold.dim_seguranca_rls s
                  WHERE lower(s.email_usuario) = gold.fn_usuario_atual()
                    AND s.perfil = 'Gerente_Regional' AND s.id_filial = f.id_filial)
$$;

-- O que o usuário atual enxerga, para a página de governança
CREATE FUNCTION gold.fn_meu_acesso() RETURNS TABLE (email_usuario text, perfil text, filial text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, gold
AS $$
    SELECT s.email_usuario, s.perfil, coalesce(f.filial, 'Todas')
    FROM gold.dim_seguranca_rls s LEFT JOIN gold.dim_filial f ON f.id_filial = s.id_filial
    WHERE lower(s.email_usuario) = gold.fn_usuario_atual()
    ORDER BY 3
$$;

-- Políticas: tudo o que carrega filial é filtrado pela mesma regra.
-- (O dono das tabelas, usado pelo ETL, não passa pelo RLS: sem FORCE.)
ALTER TABLE gold.fato_vendas  ENABLE ROW LEVEL SECURITY;
ALTER TABLE gold.fato_metas   ENABLE ROW LEVEL SECURITY;
ALTER TABLE gold.dim_vendedor ENABLE ROW LEVEL SECURITY;
ALTER TABLE gold.dim_cliente  ENABLE ROW LEVEL SECURITY;
ALTER TABLE gold.dim_filial   ENABLE ROW LEVEL SECURITY;

CREATE POLICY rls_filial ON gold.fato_vendas  FOR SELECT TO {{BI_USER}}
    USING (id_filial IN (SELECT gold.fn_filiais_permitidas()));
CREATE POLICY rls_filial ON gold.fato_metas   FOR SELECT TO {{BI_USER}}
    USING (id_filial IN (SELECT gold.fn_filiais_permitidas()));
CREATE POLICY rls_filial ON gold.dim_vendedor FOR SELECT TO {{BI_USER}}
    USING (id_filial IN (SELECT gold.fn_filiais_permitidas()));
CREATE POLICY rls_filial ON gold.dim_cliente  FOR SELECT TO {{BI_USER}}
    USING (id_filial IN (SELECT gold.fn_filiais_permitidas()));
CREATE POLICY rls_filial ON gold.dim_filial   FOR SELECT TO {{BI_USER}}
    USING (id_filial IN (SELECT gold.fn_filiais_permitidas()));

-- Auditoria: gerente vê os erros da sua filial; erros sem filial (cadastros) só a Diretoria
ALTER TABLE governanca.tb_auditoria_erros ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS rls_filial ON governanca.tb_auditoria_erros;
CREATE POLICY rls_filial ON governanca.tb_auditoria_erros FOR SELECT TO {{BI_USER}}
    USING (gold.fn_eh_diretoria() OR id_filial IN (SELECT gold.fn_filiais_permitidas()));

-- Totais de linhas por camada descrevem a carga inteira (todas as filiais): só a Diretoria
ALTER TABLE governanca.tb_linhas_por_tabela ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS rls_diretoria ON governanca.tb_linhas_por_tabela;
CREATE POLICY rls_diretoria ON governanca.tb_linhas_por_tabela FOR SELECT TO {{BI_USER}}
    USING (gold.fn_eh_diretoria());

-- Privilégios do papel de consumo: só leitura, e nunca a tabela de regras
GRANT USAGE ON SCHEMA gold, governanca TO {{BI_USER}};
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO {{BI_USER}};
REVOKE ALL ON gold.dim_seguranca_rls FROM {{BI_USER}};
GRANT SELECT ON governanca.tb_controle_carga, governanca.tb_linhas_por_tabela,
                governanca.tb_auditoria_erros TO {{BI_USER}};
GRANT EXECUTE ON FUNCTION gold.fn_meu_acesso(), gold.fn_usuario_atual() TO {{BI_USER}};
