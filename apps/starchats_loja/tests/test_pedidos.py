"""Pedido do StarChats entrando no hub."""

from decimal import Decimal

import pytest

from apps.loja.models import Cliente, Pedido, Servico
from apps.loja.services.clientes import endereco_do_cliente
from apps.loja.services.extras_pedido import extras
from apps.starchats_loja import vinculos
from apps.starchats_loja.contexto import coletando_avisos, usando_configuracao
from apps.starchats_loja.importar_catalogo import importar_produto
from apps.starchats_loja.importar_pedidos import importar_pedido
from apps.starchats_loja.tests.loja_falsa import (
    CONTATO,
    ENDERECO,
    StarChatsFalso,
    configuracao,
    item,
    pedido,
    produto,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def loja(conta, monkeypatch):
    falsa = StarChatsFalso({"contacts/44": CONTATO}).instalar(monkeypatch)
    cfg = configuracao(conta, receber_servicos=True)
    with usando_configuracao(cfg), coletando_avisos() as avisos:
        falsa.avisos, falsa.cfg = avisos, cfg
        yield falsa


def _importar(**extra):
    obj, criado = importar_pedido(pedido(**extra))
    obj.refresh_from_db()
    return obj, criado


def _servico():
    servico = Servico.objects.create(nome="Montagem", sku="SERV-M", preco=Decimal("80"))
    vinculos.referenciar("servicos_variantes", 501, servico)
    return servico


def test_pedido_pago_entra_completo_e_com_o_total_do_starchats(loja):
    importar_produto(produto())

    obj, criado = _importar()

    assert criado and not loja.avisos
    assert (obj.status, obj.financial_status) == (Pedido.Status.PROCESSANDO,
                                                  Pedido.StatusFinanceiro.PAGO)
    assert (obj.external_number, obj.source_name, obj.total) == (
        "1007", "starchats", Decimal("104.80"))
    linha = obj.itens.get()
    assert (linha.variante.sku, linha.quantidade, linha.total) == (
        "CAM-AZ", 2, Decimal("99.80"))
    assert obj.forma_pagamento_titulo == "Pix" and obj.email == "ana@exemplo.test"
    cliente = Cliente.objects.get()
    assert obj.cliente == cliente and cliente.cpf == "52998224725"
    assert obj.linhas_cupom[0]["code"] == "PROMO5"


def test_mesmo_pedido_de_novo_atualiza_sem_duplicar(loja):
    """O StarChats manda created, updated e status_changed do mesmo pedido."""
    importar_produto(produto())
    _importar(payment_status="pending", payments=[])

    obj, criado = _importar()

    assert not criado and Pedido.objects.count() == 1 and obj.itens.count() == 1
    assert obj.status == Pedido.Status.PROCESSANDO


def test_pedido_que_o_erp_concluiu_nao_volta_atras(loja):
    """O webhook atrasado devolvia o pedido concluido para processando."""
    importar_produto(produto())
    obj, _ = _importar()
    obj.status = Pedido.Status.CONCLUIDO
    obj.save()

    assert _importar()[0].status == Pedido.Status.CONCLUIDO
    assert _importar(status="cancelled")[0].status == Pedido.Status.CANCELADO


def test_item_que_o_hub_nao_tem_traz_o_produto_inteiro(loja):
    """Cadastro minimo deixava o ERP com produto sem peso, marca e variantes."""
    loja.respostas["catalog/products"] = {"payload": [produto()]}

    obj, _ = _importar()

    assert obj.itens.get().produto.marca == "Marca X"


def test_servico_vira_servico_do_item_sem_mudar_o_total(loja):
    """Reimportar somava o servico outra vez no item."""
    importar_produto(produto())
    servico = _servico()
    dados = {"total": "184.80", "items": [item(), item(
        id=72, variant_id=501, parent_item_id=71, kind="service", sku="SERV-M",
        name="Montagem", quantity="1", unit_price="80.00", total="80.00")]}

    _importar(**dados)
    obj, _ = _importar(**dados)

    linha = obj.itens.get()
    assert linha.total == Decimal("179.80") and obj.total == Decimal("184.80")
    gravado = extras(obj)["servicos"]
    assert len(gravado) == 1 and not loja.avisos
    assert (gravado[0]["servico_id"], gravado[0]["preco"], gravado[0]["item_id"]) == (
        servico.pk, "80.00", linha.pk)


def test_servico_entra_como_item_avulso_com_o_receber_desligado(loja):
    importar_produto(produto())
    _servico()
    loja.cfg.receber_servicos = False

    obj, _ = _importar(total="184.80", items=[item(), item(
        id=72, variant_id=501, parent_item_id=71, kind="service", sku="SERV-M",
        unit_price="80.00", quantity="1", total="80.00")])

    assert obj.itens.count() == 2 and obj.total == Decimal("184.80")


def test_retirada_a_pagar_na_entrega_entra_para_separar_com_documento(loja):
    importar_produto(produto())

    obj, _ = _importar(payment_status="pending", payments=[], pay_on_delivery=True,
                       payment_method="cash", delivers=False, delivery_address=None,
                       freight=None, freight_value="0", total="94.80")

    assert obj.status == Pedido.Status.PROCESSANDO
    assert obj.forma_pagamento_titulo == "Dinheiro na entrega"
    assert obj.paid_at is None and obj.shipping_method == "Retirada na loja"


@pytest.mark.parametrize("enderecos", [
    {"delivery_address": None, "billing_address": dict(ENDERECO)},
    {"delivery_address": dict(ENDERECO), "billing_address": None},
], ids=["so_cobranca", "so_entrega"])
def test_mesmo_endereco_de_entrega_e_cobranca_preenche_os_dois(loja, enderecos):
    """Marcado "mesmo endereco", o StarChats manda um so: a entrega ficava vazia no hub
    e o ERP recebia o pedido sem para onde entregar."""
    importar_produto(produto())

    obj, _ = _importar(**enderecos)

    assert obj.endereco_cobranca.address_line_1 == "Rua 3"
    assert obj.endereco_entrega.address_line_1 == "Rua 3"
    cliente = obj.cliente
    assert endereco_do_cliente(cliente, "shipping").address_line_1 == "Rua 3"
    assert endereco_do_cliente(cliente, "billing").address_line_1 == "Rua 3"


def test_retirada_com_cobranca_nao_inventa_endereco_de_entrega(loja):
    importar_produto(produto())

    obj, _ = _importar(delivers=False, delivery_address=None,
                       billing_address=dict(ENDERECO), freight=None, freight_value="0",
                       total="94.80")

    assert obj.endereco_cobranca.address_line_1 == "Rua 3"
    assert obj.endereco_entrega is None


def test_total_diferente_vira_aviso(loja):
    importar_produto(produto())

    _importar(total="999.00")

    assert any("difere do StarChats" in a["motivo"] for a in loja.avisos)


def test_contato_fora_do_ar_nao_perde_a_venda(loja):
    importar_produto(produto())
    del loja.respostas["contacts/44"]

    obj, criado = _importar()

    assert criado and obj.cliente is None
    assert any("contato nao foi lido" in a["motivo"] for a in loja.avisos)
