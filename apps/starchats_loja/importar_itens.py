"""Itens do pedido do StarChats: um ItemPedido por item, ligado a variante do catalogo.

Servico vendido (kind "service") chega como item proprio, apontando para o produto em
`parent_item_id`. Com "receber servicos" ligado, ele vira servico do item do produto
(starhub.servicos), com o valor somado no item ("somado"): o total do pedido nao muda.
Desligado, ou sem o produto dele no pedido, entra como item avulso.
"""

from decimal import Decimal

from apps.loja.dinheiro import ZERO
from apps.loja.models import ItemPedido, Produto, Servico, VarianteProduto
from apps.loja.services.servicos import vincular
from apps.loja.totais import valores_do_item
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import StarChatsClient
from apps.starchats_loja.contexto import avisar, configuracao_atual
from apps.starchats_loja.importar_catalogo import importar_produto
from apps.starchats_loja.valores import numero, valor

ENTIDADE = "itens_pedido"


def _buscar_no_starchats(sku):
    """Produto que o hub nao tem: importado inteiro, nunca um cadastro minimo. Erro da API
    sobe de proposito: o pedido inteiro volta e a tarefa fica para retomar."""
    configuracao = configuracao_atual()
    if configuracao is None or not sku:
        return
    for dados in StarChatsClient(configuracao).paginas("catalog/products", q=sku):
        if any(v.get("sku") == sku for v in dados.get("variants") or []):
            importar_produto(dados, sobrescrever=True)
            return


def variante_da_linha(linha):
    sku = str(linha.get("sku") or "").strip()

    def achar():
        variante = vinculos.existente("variantes", VarianteProduto, linha.get("variant_id"))
        return variante or (VarianteProduto.objects.filter(sku=sku).first() if sku else None)

    variante = achar()
    if variante is None:
        _buscar_no_starchats(sku)
        variante = achar()
    return variante


def _quantidade(linha, pedido):
    bruta = numero(linha.get("quantity")) or Decimal(1)
    inteira = max(int(bruta), 1)
    if bruta != inteira:
        avisar(f"Item {linha.get('sku')} com quantidade {bruta} (fracionada) gravado como "
               f"{inteira}; confira o valor no pedido.", recurso="pedidos", id=pedido.pk,
               descricao=pedido.number)
    return inteira


def _eh_servico(linha):
    return linha.get("kind") == "service" or vinculos.objeto_id(
        "servicos_variantes", linha.get("variant_id")) is not None


def _gravar(item, linha, pedido):
    variante = None if _eh_servico(linha) else variante_da_linha(linha)
    item.variante, item.produto = variante, variante.produto if variante else None
    item.id_variacao = (variante.pk if item.produto and item.produto.tipo ==
                        Produto.Tipo.VARIAVEL else 0)
    item.nome = str(linha.get("name") or "")[:255]
    item.sku = str(linha.get("sku") or "")[:100]
    item.quantidade = _quantidade(linha, pedido)
    item.preco_unitario = valor(linha.get("unit_price")) or ZERO
    total = valor(linha.get("total"))
    item.subtotal, item.total = valores_do_item(
        item.preco_unitario, item.quantidade, total, total)
    item.total_desconto = item.imposto_subtotal = item.imposto_total = ZERO
    item.save()
    return item


def _somar_servico(item, linha):
    total = valor(linha.get("total")) or ZERO
    item.subtotal += total
    item.total += total
    item.save()
    servico = vinculos.existente("servicos_variantes", Servico, linha.get("variant_id"))
    sku = servico.sku if servico else str(linha.get("sku") or "").strip()
    return {"item_id": item.pk, "sku": item.sku, "servico": str(linha.get("name") or sku),
            "opcao": "Sim", "preco": f"{total:.2f}", "somado": True,
            # `_sku`: services/servicos.vincular acha (ou cria) o cadastro por ele.
            **({"_sku": sku} if sku else {})}


def _do_produto(linhas, pedido):
    """{id da linha de servico: id da linha do produto dela}; as outras sao item comum."""
    if not getattr(configuracao_atual(), "receber_servicos", False):
        return {}
    de_servico = {linha["id"] for linha in linhas if _eh_servico(linha)}
    produtos = {linha["id"] for linha in linhas} - de_servico
    pares = {}
    for linha in linhas:
        if linha["id"] not in de_servico:
            continue
        if linha.get("parent_item_id") in produtos:
            pares[linha["id"]] = linha["parent_item_id"]
        else:
            avisar(f"Servico {linha.get('name')} sem o produto dele no pedido: entrou como "
                   "item avulso.", recurso="pedidos", id=pedido.pk, descricao=pedido.number)
    return pares


def gravar_itens(pedido, dados):
    """Cria ou atualiza os itens; o que sumiu do pedido la sai do hub.

    Devolve os servicos, ou None com "receber servicos" desligado: ai os servicos do
    pedido (os que o ERP gravou, por exemplo) ficam como estao.
    """
    linhas = dados.get("items") or []
    pares = _do_produto(linhas, pedido)
    atuais, gravados = {str(i.pk): i for i in pedido.itens.all()}, {}
    for linha in linhas:
        if linha["id"] in pares:
            continue
        pk = vinculos.objeto_id(ENTIDADE, linha["id"])
        item = _gravar(atuais.get(str(pk)) or ItemPedido(pedido=pedido), linha, pedido)
        vinculos.referenciar(ENTIDADE, linha["id"], item)
        gravados[linha["id"]] = item
    servicos = [_somar_servico(gravados[pares[linha["id"]]], linha)
                for linha in linhas if linha["id"] in pares]
    pedido.itens.exclude(pk__in=[i.pk for i in gravados.values()]).delete()
    receber = getattr(configuracao_atual(), "receber_servicos", False)
    return vincular(servicos) if receber else None
