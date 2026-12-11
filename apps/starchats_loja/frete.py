"""Tabelas de frete do hub -> tabelas de frete do catalogo do StarChats.

    enviar_frete(configuracao, progresso)    # cria/atualiza as tabelas "no checkout"
    remover_frete(configuracao, progresso)   # tira so as que o hub criou

O StarChats cota sozinho na conversa. So mexe nas tabelas com vinculo "tabelas_frete": as
criadas direto la ficam. O vinculo "frete" (com o id da configuracao) marca que esta
ligado: e ele que faz a mudanca de tabela reenviar (frete_sinais.py).
"""

from apps.core.models import ExternalReference
from apps.logistica.models import TabelaFrete
from apps.loja.dinheiro import ZERO
from apps.starchats_loja import vinculos
from apps.starchats_loja.cliente import StarChatsClient, StarChatsErro
from apps.starchats_loja.valores import inteiro, valor

ENTIDADE = "tabelas_frete"


def _filtro(configuracao):
    return {"account_id": configuracao.account_id, "platform": vinculos.PLATAFORMA,
            "entity_type": "frete", "object_id": str(configuracao.pk)}


def frete_ligado(configuracao):
    return ExternalReference.all_objects.filter(**_filtro(configuracao)).exists()


def _marcar(configuracao, ligado):
    if ligado:
        ExternalReference.objects.get_or_create(**_filtro(configuracao), defaults={
            "external_id": f"frete-{configuracao.pk}", "origin": vinculos.PLATAFORMA})
    else:
        ExternalReference.objects.filter(**_filtro(configuracao)).delete()


def _digitos(cep):
    return "".join(c for c in str(cep or "") if c.isdigit())


def _chave(faixa):
    return (_digitos(faixa.get("zip_start")), _digitos(faixa.get("zip_end")),
            valor(faixa.get("value")), inteiro(faixa.get("lead_days")))


def _faixas(tabela, atuais):
    """So a diferenca: faixa igual fica, a que saiu vai com _destroy e a nova entra."""
    desejadas = {}
    for f in tabela.faixas.all():
        prazo = f.prazo_dias if f.prazo_dias is not None else tabela.prazo_dias
        faixa = {"zip_start": f.cep_inicial, "zip_end": f.cep_final, "value": f.valor,
                 "lead_days": prazo}
        desejadas[_chave(faixa)] = faixa
    saida = []
    for atual in atuais:
        if desejadas.pop(_chave(atual), None) is None:
            saida.append({"id": atual["id"], "_destroy": True})
    return saida + list(desejadas.values())


def corpo(tabela, atuais=()):
    dados = {"name": tabela.nome, "lead_days": tabela.prazo_dias, "active": True}
    if tabela.tipo == TabelaFrete.Tipo.FAIXA_CEP:
        faixas = _faixas(tabela, atuais)
        # Faixas que sobraram de quando a tabela era outra saem juntas (_destroy).
        return {**dados, "kind": "zip_range", **(
            {"zip_ranges_attributes": faixas} if faixas else {})}
    return {**dados, "kind": "distance", "origin_zip": tabela.cep_origem,
            "price_per_km": tabela.preco_por_km, "fixed_fee": tabela.taxa_fixa or ZERO,
            "min_value": tabela.valor_minimo or ZERO,
            "max_distance_km": tabela.distancia_maxima_km,
            "reserve_value": tabela.valor_reserva}


def _ler(cliente, externo):
    try:
        return cliente.get(f"catalog/freight_tables/{externo}")
    except StarChatsErro as erro:
        if erro.status == 404:  # apagada la: nasce de novo
            return None
        raise


def _enviar_tabela(cliente, tabela):
    externo = vinculos.externo_id(ENTIDADE, tabela.pk)
    atual = _ler(cliente, externo) if externo else None
    if atual is not None:
        cliente.patch(f"catalog/freight_tables/{externo}", {
            "freight_table": corpo(tabela, atual.get("zip_ranges") or [])})
        return
    if externo:
        _vinculadas().filter(external_id=externo).delete()
    criada = cliente.post("catalog/freight_tables", {"freight_table": corpo(tabela)})
    vinculos.referenciar(ENTIDADE, criada["id"], tabela)


def _vinculadas():
    return ExternalReference.objects.filter(platform=vinculos.PLATAFORMA, entity_type=ENTIDADE)


def _remover(cliente, referencias):
    for referencia in referencias:
        try:
            cliente.delete(f"catalog/freight_tables/{referencia.external_id}")
        except StarChatsErro as erro:
            if erro.status != 404:
                raise
        referencia.delete()
    return len(referencias)


def enviar_frete(configuracao, progresso):
    cliente = StarChatsClient(configuracao)
    tabelas = list(TabelaFrete.objects.filter(active=True, no_checkout=True)
                   .prefetch_related("faixas"))
    for posicao, tabela in enumerate(tabelas, start=1):
        _enviar_tabela(cliente, tabela)
        progresso(posicao, len(tabelas), f"Tabela {tabela.nome}"[:150])
    sobras = list(_vinculadas().exclude(object_id__in=[str(t.pk) for t in tabelas]))
    removidas = _remover(cliente, sobras)
    _marcar(configuracao, True)
    return (f"{len(tabelas)} tabelas de frete no StarChats; "
            f"{removidas} que sairam do checkout removidas.")


def remover_frete(configuracao, progresso):
    removidas = _remover(StarChatsClient(configuracao), list(_vinculadas()))
    _marcar(configuracao, False)
    progresso(1, 1, "Tabelas removidas")
    return f"Frete do StarHub desligado: {removidas} tabelas removidas do StarChats."
