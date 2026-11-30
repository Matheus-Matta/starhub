"""Formas de pagamento vindas da Shopify: nome do gateway e handle do checkout.

A Shopify nao lista as formas do checkout com nome; o hub aprende pelos pedidos. Sem
isso o operador teria de digitar o handle (codigo opaco) e um erro de digitacao
deixaria o checkout sem desconto, ou com desconto na forma errada.
"""

import logging
from decimal import Decimal

import pytest

from apps.core.models import ExternalReference
from apps.integracoes.models import ConfiguracaoIntegracao
from apps.loja.models import DescontoPagamento, FormaPagamento, Produto
from apps.loja.services.variantes import criar_produto
from apps.shopify import formas_pagamento
from apps.shopify.tests.pedido_exemplo import pedido_shopify, produto_shopify_falso  # noqa: F401
from apps.shopify.webhooks import processar_webhook

pytestmark = pytest.mark.usefixtures("produto_shopify_falso")
LOGGER = "apps.shopify.formas_pagamento"


def _pedido(gateway, handle=None, numero=1001):
    atributos = [{"name": "_starhub_pagamento", "value": handle}] if handle else []
    dados = pedido_shopify(payment_gateway_names=[gateway], note_attributes=atributos,
                           id=numero, name=f"#{numero}", order_number=numero,
                           admin_graphql_api_id=f"gid://shopify/Order/{numero}")
    processar_webhook(None, "pedidos", "create", dados, lambda *_: None)


@pytest.fixture
def loja(db):
    ConfiguracaoIntegracao.objects.create(nome="Shopify", dominio_loja="loja.myshopify.com")
    criar_produto("Poltrona Exemplo", sku="POLTRONA-001", price=Decimal("1499.90"))


def _handles():
    return dict(ExternalReference.objects.filter(entity_type="formas_pagamento")
                .values_list("external_id", "object_id"))


@pytest.mark.django_db
def test_pedido_cria_a_forma_e_liga_o_handle_do_checkout(loja):
    _pedido("Appmax Pix", "h-pix")

    pix = FormaPagamento.objects.get(nome="Appmax Pix")
    assert _handles() == {"h-pix": str(pix.pk)}


@pytest.mark.django_db
def test_pedido_sem_atributo_so_cria_a_forma(loja):
    _pedido("Appmax Boleto")
    assert list(FormaPagamento.objects.values_list("nome", flat=True)) == ["Appmax Boleto"]
    assert _handles() == {}


@pytest.mark.django_db
def test_handle_de_uma_forma_pago_em_outra_avisa_e_nao_troca(loja, caplog):
    """Checkout expresso pula a extensao: o atributo do Pix chega num pedido do cartao."""
    _pedido("Appmax Pix", "h-pix")
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        _pedido("Appmax - Cartao de Credito", "h-pix", numero=1002)

    assert "#1002" in caplog.text and "Cartao" in caplog.text
    assert _handles() == {"h-pix": str(FormaPagamento.objects.get(nome="Appmax Pix").pk)}


@pytest.mark.django_db
def test_handle_novo_reenvia_os_produtos_com_regra_na_forma(loja, monkeypatch):
    """O metafield do produto so ganha o handle se o produto for enviado de novo."""
    produto = Produto.objects.create(nome="Mesa")
    pix = FormaPagamento.objects.create(nome="Appmax Pix")
    DescontoPagamento.objects.create(produto=produto, valor=Decimal("1200")).formas.add(pix)
    reenviados = []
    monkeypatch.setattr(formas_pagamento, "obter", lambda: type(
        "D", (), {"filhos_do_produto": staticmethod(reenviados.append)})())

    _pedido("Appmax Pix", "h-pix")

    assert reenviados == [produto]


class _Cliente:
    def __init__(self, paginas):
        self.paginas = paginas

    def graphql(self, query, variables=None):
        return {"orders": self.paginas.pop(0)}


@pytest.mark.django_db
def test_buscar_formas_le_os_gateways_dos_pedidos_sem_repetir(monkeypatch):
    FormaPagamento.objects.create(nome="Appmax Pix")
    paginas = [
        {"nodes": [{"paymentGatewayNames": ["Appmax Pix"]},
                   {"paymentGatewayNames": ["Appmax Boleto", " "]}],
         "pageInfo": {"hasNextPage": True, "endCursor": "c1"}},
        {"nodes": [{"paymentGatewayNames": ["Appmax Boleto"]}], "pageInfo": {}},
    ]
    monkeypatch.setattr(formas_pagamento, "ShopifyClient", lambda _c: _Cliente(paginas))

    resultado = formas_pagamento.buscar_formas(None, lambda *_: None)

    assert resultado["novas"] == ["Appmax Boleto"]
    assert sorted(FormaPagamento.objects.values_list("nome", flat=True)) == [
        "Appmax Boleto", "Appmax Pix"]
