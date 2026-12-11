"""Servico do hub -> produto do tipo "service" do StarChats, e as regras dele.

    Montagem (R$ 80; regra: categoria Guarda-roupas, R$ 120)
    -> produto service "Montagem" + regra {"kind": "service", "scope": "category",
       "suggested_product_id": <Montagem>, "category_ids": [...], "price": "120.00"}

Servico desligado, ou ignorado no StarChats (Loja > Servicos), fica inativo la.
"""

from apps.core.models import ExternalReference
from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import RegraServico, Servico
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import StarChatsErro, lista
from apps.starchats_loja.envio.base import RecursoStarChats

REGRAS = "regras_servico"


class ServicoStarChats(RecursoStarChats):
    recurso = entidade = "servicos"
    modelo = Servico

    def _grupo(self, categoria):
        if categoria is None:
            return None
        if externo := vinculos.externo_id("grupos_servico", categoria.pk):
            return int(externo)
        for grupo in lista(self.cliente.get("catalog/service_groups")):
            if (grupo.get("name") or "").casefold() == categoria.nome.casefold():
                break
        else:
            grupo = self.cliente.post("catalog/service_groups", {"service_group": {
                "name": categoria.nome, "position": categoria.ordem}})
        vinculos.referenciar("grupos_servico", grupo["id"], categoria)
        return grupo["id"]

    @staticmethod
    def _ativo(servico):
        return servico.active and not servico.ignorado_em("starchats")

    def _corpo(self, servico, atual=None):
        variantes = (atual or {}).get("variants") or []
        variante = {"sku": servico.sku, "price": servico.preco, "active": True}
        if variantes:
            variante["id"] = variantes[0]["id"]
        return {"product": {
            "name": servico.nome, "reference": servico.sku, "product_type": "service",
            "track_stock": False, "active": self._ativo(servico),
            "service_group_id": self._grupo(servico.categoria),
            "variants_attributes": [variante]}}

    def _vincular_variante(self, servico, resposta):
        for variante in resposta.get("variants") or []:
            vinculos.referenciar("servicos_variantes", variante["id"], servico,
                                 pai=resposta["id"])

    def criar(self, obj):
        if not self._ativo(obj):
            raise EnvioNaoSuportado("servico inativo ou ignorado no StarChats.")
        for achado in lista(self.cliente.get("catalog/products", q=obj.sku, kind="services")):
            skus = {v.get("sku") for v in achado.get("variants") or []}
            if obj.sku in skus | {achado.get("reference")}:
                self.atualizar(obj, achado["id"])
                return achado["id"]
        resposta = self.cliente.post("catalog/products", self._corpo(obj))
        self._vincular_variante(obj, resposta)
        self._sincronizar_regras(obj, resposta["id"])
        return resposta["id"]

    def atualizar(self, obj, external_id):
        caminho = f"catalog/products/{external_id}"
        resposta = self.cliente.patch(caminho, self._corpo(obj, self.cliente.get(caminho)))
        self._vincular_variante(obj, resposta)
        self._sincronizar_regras(obj, external_id)

    def excluir(self, external_id):
        for referencia in self._regras_la(external_id):
            self._apagar_regra(referencia)
        self.apagar(f"catalog/products/{external_id}")
        ExternalReference.objects.filter(
            platform=vinculos.PLATAFORMA, entity_type="servicos_variantes",
            external_parent_id=str(external_id)).delete()

    # Regras: quem decide em quais produtos o servico aparece, e por quanto.

    def _regras_la(self, external_id):
        return ExternalReference.objects.filter(
            platform=vinculos.PLATAFORMA, entity_type=REGRAS,
            external_parent_id=str(external_id))

    def _apagar_regra(self, referencia):
        self.apagar(f"catalog/rules/{referencia.external_id}")
        referencia.delete()

    def _corpo_regra(self, regra, external_id):
        """None quando nada da regra esta no StarChats: sem lista, valeria para tudo."""
        por_produto = regra.tipo == RegraServico.Tipo.PRODUTO
        produtos = vinculos.ids("produtos", regra.produtos.all()) if por_produto else []
        categorias = [] if por_produto else vinculos.ids("categorias", regra.categorias.all())
        if not produtos and not categorias:
            return None
        preco = regra.preco if regra.preco is not None else regra.servico.preco
        return {"kind": "service", "scope": "product" if por_produto else "category",
                "suggested_product_id": int(external_id), "position": regra.ordem,
                "price": preco, "price_min": None if por_produto else regra.preco_de,
                "price_max": None if por_produto else regra.preco_ate, "active": True,
                "product_ids": produtos, "category_ids": categorias}

    def _sincronizar_regras(self, servico, external_id):
        la = {r.object_id: r for r in self._regras_la(external_id)}
        regras = servico.regras.filter(active=True) if self._ativo(servico) else []
        for regra in regras:
            corpo = self._corpo_regra(regra, external_id)
            if corpo is None:
                continue
            referencia = la.pop(str(regra.pk), None)
            if referencia is None or not self._atualizar_regra(referencia, corpo):
                # automatic so ao criar: ligado la, o StarChats poe o servico (e cobra)
                # sozinho; quem quiser liga na tela dele e o hub nao desfaz.
                criada = self.cliente.post("catalog/rules", {
                    "rule": {**corpo, "automatic": False}})
                vinculos.referenciar(REGRAS, criada["id"], regra, pai=external_id)
        for sobra in la.values():
            self._apagar_regra(sobra)

    def _atualizar_regra(self, referencia, corpo):
        """False quando ela foi apagada no StarChats: nasce de novo."""
        try:
            self.cliente.patch(f"catalog/rules/{referencia.external_id}", {"rule": corpo})
        except StarChatsErro as erro:
            if erro.status != 404:
                raise
            referencia.delete()
            return False
        return True
