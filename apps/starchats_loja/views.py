"""Recebe os webhooks do StarChats (pedidos e produtos do catalogo).

Cada entrega vem assinada: X-Starchats-Signature = "sha256=" + HMAC-SHA256 de
"<X-Starchats-Timestamp>.<corpo>" com o segredo do webhook (webhooks_cadastro.py).
A entrega antiga repetida nao faz mal: o registro e relido pela API.
"""

import hashlib
import hmac
import json

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.core.tarefas import enfileirar
from apps.core.tenant.context import tenant_context
from apps.integracoes import trafego
from apps.integracoes.models import ConfiguracaoIntegracao, ExecucaoIntegracao
from apps.integracoes.recusas import registrar_recusa
from apps.starchats_loja.tasks import processar_webhook_starchats
from apps.starchats_loja.webhooks import (
    EVENTOS,
    aceita,
    buscar_pedidos_recentes,
    id_do_registro,
)


def assinatura(segredo, momento, corpo):
    texto = f"{momento}.".encode() + corpo
    return "sha256=" + hmac.new(segredo.encode(), texto, hashlib.sha256).hexdigest()


def _assinatura_valida(configuracao, request):
    recebida = request.headers.get("X-Starchats-Signature", "")
    momento = request.headers.get("X-Starchats-Timestamp", "")
    segredo = configuracao.segredo_app
    # Em bytes: compare_digest com texto fora do ASCII levanta TypeError.
    return bool(segredo and recebida and hmac.compare_digest(
        assinatura(segredo, momento, request.body).encode(), recebida.encode()))


@csrf_exempt
@require_POST
def webhook(request, configuracao_uuid):
    configuracao = ConfiguracaoIntegracao.all_objects.filter(
        uuid=configuracao_uuid, plataforma=ConfiguracaoIntegracao.Plataforma.STARCHATS,
        active=True).first()
    if configuracao is None:
        return HttpResponse(status=404)
    if not _assinatura_valida(configuracao, request):
        registrar_recusa(configuracao, request, 401, (
            "Assinatura do webhook do StarChats nao confere. Clique em Cadastrar webhooks "
            "em Integracoes > StarChats Loja para buscar o segredo de novo."))
        return HttpResponse(status=401)
    try:
        corpo = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        registrar_recusa(configuracao, request, 400, "Webhook recusado: o corpo nao e JSON valido.")
        return HttpResponse(status=400)
    evento = corpo.get("event", "") if isinstance(corpo, dict) else ""
    recurso, operacao = EVENTOS.get(evento, (None, None))
    if recurso is None or not aceita(configuracao, recurso, operacao):
        return HttpResponse(status=204)
    externo_id = id_do_registro(corpo)
    if not externo_id:
        buscando = recurso == "pedidos" and buscar_pedidos_recentes(configuracao)
        return HttpResponse(status=202 if buscando else 204)
    dados = {"id": externo_id}
    with tenant_context(configuracao.account_id):
        execucao = ExecucaoIntegracao.objects.create(
            configuracao=configuracao, tipo=ExecucaoIntegracao.Tipo.RECEBER,
            etapa=f"Webhook {evento} {externo_id}"[:150],
            # So o id: o Retomar rele o registro no StarChats e pega o estado atual.
            parametros={"reenvio": {"recurso": recurso, "operacao": operacao, "dados": dados},
                        "requisicao": trafego.requisicao(request, request.body),
                        "resposta": trafego.resposta(202)},
        )
        resultado = enfileirar(processar_webhook_starchats, str(execucao.pk), recurso,
                               operacao, dados)
        ExecucaoIntegracao.objects.filter(pk=execucao.pk).update(celery_task_id=resultado.id)
    return HttpResponse(status=202)
