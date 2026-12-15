"""Criar produto com "id" no corpo e recusado, como no WooCommerce (v1)."""

import json
from decimal import Decimal

import pytest

from apps.loja.models import Produto
from apps.loja.services.variantes import criar_produto, obter_variante_padrao

pytestmark = pytest.mark.django_db
URL = "/wp-json/wc/v1/products"


@pytest.fixture
def colchao(conta):
    produto = criar_produto("Colchao", sku="COL-1", price=Decimal("229"))
    variante = obter_variante_padrao(produto)
    variante.sale_price = Decimal("129.99")
    variante.save()
    return produto


def _corpo(produto):
    return {"id": str(produto.pk), "name": "COLCHAO D20 SOLTEIRO", "sale_price": "",
            "regular_price": "129.99", "stock_quantity": "162"}


def _post(api, url, corpo):
    return api.post(url, data=json.dumps(corpo), content_type="application/json")


def test_criar_com_id_e_recusado_e_nao_duplica_o_produto(api, colchao):
    """O hub criava outro produto com o preco novo e o do id ficava com o preco antigo:
    o ERP achava que tinha atualizado. O Woo real devolve 400 e nada muda."""
    resposta = _post(api, URL, _corpo(colchao))

    assert resposta.status_code == 400
    assert resposta.json()["code"] == "woocommerce_rest_product_exists"
    assert Produto.objects.count() == 1


def test_lote_create_com_id_devolve_erro_no_item(api, colchao):
    resposta = _post(api, f"{URL}/batch", {"create": [_corpo(colchao)]})

    item = resposta.json()["create"][0]
    assert item["error"]["code"] == "woocommerce_rest_product_exists"
    assert Produto.objects.count() == 1


@pytest.mark.parametrize("vazio", [0, "0", "", None])
def test_criar_com_id_vazio_continua_criando(api, vazio):
    """No Woo so id preenchido barra; 0 e "" (o "empty" do PHP) criam normal."""
    resposta = _post(api, URL, {"id": vazio, "name": "Travesseiro", "regular_price": "30"})

    assert resposta.status_code == 201


def test_atualizar_pelo_id_troca_o_preco_e_tira_a_promocao(api, colchao):
    """O caminho certo para o ERP: PUT no id do produto."""
    resposta = api.put(f"{URL}/{colchao.pk}", data=json.dumps(_corpo(colchao)),
                       content_type="application/json")

    variante = obter_variante_padrao(colchao)
    assert resposta.status_code == 200
    assert (variante.price, variante.sale_price, variante.inventory_quantity) == (
        Decimal("129.99"), None, 162)
