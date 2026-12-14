"""Produto do hub no formato do catalogo do StarChats.

    {"name", "reference", "product_type": "simple" | "variable", "description",
     "category_id", "brand_id", "track_stock", "active",
     "image_urls": ["https://..."],
     "variants_attributes": [{"id", "sku", "options": {"Cor": "Azul"}, "price": ...,
                              "image_source_url": "https://..."}],
     "payment_discounts_attributes": [...]}

A variante que saiu do hub vai com active false, e nao apagada: pedido antigo aponta para
ela. O kit vai como produto simples, com o estoque que os componentes permitem (a API do
StarChats nao recebe componentes). As fotos vem de `produtos_fotos.fotos`.
"""

from decimal import Decimal

from apps.loja.dinheiro import ZERO
from apps.loja.models import Produto, VarianteProduto
from apps.loja.services.variantes import obter_variante_padrao
from apps.starchats_loja import vinculos
from apps.starchats_loja.envio.descontos import diferenca
from apps.starchats_loja.texto import texto_simples
from apps.starchats_loja.valores import numero

MEDIDAS = ("length", "width", "height")


def sku_da(variante):
    """SKU que vai para o StarChats; sem SKU no hub, um que volta reconhecivel."""
    return variante.sku or f"SH-{variante.pk}"


def variantes_do(produto):
    return list(produto.variantes.order_by("posicao", "id")) or [obter_variante_padrao(produto)]


def estoque_da(variante, produto):
    """Quantidade a vender; None = sem limite."""
    if produto.tipo == Produto.Tipo.BUNDLE:
        return produto.estoque_do_bundle()[0]
    return max(variante.inventory_quantity, 0) if variante.manage_inventory else None


def _numero(bruto):
    return numero(str(bruto or "").replace(",", "."))


def _quando(momento):
    return momento.isoformat() if momento else None


def _opcoes(variante):
    return {o.valor.tipo.nome: o.valor.valor
            for o in variante.opcoes.select_related("valor__tipo")}


def _variante(variante, produto, externo, foto=None):
    quantidade = estoque_da(variante, produto)
    peso = _numero(variante.weight)
    if peso is not None and variante.weight_unit == "g":
        peso = peso / Decimal(1000)
    medidas = variante.dimensions if isinstance(variante.dimensions, dict) else {}
    dados = {
        "sku": sku_da(variante), "price": variante.price or ZERO,
        "promotional_price": variante.sale_price,
        "promotion_starts_at": _quando(variante.sale_starts_at),
        "promotion_ends_at": _quando(variante.sale_ends_at),
        "compare_at_price": variante.compare_at_price, "cost": variante.cost,
        "stock_quantity": quantidade or 0, "min_stock": variante.low_stock_amount,
        # Variante sem controle num produto que controla: vende sem olhar o estoque.
        "backorder": quantidade is None or variante.inventory_policy
        == VarianteProduto.PoliticaEstoque.CONTINUAR,
        "barcode": variante.barcode or None, "weight": peso,
        **{campo: _numero(medidas.get(campo)) for campo in MEDIDAS},
        # Sem preco no hub nao fica a venda: sairia de graca.
        "active": variante.active and bool(variante.price), "is_default": variante.is_default,
    }
    if produto.tipo == Produto.Tipo.VARIAVEL:
        dados["name"] = variante.titulo
        dados["options"] = _opcoes(variante) or {"Variação": variante.titulo}
        # So a variavel: no simples a foto da variante e a do produto, ja em image_urls.
        # Sem foto propria a chave nao vai, e a de la fica como esta.
        if foto:
            dados["image_source_url"] = foto
    return {"id": externo, **dados} if externo else dados


def _ids_atuais(variantes, atuais):
    """{pk no hub: id no StarChats}, pelo vinculo e depois pelo SKU."""
    existentes = {a["id"] for a in atuais}
    por_sku = {a["sku"]: a["id"] for a in atuais if a.get("sku")}
    mapa = {}
    for variante in variantes:
        externo = vinculos.externo_id("variantes", variante.pk)
        externo = int(externo) if externo and int(externo) in existentes else None
        externo = externo or por_sku.get(sku_da(variante))
        if externo and externo not in mapa.values():
            mapa[variante.pk] = externo
    if len(variantes) == len(atuais) == 1 and not mapa:
        # Produto simples com o SKU trocado: a variante e a mesma.
        mapa[variantes[0].pk] = atuais[0]["id"]
    return mapa


def corpo(produto, atual=None, categoria_id=None, marca_id=None, fotos=((), {})):
    """`atual`: o produto como esta no StarChats (None ao criar); `fotos`: (links do
    produto, {pk da variante: link}), de `produtos_fotos.fotos`."""
    atual, (links, da_variante) = atual or {}, fotos
    atuais, variantes = atual.get("variants") or [], variantes_do(produto)
    ids = _ids_atuais(variantes, atuais)
    linhas = [_variante(v, produto, ids.get(v.pk), da_variante.get(v.pk)) for v in variantes]
    linhas += [{"id": a["id"], "active": False} for a in atuais
               if a["id"] not in ids.values() and a.get("active", True)]
    padrao = next((v for v in variantes if v.is_default), variantes[0])
    dados = {
        "name": produto.nome, "reference": padrao.sku or f"SH-{produto.pk}",
        "product_type": "variable" if produto.tipo == Produto.Tipo.VARIAVEL else "simple",
        "description": texto_simples(produto.descricao),
        "track_stock": any(estoque_da(v, produto) is not None for v in variantes),
        "active": produto.active and produto.status == Produto.Status.PUBLICADO,
        "variants_attributes": linhas,
    }
    # Sem categoria, marca ou foto no hub, a de la fica como esta: lista vazia poderia
    # apagar as fotos cadastradas direto no StarChats.
    if links:
        dados["image_urls"] = list(links)
    if categoria_id:
        dados["category_id"] = categoria_id
    if marca_id:
        dados["brand_id"] = marca_id
    if descontos := diferenca(produto, atual.get("payment_discounts")):
        dados["payment_discounts_attributes"] = descontos
    return dados
