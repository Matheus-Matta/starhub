"""Conversao dos valores que a API do StarChats manda (texto) para os do hub."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from django.utils.dateparse import parse_datetime

from apps.loja.dinheiro import ValorInvalido, dinheiro


def valor(bruto):
    """Dinheiro, ou None se vazio ou ilegivel."""
    try:
        return dinheiro(bruto)
    except ValorInvalido:
        return None


def numero(bruto):
    """Decimal sem arredondar (peso, quantidade); None se vazio ou ilegivel."""
    try:
        return Decimal(str(bruto)) if bruto not in (None, "") else None
    except InvalidOperation:
        return None


def inteiro(bruto):
    achado = numero(bruto)
    return int(achado) if achado is not None else None


def data(bruto):
    """Data com fuso (sem fuso vale UTC). Aceita ISO e timestamp: a doc diz texto, mas a
    API de conversas do mesmo servidor usa segundos."""
    if bruto in (None, ""):
        return None
    if isinstance(bruto, int | Decimal):
        return datetime.fromtimestamp(int(bruto), tz=UTC)
    momento = parse_datetime(str(bruto))
    return momento.replace(tzinfo=UTC) if momento and momento.tzinfo is None else momento
