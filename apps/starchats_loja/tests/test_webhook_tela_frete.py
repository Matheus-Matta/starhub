"""Webhook assinado, tela de configuracao, retomar e frete do StarChats Loja."""

import json
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.integracoes.models import ConfiguracaoIntegracao, ExecucaoIntegracao
from apps.integracoes.retomar import argumentos
from apps.logistica.models import FaixaCep, TabelaFrete
from apps.loja.models import Pedido, RegraServico, Servico
from apps.starchats_loja import servicos_sinais
from apps.starchats_loja.frete import enviar_frete, frete_ligado, remover_frete
from apps.starchats_loja.tests.loja_falsa import (
    CONTATO,
    StarChatsFalso,
    configuracao,
    pedido,
    produto,
)
from apps.starchats_loja.views import assinatura
from apps.starchats_loja.webhooks_cadastro import cadastrar_webhooks

pytestmark = pytest.mark.django_db
URL = "admin:integracoes_configuracaointegracao_starchats"
PEDIDOS = (("pedidos", "create"), ("pedidos", "update"))


def _sem_progresso(*_args):
    pass


def _postar(client, cfg, corpo, segredo="seg"):
    bruto = json.dumps(corpo).encode()
    return client.post(reverse("starchats_webhook", args=[cfg.uuid]), bruto,
                       content_type="application/json", headers={
                           "X-Starchats-Timestamp": "1760000000",
                           "X-Starchats-Signature": assinatura(segredo, "1760000000", bruto)})


@pytest.fixture
def cfg(conta):
    cfg = configuracao(conta, receber=PEDIDOS)
    cfg.segredo_app = "seg"
    cfg.save()
    return cfg


def test_webhook_assinado_importa_o_pedido_relido_da_api(
        client, cfg, monkeypatch, django_capture_on_commit_callbacks):
    StarChatsFalso({"catalog/orders/7": pedido(), "contacts/44": CONTATO,
                    "catalog/products": {"payload": [produto()]}}).instalar(monkeypatch)

    with django_capture_on_commit_callbacks(execute=True):
        resposta = _postar(client, cfg, {"event": "catalog_order_created", "id": 7,
                                         "total": "0.01"})

    assert resposta.status_code == 202
    assert Pedido.objects.get().total == Decimal("104.80"), "nunca o total do corpo"
    execucao = ExecucaoIntegracao.objects.get(tipo="receive")
    assert execucao.status == "completed"
    assert argumentos(execucao)[1][1:] == ("pedidos", "create", {"id": "7"})


def test_webhook_com_assinatura_errada_e_recusado(client, cfg):
    resposta = _postar(client, cfg, {"event": "catalog_order_created", "id": 7}, "outro")

    assert resposta.status_code == 401 and not Pedido.objects.exists()


def test_webhook_de_conversa_e_ignorado(client, cfg):
    assert _postar(client, cfg, {"event": "message_created", "id": 1}).status_code == 204


def test_cadastrar_webhook_guarda_o_segredo_que_confere_a_assinatura(cfg, monkeypatch):
    loja = StarChatsFalso({"webhooks": {"payload": {"webhooks": []}}}).instalar(monkeypatch)
    monkeypatch.setattr(loja, "post", lambda *_a: {
        "payload": {"webhook": {"id": 1, "secret": "novo"}}})

    cadastrar_webhooks(cfg, _sem_progresso)

    assert ConfiguracaoIntegracao.objects.get().segredo_app == "novo"


def test_tela_salva_a_conta_e_aparece_no_menu(admin_logado):
    resposta = admin_logado.post(reverse(URL), {
        "dominio_loja": "https://app.starchats.com.br/app/accounts/3/inbox/1",
        "token_acesso": "tk", "active": "on", "receber__pedidos__create": "on",
        "enviar_servicos": "on", "acao": "salvar"})

    assert resposta.status_code == 302
    gravada = ConfiguracaoIntegracao.objects.get()
    assert (gravada.plataforma, gravada.dominio_loja, gravada.enviar_servicos) == (
        "starchats", "https://app.starchats.com.br/app/accounts/3", True)
    html = admin_logado.get(reverse(URL)).content.decode()
    assert reverse(URL) in html and "StarChats Loja" in html and gravada.token_acesso == "tk"


def test_frete_manda_so_a_faixa_que_mudou_e_desliga(cfg, monkeypatch):
    loja = StarChatsFalso().instalar(monkeypatch)
    tabela = TabelaFrete.objects.create(nome="Sul", tipo="faixa_cep", no_checkout=True,
                                        prazo_dias=3)
    for inicio, fim in (("01000000", "01999999"), ("02000000", "02999999")):
        FaixaCep.objects.create(tabela=tabela, cep_inicial=inicio, cep_final=fim, valor=10)
    enviar_frete(cfg, _sem_progresso)
    assert frete_ligado(cfg) and len(
        loja.escritas("POST")[0][2]["freight_table"]["zip_ranges_attributes"]) == 2

    from apps.starchats_loja import vinculos
    externo = vinculos.externo_id("tabelas_frete", tabela.pk)
    loja.respostas[f"catalog/freight_tables/{externo}"] = {"id": int(externo), "zip_ranges": [
        {"id": 1, "zip_start": "01000000", "zip_end": "01999999", "value": "10.0",
         "lead_days": 3},
        {"id": 2, "zip_start": "02000000", "zip_end": "02999999", "value": "9.0",
         "lead_days": 3}]}
    enviar_frete(cfg, _sem_progresso)

    faixas = loja.escritas("PATCH")[0][2]["freight_table"]["zip_ranges_attributes"]
    assert faixas[0] == {"id": 2, "_destroy": True} and faixas[1]["value"] == Decimal("10")
    assert len(faixas) == 2

    remover_frete(cfg, _sem_progresso)
    assert not frete_ligado(cfg) and loja.escritas("DELETE")


def test_regra_de_servico_nova_agenda_o_envio_do_servico(conta, monkeypatch):
    agendados = []
    monkeypatch.setattr(servicos_sinais.transacao, "agendar",
                        lambda *args: agendados.append(args[1:4]))
    configuracao(conta, enviar=[("produtos", "create"), ("produtos", "update")],
                 enviar_servicos=True)

    servico = Servico.objects.create(nome="Montagem", sku="SERV-M")
    RegraServico.objects.create(servico=servico)

    assert ("servicos", "create", servico.pk) in agendados
    assert ("servicos", "update", servico.pk) in agendados
