"""Catalogo do hub indo para o StarChats."""

from decimal import Decimal

import pytest

from apps.core.models import ExternalReference
from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import (
    Categoria,
    Cupom,
    ItemBundle,
    Pedido,
    Produto,
    RegraServico,
    Servico,
)
from apps.starchats_loja import vinculos
from apps.starchats_loja.envio.marketplace import StarChatsMarketplace
from apps.starchats_loja.tests.loja_falsa import StarChatsFalso, configuracao, pedido

pytestmark = pytest.mark.django_db
ENVIA = [(r, o) for r in ("produtos", "estoque", "categorias", "cupons", "pedidos")
         for o in ("create", "update", "delete")]


@pytest.fixture
def loja(conta, monkeypatch):
    return StarChatsFalso().instalar(monkeypatch)


@pytest.fixture
def mercado(conta, loja):
    return StarChatsMarketplace(configuracao(conta, enviar=ENVIA, enviar_servicos=True))


def _produto(nome="Mesa", sku="MESA-1", **extra):
    obj = Produto.objects.create(nome=nome, descricao="<p>Boa</p>", **extra)
    variante = obj.variante_padrao
    variante.sku, variante.price, variante.inventory_quantity = sku, Decimal("100"), 4
    variante.weight, variante.dimensions = Decimal("2"), {"length": "10,5"}
    variante.save()
    return obj


def test_produto_novo_leva_categoria_marca_e_variante(mercado, loja):
    roupas = Categoria.objects.create(nome="Moveis", slug="moveis")
    obj = _produto(marca="Acme", categoria=Categoria.objects.create(
        nome="Mesas", slug="mesas", pai=roupas))

    mercado.enviar("produtos", "create", obj.pk)

    rotas = [r for _m, r, _c in loja.escritas()]
    assert rotas == ["catalog/categories", "catalog/categories", "catalog/brands",
                     "catalog/products"]
    corpo = loja.escritas()[-1][2]["product"]
    assert (corpo["name"], corpo["reference"], corpo["product_type"], corpo["description"]) == (
        "Mesa", "MESA-1", "simple", "Boa")
    (variante,) = corpo["variants_attributes"]
    assert (variante["price"], variante["stock_quantity"], variante["length"]) == (
        Decimal("100"), 4, Decimal("10.5"))
    assert vinculos.referencia("variantes", obj.variante_padrao.pk).external_parent_id


def test_produto_que_ja_esta_la_pelo_sku_e_vinculado_e_nao_repetido(mercado, loja):
    obj = _produto()
    la = {"id": 15, "product_type": "simple", "variants": [
        {"id": 151, "sku": "MESA-1", "active": True}, {"id": 152, "sku": "OUTRA"}]}
    loja.respostas.update({"catalog/products": {"payload": [la]}, "catalog/products/15": la})

    assert mercado.enviar("produtos", "create", obj.pk) == "criado 15"

    ((metodo, rota, corpo),) = loja.escritas()
    assert (metodo, rota) == ("PATCH", "catalog/products/15")
    linhas = corpo["product"]["variants_attributes"]
    assert linhas[0]["id"] == 151 and linhas[1] == {"id": 152, "active": False}


def test_variante_sem_preco_nao_fica_a_venda(mercado, loja):
    """Sem preco no hub ia "0.00" e ativa: o cliente fecharia o pedido de graca."""
    obj = _produto()
    variante = obj.variante_padrao
    variante.price = None
    variante.save()

    mercado.enviar("produtos", "create", obj.pk)

    assert loja.escritas()[-1][2]["product"]["variants_attributes"][0]["active"] is False


def test_estoque_manda_so_a_quantidade_e_a_do_kit(mercado, loja):
    peca = _produto()
    kit = Produto.objects.create(nome="Kit", tipo=Produto.Tipo.BUNDLE)
    ItemBundle.objects.create(bundle_product=kit, component_variant=peca.variante_padrao,
                              quantity=2)
    mercado.enviar("produtos", "create", peca.pk)
    mercado.enviar("produtos", "create", kit.pk)
    loja.chamadas.clear()

    mercado.enviar("estoque", "update", peca.variante_padrao.pk)

    linhas = [c["product"]["variants_attributes"][0] for _m, _r, c in loja.escritas("PATCH")]
    assert [linha["stock_quantity"] for linha in linhas] == [2, 4]


def test_servico_vira_produto_service_com_a_regra(mercado, loja):
    obj = _produto()
    mercado.enviar("produtos", "create", obj.pk)
    servico = Servico.objects.create(nome="Montagem", sku="SERV-M", preco=Decimal("80"))
    regra = RegraServico.objects.create(servico=servico, tipo=RegraServico.Tipo.PRODUTO)
    regra.produtos.add(obj)
    sem_produto = RegraServico.objects.create(servico=servico)
    loja.chamadas.clear()

    mercado.enviar("servicos", "create", servico.pk)

    (_, rota, do_produto), (_, rota_regra, da_regra) = loja.escritas()
    assert (rota, rota_regra) == ("catalog/products", "catalog/rules")
    assert do_produto["product"]["product_type"] == "service"
    assert da_regra["rule"]["product_ids"] == vinculos.ids("produtos", [obj])
    assert (da_regra["rule"]["price"], da_regra["rule"]["automatic"]) == (Decimal("80"), False)
    assert not vinculos.externo_id("regras_servico", sem_produto.pk), "valeria para tudo"


def test_regra_apagada_no_hub_sai_do_starchats(mercado, loja):
    obj = _produto()
    mercado.enviar("produtos", "create", obj.pk)
    servico = Servico.objects.create(nome="Montagem", sku="SERV-M")
    regra = RegraServico.objects.create(servico=servico, tipo=RegraServico.Tipo.PRODUTO)
    regra.produtos.add(obj)
    mercado.enviar("servicos", "create", servico.pk)
    externo = vinculos.externo_id("servicos", servico.pk)
    loja.respostas[f"catalog/products/{externo}"] = {"id": int(externo), "variants": []}
    regra.delete()
    loja.chamadas.clear()

    mercado.enviar("servicos", "update", servico.pk)

    assert [m for m, _r, _c in loja.escritas()] == ["PATCH", "DELETE"]


def test_cupom_que_o_starchats_nao_entende_nao_vai_pela_metade(mercado, loja):
    """Ir sem a restricao daria o desconto a quem nao tem direito."""
    cupom = Cupom.objects.create(code="vip", name="VIP", discount_type="percentage",
                                 value=10, status="active", customer_eligibility="customer_tags")

    with pytest.raises(EnvioNaoSuportado):
        mercado.enviar("cupons", "create", cupom.pk)
    assert not loja.escritas()

    vinculos.referenciar("cupons", 5, cupom)
    with pytest.raises(EnvioNaoSuportado):
        mercado.enviar("cupons", "update", cupom.pk)
    assert loja.escritas() == [("PATCH", "catalog/coupons/5", {"coupon": {"active": False}})]


def test_cupom_vai_com_dia_e_minimo_so_do_requisito(mercado, loja):
    cupom = Cupom.objects.create(
        code="promo10", name="Promo", discount_type="percentage", value=10, status="active",
        minimum_subtotal=50, minimum_requirement="none", dias_semana=["0"])

    mercado.enviar("cupons", "create", cupom.pk)

    corpo = loja.escritas()[0][2]["coupon"]
    assert (corpo["code"], corpo["weekdays"], corpo["min_subtotal"]) == ("PROMO10", [1], None)


@pytest.mark.parametrize(("status", "la", "esperado"), [
    ("cancelled", {}, ["cancel"]),
    ("cancelled", {"status": "cancelled"}, []),
    ("processing", {"status": "open"}, ["confirm"]),
    ("completed", {"fulfillment_status": "ready"}, ["shipped", "delivered"]),
    ("completed", {"delivers": False}, ["ready", "picked_up"]),
])
def test_situacao_do_pedido_manda_so_o_que_falta(mercado, loja, status, la, esperado):
    """Confirmar ou cancelar duas vezes devolve 422 e a tarefa ficava falhando."""
    obj = Pedido.objects.create(status=status)
    vinculos.referenciar("pedidos", 7, obj)
    loja.respostas["catalog/orders/7"] = pedido(**la)

    mercado.enviar("pedidos", "update", obj.pk)

    assert [(c or {}).get("step") or r.rpartition("/")[2]
            for _m, r, c in loja.escritas()] == esperado


def test_excluir_o_que_ja_sumiu_la_tira_os_vinculos(mercado, loja):
    obj = _produto()
    mercado.enviar("produtos", "create", obj.pk)

    assert mercado.enviar("produtos", "delete", obj.pk) == "excluido"
    assert not ExternalReference.objects.filter(platform="starchats",
                                                entity_type="variantes").exists()
