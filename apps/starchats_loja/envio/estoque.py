"""Estoque da variante -> catalogo do StarChats (e o dos kits que a usam)."""

from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import Produto, VarianteProduto
from apps.starchats_loja import vinculos
from apps.starchats_loja.envio.base import RecursoStarChats
from apps.starchats_loja.envio.produtos_corpo import estoque_da


class EstoqueStarChats(RecursoStarChats):
    recurso = "estoque"
    entidade = "variantes"
    modelo = VarianteProduto

    def criar(self, obj):
        raise EnvioNaoSuportado("estoque so vai para variante ja vinculada; envie o produto.")

    def excluir(self, external_id):
        raise EnvioNaoSuportado("estoque nao se exclui; sai junto com o produto.")

    def enviar(self, operacao, pk):
        # Antes da variante: a peca pode nem estar no StarChats, mas o kit dela estar.
        if operacao != "delete":
            self._kits(pk)
        return super().enviar(operacao, pk)

    def _kits(self, pk):
        kits = Produto.all_objects.filter(
            account_id=self.configuracao.account_id, tipo=Produto.Tipo.BUNDLE,
            componentes__component_variant_id=pk).distinct()
        for kit in kits:
            variante = kit.variante_padrao
            if variante and self.referencia(variante.pk):
                self._gravar(variante)

    def _gravar(self, variante):
        referencia = vinculos.referencia("variantes", variante.pk)
        quantidade = estoque_da(variante, variante.produto)
        if quantidade is None:
            return  # sem controle de estoque: nao ha numero para mandar
        if not referencia.external_parent_id:
            raise ValueError("Vinculo da variante sem o produto do StarChats; envie o "
                             "produto de novo.")
        self.cliente.patch(f"catalog/products/{referencia.external_parent_id}", {"product": {
            "variants_attributes": [{"id": int(referencia.external_id),
                                     "stock_quantity": quantidade}]}})

    def atualizar(self, obj, external_id):
        self._gravar(obj)
