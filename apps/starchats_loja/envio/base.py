"""Base dos enviadores do StarChats: o cliente da API, criado na primeira chamada."""

from apps.integracoes.envio.base import EnviadorRecurso
from apps.starchats_loja.cliente import StarChatsClient, StarChatsErro


class RecursoStarChats(EnviadorRecurso):
    _cliente = None

    @property
    def cliente(self):
        if self._cliente is None:
            self._cliente = StarChatsClient(self.configuracao)
        return self._cliente

    def apagar(self, caminho):
        """DELETE em que "ja nao existe" e sucesso: alguem apagou direto no StarChats."""
        try:
            self.cliente.delete(caminho)
        except StarChatsErro as erro:
            if erro.status != 404:
                raise
