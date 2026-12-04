"""Teste de fumaça do dashboard: as páginas sobem sem erro e a identidade escolhida chega ao banco."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

pytestmark = pytest.mark.integracao

APP = str(Path(__file__).resolve().parents[1] / "dashboard" / "streamlit_app.py")
PAGINAS = ["app_pages/executiva.py", "app_pages/rentabilidade.py", "app_pages/governanca.py"]
DIRETORIA = "diretoria@distribuidora.example"
SUL = "gerente.sul@distribuidora.example"
INTERINO = "gerente.interino@distribuidora.example"
INTRUSO = "intruso@outro.com"


def abrir(email, pagina=None):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.selectbox(key="usuario_email").select(email).run()
    if pagina:
        at.switch_page(pagina).run()
    return at


@pytest.mark.parametrize("pagina", PAGINAS)
@pytest.mark.parametrize("email", [DIRETORIA, SUL, INTERINO, INTRUSO])
def test_paginas_renderizam_sem_erro_para_cada_perfil(carga, email, pagina):
    at = abrir(email, pagina)
    assert not at.exception, [e.value for e in at.exception]


def test_filtro_de_filial_lista_so_as_filiais_liberadas(carga):
    def filiais(email):
        return {o for o in abrir(email).selectbox(key="filial").options if not o.startswith("Todas")}

    assert filiais(DIRETORIA) == {"Sudeste", "Sul", "Nordeste"}
    assert filiais(SUL) == {"Sul"}
    assert filiais(INTERINO) == {"Sul", "Nordeste"}
    assert filiais(INTRUSO) == set()


def test_numeros_da_diretoria_diferem_dos_do_gerente_regional(carga):
    def receita(email):
        at = abrir(email)
        return {m.label: m.value for m in at.metric}["Receita líquida"]

    assert receita(DIRETORIA) != receita(SUL)


def test_usuario_sem_cadastro_recebe_aviso_e_nenhum_numero(carga):
    at = abrir(INTRUSO)
    assert any("falha fechada" in w.value for w in at.warning)
    assert len(at.metric) == 0


def test_totais_da_carga_aparecem_so_para_a_diretoria(carga):
    ve_conciliacao = lambda at: any("Conciliação Bronze" in m.value for m in at.markdown)
    assert ve_conciliacao(abrir(DIRETORIA, "app_pages/governanca.py"))
    assert not ve_conciliacao(abrir(SUL, "app_pages/governanca.py"))
