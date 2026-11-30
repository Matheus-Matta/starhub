"""Formas de pagamento (vindas da Shopify) e o inline de desconto por pagamento do produto.

As formas nao sao digitadas: "Buscar na Shopify" le os gateways dos pedidos da loja e
cada pedido novo acrescenta o seu (apps/shopify/formas_pagamento.py). O produto escolhe
as formas num multi-select, entao nome errado nao tem como entrar.
"""

from django.contrib import admin, messages
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import path, reverse

from apps.core.admin_base import TemaModelAdmin, TemaTabularInline
from apps.integracoes.models import ConfiguracaoIntegracao, ExecucaoIntegracao
from apps.integracoes.retomar import colocar_na_fila
from apps.loja.models import DescontoPagamento, FormaPagamento

TAREFA = "apps.shopify.tasks.buscar_formas_pagamento_shopify"


class DescontoPagamentoInline(TemaTabularInline):
    model = DescontoPagamento
    fk_name = "produto"
    extra = 0
    fields = ["formas", "tipo", "valor"]
    verbose_name = "desconto por forma de pagamento"
    verbose_name_plural = "desconto por forma de pagamento"


@admin.register(FormaPagamento)
class FormaPagamentoAdmin(TemaModelAdmin):
    list_display = ["nome", "checkout", "produtos"]
    search_fields = ["nome"]
    fields = ["nome", "active"]
    change_list_template = "admin/loja/formapagamento/change_list.html"

    def get_readonly_fields(self, request, obj=None):
        # O nome e o do gateway na Shopify: trocado, o pedido nao acharia mais a forma.
        return ["nome"] if obj else []

    @admin.display(description="no checkout")
    def checkout(self, obj):
        from apps.shopify.formas_pagamento import handles_por_forma

        if handles_por_forma([obj.pk]).get(obj.pk):
            return "Pronta: o checkout ja reconhece"
        return "Aguardando 1 pedido com esta forma"

    @admin.display(description="produtos com desconto")
    def produtos(self, obj):
        return obj.descontos.values("produto").distinct().count()

    def get_urls(self):
        rota = path("buscar-shopify/", self.admin_site.admin_view(self.buscar_view),
                    name="loja_formapagamento_buscar")
        return [rota, *super().get_urls()]

    def changelist_view(self, request, extra_context=None):
        extra = {"url_buscar": reverse("admin:loja_formapagamento_buscar"),
                 "pode_buscar": self.has_add_permission(request)}
        return super().changelist_view(request, {**extra, **(extra_context or {})})

    def buscar_view(self, request):
        voltar = HttpResponseRedirect(reverse("admin:loja_formapagamento_changelist"))
        if request.method != "POST" or not self.has_add_permission(request):
            return voltar
        configuracao = ConfiguracaoIntegracao.objects.filter(
            plataforma=ConfiguracaoIntegracao.Plataforma.SHOPIFY, active=True).first()
        if configuracao is None:
            messages.error(request, "Nenhuma loja Shopify ativa nesta conta: configure em "
                                    "Integracoes > Shopify e salve.")
            return voltar
        execucao = ExecucaoIntegracao.objects.create(
            configuracao=configuracao, tipo=ExecucaoIntegracao.Tipo.FORMAS_PAGAMENTO,
            etapa="Na fila")
        transaction.on_commit(lambda: colocar_na_fila(execucao.pk, TAREFA, (str(execucao.pk),)))
        messages.success(request, "Busca das formas de pagamento enviada para a fila.")
        return HttpResponseRedirect(
            reverse("admin:integracoes_execucaointegracao_change", args=[execucao.pk]))
