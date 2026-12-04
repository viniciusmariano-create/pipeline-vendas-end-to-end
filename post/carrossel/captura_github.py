"""Tira o print da página pública do repositório no GitHub, usado no último slide do carrossel.

Uso:
    python post/carrossel/captura_github.py
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://github.com/viniciusmariano-create/pipeline-vendas-end-to-end"
SAIDA = Path(__file__).parent / "capturas" / "github_repositorio.png"

with sync_playwright() as p:
    nav = p.chromium.launch()
    pg = nav.new_page(viewport={"width": 1280, "height": 1200}, device_scale_factor=2)
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_timeout(4000)
    # nome do repositório, barra do último commit e lista de arquivos (sem a barra lateral)
    pg.screenshot(path=str(SAIDA), clip={"x": 24, "y": 175, "width": 920, "height": 762})
    print("ok", SAIDA.name)
    nav.close()
