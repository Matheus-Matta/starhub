"""Desconto por forma de pagamento: o banco recusa valor que zera ou inverte o preco.

Importacao e API gravam sem o formulario; o `if` do form nao protege essas gravacoes.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.loja.models import DescontoPagamento, FormaPagamento, Produto

pytestmark = pytest.mark.django_db


@pytest.fixture
def produto():
    return Produto.objects.create(nome="Mesa")


def test_preco_final_aceita_valor_acima_de_100(produto):
    regra = DescontoPagamento.objects.create(produto=produto, tipo="price",
                                             valor=Decimal("1200"))
    regra.refresh_from_db()
    assert regra.valor == Decimal("1200.00")


@pytest.mark.parametrize("tipo,valor", [("percent", "100"), ("percent", "0"), ("price", "0"),
                                        ("price", "-1")])
def test_banco_recusa_valor_fora_da_faixa(produto, tipo, valor):
    with pytest.raises(IntegrityError):
        DescontoPagamento.objects.create(produto=produto, tipo=tipo, valor=Decimal(valor))


def test_formulario_explica_o_limite_do_percentual(produto):
    regra = DescontoPagamento(produto=produto, tipo="percent", valor=Decimal("100"))
    with pytest.raises(ValidationError) as erro:
        regra.full_clean(exclude=["account"])
    assert "Preco final" in str(erro.value.message_dict["valor"])


def test_nome_da_forma_e_unico_na_conta():
    FormaPagamento.objects.create(nome="Appmax Pix")
    with pytest.raises(IntegrityError):
        FormaPagamento.objects.create(nome="Appmax Pix")
