"""Demo de formas de pagamento e desconto por forma: preco final e percentual.

Os nomes imitam os gateways que a Shopify grava no pedido; sem handle (vinculo), a
pagina do produto mostra o preco e o checkout so desconta depois do primeiro pedido.
"""

from decimal import Decimal

from apps.loja.demo import marca, nome_n
from apps.loja.models import DescontoPagamento, FormaPagamento

NOMES = ["Appmax Pix", "Appmax Boleto", "Appmax - Cartao de Credito", "PagBank - PIX e Boleto",
         "Mercado Pago Cartoes", "Mercado Pago Pix", "Pagamento na entrega em Dinheiro",
         "Pagamento na entrega com cartao", "Pagar.me Pix", "Pagar.me Boleto"]


def formas(quantidade):
    return [FormaPagamento.objects.get_or_create(
        nome=nome_n(NOMES, indice), defaults={"metadados": marca()})[0]
        for indice in range(quantidade)]


def descontos(produtos, lista):
    for indice, produto in enumerate(produtos):
        percentual = indice % 2 == 1
        preco = produto.preco_regular or Decimal("100")
        valor = Decimal("5") if percentual else (preco * Decimal("0.9")).quantize(Decimal("0.01"))
        regra = DescontoPagamento.objects.create(
            produto=produto, tipo="percent" if percentual else "price",
            valor=max(valor, Decimal("0.01")), metadados=marca())
        regra.formas.set([lista[indice % len(lista)]])
