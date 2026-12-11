"""Catalogo do StarChats entrando no hub: produto, categoria, cupom e dias da semana."""

from decimal import Decimal

import pytest

from apps.loja.models import Categoria, Cupom, Produto
from apps.starchats_loja.dias import do_starchats, para_starchats
from apps.starchats_loja.endereco import EnderecoInvalido, normalizar, raiz_da_api
from apps.starchats_loja.importar_catalogo import importar_categorias, importar_produto
from apps.starchats_loja.importar_cupons import importar_cupom
from apps.starchats_loja.sincronizar import sincronizar_loja
from apps.starchats_loja.tests.loja_falsa import StarChatsFalso, configuracao, produto
from apps.starchats_loja.texto import texto_simples


@pytest.mark.django_db
def test_produto_novo_entra_com_as_variantes():
    obj, criado = importar_produto(produto())

    assert criado and (obj.nome, obj.tipo, obj.marca) == (
        "Camiseta", Produto.Tipo.VARIAVEL, "Marca X")
    azul, verde = obj.variantes.order_by("sku")
    assert (azul.price, azul.inventory_quantity, azul.weight) == (
        Decimal("49.90"), 3, Decimal("0.250"))
    assert verde.sale_price == Decimal("55.00")
    assert azul.opcoes.get().valor.valor == "Azul"


@pytest.mark.django_db
def test_produto_que_ja_existe_pelo_sku_so_muda_preco_e_estoque():
    """O webhook apagava o nome e a descricao arrumados no hub."""
    obj, _ = importar_produto(produto())
    obj.nome, obj.descricao = "Nome do hub", "<p>Algodao</p>"
    obj.save()

    mesmo, criado = importar_produto(produto(variants=[
        {**produto()["variants"][0], "price": "39.90"}]))

    mesmo.refresh_from_db()
    assert not criado and mesmo.pk == obj.pk and mesmo.nome == "Nome do hub"
    assert mesmo.variantes.get(sku="CAM-AZ").price == Decimal("39.90")
    assert importar_produto(produto(), sobrescrever=True)[0].descricao == "<p>Algodao</p>"


@pytest.mark.django_db
def test_servico_do_starchats_nao_vira_produto():
    assert importar_produto(produto(product_type="service")) == (None, False)
    assert not Produto.objects.exists()


@pytest.mark.django_db
def test_categoria_filha_que_vem_antes_da_mae_fica_embaixo_dela():
    importar_categorias([{"id": 2, "name": "Camisetas", "parent_id": 1},
                         {"id": 1, "name": "Roupas", "parent_id": None}])

    assert Categoria.objects.get(nome="Camisetas").pai.nome == "Roupas"


@pytest.mark.django_db
def test_cupom_de_produto_desconhecido_nao_vale_para_a_loja_toda():
    """Virar "todos" daria o desconto no catalogo inteiro."""
    cupom, criado = importar_cupom({
        "id": 3, "code": "PROMO10", "name": "Promo", "discount_type": "percentage",
        "value": "10", "active": True, "weekdays": [0, 1], "min_subtotal": "100",
        "product_scope": "products", "products": [{"id": 99, "name": "X"}]})

    cupom.refresh_from_db()
    assert criado and cupom.product_eligibility == Cupom.ElegibilidadeProduto.PRODUTOS
    assert cupom.minimum_requirement == Cupom.RequisitoMinimo.SUBTOTAL
    assert cupom.dias_semana == ["0", "6"], "segunda e domingo no hub"


@pytest.mark.django_db
def test_sincronizar_traz_o_que_esta_ligado_e_um_item_ruim_nao_para_os_outros(
        conta, monkeypatch):
    ruim = {"id": 16, "name": "Ruim", "product_type": "simple", "variants": [{"sku": "X"}]}
    StarChatsFalso({"catalog/products": {"payload": [ruim, produto()]}}).instalar(monkeypatch)

    mensagem = sincronizar_loja(configuracao(conta, receber=[("produtos", "get")]),
                                lambda *_a: None)

    assert [p.nome for p in Produto.objects.all()] == ["Camiseta"]
    assert mensagem.startswith("2 itens encontrados; 1 novos")


def test_dias_da_semana_vao_e_voltam():
    """Segunda e "0" no hub e 1 no StarChats: sem converter, o cupom valia no dia errado."""
    assert para_starchats(["0", "6"]) == [0, 1]
    assert do_starchats(para_starchats(["2", "4"])) == ["2", "4"]


def test_endereco_da_conta_vira_a_raiz_da_api():
    colado = "https://app.starchats.com.br/app/accounts/3/inbox/9"
    assert normalizar(colado) == "https://app.starchats.com.br/app/accounts/3"
    assert raiz_da_api(colado) == "https://app.starchats.com.br/api/v1/accounts/3/"
    with pytest.raises(EnderecoInvalido):
        normalizar("http://app.starchats.com.br/app/accounts/3")


def test_descricao_html_vira_texto():
    assert texto_simples("<p>Sof&aacute;</p><ul><li>3 lugares</li></ul>") == "Sofá\n3 lugares"
