"""Cupom do hub -> cupom do catalogo do StarChats.

Regra que o StarChats nao tem (variantes, tags, clientes escolhidos, produtos distintos)
nunca vai pela metade: daria desconto a quem nao devia. O cupom nao e enviado e, se ja
estava la, fica inativo.
"""

from apps.integracoes.envio.base import EnvioNaoSuportado
from apps.loja.models import Cupom
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import lista
from apps.starchats_loja.dias import para_starchats
from apps.starchats_loja.envio.base import RecursoStarChats

R, E = Cupom.RequisitoMinimo, Cupom.ElegibilidadeProduto
ESCOPO = {E.TODOS: "all", E.PRODUTOS: "products", E.CATEGORIAS: "categories"}


def recusa(cupom):
    """Por que o cupom nao cabe no StarChats; "" quando cabe."""
    if cupom.product_eligibility not in ESCOPO:
        return "cupom por variante ou por tag de produto"
    if cupom.customer_eligibility != Cupom.ElegibilidadeCliente.TODOS:
        return "cupom para clientes escolhidos"
    if cupom.produtos_distintos_minimos or cupom.produtos_distintos_maximos:
        return "cupom com limite de produtos distintos"
    if cupom.free_shipping and cupom.discount_type != Cupom.TipoDesconto.FRETE_GRATIS:
        return "cupom com desconto e frete gratis juntos"
    if cupom.product_eligibility == E.PRODUTOS and not vinculos.ids(
            "produtos", cupom.produtos.all()):
        return "nenhum dos produtos deste cupom (envie os produtos antes)"
    if cupom.product_eligibility == E.CATEGORIAS and not vinculos.ids(
            "categorias", cupom.categorias.all()):
        return "nenhuma das categorias deste cupom (envie as categorias antes)"
    return ""


def _quando(momento):
    return momento.isoformat() if momento else None


def _hora(hora):
    return hora.strftime("%H:%M") if hora else None


def corpo(cupom):
    requisito, escopo = cupom.minimum_requirement, cupom.product_eligibility
    subtotal = cupom.minimum_subtotal if requisito in (R.SUBTOTAL, R.AMBOS) else None
    quantidade = cupom.minimum_quantity if requisito in (R.QUANTIDADE, R.AMBOS) else None
    return {
        "code": cupom.code.upper(), "name": cupom.name, "description": cupom.description,
        "discount_type": cupom.discount_type, "value": cupom.value,
        "active": cupom.active and cupom.status == Cupom.Status.ATIVO,
        "starts_at": _quando(cupom.starts_at), "ends_at": _quando(cupom.ends_at),
        "weekdays": para_starchats(cupom.dias_semana),
        "start_time": _hora(cupom.horario_inicio), "end_time": _hora(cupom.horario_fim),
        "usage_limit": cupom.usage_limit,
        "usage_limit_per_customer": cupom.usage_limit_per_customer,
        "min_subtotal": subtotal, "max_subtotal": cupom.subtotal_maximo,
        "min_quantity": quantidade, "max_quantity": cupom.quantidade_maxima,
        "min_item_price": cupom.preco_item_minimo, "max_item_price": cupom.preco_item_maximo,
        "first_order_only": cupom.first_order_only,
        "exclude_promotional": cupom.excluir_promocao,
        "product_scope": ESCOPO[escopo],
        "product_ids": (vinculos.ids("produtos", cupom.produtos.all())
                        if escopo == E.PRODUTOS else []),
        "category_ids": (vinculos.ids("categorias", cupom.categorias.all())
                         if escopo == E.CATEGORIAS else []),
        "excluded_product_ids": vinculos.ids("produtos", cupom.produtos_excluidos.all()),
        "excluded_category_ids": vinculos.ids("categorias", cupom.categorias_excluidas.all()),
    }


class CupomStarChats(RecursoStarChats):
    recurso = entidade = "cupons"
    modelo = Cupom

    def criar(self, obj):
        if motivo := recusa(obj):
            raise EnvioNaoSuportado(f"O StarChats nao tem {motivo}.")
        for atual in lista(self.cliente.get("catalog/coupons")):
            if (atual.get("code") or "").casefold() == obj.code.casefold():
                self.atualizar(obj, atual["id"])
                return atual["id"]
        return self.cliente.post("catalog/coupons", {"coupon": corpo(obj)})["id"]

    def atualizar(self, obj, external_id):
        caminho, motivo = f"catalog/coupons/{external_id}", recusa(obj)
        if motivo:
            self.cliente.patch(caminho, {"coupon": {"active": False}})
            raise EnvioNaoSuportado(f"O StarChats nao tem {motivo}; o cupom ficou inativo la.")
        self.cliente.patch(caminho, {"coupon": corpo(obj)})

    def excluir(self, external_id):
        self.apagar(f"catalog/coupons/{external_id}")
