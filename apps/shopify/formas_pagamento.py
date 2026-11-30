"""Formas de pagamento da Shopify: nome (do pedido) e handle (do checkout).

A Shopify nao tem consulta que liste as formas do checkout com nome. Entao:

- **nome**: `buscar_formas` le `paymentGatewayNames` dos pedidos recentes da loja
  (ex.: "Appmax Pix") e o webhook de pedido acrescenta o de cada pedido novo.
- **handle**: a extensao pagamento-escolhido grava no checkout o atributo
  `_starhub_pagamento` com o handle escolhido; o pedido chega com o atributo e o
  gateway, e `aprender` liga os dois. Um pedido por forma basta (pode ser um Pix nao
  pago, depois cancelado).

O vinculo e ExternalReference `formas_pagamento` (external_id = handle): o indice unico
dele garante um handle numa forma so, mesmo com dois webhooks ao mesmo tempo.
"""

import logging

from django.db import IntegrityError, transaction

from apps.core import origem
from apps.core.models import ExternalReference, Origin
from apps.integracoes.envio.distribuidor import obter
from apps.loja.models import FormaPagamento, Produto
from apps.shopify.cliente import ShopifyClient
from apps.shopify.pedidos_base import atributo

ATRIBUTO = "_starhub_pagamento"
ENTIDADE = "formas_pagamento"
PEDIDOS = """query ($depois: String) {
  orders(first: 250, after: $depois, sortKey: CREATED_AT, reverse: true) {
    nodes { paymentGatewayNames } pageInfo { hasNextPage endCursor }
  }
}"""
PAGINAS = 4  # 1000 pedidos: cobre as formas em uso sem pesar no limite da API

logger = logging.getLogger(__name__)


def _vinculos():
    return ExternalReference.objects.filter(platform=Origin.SHOPIFY, entity_type=ENTIDADE)


def handles_por_forma(ids):
    resultado = {}
    for object_id, handle in _vinculos().filter(object_id__in=[str(i) for i in ids]) \
            .values_list("object_id", "external_id"):
        resultado.setdefault(int(object_id), []).append(handle)
    return resultado


def forma_do_nome(nome):
    nome = (nome or "").strip()[:200]
    if not nome:
        return None
    forma, _ = FormaPagamento.objects.get_or_create(nome=nome)
    return forma


def aprender(dados, gateway):
    """Grava a forma do pedido e liga o handle do checkout a ela. Chamado no import."""
    forma = forma_do_nome(gateway)
    handle = atributo(dados, [ATRIBUTO])
    if forma is None or not handle:
        return
    vinculo = _vinculos().filter(external_id=handle).first()
    if vinculo is not None:
        if vinculo.object_id != str(forma.pk):
            # Atributo de uma forma e pagamento em outra: checkout expresso (pula a
            # extensao) ou atributo gravado pelo carrinho. O desconto pode ter entrado.
            logger.warning("Pedido %s: desconto de pagamento pelo handle %r, mas pago com "
                           "%r. Confira o valor e cobre a diferenca se o desconto entrou.",
                           dados.get("name"), handle, gateway)
        return
    try:
        with transaction.atomic():
            ExternalReference.objects.create(
                platform=Origin.SHOPIFY, origin=Origin.SHOPIFY, entity_type=ENTIDADE,
                object_id=str(forma.pk), external_id=handle, metadata={"nome": forma.nome})
    except IntegrityError:
        return  # outro webhook gravou o mesmo handle agora: ja esta ligado
    logger.info("Forma de pagamento %r ligada ao handle %r (pedido %s).",
                forma.nome, handle, dados.get("name"))
    reenviar_produtos(forma)


def reenviar_produtos(forma):
    """Produtos com regra nesta forma vao de novo: o metafield passa a levar o handle."""
    produtos = Produto.objects.filter(descontos_pagamento__formas=forma).distinct()
    # Dentro do webhook a origem e "shopify" e o distribuidor pularia a Shopify (eco).
    # Aqui a mudanca e do hub (o metafield ganhou o handle), entao vai para ela tambem.
    with origem.origem(origem.SISTEMA, via="handle de pagamento aprendido"):
        for produto in produtos:
            obter().filhos_do_produto(produto)


def buscar_formas(configuracao, progresso):
    """Tarefa "Buscar formas de pagamento": nomes dos gateways dos pedidos da Shopify."""
    cliente = ShopifyClient(configuracao)
    nomes, depois = set(), None
    for pagina in range(PAGINAS):
        progresso(pagina, PAGINAS, "Lendo os pedidos da Shopify")
        dados = (cliente.graphql(PEDIDOS, {"depois": depois}) or {}).get("orders") or {}
        for no in dados.get("nodes") or []:
            nomes.update(nome.strip() for nome in no.get("paymentGatewayNames") or []
                         if nome and nome.strip())
        info = dados.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        depois = info.get("endCursor")
    antes = set(FormaPagamento.objects.values_list("nome", flat=True))
    for nome in sorted(nomes):
        forma_do_nome(nome)
    novas = sorted(nomes - antes)
    progresso(PAGINAS, PAGINAS, "Concluido")
    return {"encontradas": sorted(nomes), "novas": novas,
            "mensagem": f"{len(nomes)} forma(s) nos pedidos, {len(novas)} nova(s)."}
