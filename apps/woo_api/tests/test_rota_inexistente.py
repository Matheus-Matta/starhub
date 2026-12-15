"""Rota que o hub nao tem responde como o WordPress e fica na tela de Tarefas."""

import pytest

from apps.integracoes.models import ExecucaoIntegracao
from apps.loja.services.variantes import criar_produto, obter_variante_padrao

pytestmark = pytest.mark.django_db
CORPO = {"id": "8", "regular_price": "129.99", "sale_price": ""}


def _tarefas():
    return ExecucaoIntegracao.objects.filter(tipo=ExecucaoIntegracao.Tipo.API_WOO)


@pytest.mark.parametrize("url", [
    "/wp-json/wc/v2/products/8",
    "/wp-json/wc/v1/produtos/8",
    "/wc-api/v3/products/8",
])
def test_escrita_em_rota_inexistente_vira_tarefa_com_a_url_e_o_corpo(api, url):
    """O ERP mandou o preco para uma rota que o hub nao tem: voltava o 404 em HTML do
    Django e nada ficava registrado, nem tarefa nem log; ninguem sabia o que tinha chegado."""
    resposta = api.put(url, CORPO, format="json")

    assert resposta.status_code == 404
    assert resposta.json()["code"] == "rest_no_route"
    tarefa = _tarefas().get()
    assert tarefa.status == ExecucaoIntegracao.Status.FALHOU
    assert tarefa.parametros["requisicao"]["metodo"] == "PUT"
    assert url in tarefa.parametros["requisicao"]["caminho"]
    assert tarefa.parametros["requisicao"]["corpo"] == CORPO


def test_leitura_em_rota_inexistente_tambem_fica_registrada(api):
    resposta = api.get("/wp-json/wc/v2/products")

    assert resposta.status_code == 404
    assert _tarefas().get().status == ExecucaoIntegracao.Status.FALHOU


def test_rota_inexistente_nao_mexe_no_produto(api):
    produto = criar_produto("Colchao", sku="COL-1", price="229")

    api.put(f"/wp-json/wc/v2/products/{produto.pk}", CORPO, format="json")

    assert obter_variante_padrao(produto).price == 229


def test_rotas_que_existem_continuam_iguais(api):
    produto = criar_produto("Colchao", sku="COL-1", price="229")

    resposta = api.put(f"/wp-json/wc/v1/products/{produto.pk}", CORPO, format="json")

    assert resposta.status_code == 200
    assert api.get("/wp-json/wc/v1").status_code == 200
