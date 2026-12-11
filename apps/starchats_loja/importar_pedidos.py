"""Pedido do catalogo do StarChats (GET catalog/orders/<id>) no pedido do hub.

    pedido, criado = importar_pedido(json_do_pedido)

Status do hub: cancelado -> cancelado; completed -> concluido; confirmado e pago (ou a
pagar na entrega) -> processando; o resto -> pendente. Nunca volta atras: o ERP ja pode
ter andado com o pedido. O mesmo pedido chegando de novo atualiza, nao duplica: quem
segura dois webhooks juntos e o indice unico do vinculo "pedidos".
"""

from django.db import IntegrityError, transaction

from apps.core.models import ExternalReference, Origin
from apps.loja.dinheiro import ZERO, texto
from apps.loja.models import PagamentoPedido, Pedido
from apps.loja.services.extras_pedido import mesclar_extras
from apps.loja.services.pedidos import gravar_endereco_do_pedido, gravar_transacao
from apps.loja.services.pedidos_ativos import ignorar_entrada
from apps.loja.services.servicos_automaticos import completar as servicos_automaticos
from apps.loja.totais import recalcular_totais
from apps.starchats_loja import vinculos
from apps.starchats_loja.contexto import avisar
from apps.starchats_loja.importar_cliente import cliente_do_pedido, contato, endereco
from apps.starchats_loja.importar_itens import gravar_itens
from apps.starchats_loja.valores import data, valor

ORIGEM = Origin.STARCHATS
S, F = Pedido.Status, Pedido.StatusFinanceiro
FINANCEIRO = {"paid": F.PAGO, "partial": F.PARCIAL, "cancelled": F.ESTORNADO}
# Status que o StarChats pode fazer andar, e so para a frente. Os de fora (cancelado,
# reembolsado...) foram decisao do hub ou do ERP.
PESO = {S.RASCUNHO: 0, S.PENDENTE: 0, S.CONFIRMADO: 0, S.AGUARDANDO: 0, S.PROCESSANDO: 1,
        S.CONCLUIDO: 2}
PAGAMENTOS = {"pix": "Pix", "cash": "Dinheiro", "credit_card": "Cartao de credito",
              "debit_card": "Cartao de debito", "bank_slip": "Boleto",
              "bank_transfer": "Transferencia", "voucher": "Vale", "other": "Outro"}


def _pedido_da_linha(dados):
    externo = str(dados["id"])
    obj = vinculos.existente("pedidos", Pedido, externo)
    if obj is not None:
        return obj, False
    try:
        with transaction.atomic():
            obj = Pedido.objects.create(external_number=str(dados.get("number") or externo),
                                        source_name="starchats", source_reference=externo,
                                        origin=ORIGEM)
            ExternalReference.objects.create(platform=ORIGEM, entity_type="pedidos",
                                             external_id=externo, object_id=str(obj.pk),
                                             origin=ORIGEM)
    except IntegrityError:
        return vinculos.existente("pedidos", Pedido, externo), False
    return obj, True


def status_do_hub(dados):
    if dados.get("status") == "cancelled":
        return S.CANCELADO
    if dados.get("overall_status") == "completed":
        return S.CONCLUIDO
    pago = dados.get("payment_status") == "paid" or dados.get("pay_on_delivery")
    return S.PROCESSANDO if dados.get("status") == "confirmed" and pago else S.PENDENTE


def _status(pedido, dados):
    novo, atual = status_do_hub(dados), PESO.get(pedido.status)
    if novo == S.CANCELADO or (atual is not None and PESO[novo] > atual):
        pedido.status = novo
    pedido.financial_status = FINANCEIRO.get(dados.get("payment_status"), F.PENDENTE)
    if dados.get("fulfillment_status") in ("delivered", "picked_up"):
        pedido.fulfillment_status = Pedido.StatusEntrega.ATENDIDO
        pedido.fulfilled_at = data(dados.get("delivered_at")) or pedido.fulfilled_at
    metodo = dados.get("payment_method") or ""
    titulo = PAGAMENTOS.get(metodo, metodo)
    na_entrega = bool(titulo and dados.get("pay_on_delivery"))
    pedido.forma_pagamento = metodo[:100]
    pedido.forma_pagamento_titulo = f"{titulo} na entrega" if na_entrega else titulo
    pedido.placed_at = data(dados.get("created_at")) or pedido.placed_at
    pagos = [p for p in (data(x.get("paid_at")) for x in dados.get("payments") or []) if p]
    pedido.paid_at = max(pagos) if pagos and dados.get("payment_status") == "paid" else None
    pedido.cancelled_at = data(dados.get("cancelled_at")) or pedido.cancelled_at


def _linhas(pedido, dados):
    entrega = dados.get("freight") or {}
    frete = valor(dados.get("freight_value")) or ZERO
    nome = str(entrega.get("name") or ("Entrega" if dados.get("delivers", True)
                                       else "Retirada na loja"))
    pedido.linhas_frete = [{"id": 1, "method_id": str(entrega.get("table_id") or ""),
                            "method_title": nome, "total": texto(frete), "total_tax": "0.00",
                            "taxes": [], "meta_data": []}] if entrega or frete else []
    pedido.shipping_method = nome[:150]
    desconto = valor(dados.get("discount")) or ZERO
    # Desconto do pedido inteiro (cupom + forma de pagamento): taxa negativa, como no Woo.
    pedido.linhas_taxa = [{"id": 1, "name": "Desconto do pedido", "total": texto(-desconto),
                           "total_tax": "0.00", "tax_class": "", "tax_status": "none",
                           "taxes": [], "meta_data": []}] if desconto else []
    cupom = dados.get("coupon_code")
    # discount 0: o valor ja esta na taxa acima; repetir descontaria duas vezes no ERP.
    pedido.linhas_cupom = [{"id": 1, "code": cupom, "discount": "0.00", "discount_tax": "0.00",
                            "meta_data": []}] if cupom else []


def _conferir_total(pedido, dados):
    esperado = valor(dados.get("total"))
    if esperado is not None and esperado != pedido.total:
        avisar(f"Total do hub {pedido.total} difere do StarChats {esperado}; confira o pedido.",
               recurso="pedidos", id=pedido.pk, descricao=pedido.number, id_externo=dados["id"])


def _comprador(pedido, dados, do_contato):
    pedido.email = ((do_contato.get("email") or "").strip() or pedido.email)[:254]
    pedido.telefone = str(do_contato.get("phone_number") or pedido.telefone)[:30]
    pedido.cliente = cliente_do_pedido(dados, do_contato) or pedido.cliente
    entrega = dados.get("delivery_address") or {}
    cobranca = dados.get("billing_address") or {}
    for tipo, origem in (("billing", cobranca if cobranca.get("street") else entrega),
                         ("shipping", entrega)):
        limpo = endereco(dados, origem, do_contato)
        # Retirada na loja nao tem rua: a cobranca leva nome, documento e telefone mesmo
        # assim (o ERP fatura por eles); a entrega fica sem endereco.
        if limpo.get("address_1") or tipo == "billing":
            gravar_endereco_do_pedido(pedido, tipo, limpo)


def _pagamento(pedido, dados):
    referencias = [p["reference"] for p in dados.get("payments") or [] if p.get("reference")]
    pagamento = gravar_transacao(
        pedido, str(referencias[0] if referencias else f"starchats-{dados['id']}")[:255])
    pagamento.amount, pagamento.currency = pedido.total, pedido.moeda
    pagamento.paid_at = pedido.paid_at
    pagamento.status = {F.PAGO: PagamentoPedido.Status.PAGO,
                        F.ESTORNADO: PagamentoPedido.Status.ESTORNADO}.get(
        pedido.financial_status, PagamentoPedido.Status.PENDENTE)
    pagamento.save()


def importar_pedido(dados):
    conhecido = vinculos.existente("pedidos", Pedido, dados["id"])
    # Antes do lock: a chamada a API nao pode segurar a linha do pedido. Pedido que ja tem
    # telefone nao precisa do contato de novo.
    do_contato = {} if conhecido and conhecido.telefone else contato(dados)
    return _importar(dados, do_contato)


@transaction.atomic
def _importar(dados, do_contato):
    pedido, criado = _pedido_da_linha(dados)
    # Lock e releitura: o que foi lido antes do lock pode ser de outro webhook.
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if ignorar_entrada(pedido, "starchats"):
        return pedido, False
    _comprador(pedido, dados, do_contato)
    _status(pedido, dados)
    _linhas(pedido, dados)
    pedido.observacao_cliente = dados.get("notes") or pedido.observacao_cliente
    pedido.save()
    servicos = gravar_itens(pedido, dados)
    origem = {"canal": "starchats", "id": str(dados["id"]), "vendedor": dados.get("seller_name"),
              "conversa": dados.get("conversation_id"), "troco_para": dados.get("change_for")}
    mesclar_extras(pedido, {"origem": origem} if servicos is None
                   else {"origem": origem, "servicos": servicos})
    pedido.save(update_fields=["metadados", "updated_at"])
    servicos_automaticos(pedido)
    recalcular_totais(pedido)
    _conferir_total(pedido, dados)
    _pagamento(pedido, dados)
    return pedido, criado
