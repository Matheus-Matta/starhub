"""Categoria do hub -> categoria do catalogo do StarChats (a mae vai antes da filha)."""

from apps.loja.models import Categoria
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import lista
from apps.starchats_loja.envio.base import RecursoStarChats


class CategoriaStarChats(RecursoStarChats):
    recurso = entidade = "categorias"
    modelo = Categoria

    def garantir(self, categoria, caminho=()):
        """Id da categoria no StarChats, criando a arvore dela se faltar."""
        externo = vinculos.externo_id("categorias", categoria.pk)
        if externo:
            return int(externo)
        novo = self.criar(categoria, caminho)
        vinculos.referenciar("categorias", novo, categoria)
        return int(novo)

    def _corpo(self, obj, caminho=()):
        caminho = (*caminho, obj.pk)
        # `caminho`: categoria que aponta para ela mesma nao vira laco infinito.
        mae = (self.garantir(obj.pai, caminho)
               if obj.pai_id and obj.pai_id not in caminho else None)
        return {"name": obj.nome, "parent_id": mae, "description": obj.descricao or "",
                "position": obj.ordem, "active": obj.active}

    def criar(self, obj, caminho=()):
        corpo = self._corpo(obj, caminho)
        # Mesma categoria ja cadastrada la: usa, em vez de criar repetida.
        for atual in lista(self.cliente.get("catalog/categories")):
            if ((atual.get("name") or "").casefold() == obj.nome.casefold()
                    and atual.get("parent_id") == corpo["parent_id"]):
                return atual["id"]
        return self.cliente.post("catalog/categories", {"category": corpo})["id"]

    def atualizar(self, obj, external_id):
        self.cliente.patch(f"catalog/categories/{external_id}", {"category": self._corpo(obj)})

    def excluir(self, external_id):
        self.apagar(f"catalog/categories/{external_id}")
