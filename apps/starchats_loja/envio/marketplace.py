"""StarChats como destino do envio: junta os enviadores de cada recurso e se registra."""

from apps.integracoes.envio.base import Marketplace
from apps.integracoes.envio.registro import registrar
from apps.starchats_loja.envio.categorias import CategoriaStarChats
from apps.starchats_loja.envio.cupons import CupomStarChats
from apps.starchats_loja.envio.estoque import EstoqueStarChats
from apps.starchats_loja.envio.pedidos import PedidoStarChats
from apps.starchats_loja.envio.produtos import ProdutoStarChats
from apps.starchats_loja.envio.servicos import ServicoStarChats


@registrar
class StarChatsMarketplace(Marketplace):
    plataforma = "starchats"
    recursos = (ProdutoStarChats, ServicoStarChats, EstoqueStarChats, CategoriaStarChats,
                CupomStarChats, PedidoStarChats)

    def habilitado(self, recurso, operacao):
        # Servico nao tem linha na matriz: segue a de Produtos e o "enviar servicos".
        if recurso == "servicos":
            return self.configuracao.enviar_servicos and super().habilitado(
                "produtos", operacao)
        return super().habilitado(recurso, operacao)

    def recursos_da_exportacao(self, recursos):
        if "produtos" in recursos and self.configuracao.enviar_servicos:
            return [*recursos, "servicos"]
        return recursos
