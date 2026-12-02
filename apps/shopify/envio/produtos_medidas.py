"""Medidas da variante -> metafields custom.*_cm do produto (texto, como a loja cadastra).

A loja ja tinha as definicoes "Profundidade (cm)", "Largura (cm)" e "Altura (cm)" no
produto, e o tema le delas. O Shopify nao tem campo nativo de medida (so peso), e as
definicoes de variante (frenet, kokfy) sao de apps de frete e estao vazias na loja.

Produto tem um valor so por medida: vale a variante padrao; sem medida nela, a primeira
variante que tiver alguma (variavel em que so as variacoes foram medidas).
"""

from decimal import Decimal, InvalidOperation

NAMESPACE, TIPO = "custom", "single_line_text_field"
# Comprimento do hub (length) e a profundidade do movel na loja.
CHAVES = (("length", "profundidade_cm"), ("width", "largura_cm"), ("height", "altura_cm"))


def _numero(valor):
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return numero if numero.is_finite() and numero > 0 else None


def _texto(numero):
    # "71.50" -> "71,5" e "80.00" -> "80": o formato que a equipe digita na Shopify.
    return f"{numero.normalize():f}".replace(".", ",")


def _medidas(variante):
    dados = variante.dimensions if isinstance(variante.dimensions, dict) else {}
    return {chave: numero for origem, chave in CHAVES
            if (numero := _numero(dados.get(origem, ""))) is not None}


def metafields(produto):
    # Medida vazia ou zero nao vai: no productUpdate o metafield omitido fica como esta,
    # e mandar "" apagaria a medida que so foi cadastrada na loja.
    if not produto.pk:
        return []
    padrao = produto.variante_padrao
    candidatas = [padrao, *produto.variantes.all()] if padrao else []
    medidas = next((m for v in candidatas if (m := _medidas(v))), {})
    return [{"namespace": NAMESPACE, "key": chave, "type": TIPO, "value": _texto(numero)}
            for chave, numero in medidas.items()]
