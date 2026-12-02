"""Telefone do pedido sai sem o "+55" so para a FDC; o hub guarda como veio."""

import pytest

from apps.loja.models import Pedido
from apps.woo_api.recursos.pedidos_saida import pedido_para_woo
from apps.woo_api.tests.conftest import criar_pedido

pytestmark = pytest.mark.django_db
URL = "/wp-json/wc/v1/orders"
COM_DDI = {"billing": {"phone": "+55 21 99999-8888", "cellphone": "+5521988887777"},
           "shipping": {"phone": "+55 (21) 3333-4444"}}


def test_fdc_recebe_o_telefone_do_pedido_sem_o_55(api):
    """A FDC le o telefone como numero nacional; com o +55 o cadastro dela saia errado."""
    pedido = criar_pedido(COM_DDI)

    corpo = api.get(f"{URL}/{pedido['id']}").json()

    assert corpo["billing"]["phone"] == "21 99999-8888"
    assert corpo["billing"]["cellphone"] == "21988887777"
    assert corpo["shipping"]["phone"] == "(21) 3333-4444"


def test_listagem_da_fdc_tambem_sai_sem_o_55(api):
    criar_pedido(COM_DDI)

    corpo = api.get(URL).json()

    assert corpo[0]["billing"]["phone"] == "21 99999-8888"


def test_hub_continua_guardando_o_telefone_com_o_55(api):
    """So a saida para a FDC muda: o pedido no StarHub fica igual ao da loja."""
    criar_pedido(COM_DDI)

    pedido = Pedido.objects.get()

    assert pedido.endereco_cobranca.phone == "+55 21 99999-8888"
    assert pedido.endereco_entrega.phone == "+55 (21) 3333-4444"


def test_envio_para_a_loja_woocommerce_mantem_o_55(api):
    """pedidos_legado manda o pedido para uma loja Woo, nao para a FDC: vai como esta."""
    criar_pedido(COM_DDI)

    saida = pedido_para_woo(Pedido.objects.get(), servico_no_item=True)

    assert saida["billing"]["phone"] == "+55 21 99999-8888"


def test_telefone_sem_55_ou_de_outro_pais_sai_como_esta(api):
    pedido = criar_pedido({"billing": {"phone": "21 99999-8888", "cellphone": "+351 912 345 678"}})

    billing = api.get(f"{URL}/{pedido['id']}").json()["billing"]

    assert (billing["phone"], billing["cellphone"]) == ("21 99999-8888", "+351 912 345 678")
