"""Cupom do StarChats no hub.

    cupom, criado = importar_cupom({"id": 3, "code": "PROMO10", "discount_type":
                                    "percentage", "value": "10.00", ...})

Os tipos de desconto tem o mesmo nome dos dois lados. Sem vinculo, o mesmo codigo e o
mesmo cupom.
"""

from django.db import transaction
from django.utils.dateparse import parse_time

from apps.core.models import Origin
from apps.loja.dinheiro import ZERO
from apps.loja.models import Categoria, Cupom, Produto
from apps.starchats_loja import vinculos
from apps.starchats_loja.dias import do_starchats
from apps.starchats_loja.valores import data, inteiro, valor

R, E = Cupom.RequisitoMinimo, Cupom.ElegibilidadeProduto


def _campos(cupom, dados):
    tipo = dados.get("discount_type")
    cupom.discount_type = (tipo if tipo in Cupom.TipoDesconto.values
                           else Cupom.TipoDesconto.VALOR_FIXO)
    cupom.value = valor(dados.get("value")) or ZERO
    cupom.free_shipping = tipo == Cupom.TipoDesconto.FRETE_GRATIS
    cupom.description = dados.get("description") or ""
    if dados.get("active", True):
        cupom.status = Cupom.Status.ATIVO
    elif cupom.status == Cupom.Status.ATIVO:
        # Rascunho, pausado e expirado do hub vao todos como inativo: nao da para voltar.
        cupom.status = Cupom.Status.PAUSADO
    cupom.starts_at, cupom.ends_at = data(dados.get("starts_at")), data(dados.get("ends_at"))
    cupom.dias_semana = do_starchats(dados.get("weekdays"))
    cupom.horario_inicio = parse_time(dados.get("start_time") or "")
    cupom.horario_fim = parse_time(dados.get("end_time") or "")
    cupom.usage_limit = inteiro(dados.get("usage_limit"))
    cupom.usage_limit_per_customer = inteiro(dados.get("usage_limit_per_customer"))
    cupom.minimum_subtotal = valor(dados.get("min_subtotal"))
    cupom.minimum_quantity = inteiro(dados.get("min_quantity"))
    cupom.minimum_requirement = {
        (True, True): R.AMBOS, (True, False): R.SUBTOTAL, (False, True): R.QUANTIDADE,
    }.get((bool(cupom.minimum_subtotal), bool(cupom.minimum_quantity)), R.NENHUM)
    cupom.subtotal_maximo = valor(dados.get("max_subtotal"))
    cupom.quantidade_maxima = inteiro(dados.get("max_quantity"))
    cupom.preco_item_minimo = valor(dados.get("min_item_price"))
    cupom.preco_item_maximo = valor(dados.get("max_item_price"))
    cupom.first_order_only = bool(dados.get("first_order_only"))
    cupom.excluir_promocao = bool(dados.get("exclude_promotional"))


def _do_hub(modelo, recurso, ids):
    return [obj for obj in (vinculos.existente(recurso, modelo, i) for i in ids or []) if obj]


def _ids(itens):
    return [i["id"] for i in itens or []]


def _listas(cupom, dados):
    produtos = _do_hub(Produto, "produtos", _ids(dados.get("products")))
    categorias = _do_hub(Categoria, "categorias", dados.get("category_ids"))
    escopo = dados.get("product_scope")
    # Com a lista que o hub ainda nao conhece, o cupom fica restrito e vazio: virar "todos"
    # daria o desconto na loja inteira.
    if cupom.product_eligibility not in (E.VARIANTES, E.TAGS):
        cupom.product_eligibility = {"products": E.PRODUTOS,
                                     "categories": E.CATEGORIAS}.get(escopo, E.TODOS)
        cupom.produtos.set(produtos)
        cupom.categorias.set(categorias)
    cupom.produtos_excluidos.set(
        _do_hub(Produto, "produtos", _ids(dados.get("excluded_products"))))
    cupom.categorias_excluidas.set(
        _do_hub(Categoria, "categorias", dados.get("excluded_category_ids")))
    cupom.save(update_fields=["product_eligibility", "updated_at"])


@transaction.atomic
def importar_cupom(dados):
    codigo = str(dados.get("code") or "").strip()[:100]
    if not codigo:
        return None, False
    cupom = (vinculos.existente("cupons", Cupom, dados["id"])
             or Cupom.objects.filter(code__iexact=codigo).order_by("pk").first())
    criado = cupom is None
    if criado:
        nome = (dados.get("name") or codigo)[:150]
        # O nome e unico no hub e livre no StarChats: o repetido entra pelo codigo.
        if Cupom.objects.filter(name=nome).exists():
            nome = codigo
        cupom = Cupom(name=nome, code=codigo, origin=Origin.STARCHATS)
    _campos(cupom, dados)
    cupom.save()
    _listas(cupom, dados)
    vinculos.referenciar("cupons", dados["id"], cupom)
    return cupom, criado
