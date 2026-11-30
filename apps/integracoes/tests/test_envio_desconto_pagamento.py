"""Regra de desconto por pagamento criada, trocada ou apagada envia o produto.

O inline salva a regra depois do produto: sem este disparo o metafield
starhub.descontos_pagamento ficava com a regra velha (ou sem ela) na Shopify.
"""

from decimal import Decimal

import pytest

from apps.loja.models import DescontoPagamento, FormaPagamento, Produto

from .envio_falso import configuracao


@pytest.fixture
def cenario(falsos, enfileirados):
    produto = Produto.objects.create(nome="Mesa")
    pix = FormaPagamento.objects.create(nome="Appmax Pix")
    configuracao("shopify")
    return produto, pix, enfileirados


@pytest.mark.django_db
def test_criar_regra_e_escolher_a_forma_envia_o_produto(cenario,
                                                        django_capture_on_commit_callbacks):
    produto, pix, enfileirados = cenario
    with django_capture_on_commit_callbacks(execute=True):
        regra = DescontoPagamento.objects.create(produto=produto, valor=Decimal("1200"))
        regra.formas.add(pix)
    assert set(enfileirados) == {("shopify", "produtos", "update", str(produto.pk))}


@pytest.mark.django_db
def test_tirar_a_forma_ou_apagar_a_regra_envia_o_produto(cenario,
                                                         django_capture_on_commit_callbacks):
    produto, pix, enfileirados = cenario
    # Montagem dentro do capture: o agendamento junta envios iguais pendentes na transacao.
    with django_capture_on_commit_callbacks(execute=True):
        regra = DescontoPagamento.objects.create(produto=produto, valor=Decimal("1200"))
        regra.formas.add(pix)
    enfileirados.clear()
    with django_capture_on_commit_callbacks(execute=True):
        regra.formas.remove(pix)
    assert enfileirados
    enfileirados.clear()
    with django_capture_on_commit_callbacks(execute=True):
        regra.delete()
    assert set(enfileirados) == {("shopify", "produtos", "update", str(produto.pk))}
