"""Vinculo id do StarChats <-> registro do hub (apps/integracoes/vinculos.py).

Recursos: produtos, variantes (pai = produto), categorias, cupons, pedidos,
itens_pedido, servicos (o produto "service" de la), servicos_variantes,
grupos_servico, regras_servico (pai = produto do servico), tabelas_frete.
"""

from apps.core.models import Origin
from apps.integracoes.vinculos import Vinculos

PLATAFORMA = Origin.STARCHATS
_vinculos = Vinculos(PLATAFORMA)
objeto_id = _vinculos.objeto_id
existente = _vinculos.existente
referenciar = _vinculos.referenciar
externo_id = _vinculos.externo_id
referencia = _vinculos.referencia


def ids(recurso, objetos):
    """Ids no StarChats dos registros ja vinculados; o que nao foi para la fica fora."""
    return [int(i) for i in (externo_id(recurso, o.pk) for o in objetos) if i]
