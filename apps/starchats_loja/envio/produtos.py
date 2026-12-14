"""Produto do hub -> produto do catalogo do StarChats, com as variantes dele."""

from apps.core.models import ExternalReference
from apps.integracoes.envio import lote
from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import Produto
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import lista
from apps.starchats_loja.envio.base import RecursoStarChats
from apps.starchats_loja.envio.produtos_corpo import corpo, sku_da, variantes_do
from apps.starchats_loja.envio.produtos_fotos import fotos

FORA = (Produto.Tipo.EXTERNO, Produto.Tipo.AGRUPADO)


class ProdutoStarChats(RecursoStarChats):
    recurso = entidade = "produtos"
    modelo = Produto

    def _marca(self, nome):
        nome = (nome or "").strip()
        if not nome:
            return None
        for marca in lista(self.cliente.get("catalog/brands")):
            if (marca.get("name") or "").casefold() == nome.casefold():
                return marca["id"]
        return self.cliente.post("catalog/brands", {"brand": {"name": nome, "active": True}})["id"]

    def _categoria(self, produto):
        # O StarChats aceita uma categoria: a principal ou, sem ela, uma subcategoria.
        categoria = produto.categoria or produto.categorias.filter(
            pai__isnull=False).first() or produto.categorias.first()
        return self.marketplace.enviador("categorias").garantir(categoria) if categoria else None

    def _corpo(self, produto, atual=None):
        if produto.tipo in FORA:
            raise EnvioNaoSuportado(
                f"O StarChats nao tem produto do tipo {produto.get_tipo_display()}.")
        return {"product": corpo(produto, atual, self._categoria(produto),
                                 self._marca(produto.marca), fotos(self.configuracao, produto))}

    def _vincular_variantes(self, produto, resposta):
        por_sku = {v.get("sku"): v["id"] for v in resposta.get("variants") or []}
        for variante in variantes_do(produto):
            if externo := por_sku.get(sku_da(variante)):
                # O vinculo antigo da variante sai: dois fariam o estoque ir para o errado.
                ExternalReference.objects.filter(
                    platform=vinculos.PLATAFORMA, entity_type="variantes",
                    object_id=str(variante.pk)).exclude(external_id=str(externo)).delete()
                vinculos.referenciar("variantes", externo, variante, pai=resposta["id"])

    def _ja_cadastrado(self, produto):
        """Produto de la com um dos SKUs daqui, ainda sem dono no hub: vincula em vez de
        criar repetido."""
        for variante in variantes_do(produto):
            if not variante.sku:
                continue
            for achado in lista(self.cliente.get("catalog/products", q=variante.sku)):
                tem = any(v.get("sku") == variante.sku for v in achado.get("variants") or [])
                livre = vinculos.objeto_id("produtos", achado["id"]) is None
                if tem and livre and achado.get("product_type") != "service":
                    return achado
        return None

    def criar(self, obj):
        if obj.tipo not in FORA and (atual := self._ja_cadastrado(obj)):
            self.atualizar(obj, atual["id"])
            externo = atual["id"]
        else:
            resposta = self.cliente.post("catalog/products", self._corpo(obj))
            self._vincular_variantes(obj, resposta)
            externo = resposta["id"]
        self._reenviar_servicos(obj)
        return externo

    def atualizar(self, obj, external_id):
        caminho = f"catalog/products/{external_id}"
        dados = self._corpo(obj, self.cliente.get(caminho))
        self._vincular_variantes(obj, self.cliente.patch(caminho, dados))

    def _reenviar_servicos(self, produto):
        """A regra do servico so cita produto que ja esta la: agora este esta."""
        if not self.configuracao.enviar_servicos:
            return
        for servico, _preco in produto.servicos:
            lote.acumular(str(self.configuracao.pk), "servicos", "update", str(servico.pk))

    def excluir(self, external_id):
        self.apagar(f"catalog/products/{external_id}")
        ExternalReference.objects.filter(
            platform=vinculos.PLATAFORMA, entity_type="variantes",
            external_parent_id=str(external_id)).delete()
