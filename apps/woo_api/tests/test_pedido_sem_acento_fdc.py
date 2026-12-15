"""Pedido sai sem acento so para a FDC; o hub guarda como veio."""

from decimal import Decimal

import pytest

from apps.loja.models import Pedido
from apps.loja.services.variantes import criar_produto
from apps.woo_api.recursos.pedidos_saida import pedido_para_woo
from apps.woo_api.tests.conftest import criar_pedido

pytestmark = pytest.mark.django_db
URL = "/wp-json/wc/v1/orders"
ACENTUADO = {
    "billing": {"first_name": "João", "last_name": "Conceição", "address_1": "Praça São Ângelo",
                "neighborhood": "Jardim Açaí", "city": "São Paulo", "address_2": "Apto nº 3"},
    "shipping": {"first_name": "MÁRCIA", "address_1": "Rua Içara", "city": "Maceió"},
    "payment_method_title": "Cartão de crédito",
    "customer_note": "Entregar após às 18h, não tocar a campainha",
}


@pytest.fixture
def pedido(conta):
    produto = criar_produto("Colchão Ortopédico", sku="COL-1", price=Decimal("10"))
    return criar_pedido({**ACENTUADO, "line_items": [{"product_id": produto.pk}]})


def test_fdc_recebe_o_pedido_sem_acento_e_sem_cedilha(api, pedido):
    """A FDC grava o texto como vem e o acento chegava quebrado no cadastro dela."""
    corpo = api.get(f"{URL}/{pedido['id']}").json()

    billing, shipping = corpo["billing"], corpo["shipping"]
    assert (billing["first_name"], billing["last_name"]) == ("Joao", "Conceicao")
    assert (billing["address_1"], billing["neighborhood"]) == ("Praca Sao Angelo", "Jardim Acai")
    assert (billing["city"], billing["address_2"]) == ("Sao Paulo", "Apto no 3")
    assert (shipping["first_name"], shipping["address_1"], shipping["city"]) == (
        "MARCIA", "Rua Icara", "Maceio")
    assert corpo["payment_method_title"] == "Cartao de credito"
    assert corpo["customer_note"] == "Entregar apos as 18h, nao tocar a campainha"
    assert corpo["line_items"][0]["name"] == "Colchao Ortopedico"


def test_listagem_e_v3_da_fdc_tambem_saem_sem_acento(api, pedido):
    lista = api.get(URL).json()
    v3 = api.get(f"/wp-json/wc/v3/orders/{pedido['id']}").json()

    assert lista[0]["billing"]["city"] == v3["billing"]["city"] == "Sao Paulo"


def test_numeros_e_valores_do_pedido_nao_mudam(api, pedido):
    corpo = api.get(f"{URL}/{pedido['id']}").json()

    assert (corpo["total"], corpo["line_items"][0]["price"]) == ("10.00", 10.0)
    assert corpo["id"] == pedido["id"] and corpo["prices_include_tax"] is False


def test_hub_continua_guardando_com_acento(api, pedido):
    """So a saida para a FDC muda: o pedido no StarHub fica igual ao do marketplace."""
    obj = Pedido.objects.get()

    assert obj.endereco_cobranca.city == "São Paulo"
    assert obj.itens.get().nome == "Colchão Ortopédico"


def test_envio_para_a_loja_woocommerce_mantem_o_acento(api, pedido):
    """pedidos_legado manda o pedido para uma loja Woo, nao para a FDC: vai como esta."""
    saida = pedido_para_woo(Pedido.objects.get(), servico_no_item=True)

    assert saida["billing"]["city"] == "São Paulo"
    assert saida["line_items"][0]["name"] == "Colchão Ortopédico"
