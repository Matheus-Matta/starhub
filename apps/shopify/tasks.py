from contextlib import contextmanager

from celery import shared_task

from apps.integracoes.execucao import executar
from apps.integracoes.models import ExecucaoIntegracao
from apps.shopify.contexto import coletando_avisos, usando_configuracao
from apps.shopify.frete_cadastro import cadastrar_frete
from apps.shopify.frete_diagnostico import verificar
from apps.shopify.sincronizar import cadastrar_webhooks, sincronizar_loja
from apps.shopify.webhooks import processar_webhook


@contextmanager
def _ambiente(configuracao):
    with usando_configuracao(configuracao), coletando_avisos() as avisos:
        yield avisos


def _executar(execucao_id, funcao):
    return executar(execucao_id, funcao, canal="shopify", ambiente=_ambiente)


@shared_task
def sincronizar_shopify(execucao_id):
    parametros = ExecucaoIntegracao.all_objects.filter(pk=execucao_id).values_list(
        "parametros", flat=True
    ).first() or {}
    recursos = parametros.get("recursos")
    janela = parametros.get("janela")  # conferencia do beat: so o que mudou nela
    if recursos is None:  # execucao sem escolha na tela: todos os permitidos
        return _executar(execucao_id, sincronizar_loja)

    def sincronizar(configuracao, progresso):
        return sincronizar_loja(configuracao, progresso, recursos=recursos, janela=janela)

    return _executar(execucao_id, sincronizar)


@shared_task
def cadastrar_webhooks_shopify(execucao_id):
    return _executar(execucao_id, cadastrar_webhooks)


@shared_task
def processar_webhook_shopify(execucao_id, recurso, operacao, dados):
    def processar(configuracao, progresso):
        return processar_webhook(configuracao, recurso, operacao, dados, progresso)

    return _executar(execucao_id, processar)


@shared_task
def cadastrar_frete_shopify(execucao_id):
    return _executar(execucao_id, cadastrar_frete)


@shared_task
def verificar_frete_shopify(execucao_id):
    return _executar(execucao_id, verificar)


@shared_task
def preencher_cpf_shopify(execucao_id):
    from apps.shopify.pedidos_documento_lote import preencher_documentos

    parametros = ExecucaoIntegracao.all_objects.filter(pk=execucao_id).values_list(
        "parametros", flat=True
    ).first() or {}

    def preencher(configuracao, progresso):
        # Sem lista: todos os pedidos do Shopify que ainda estao sem CPF.
        return preencher_documentos(configuracao, progresso, parametros.get("pedidos"))

    return _executar(execucao_id, preencher)


@shared_task
def exportar_servicos_shopify(execucao_id):
    from apps.shopify.servicos_exportar import exportar_servicos

    return _executar(execucao_id, exportar_servicos)


@shared_task
def reimportar_pedidos_shopify(execucao_id):
    from apps.shopify.pedidos_reimportar import reimportar

    parametros = ExecucaoIntegracao.all_objects.filter(pk=execucao_id).values_list(
        "parametros", flat=True
    ).first() or {}

    def processar(configuracao, progresso):
        return reimportar(configuracao, progresso, parametros.get("pedidos") or [])

    return _executar(execucao_id, processar)


@shared_task
def buscar_formas_pagamento_shopify(execucao_id):
    from apps.shopify.formas_pagamento import buscar_formas

    return _executar(execucao_id, buscar_formas)
