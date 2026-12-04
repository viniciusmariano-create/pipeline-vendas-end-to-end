"""Tira as capturas do dashboard em execução que alimentam o carrossel do post.

Todas as imagens são do app real, rodando sobre a base sintética (nada é desenhado à mão).

Uso, com o dashboard no ar (streamlit run dashboard/streamlit_app.py --server.port 8501):
    python post/carrossel/capturas.py [--url http://127.0.0.1:8501]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

SAIDA = Path(__file__).parent / "capturas"
ESCALA = 2


def abrir(contexto, base: str, caminho: str, usuario: str | None = None, periodo: str | None = None) -> Page:
    page = contexto.new_page()
    page.goto(f"{base}{caminho}", wait_until="networkidle")
    page.wait_for_timeout(2500)
    if usuario:
        page.locator('[data-testid="stSidebar"] [data-testid="stSelectbox"]').first.click()
        page.get_by_role("option").filter(has_text=usuario).first.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2500)
    if periodo:
        page.get_by_text(periodo, exact=True).click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2500)
    return page


def secao(page: Page, titulo: str):
    """Cartão (container com borda) do primeiro gráfico que vem depois do subtítulo."""
    return page.get_by_role("heading", name=titulo).first.locator(
        "xpath=following::div[@data-testid='stEChartsChart'][1]"
        "/ancestor::div[@data-testid='stLayoutWrapper'][1]")


def linha_de(page: Page, rotulo: str):
    """Linha de colunas (st.columns) que contém o texto, por exemplo a fileira de indicadores."""
    return page.get_by_text(rotulo, exact=True).first.locator(
        "xpath=ancestor::div[@data-testid='stHorizontalBlock'][1]")


def salvar(alvo, nome: str) -> None:
    alvo.scroll_into_view_if_needed()
    alvo.page.wait_for_timeout(600)
    alvo.screenshot(path=str(SAIDA / f"{nome}.png"))
    print("ok", nome)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8501")
    base = ap.parse_args().url
    SAIDA.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        nav = p.chromium.launch()
        ctx = nav.new_context(locale="pt-BR", viewport={"width": 1440, "height": 1500}, device_scale_factor=ESCALA)

        # Visão executiva como Diretoria
        pg = abrir(ctx, base, "/")
        salvar(pg.locator('[data-testid="stMainBlockContainer"]'), "executiva_pagina")
        salvar(linha_de(pg, "Receita líquida"), "executiva_indicadores_diretoria")
        pg.close()

        # Mesma página como gerente do Sul
        pg = abrir(ctx, base, "/", usuario="gerente sul")
        salvar(linha_de(pg, "Receita líquida"), "executiva_indicadores_sul")
        pg.close()

        # Governança
        pg = abrir(ctx, base, "/governanca")
        salvar(linha_de(pg, "Perfil"), "governanca_acesso_diretoria")
        salvar(linha_de(pg, "Em quarentena"), "governanca_quarentena")
        salvar(secao(pg, "Reconciliação de margem"), "governanca_reconciliacao")
        pg.close()

        pg = abrir(ctx, base, "/governanca", usuario="gerente sul")
        salvar(linha_de(pg, "Perfil"), "governanca_acesso_sul")
        pg.close()

        # Rentabilidade, janela completa
        pg = abrir(ctx, base, "/rentabilidade", periodo="Janela completa")
        salvar(linha_de(pg, "Produtos classe A"), "rentabilidade_indicadores")
        salvar(secao(pg, "Volume × margem % por produto"), "rentabilidade_dispersao")
        pg.close()

        nav.close()


if __name__ == "__main__":
    main()
