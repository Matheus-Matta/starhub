"""Mudou uma tabela ou faixa de frete: a conta StarChats com frete ligado recebe de novo.

Depois do commit e uma tarefa por conta: se ja ha uma na fila (Pendente), a mudanca
seguinte nao cria outra, porque a da fila le as tabelas quando roda. A importacao de
planilha nao reenvia por linha: manda `tabelas_alteradas` uma vez no fim.
"""

from django.db import transaction
from django.db.models.signals import post_delete, post_save

from apps.core import origem
from apps.core.tarefas import enfileirar
from apps.integracoes.models import ConfiguracaoIntegracao, ExecucaoIntegracao
from apps.logistica.models import FaixaCep, TabelaFrete
from apps.logistica.sinais import tabelas_alteradas

TIPO = ExecucaoIntegracao.Tipo.FRETE_CHECKOUT


def enfileirar_frete(configuracao, remover=False):
    execucao = ExecucaoIntegracao.objects.create(
        configuracao=configuracao, tipo=TIPO, parametros={"remover": remover})
    from apps.starchats_loja.tasks import frete_starchats

    resultado = enfileirar(frete_starchats, str(execucao.pk))
    ExecucaoIntegracao.objects.filter(pk=execucao.pk).update(celery_task_id=resultado.id or "")
    return execucao


def _reenviar():
    from apps.starchats_loja.frete import frete_ligado

    contas = ConfiguracaoIntegracao.objects.filter(
        plataforma=ConfiguracaoIntegracao.Plataforma.STARCHATS, active=True)
    for configuracao in contas:
        na_fila = ExecucaoIntegracao.objects.filter(
            configuracao=configuracao, tipo=TIPO, status=ExecucaoIntegracao.Status.PENDENTE)
        if frete_ligado(configuracao) and not na_fila.exists():
            enfileirar_frete(configuracao)


def _agendar():
    # Apagar uma tabela apaga as faixas: um sinal por faixa, uma tarefa so por commit.
    conexao = transaction.get_connection()
    if any(item[1] is _reenviar for item in conexao.run_on_commit):
        return
    transaction.on_commit(_reenviar)


def tabelas_mudaram(sender=None, **kwargs):
    if origem.atual() != "importacao":
        _agendar()


def lote_importado(sender=None, **kwargs):
    _agendar()


def conectar():
    for modelo in (TabelaFrete, FaixaCep):
        rotulo = modelo._meta.label
        post_save.connect(tabelas_mudaram, sender=modelo,
                          dispatch_uid=f"starchats-frete-{rotulo}")
        post_delete.connect(tabelas_mudaram, sender=modelo,
                            dispatch_uid=f"starchats-frete-del-{rotulo}")
    tabelas_alteradas.connect(lote_importado, dispatch_uid="starchats-frete-lote")
