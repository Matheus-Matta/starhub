"""Busca o catalogo e os pedidos do StarChats (tela Sincronizar loja) e importa no hub.

Ordem: categorias, produtos, estoque, cupons e pedidos (o item do pedido e as listas do
cupom acham o produto pelo vinculo). Pedidos: os criados nos ultimos 30 dias. A API lista
do mais novo para o mais antigo e nao filtra por data: a busca para no primeiro mais
velho que isso.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.integracoes.conferencia import limites
from apps.integracoes.falhas import motivo_legivel
from apps.starchats_loja.cliente import StarChatsClient, StarChatsErro, lista
from apps.starchats_loja.contexto import avisar
from apps.starchats_loja.importar_catalogo import (
    atualizar_estoque,
    importar_categorias,
    importar_produto,
)
from apps.starchats_loja.importar_cupons import importar_cupom
from apps.starchats_loja.importar_pedidos import importar_pedido
from apps.starchats_loja.valores import data

logger = logging.getLogger(__name__)
RECURSOS = ("categorias", "produtos", "estoque", "cupons", "pedidos")
PEDIDOS_DESDE = timedelta(days=30)
SINAL_A_CADA = 10
IMPORTADORES = {
    "produtos": lambda dados: importar_produto(dados, sobrescrever=True),
    "estoque": atualizar_estoque,
    "cupons": importar_cupom,
    "pedidos": importar_pedido,
}
DATAS_DO_PEDIDO = ("created_at", "confirmed_at", "ready_at", "shipped_at", "delivered_at",
                   "cancelled_at")


def na_janela(dados, janela):
    """Criado, pago ou com mudanca de situacao dentro da janela da conferencia."""
    inicio, fim = limites(janela)
    datas = [dados.get(campo) for campo in DATAS_DO_PEDIDO]
    datas += [evento.get("at") for evento in dados.get("history") or []]
    datas += [pagamento.get("paid_at") for pagamento in dados.get("payments") or []]
    return any(inicio <= quando <= fim for quando in map(data, datas) if quando)


def _pedidos(cliente, janela):
    limite = timezone.now() - PEDIDOS_DESDE
    for dados in cliente.paginas("catalog/orders"):
        criado = data(dados.get("created_at"))
        if criado and criado < limite:
            return
        if janela is None or na_janela(dados, janela):
            yield dados


def _itens(cliente, recurso, janela):
    if recurso == "pedidos":
        return _pedidos(cliente, janela)
    if recurso == "cupons":
        return lista(cliente.get("catalog/coupons"))
    return cliente.paginas("catalog/products", kind="goods")


def _importar_item(recurso, dados):
    try:
        # Savepoint por item: erro de banco de um nao envenena a transacao dos outros.
        with transaction.atomic():
            return IMPORTADORES[recurso](dados)
    except Exception as erro:  # noqa: BLE001 - item ruim nao pode derrubar os outros
        if isinstance(erro, StarChatsErro) and erro.status in (None, 401, 403):
            raise  # credencial ou rede: afeta todos os itens
        logger.exception("Item %s %s nao importado", recurso, dados.get("id"))
        avisar(motivo_legivel(erro), recurso=recurso, id_externo=dados.get("id"),
               descricao=dados.get("name") or dados.get("code") or dados.get("number") or "")
        return None


def sincronizar_loja(configuracao, progresso, recursos=None, janela=None):
    cliente = StarChatsClient(configuracao)
    recursos = [r for r in RECURSOS if configuracao.habilitado("receber", r, "get")
                and (recursos is None or r in recursos)]
    processados = criados = 0
    for posicao, recurso in enumerate(recursos):
        # A API nao conta os itens antes: a barra anda por recurso, a etapa conta os itens.
        progresso(posicao, len(recursos), f"{recurso.capitalize()}: buscando")
        if recurso == "categorias":
            processados += len(importar_categorias(lista(cliente.get("catalog/categories"))))
            continue
        for do_recurso, dados in enumerate(_itens(cliente, recurso, janela), start=1):
            resultado = _importar_item(recurso, dados)
            processados += 1
            criados += int(bool(resultado and resultado[1]))
            if do_recurso % SINAL_A_CADA == 0:
                progresso(posicao, len(recursos),
                          f"{recurso.capitalize()}: {do_recurso} processados")
    progresso(len(recursos), len(recursos), "Concluido")
    return f"{processados} itens encontrados; {criados} novos cadastros."
