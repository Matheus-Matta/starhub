"""Servico, regra ou categoria de servico mudou: o servico vai de novo ao StarChats.

Uma tarefa por servico por transacao (integracoes/envio/transacao.py): o admin salva a
regra e depois as linhas de produto e de categoria dela.
"""

from django.db.models.signals import m2m_changed, post_delete, post_save

from apps.integracoes.envio import transacao
from apps.integracoes.envio.distribuidor import _enfileirar, obter
from apps.integracoes.models import ConfiguracaoIntegracao

RECURSO = "servicos"


def servico_mudou(conta_id, servico_id, operacao="update"):
    for configuracao in obter().candidatos(conta_id):
        if (configuracao.plataforma == ConfiguracaoIntegracao.Plataforma.STARCHATS
                and configuracao.enviar_servicos
                and configuracao.habilitado("enviar", "produtos", operacao)):
            transacao.agendar(configuracao.pk, RECURSO, operacao, servico_id, _enfileirar)


def _salvo(sender, instance, created, raw=False, **kwargs):
    if not raw:
        servico_mudou(instance.account_id, instance.pk, "create" if created else "update")


def _excluido(sender, instance, **kwargs):
    servico_mudou(instance.account_id, instance.pk, "delete")


def _da_regra(sender, instance, raw=False, **kwargs):
    if not raw:
        servico_mudou(instance.account_id, instance.servico_id)


def _da_categoria(sender, instance, raw=False, **kwargs):
    if not raw:
        for servico_id in instance.servicos.values_list("pk", flat=True):
            servico_mudou(instance.account_id, servico_id)


def _da_linha(sender, instance, raw=False, **kwargs):
    # Linha do inline (tabela M2M automatica): a regra diz a conta e o servico.
    from apps.loja.models import RegraServico

    regra = RegraServico.all_objects.filter(pk=instance.regraservico_id).values(
        "account_id", "servico_id").first()
    if regra and not raw:
        servico_mudou(regra["account_id"], regra["servico_id"])


def _m2m(sender, instance, action, reverse, **kwargs):
    # reverse: produto.regras_servico.add(...) mexe em varias regras; fica sem envio.
    if action in {"post_add", "post_remove", "post_clear"} and not reverse:
        servico_mudou(instance.account_id, instance.servico_id)


def conectar():
    from apps.loja.models import CategoriaServico, RegraServico, Servico

    post_save.connect(_salvo, sender=Servico, dispatch_uid="starchats-servico")
    post_delete.connect(_excluido, sender=Servico, dispatch_uid="starchats-servico-del")
    post_save.connect(_da_regra, sender=RegraServico, dispatch_uid="starchats-regra")
    post_delete.connect(_da_regra, sender=RegraServico, dispatch_uid="starchats-regra-del")
    post_save.connect(_da_categoria, sender=CategoriaServico,
                      dispatch_uid="starchats-servico-categoria")
    for campo in ("produtos", "categorias"):
        through = getattr(RegraServico, campo).through
        post_save.connect(_da_linha, sender=through, dispatch_uid=f"starchats-regra-{campo}")
        post_delete.connect(_da_linha, sender=through,
                            dispatch_uid=f"starchats-regra-del-{campo}")
        m2m_changed.connect(_m2m, sender=through, dispatch_uid=f"starchats-regra-m2m-{campo}")
