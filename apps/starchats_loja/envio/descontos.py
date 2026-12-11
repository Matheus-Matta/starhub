"""Descontos por forma de pagamento do produto -> payment_discounts do StarChats.

    "Appmax Pix" -> preco final 1200
    =>  {"kind": "price", "value": 1200, "payment_methods": ["pix"]}

O hub guarda o nome da forma como a loja escreve; o StarChats tem uma lista fixa. A forma
que o nome nao revela ("Appmax") fica de fora, com aviso: chutar daria o desconto na
forma errada.
"""

from apps.loja.models import DescontoPagamento
from apps.starchats_loja.contexto import avisar
from apps.starchats_loja.valores import valor

# Ordem importa: "Cartao de debito" tem que cair em debito antes de "cartao".
PALAVRAS = (("pix", "pix"), ("boleto", "bank_slip"), ("debit", "debit_card"),
            ("débit", "debit_card"), ("cart", "credit_card"), ("card", "credit_card"),
            ("credit", "credit_card"), ("crédit", "credit_card"), ("dinheiro", "cash"),
            ("cash", "cash"), ("transf", "bank_transfer"), ("voucher", "voucher"))


def metodo(nome):
    nome = nome.casefold()
    return next((codigo for palavra, codigo in PALAVRAS if palavra in nome), None)


def _do_hub(produto):
    for desconto in produto.descontos_pagamento.prefetch_related("formas"):
        if not desconto.active:
            continue
        metodos = set()
        for forma in desconto.formas.all():
            if codigo := metodo(forma.nome):
                metodos.add(codigo)
            else:
                avisar(f"Desconto da forma \"{forma.nome}\" nao foi ao StarChats: ele nao "
                       "tem forma de pagamento com esse nome.", recurso="produtos",
                       id=produto.pk, descricao=produto.nome)
        if metodos:
            percentual = desconto.tipo == DescontoPagamento.Tipo.PERCENTUAL
            yield {"kind": "percent" if percentual else "price", "value": desconto.valor,
                   "payment_methods": sorted(metodos)}


def _chave(desconto):
    return (desconto.get("kind"), valor(desconto.get("value")),
            tuple(sorted(desconto.get("payment_methods") or [])))


def diferenca(produto, atuais):
    """payment_discounts_attributes: so o que muda; [] quando ja esta igual."""
    desejados = {_chave(d): d for d in _do_hub(produto)}
    saem = [{"id": a["id"], "_destroy": True} for a in atuais or []
            if desejados.pop(_chave(a), None) is None]
    return saem + list(desejados.values())
