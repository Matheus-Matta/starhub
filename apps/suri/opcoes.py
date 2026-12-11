"""Opcoes da variante do Suri ({"Cor": "Azul"}) nos tipos e valores globais do hub."""

from apps.core.models import Origin
from apps.loja.services import opcoes as opcoes_loja


def gravar_opcoes(variante, opcoes):
    opcoes_loja.gravar_opcoes(variante, opcoes, Origin.SURI)
