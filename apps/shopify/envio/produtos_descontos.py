"""Descontos por forma de pagamento -> metafield starhub.descontos_pagamento (json).

    [{"tipo": "preco", "valor": "1200.00", "formas": ["Appmax Pix"], "handles": ["..."]}]

Quem le: a Function do checkout (`shopify_app/extensions/desconto-pagamento`, pelos
`handles`) e o tema (bloco "Preco no pagamento" e o Liquid do README, pelos `formas` e
`valor`). Mudar o formato aqui exige mudar os dois no mesmo commit.
"""

import json

from apps.loja.models import DescontoPagamento
from apps.shopify.formas_pagamento import handles_por_forma

NAMESPACE, CHAVE = "starhub", "descontos_pagamento"
TIPOS = {DescontoPagamento.Tipo.PRECO: "preco", DescontoPagamento.Tipo.PERCENTUAL: "percentual"}


def regras(produto):
    if not produto.pk:
        return []
    lista = list(produto.descontos_pagamento.prefetch_related("formas"))
    handles = handles_por_forma({forma.pk for regra in lista for forma in regra.formas.all()})
    return [{
        "tipo": TIPOS[regra.tipo],
        "valor": f"{regra.valor:.2f}",
        "formas": [forma.nome for forma in regra.formas.all()],
        "handles": sorted(h for forma in regra.formas.all() for h in handles.get(forma.pk, [])),
    } for regra in lista]


def metafields(produto):
    # Sempre vai, mesmo vazio: omitir deixaria na loja a regra antiga depois de apagada
    # no hub, e o checkout seguiria descontando.
    return [{"namespace": NAMESPACE, "key": CHAVE, "type": "json",
             "value": json.dumps(regras(produto), ensure_ascii=False)}]
