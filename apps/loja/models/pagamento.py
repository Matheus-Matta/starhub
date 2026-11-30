"""Formas de pagamento e desconto do produto por forma de pagamento.

Exemplo: Mesa de R$ 1.400,00 com a regra "Appmax Pix -> preco final R$ 1.200,00" e a
regra "Appmax Boleto -> 5%". No checkout da Shopify a Function desconta so a Mesa, so
quando o pagamento escolhido for um desses (shopify_app/extensions/desconto-pagamento).

O nome da forma e o que a Shopify grava no pedido (`paymentGatewayNames`, ex.:
"Appmax Pix"); ele vem da Shopify (botao "Buscar na Shopify" e webhook de pedido), nunca
digitado. O codigo da forma no checkout (handle) e da Shopify: fica no vinculo
ExternalReference `formas_pagamento` (apps/shopify/formas_pagamento.py).
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from .base import ComDatas


class FormaPagamento(ComDatas):
    nome = models.CharField("nome", max_length=200)

    class Meta:
        verbose_name = "forma de pagamento"
        verbose_name_plural = "formas de pagamento"
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(
            fields=["account", "nome"], name="forma_pagamento_nome_conta_unico")]

    def __str__(self):
        return self.nome


class DescontoPagamento(ComDatas):
    class Tipo(models.TextChoices):
        PRECO = "price", "Preco final"
        PERCENTUAL = "percent", "Percentual (%)"

    produto = models.ForeignKey("loja.Produto", on_delete=models.CASCADE,
                                related_name="descontos_pagamento")
    formas = models.ManyToManyField(FormaPagamento, verbose_name="formas de pagamento",
                                    related_name="descontos")
    tipo = models.CharField("tipo", max_length=10, choices=Tipo, default=Tipo.PRECO)
    valor = models.DecimalField(
        "valor", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Preco final: 1200 = o produto sai por R$ 1.200,00 nessas formas. "
                  "Percentual: 5 = 5% de desconto.")

    class Meta:
        verbose_name = "desconto por pagamento"
        verbose_name_plural = "descontos por forma de pagamento"
        ordering = ["id"]
        constraints = [
            # Importacao e API gravam sem o formulario: 100% daria o produto de graca.
            models.CheckConstraint(name="desconto_pagamento_faixa", condition=models.Q(
                valor__gt=0) & (~models.Q(tipo="percent") | models.Q(valor__lt=100))),
        ]

    def __str__(self):
        if self.tipo == self.Tipo.PERCENTUAL:
            return f"{self.valor}%"
        return f"R$ {self.valor}"

    def clean(self):
        super().clean()
        if self.tipo == self.Tipo.PERCENTUAL and self.valor is not None and self.valor >= 100:
            raise ValidationError({"valor": "Percentual vai ate 99,99. Para um valor fixo, "
                                            "escolha o tipo Preco final."})
