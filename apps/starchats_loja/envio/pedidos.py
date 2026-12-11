"""Situacao do pedido do hub -> pedido do StarChats.

O pedido nasce la. O hub (ou o ERP, pela API Woo) manda o que muda: cancelado, confirmado
e entregue. O pagamento nao vai: quem registra dinheiro recebido e o StarChats.
"""

from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import Pedido
from apps.starchats_loja.envio.base import RecursoStarChats

S = Pedido.Status
ETAPAS = {True: ("ready", "shipped", "delivered"), False: ("ready", "picked_up")}


def etapas_que_faltam(dados):
    """Passos ate entregue, a partir de onde o pedido esta la."""
    caminho = ETAPAS[bool(dados.get("delivers", True))]
    atual = dados.get("fulfillment_status")
    return caminho[caminho.index(atual) + 1:] if atual in caminho else caminho


class PedidoStarChats(RecursoStarChats):
    recurso = entidade = "pedidos"
    modelo = Pedido

    def criar(self, obj):
        raise EnvioNaoSuportado("pedido nasce no StarChats: o hub nao cria pedido la.")

    def excluir(self, external_id):
        raise EnvioNaoSuportado("pedido nao e excluido no StarChats pelo hub.")

    def atualizar(self, obj, external_id):
        caminho = f"catalog/orders/{external_id}"
        # Relido na hora: confirmar ou cancelar duas vezes devolve 422.
        dados = self.cliente.get(caminho)
        if dados.get("status") == "cancelled":
            return
        if obj.status == S.CANCELADO:
            self.cliente.post(f"{caminho}/cancel", {"reason": "Cancelado no StarHub"})
            return
        if obj.status in (S.PROCESSANDO, S.CONCLUIDO) and dados.get("status") == "open":
            self.cliente.post(f"{caminho}/confirm")
        entregue = (obj.status == S.CONCLUIDO
                    or obj.fulfillment_status == Pedido.StatusEntrega.ATENDIDO)
        if entregue and dados.get("fulfillment_status") not in (
                "delivered", "picked_up", "cancelled"):
            for etapa in etapas_que_faltam(dados):
                self.cliente.post(f"{caminho}/fulfillment", {"step": etapa})
