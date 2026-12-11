from celery import shared_task

from apps.integracoes.execucao import executar
from apps.integracoes.models import ExecucaoIntegracao
from apps.starchats_loja.contexto import ambiente
from apps.starchats_loja.frete import enviar_frete, remover_frete
from apps.starchats_loja.sincronizar import sincronizar_loja
from apps.starchats_loja.webhooks import processar_webhook
from apps.starchats_loja.webhooks_cadastro import cadastrar_webhooks


def _executar(execucao_id, funcao):
    return executar(execucao_id, funcao, canal="starchats", ambiente=ambiente)


def _parametros(execucao_id):
    return ExecucaoIntegracao.all_objects.filter(pk=execucao_id).values_list(
        "parametros", flat=True).first() or {}


@shared_task
def sincronizar_starchats_loja(execucao_id):
    parametros = _parametros(execucao_id)
    recursos = parametros.get("recursos")  # None: todos os permitidos
    janela = parametros.get("janela")  # conferencia do beat: so o que mudou nela

    def sincronizar(configuracao, progresso):
        return sincronizar_loja(configuracao, progresso, recursos=recursos, janela=janela)

    return _executar(execucao_id, sincronizar)


@shared_task
def cadastrar_webhooks_starchats(execucao_id):
    return _executar(execucao_id, cadastrar_webhooks)


@shared_task
def processar_webhook_starchats(execucao_id, recurso, operacao, dados):
    def processar(configuracao, progresso):
        return processar_webhook(configuracao, recurso, operacao, dados["id"], progresso)

    return _executar(execucao_id, processar)


@shared_task
def frete_starchats(execucao_id):
    """Liga (envia as tabelas) ou desliga (parametros["remover"]) o frete do hub la."""
    remover = _parametros(execucao_id).get("remover")
    return _executar(execucao_id, remover_frete if remover else enviar_frete)
