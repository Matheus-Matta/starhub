"""Comprimento, largura e altura da variante vao para os metafields de medida do produto.

A loja mostra as medidas pelos metafields custom.profundidade_cm, custom.largura_cm e
custom.altura_cm (texto, "71,5"); sem eles o produto editado no hub chegava sem medida.
"""

import pytest

from apps.loja.models import Produto, VarianteProduto
from apps.shopify.envio.produtos_medidas import metafields
from apps.shopify.tests.test_envio_produtos import _enviador, _resposta_set, _simples
from apps.shopify.tests.test_envio_produtos_atualizar import _chamada, _respostas, _vincular


def _medidas(entrada):
    return {m["key"]: (m["namespace"], m["type"], m["value"]) for m in entrada["metafields"]
            if m["key"].endswith("_cm")}


def _com_medidas(variante, **medidas):
    variante.dimensions = medidas
    variante.save()


@pytest.mark.django_db
def test_update_manda_comprimento_como_profundidade_largura_e_altura(conta):
    produto, variante = _simples()
    _com_medidas(variante, length="80", width="160.00", height="71.50")
    _vincular(variante, 1)
    enviador = _enviador(conta, _respostas())

    enviador.atualizar(produto, "900")

    texto = "single_line_text_field"
    assert _medidas(_chamada(enviador, "productUpdate")["product"]) == {
        "profundidade_cm": ("custom", texto, "80"),
        "largura_cm": ("custom", texto, "160"),
        "altura_cm": ("custom", texto, "71,5"),  # virgula, como a loja ja cadastra
    }


@pytest.mark.django_db
def test_criacao_tambem_manda_as_medidas(conta):
    produto, variante = _simples()
    _com_medidas(variante, length="56", width="270", height="230")
    enviador = _enviador(conta, {"productSet": _resposta_set(1), "location": {
        "location": {"id": "gid://shopify/Location/1"}}})

    enviador.criar(produto)

    medidas = _medidas(_chamada(enviador, "productSet")["input"])
    assert {chave: valor[2] for chave, valor in medidas.items()} == {
        "profundidade_cm": "56", "largura_cm": "270", "altura_cm": "230"}


@pytest.mark.django_db
def test_medida_vazia_ou_zero_nao_vai_para_nao_apagar_a_da_loja(conta):
    """Mandar "" ou "0" trocaria a medida que a equipe digitou na Shopify por nada."""
    produto, variante = _simples()
    _com_medidas(variante, length="", width="0", height="79")
    _vincular(variante, 1)
    enviador = _enviador(conta, _respostas())

    enviador.atualizar(produto, "900")

    assert list(_medidas(_chamada(enviador, "productUpdate")["product"])) == ["altura_cm"]


@pytest.mark.django_db
def test_variavel_usa_a_padrao_e_sem_medida_nela_usa_a_primeira_que_tem(conta):
    produto, padrao = _simples()
    produto.tipo = produto.Tipo.VARIAVEL
    produto.save()
    outra = VarianteProduto.objects.create(produto=produto, titulo="Off White", sku="MESA-2",
                                           dimensions={"length": "90", "width": "90",
                                                       "height": "79"})
    assert padrao.is_default and not outra.is_default

    assert [m["value"] for m in metafields(produto)] == ["90", "90", "79"]

    _com_medidas(padrao, length="80", width="160", height="80")
    produto = Produto.objects.get(pk=produto.pk)
    assert [m["value"] for m in metafields(produto)] == ["80", "160", "80"]
