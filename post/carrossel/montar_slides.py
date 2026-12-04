"""Monta o carrossel do post (1080x1350) a partir das capturas reais do dashboard.

Gera um PNG por slide em post/carrossel/ e um PDF único (formato nativo de carrossel do LinkedIn).
Os números dos slides vêm da execução do pipeline com a semente 42 (README e dicionário de dados).

Uso:
    python post/carrossel/capturas.py        # com o dashboard no ar
    python post/carrossel/captura_github.py  # página pública do repositório
    python post/carrossel/montar_slides.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

AQUI = Path(__file__).parent
CAP = AQUI / "capturas"
LARGURA, ALTURA = 1080, 1350

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700;800&display=swap');
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1080px; height: 1350px; }
body { font-family: 'Geist', 'Segoe UI', Arial, sans-serif; background: #F6F6FA; color: #14151C; overflow: hidden; position: relative; }
.pad { padding: 72px 70px 0 70px; }
.tag { font-size: 22px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: #5B5BD6; }
h1 { font-size: 52px; line-height: 1.08; font-weight: 750; letter-spacing: -.02em; margin-top: 18px; text-wrap: balance; }
h2 { font-size: 50px; line-height: 1.08; font-weight: 750; letter-spacing: -.02em; margin-top: 14px; text-wrap: balance; }
.stats { display: flex; gap: 16px; margin-top: 26px; }
.stats .card { flex: 1; padding: 18px 22px; }
.stats .f { font-size: 23px; font-weight: 600; color: #50515F; }
.stats .v { font-size: 36px; font-weight: 750; margin-top: 4px; letter-spacing: -.02em; }
.stats .v i { font-style: normal; color: #9A9BAA; font-weight: 500; }
.stats .d { font-size: 22px; color: #B42318; font-weight: 600; margin-top: 2px; }
.chips { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 34px; }
.chips span { background: #fff; border: 2px solid #E4E4EC; border-radius: 999px; padding: 10px 22px; font-size: 24px; font-weight: 600; color: #3E3F52; }
ul.pontos.grande li { font-size: 31px; margin-bottom: 26px; padding-left: 46px; }
ul.pontos.grande li::before { top: 14px; }
p.lead { font-size: 28px; line-height: 1.35; color: #3E3F52; margin-top: 22px; }
.card { background: #fff; border: 2px solid #E4E4EC; border-radius: 24px; }
.shot { border-radius: 20px; border: 2px solid #E4E4EC; background: #fff; display: block; }
.rodape { position: absolute; left: 70px; right: 70px; bottom: 42px; display: flex; justify-content: space-between;
          font-size: 21px; color: #6B6C7B; }
.rodape b { color: #5B5BD6; font-weight: 600; }
.num { font-size: 150px; line-height: 1; font-weight: 800; letter-spacing: -.04em; color: #5B5BD6; }
.chip { display: inline-block; padding: 8px 20px; border-radius: 999px; font-size: 24px; font-weight: 650; }
.chip.dir { background: #E8E8FA; color: #3B3BA6; }
.chip.sul { background: #DDF3EE; color: #0B6B5D; }
.flow { display: flex; flex-direction: column; align-items: stretch; gap: 0; margin-top: 34px; }
.camada { display: flex; align-items: center; gap: 22px; padding: 32px 30px; }
.camada .ponto { width: 18px; height: 18px; border-radius: 50%; flex: none; }
.camada .t { font-size: 30px; font-weight: 700; }
.camada .d { font-size: 23px; color: #50515F; margin-top: 3px; line-height: 1.25; }
.camada .n { margin-left: auto; text-align: right; font-size: 38px; font-weight: 750; color: #14151C; flex: none; }
.camada .n small { display: block; font-size: 19px; font-weight: 500; color: #6B6C7B; }
.seta { text-align: center; color: #9A9BAA; font-size: 32px; height: 48px; line-height: 48px; }
.origem { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.origem div { padding: 22px 14px; font-size: 21px; line-height: 1.25; text-align: center; }
.origem b { display: block; font-size: 23px; }
.lado { display: flex; gap: 16px; align-items: stretch; }
ul.pontos { list-style: none; margin-top: 26px; }
ul.pontos li { font-size: 27px; line-height: 1.32; color: #2A2B38; padding-left: 40px; position: relative; margin-bottom: 18px; }
ul.pontos li::before { content: ''; position: absolute; left: 4px; top: 12px; width: 16px; height: 16px; border-radius: 5px; background: #5B5BD6; }
.dest { background: #5B5BD6; color: #fff; border-radius: 22px; padding: 26px 32px; font-size: 30px; line-height: 1.3; font-weight: 600; }
.dest span { opacity: .8; font-weight: 500; }
pre { font-family: 'Geist Mono', Consolas, monospace; font-size: 22px; line-height: 1.45; background: #14151C; color: #E7E8F2;
      border-radius: 20px; padding: 28px 32px; }
pre .k { color: #9DA2FF; } pre .c { color: #7C7E92; } pre .s { color: #7FE0C8; }
"""


def pagina(corpo: str) -> str:
    return f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><style>{CSS}</style></head><body>{corpo}</body></html>"


def rodape(n: int, total: int, texto: str = "Pipeline de vendas de ponta a ponta") -> str:
    return f"<div class='rodape'><span>{texto}</span><span><b>{n}</b> / {total}</span></div>"


def preparar_capa() -> Path:
    """Recorta o cabeçalho do Streamlit (botão Deploy) da captura da visão executiva."""
    destino = CAP / "executiva_capa.png"
    img = Image.open(CAP / "executiva_pagina.png")
    img.crop((100, 120, 2300, 2200)).save(destino)
    # só o gráfico de quarentena (sem os três indicadores ao lado), para o texto ficar legível no slide
    Image.open(CAP / "governanca_quarentena.png").crop((0, 0, 1245, 738)).save(CAP / "governanca_quarentena_grafico.png")
    return destino


def slides() -> list[str]:
    total = 8
    capa = preparar_capa().name
    s = []

    # 1. Capa
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Projeto de portfólio · dados sintéticos</div>
        <h1>Um dashboard bonito com dado sujo ou sem controle de acesso só espalha decisão errada mais rápido.</h1>
      </div>
      <img class='shot' src='capturas/{capa}' style='position:absolute; left:90px; top:400px; width:900px;'>
      {rodape(1, total, "Do arquivo de ERP ao dashboard com acesso por filial")}
    """))

    # 2. Arquitetura
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>O caminho do dado</div>
        <h2>Três ERPs, três formatos, um modelo só</h2>
        <div class='flow'>
          <div class='origem'>
            <div class='card'><b>ERP Sudeste</b>CSV ; latin-1</div>
            <div class='card'><b>ERP Sul</b>CSV , utf-8</div>
            <div class='card'><b>ERP Nordeste</b>CSV | latin-1</div>
            <div class='card'><b>Planilhas</b>metas, produtos, custos</div>
          </div>
          <div class='seta'>↓</div>
          <div class='card camada'><span class='ponto' style='background:#B7791F'></span>
            <div><div class='t'>Bronze</div><div class='d'>Texto bruto, com arquivo, linha e carga de origem</div></div>
            <div class='n'>49.470<small>linhas de item</small></div></div>
          <div class='seta'>↓</div>
          <div class='lado'>
            <div class='card camada' style='flex:1.25'><span class='ponto' style='background:#8A8CA0'></span>
              <div><div class='t'>Silver</div><div class='d'>Tipada, padronizada, sem duplicatas</div></div>
              <div class='n'>47.671<small>linhas</small></div></div>
            <div class='card camada' style='flex:1; border-color:#F3C4C4; background:#FFF6F6'><span class='ponto' style='background:#DC2626'></span>
              <div><div class='t'>Quarentena</div><div class='d'>Motivo e registro original</div></div></div>
          </div>
          <div class='seta'>↓</div>
          <div class='card camada'><span class='ponto' style='background:#CA8A04'></span>
            <div><div class='t'>Gold</div><div class='d'>Esquema estrela: vendas, metas e 5 dimensões</div></div>
            <div class='n'>45.546<small>linhas de venda</small></div></div>
          <div class='seta'>↓</div>
          <div class='card camada' style='border-color:#C9C9F2'><span class='ponto' style='background:#5B5BD6'></span>
            <div><div class='t'>RLS por filial → Dashboard</div><div class='d'>Política no PostgreSQL; o dashboard usa um papel só de leitura</div></div></div>
        </div>
      </div>
      {rodape(2, total)}
    """))

    # 3. Quarentena
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Decisão 1 · quarentena</div>
        <h2>Dado ruim não some e não derruba a carga</h2>
        <div style='display:flex; align-items:flex-end; gap:30px; margin-top:34px'>
          <div class='num'>1.799</div>
          <div style='font-size:28px; line-height:1.3; color:#3E3F52; padding-bottom:14px'>linhas de item ficaram fora da Silver.<br>Cada uma tem motivo e registro original.</div>
        </div>
        <div class='card' style='margin-top:30px; padding:22px 28px; font-size:27px; line-height:1.45'>
          <b>970</b> duplicadas · <b>484</b> com preço nulo, zero ou negativo · <b>193</b> sem produto · <b>152</b> de pedido inválido ou ausente
        </div>
        <img class='shot' src='capturas/governanca_quarentena_grafico.png' style='width:940px; margin-top:30px'>
        <p style='font-size:25px; color:#3E3F52; margin-top:22px; line-height:1.35'>Teste automatizado: <b>Bronze = Silver + quarentena + removidos</b>, em itens, pedidos e devoluções. Nada some em silêncio.</p>
      </div>
      {rodape(3, total)}
    """))

    # 4. Margem / modelo
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Decisão 2 · modelo e regra única</div>
        <h2>A margem de cada filial não era comparável</h2>
        <p class='lead'>Cada filial calculava imposto e devolução do seu jeito. Com uma regra única, o Nordeste cai de <b>14,6%</b> para <b>12,8%</b>.</p>
        <img class='shot' src='capturas/governanca_reconciliacao.png' style='width:940px; margin-top:30px'>
        <div class='stats'>
          <div class='card'><div class='f'>Nordeste</div><div class='v'>14,6% <i>→</i> 12,8%</div><div class='d'>−1,8 p.p.</div></div>
          <div class='card'><div class='f'>Sudeste</div><div class='v'>15,8% <i>→</i> 15,4%</div><div class='d'>−0,4 p.p.</div></div>
          <div class='card'><div class='f'>Sul</div><div class='v'>15,7% <i>→</i> 14,6%</div><div class='d'>−1,1 p.p.</div></div>
        </div>
        <ul class='pontos' style='margin-top:30px'>
          <li>Venda e meta são <b>tabelas fato separadas</b>: item do pedido de um lado, mês por vendedor do outro</li>
          <li>Devolução é uma linha própria e estorna imposto, CMV e comissão</li>
          <li>Imposto = alíquota da categoria × (bruta − desconto), igual nas três filiais</li>
        </ul>
      </div>
      {rodape(4, total)}
    """))

    # 5. RLS
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Decisão 3 · acesso por filial</div>
        <h2>O banco decide quem vê o quê</h2>
        <div class='card' style='margin-top:30px; padding:22px 24px 26px'>
          <span class='chip dir'>Diretoria</span>
          <img src='capturas/executiva_indicadores_diretoria.png' style='width:100%; margin-top:16px; display:block'>
          <img src='capturas/governanca_acesso_diretoria.png' style='width:100%; margin-top:12px; display:block'>
        </div>
        <div class='card' style='margin-top:22px; padding:22px 24px 26px'>
          <span class='chip sul'>Gerente da filial Sul</span>
          <img src='capturas/executiva_indicadores_sul.png' style='width:100%; margin-top:16px; display:block'>
          <img src='capturas/governanca_acesso_sul.png' style='width:100%; margin-top:12px; display:block'>
        </div>
        <p style='font-size:26px; line-height:1.35; color:#2A2B38; margin-top:24px'>Mesma página, mesmo código. O RLS do PostgreSQL filtra as linhas antes de qualquer gráfico.</p>
        <ul class='pontos' style='margin-top:16px'>
          <li style='font-size:24px; margin-bottom:8px'>Pedir outra filial retorna vazio (testado)</li>
          <li style='font-size:24px; margin-bottom:8px'>E-mail sem cadastro não vê nada</li>
        </ul>
      </div>
      {rodape(5, total)}
    """))

    # 6. Curva ABC
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Bônus · Curva ABC pela margem</div>
        <h2>Quem mais vende nem sempre é quem mais lucra</h2>
        <img class='shot' src='capturas/rentabilidade_indicadores.png' style='width:940px; margin-top:30px'>
        <img class='shot' src='capturas/rentabilidade_dispersao.png' style='width:940px; margin-top:22px'>
        <div class='dest' style='margin-top:26px'>Pallet plástico: <b>1º em volume e 92º em margem</b> <span>(1,2%)</span></div>
        <ul class='pontos' style='margin-top:30px'>
          <li style='font-size:25px; margin-bottom:10px'><b>Classe A:</b> produtos que somam até 80% da margem positiva</li>
          <li style='font-size:25px; margin-bottom:10px'><b>Falso campeão:</b> top 20% em volume, com margem abaixo de metade da média</li>
        </ul>
      </div>
      {rodape(6, total)}
    """))

    # 7. Fechamento
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>O que tem no repositório</div>
        <h2>Código, testes e documentação abertos</h2>
        <ul class='pontos grande' style='margin-top:44px'>
          <li>Pipeline Bronze → Silver → Gold em Python e SQL, com carga numa única transação</li>
          <li>Mais de 100 testes automatizados (pytest), incluindo os de RLS</li>
          <li>Dicionário de dados, diagrama de arquitetura e CI no GitHub Actions</li>
          <li>Dashboard em Streamlit, 100% Python</li>
          <li>Medidas DAX e RLS do Power BI como referência (ainda não validadas no Desktop)</li>
        </ul>
        <div class='chips'><span>PostgreSQL</span><span>Python</span><span>pandas</span><span>SQLAlchemy</span><span>Streamlit</span><span>pytest</span></div>
        <div class='stats' style='margin-top:56px'>
          <div class='card'><div class='v' style='font-size:68px; color:#5B5BD6'>102</div><div class='f'>testes automatizados passando no CI</div></div>
          <div class='card'><div class='v' style='font-size:68px; color:#5B5BD6'>10</div><div class='f'>motivos de erro auditados</div></div>
          <div class='card'><div class='v' style='font-size:68px; color:#5B5BD6'>3</div><div class='f'>formatos de ERP padronizados</div></div>
        </div>
      </div>
      {rodape(7, total)}
    """))

    # 8. Repositório no GitHub
    s.append(pagina(f"""
      <div class='pad'>
        <div class='tag'>Está no GitHub</div>
        <h2>Clone, rode e confira os testes</h2>
        <img class='shot' src='capturas/github_repositorio.png' style='width:940px; margin-top:34px'>
        <div class='dest' style='margin-top:30px; font-size:34px'>Link do repositório nos comentários.<br><span>Todos os dados são sintéticos.</span></div>
      </div>
      {rodape(8, total)}
    """))
    return s


def main() -> None:
    paginas = slides()
    pngs: list[Path] = []
    with sync_playwright() as p:
        nav = p.chromium.launch()
        pg = nav.new_page(viewport={"width": LARGURA, "height": ALTURA}, device_scale_factor=1)
        for i, html in enumerate(paginas, 1):
            arq = AQUI / f"_slide{i}.html"
            arq.write_text(html, encoding="utf-8")
            pg.goto(arq.as_uri(), wait_until="networkidle")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(400)
            saida = AQUI / f"slide_{i:02d}.png"
            pg.screenshot(path=str(saida))
            pngs.append(saida)
            arq.unlink()
            print("ok", saida.name)
        nav.close()
    imagens = [Image.open(f).convert("RGB") for f in pngs]
    imagens[0].save(AQUI / "carrossel.pdf", save_all=True, append_images=imagens[1:], resolution=96)
    print("ok carrossel.pdf")


if __name__ == "__main__":
    main()
