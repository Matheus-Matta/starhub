"""Comprador do pedido do StarChats -> Cliente do hub e endereco no formato Woo do hub.

O pedido traz nome, documento e enderecos; e-mail e telefone ficam no contato
(`contato`, GET contacts/<id>). Sem e-mail e sem CPF ja cadastrado, o pedido fica sem
Cliente (o Cliente do hub exige e-mail), com os dados no proprio pedido.
"""

from django.core.exceptions import ValidationError

from apps.core.models import Address, Origin
from apps.core.validators import somente_digitos, validar_cnpj, validar_cpf
from apps.loja.models import Cliente
from apps.loja.services.clientes import gravar_endereco_do_cliente
from apps.loja.services.enderecos import COLUNAS
from apps.loja.validators import normalizar_telefone
from apps.starchats_loja.cliente import StarChatsClient, StarChatsErro
from apps.starchats_loja.contexto import avisar, configuracao_atual


def contato(dados):
    """{"email", "phone_number", ...} do contato. Falha vira aviso: a venda entra igual."""
    configuracao = configuracao_atual()
    if configuracao is None or not dados.get("contact_id"):
        return {}
    try:
        resposta = StarChatsClient(configuracao).get(f"contacts/{dados['contact_id']}") or {}
    except StarChatsErro as erro:
        avisar(f"Pedido sem telefone e e-mail: o contato nao foi lido ({erro}).",
               recurso="pedidos", descricao=f"Pedido {dados.get('number')}",
               id_externo=dados.get("id"))
        return {}
    dentro = resposta.get("payload")
    return dentro if isinstance(dentro, dict) else resposta


def _valido(digitos, validar):
    try:
        validar(digitos)
    except ValidationError:
        return ""
    return digitos


def documentos(bruto):
    digitos = somente_digitos(bruto or "")
    if len(digitos) == 14:
        return {"cnpj": _valido(digitos, validar_cnpj), "cpf": ""}
    return {"cpf": _valido(digitos, validar_cpf), "cnpj": ""}


def telefone(bruto):
    try:
        return normalizar_telefone(bruto or "")
    except ValidationError:
        return ""


def _nomes(nome):
    partes = (nome or "").strip().split(None, 1)
    return (partes[0] if partes else ""), (partes[1] if len(partes) > 1 else "")


def origens(dados):
    """(cobranca, entrega) do pedido. Com "mesmo endereco" marcado o StarChats manda so
    um dos dois; o que faltar copia o outro. Retirada na loja fica sem entrega."""
    entrega = dados.get("delivery_address") or {}
    cobranca = dados.get("billing_address") or {}
    if not cobranca.get("street"):
        cobranca = entrega
    if not entrega.get("street") and dados.get("delivers", True):
        entrega = cobranca
    return cobranca, entrega


def endereco(dados, origem, do_contato):
    """Endereco no formato Woo do hub, sem vazio e cortado no tamanho da coluna."""
    origem = origem or {}
    primeiro, ultimo = _nomes(dados.get("customer_name"))
    bruto = {"first_name": primeiro, "last_name": ultimo, "address_1": origem.get("street"),
             "number": origem.get("number"), "address_2": origem.get("complement"),
             "neighborhood": origem.get("district"), "city": origem.get("city"),
             "state": origem.get("state"), "postcode": origem.get("zip_code"),
             "country": "BR", "referencia": origem.get("reference"),
             "phone": do_contato.get("phone_number"), "email": do_contato.get("email"),
             **documentos(dados.get("customer_document"))}
    saida = {}
    for chave, texto in bruto.items():
        texto = "" if texto is None else str(texto).strip()
        if chave in COLUNAS:
            texto = texto[:Address._meta.get_field(COLUNAS[chave]).max_length]
        if texto:
            saida[chave] = texto
    return saida


def cliente_do_pedido(dados, do_contato):
    """Cliente pelo e-mail (cria se faltar) ou, sem e-mail, pelo CPF ja cadastrado."""
    email = (do_contato.get("email") or "").strip()
    docs = documentos(dados.get("customer_document"))
    do_cpf = Cliente.objects.filter(cpf=docs["cpf"]).first() if docs["cpf"] else None
    if not email:
        return do_cpf
    obj = Cliente.objects.filter(email_normalizado=email.casefold()).first() or do_cpf
    if obj is None:
        primeiro, ultimo = _nomes(dados.get("customer_name"))
        obj = Cliente.objects.create(
            email=email, nome=primeiro[:150], sobrenome=ultimo[:150], origin=Origin.STARCHATS,
            telefone=telefone(do_contato.get("phone_number")), **docs)
        for tipo, origem in zip(("billing", "shipping"), origens(dados), strict=True):
            limpo = endereco(dados, origem, do_contato)
            if limpo.get("address_1"):
                gravar_endereco_do_cliente(obj, tipo, limpo)
    return obj
