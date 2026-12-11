"""Aplica o webhook recebido do StarChats: pedido ou produto do catalogo.

O corpo so serve para achar o id; o registro e relido pela API com o token. Assim a
entrega repetida ou fora de ordem sempre grava o estado atual.
"""

import logging

from apps.core.tenant.context import tenant_context
from apps.integracoes import sincronizacao
from apps.loja.models import Pedido, Produto
from apps.loja.services.pedidos_ativos import AVISO_WEBHOOK, desativado
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import StarChatsClient
from apps.starchats_loja.importar_catalogo import importar_produto
from apps.starchats_loja.importar_pedidos import importar_pedido

logger = logging.getLogger(__name__)
# Evento -> (recurso, operacao) da matriz.
EVENTOS = {
    "catalog_order_created": ("pedidos", "create"),
    "catalog_order_updated": ("pedidos", "update"),
    "catalog_order_status_changed": ("pedidos", "update"),
    "catalog_product_created": ("produtos", "create"),
    "catalog_product_updated": ("produtos", "update"),
    "catalog_product_deleted": ("produtos", "delete"),
}


def id_do_registro(corpo):
    """Id no corpo. A doc nao mostra o formato: vem solto ({"event", "id", ...}, como nos
    outros eventos do StarChats) ou dentro de order/product/data."""
    if not isinstance(corpo, dict):
        return ""
    for chave in ("order", "catalog_order", "product", "catalog_product", "data", "payload"):
        dentro = corpo.get(chave)
        if isinstance(dentro, dict) and id_do_registro(dentro):
            return id_do_registro(dentro)
    achado = corpo.get("id")
    return str(achado) if isinstance(achado, int | str) and achado else ""


def aceita(configuracao, recurso, operacao):
    if recurso == "pedidos":
        # Pedido novo entra com Criar ou Atualizar: a venda ja aconteceu la.
        return any(configuracao.habilitado("receber", recurso, o) for o in ("create", "update"))
    return configuracao.habilitado("receber", recurso, operacao)


def buscar_pedidos_recentes(configuracao):
    """Evento de pedido sem id reconhecido: busca pela API em vez de perder o pedido."""
    try:
        with tenant_context(configuracao.account_id):
            sincronizacao.iniciar(configuracao, sincronizacao.IMPORTAR, ["pedidos"])
    except sincronizacao.SincronizacaoEmAndamento:
        return True
    except ValueError as erro:
        logger.warning("Webhook do StarChats sem id e a busca de pedidos nao foi feita na "
                       "conta %s: %s", configuracao.pk, erro)
        return False
    return True


def processar_webhook(configuracao, recurso, operacao, externo_id, progresso):
    progresso(0, 1, f"{recurso} {externo_id}")
    mensagem = (_pedido if recurso == "pedidos" else _produto)(
        configuracao, operacao, externo_id)
    progresso(1, 1, "Webhook processado")
    return mensagem


def _pedido(configuracao, _operacao, externo_id):
    conhecido = vinculos.existente("pedidos", Pedido, externo_id) is not None
    if conhecido and not configuracao.habilitado("receber", "pedidos", "update"):
        return "Receber > Pedidos > Atualizar esta desligado."
    pedido, criado = importar_pedido(
        StarChatsClient(configuracao).get(f"catalog/orders/{externo_id}"))
    if desativado(pedido):
        return AVISO_WEBHOOK
    return f"Pedido {pedido.number} {'criado' if criado else 'atualizado'}."


def _produto(configuracao, operacao, externo_id):
    produto = vinculos.existente("produtos", Produto, externo_id)
    if operacao == "delete":
        if produto is None:
            return "Registro ja nao existia."
        produto.active = False  # some das listas; o historico fica
        produto.save()
        return "Registro desativado."
    if produto is None and not configuracao.habilitado("receber", "produtos", "create"):
        return "Registro nao encontrado; ligue Receber > Produtos > Criar para cadastrar."
    obj, criado = importar_produto(
        StarChatsClient(configuracao).get(f"catalog/products/{externo_id}"))
    if obj is None:
        return "Servico do StarChats nao vira produto no hub: ignorado."
    return f"Produto {obj.pk} {'criado' if criado else 'atualizado'}."
