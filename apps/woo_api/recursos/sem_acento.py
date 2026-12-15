"""Texto sem acento para a FDC Sistemas: o ERP dela grava o texto como vem e o acento
chegava quebrado no cadastro ("SÃ£o Paulo"). So a saida muda; o hub guarda com acento.

    sem_acento({"city": "São Paulo", "items": ["Colchão"], "total": 10.0})
    -> {"city": "Sao Paulo", "items": ["Colchao"], "total": 10.0}
"""

import unicodedata


def _texto(valor):
    # NFKD separa a letra do acento ("ã" -> "a" + til); sobra so a letra. Tambem leva
    # "º" e "ª" para "o" e "a". Outros simbolos (emoji, "€") passam como estao.
    return "".join(c for c in unicodedata.normalize("NFKD", valor)
                   if not unicodedata.combining(c))


def sem_acento(valor):
    """Tira o acento de todo texto dentro de dict/list; numero, booleano e None ficam."""
    if isinstance(valor, str):
        return _texto(valor)
    if isinstance(valor, dict):
        return {chave: sem_acento(item) for chave, item in valor.items()}
    if isinstance(valor, list):
        return [sem_acento(item) for item in valor]
    return valor
