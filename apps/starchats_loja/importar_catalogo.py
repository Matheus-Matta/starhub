"""Categorias e produtos do catalogo do StarChats no hub.

    importar_categorias(lista(cliente.get("catalog/categories")))
    produto, criado = importar_produto(cliente.get("catalog/products/15"))

Servico do StarChats (product_type "service") nao entra: quem cadastra servico e o hub.
A API do catalogo nao traz fotos, entao as do hub ficam como estao.
"""

from django.db import transaction
from django.utils.text import slugify

from apps.core.models import Origin
from apps.loja.dinheiro import ZERO
from apps.loja.models import Categoria, Produto, VarianteProduto
from apps.loja.services.opcoes import gravar_opcoes
from apps.loja.services.slugs import slug_livre
from apps.loja.services.variantes import obter_variante_padrao
from apps.starchats_loja import vinculos
from apps.starchats_loja.contexto import avisar
from apps.starchats_loja.texto import texto_simples
from apps.starchats_loja.valores import data, inteiro, numero, valor

ORIGEM = Origin.STARCHATS


def importar_categorias(categorias):
    """Cria/atualiza; devolve {id do StarChats: Categoria}. A pai entra antes da filha."""
    por_id, mapa = {c["id"]: c for c in categorias}, {}

    def gravar(dados, caminho=()):
        if dados["id"] in mapa:
            return mapa[dados["id"]]
        pai, caminho = por_id.get(dados.get("parent_id")), (*caminho, dados["id"])
        # `caminho`: categoria que aponta para ela mesma nao vira laco infinito.
        pai = gravar(pai, caminho) if pai and pai["id"] not in caminho else None
        obj = vinculos.existente("categorias", Categoria, dados["id"])
        if obj is None:
            slug = slugify(dados.get("name") or "", allow_unicode=True)
            obj = Categoria.objects.filter(slug=slug).first() if slug else None
            obj = obj or Categoria(slug=slug_livre(Categoria, slug or "categoria"), origin=ORIGEM)
        obj.nome = (dados.get("name") or obj.nome or "Categoria StarChats")[:200]
        obj.descricao = dados.get("description") or obj.descricao
        obj.pai = pai or obj.pai
        obj.ordem = inteiro(dados.get("position")) or obj.ordem
        obj.save()
        mapa[dados["id"]] = vinculos.referenciar("categorias", dados["id"], obj)
        return obj

    for dados in categorias:
        gravar(dados)
    return mapa


def _achar(dados):
    """Produto do hub pelo vinculo ou, sem ele, pelo SKU de uma variante."""
    obj = vinculos.existente("produtos", Produto, dados["id"])
    if obj is not None:
        return obj
    skus = [v["sku"] for v in dados.get("variants") or [] if v.get("sku")]
    variante = VarianteProduto.objects.filter(sku__in=skus).first() if skus else None
    return variante.produto if variante else None


def _livre(variante, campo, texto, dados):
    """SKU e codigo de barras sao unicos: o de outra variante do hub nao entra."""
    if not texto or texto == getattr(variante, campo):
        return
    if VarianteProduto.objects.filter(**{campo: texto}).exclude(pk=variante.pk).exists():
        avisar(f"{campo} {texto} do StarChats ja e de outra variante no hub; mantido o "
               f"{getattr(variante, campo) or 'vazio'}.", recurso="produtos",
               id=variante.produto_id, descricao=variante.produto.nome, id_externo=dados["id"])
        return
    setattr(variante, campo, texto)


def _gravar_variante(variante, dados, produto, completa):
    variante.price = valor(dados.get("price")) or ZERO
    promocional = valor(dados.get("promotional_price"))
    variante.sale_price = promocional if promocional and promocional < variante.price else None
    variante.sale_starts_at = data(dados.get("promotion_starts_at"))
    variante.sale_ends_at = data(dados.get("promotion_ends_at"))
    variante.manage_inventory = bool(produto.get("track_stock", True))
    variante.inventory_quantity = inteiro(dados.get("stock_quantity")) or 0
    opcoes = dados.get("options") or {}
    if completa:
        _livre(variante, "sku", str(dados.get("sku") or "").strip()[:100], produto)
        _livre(variante, "barcode", str(dados.get("barcode") or "").strip(), produto)
        variante.titulo = (dados.get("name") or " / ".join(map(str, opcoes.values()))
                           or "Default")[:255]
        variante.weight = numero(dados.get("weight")) or variante.weight
        medidas = {c: str(dados[c]) for c in ("length", "width", "height") if dados.get(c)}
        variante.dimensions = {**(variante.dimensions or {}), **medidas}
    variante.save()
    if opcoes:
        gravar_opcoes(variante, opcoes, ORIGEM)


def _variantes(produto, dados, completa):
    variavel = dados.get("product_type") == "variable"
    for posicao, linha in enumerate(dados.get("variants") or []):
        if not linha.get("active", True):
            continue  # o envio desativa la a variante que saiu do hub: nao volta
        variante = vinculos.existente("variantes", VarianteProduto, linha["id"])
        if variante is None and linha.get("sku"):
            variante = produto.variantes.filter(sku=linha["sku"]).first()
        if variante is None and not variavel:
            variante = produto.variante_padrao or obter_variante_padrao(produto)
        nova = variante is None
        if nova:
            variante = VarianteProduto(produto=produto, origin=ORIGEM, posicao=posicao,
                                       is_default=not produto.variantes.exists())
        _gravar_variante(variante, linha, dados, completa or nova)
        vinculos.referenciar("variantes", linha["id"], variante, pai=dados["id"])


def _textos(obj, dados):
    obj.nome = (dados.get("name") or "Produto StarChats")[:255]
    descricao = dados.get("description") or ""
    # O hub guarda HTML e manda texto puro: so troca se o texto mudou la, senao a volta
    # apagaria a formatacao.
    if texto_simples(obj.descricao) != descricao.strip():
        obj.descricao = descricao
    obj.marca = ((dados.get("brand") or {}).get("name") or obj.marca)[:150]
    ativo = dados.get("active", True)
    obj.status = Produto.Status.PUBLICADO if ativo else Produto.Status.RASCUNHO
    if obj.tipo in (Produto.Tipo.SIMPLES, Produto.Tipo.VARIAVEL):
        obj.tipo = (Produto.Tipo.VARIAVEL if dados.get("product_type") == "variable"
                    else Produto.Tipo.SIMPLES)


@transaction.atomic
def importar_produto(dados, sobrescrever=False):
    """(produto, criado). Produto novo recebe tudo; o existente, so preco e estoque, salvo
    `sobrescrever` (o Sincronizar). Servico devolve (None, False)."""
    if dados.get("product_type") == "service":
        return None, False
    obj = _achar(dados)
    criado = obj is None
    if criado:
        obj = Produto(slug=slug_livre(Produto, slugify(dados.get("name") or "produto")),
                      origin=ORIGEM)
    if criado or sobrescrever:
        _textos(obj, dados)
        obj.save()
    vinculos.referenciar("produtos", dados["id"], obj)
    categoria = vinculos.existente("categorias", Categoria,
                                   (dados.get("category") or {}).get("id"))
    # add, e nao set: o StarChats tem uma categoria so, o hub pode ter varias.
    if categoria and not obj.categorias.filter(pk=categoria.pk).exists():
        obj.categorias.add(categoria)
    if obj.tipo != Produto.Tipo.BUNDLE:  # preco e estoque do kit saem dos componentes
        _variantes(obj, dados, criado or sobrescrever)
    return obj, criado


def atualizar_estoque(dados):
    """So a quantidade das variantes ja vinculadas; o estoque nunca cria cadastro."""
    produto = vinculos.existente("produtos", Produto, dados["id"])
    if produto is None or not dados.get("track_stock", True):
        return None, False
    for linha in dados.get("variants") or []:
        variante = vinculos.existente("variantes", VarianteProduto, linha["id"])
        if variante is not None and variante.manage_inventory:
            variante.inventory_quantity = inteiro(linha.get("stock_quantity")) or 0
            variante.save()  # save(), nao update(): recalcula a situacao do estoque
    return produto, False
