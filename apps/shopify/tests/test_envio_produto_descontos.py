"""Descontos por forma de pagamento vao para o metafield starhub.descontos_pagamento.

A Function do checkout desconta pelo handle e o tema mostra pelo nome e valor: sem o
metafield, a regra cadastrada no hub nao chegaria a loja.
"""

import json
from decimal import Decimal

import pytest

from apps.core.models import ExternalReference, Origin
from apps.loja.models import DescontoPagamento, FormaPagamento
from apps.shopify.envio.produtos_descontos import CHAVE, NAMESPACE
from apps.shopify.tests.test_envio_produtos import _enviador, _resposta_set, _simples
from apps.shopify.tests.test_envio_produtos_atualizar import _chamada, _respostas, _vincular


def _metafield(entrada):
    (campo,) = [m for m in entrada["metafields"] if m["key"] == CHAVE]
    assert campo["namespace"] == NAMESPACE and campo["type"] == "json"
    return json.loads(campo["value"])


def _regra(produto, tipo, valor, *formas):
    regra = DescontoPagamento.objects.create(produto=produto, tipo=tipo, valor=Decimal(valor))
    regra.formas.set(formas)
    return regra


def _handle(forma, handle):
    ExternalReference.objects.create(platform=Origin.SHOPIFY, entity_type="formas_pagamento",
                                     object_id=str(forma.pk), external_id=handle)


@pytest.mark.django_db
def test_update_leva_preco_final_e_percentual_com_nomes_e_handles(conta):
    produto, variante = _simples()
    _vincular(variante, 1)
    pix = FormaPagamento.objects.create(nome="Appmax Pix")
    boleto = FormaPagamento.objects.create(nome="Appmax Boleto")
    _handle(pix, "h-pix")
    _regra(produto, "price", "1200", pix)
    _regra(produto, "percent", "5", boleto)
    enviador = _enviador(conta, _respostas())

    enviador.atualizar(produto, "900")

    assert _metafield(_chamada(enviador, "productUpdate")["product"]) == [
        {"tipo": "preco", "valor": "1200.00", "formas": ["Appmax Pix"], "handles": ["h-pix"]},
        # Boleto sem pedido ainda: vai sem handle (o tema mostra, o checkout nao desconta).
        {"tipo": "percentual", "valor": "5.00", "formas": ["Appmax Boleto"], "handles": []},
    ]


@pytest.mark.django_db
def test_sem_regra_manda_lista_vazia_para_tirar_o_que_estava_na_loja(conta):
    """Omitir o metafield deixaria na loja o desconto antigo depois de apagado no hub."""
    produto, variante = _simples()
    _vincular(variante, 1)
    enviador = _enviador(conta, _respostas())

    enviador.atualizar(produto, "900")

    assert _metafield(_chamada(enviador, "productUpdate")["product"]) == []


@pytest.mark.django_db
def test_criacao_tambem_manda_os_descontos(conta):
    produto, _variante = _simples()
    _regra(produto, "price", "80", FormaPagamento.objects.create(nome="PagBank - PIX e Boleto"))
    enviador = _enviador(conta, {"productSet": _resposta_set(1), "location": {
        "location": {"id": "gid://shopify/Location/1"}}})

    enviador.criar(produto)

    regras = _metafield(_chamada(enviador, "productSet")["input"])
    assert [r["formas"] for r in regras] == [["PagBank - PIX e Boleto"]]
