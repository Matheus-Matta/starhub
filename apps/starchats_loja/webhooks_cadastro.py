"""Cadastra no StarChats o webhook dos recursos ligados em Receber.

Um webhook so, em /integracoes/starchats/webhook/<uuid>/, com os eventos de pedido e de
produto. Recadastrar atualiza o que ja aponta para o hub, em vez de criar outro (cada
evento chegaria duas vezes). O StarChats gera o segredo que assina as entregas; ele fica
criptografado na configuracao (segredo_app) e views.py confere a assinatura com ele.
"""

from apps.starchats_loja.cliente import StarChatsClient, StarChatsErro, lista

PEDIDOS = ("catalog_order_created", "catalog_order_updated", "catalog_order_status_changed")
PRODUTOS = {"create": "catalog_product_created", "update": "catalog_product_updated",
            "delete": "catalog_product_deleted"}


def eventos(configuracao):
    saida = []
    if any(configuracao.habilitado("receber", "pedidos", o) for o in ("create", "update")):
        saida += PEDIDOS
    saida += [evento for operacao, evento in PRODUTOS.items()
              if configuracao.habilitado("receber", "produtos", operacao)]
    return saida


def endereco(configuracao):
    return f"{configuracao.url_webhook.rstrip('/')}/{configuracao.uuid}/"


def _webhooks(resposta):
    # A doc mostra a lista solta; o servidor (base Chatwoot) embrulha em payload.webhooks.
    if isinstance(resposta, dict) and isinstance(resposta.get("payload"), dict):
        resposta = resposta["payload"].get("webhooks")
    return lista(resposta) if isinstance(resposta, dict) else resposta or []


def _webhook(resposta):
    resposta = resposta or {}
    if isinstance(resposta.get("payload"), dict):
        resposta = resposta["payload"]
    return resposta.get("webhook") if isinstance(resposta.get("webhook"), dict) else resposta


def cadastrar_webhooks(configuracao, progresso):
    if not configuracao.url_webhook:
        raise ValueError("Informe a URL publica dos webhooks antes de cadastrar.")
    assinados = eventos(configuracao)
    if not assinados:
        raise ValueError("Ligue Receber > Pedidos > Criar ou Atualizar (ou Receber > "
                         "Produtos) antes de cadastrar os webhooks.")
    cliente, url = StarChatsClient(configuracao), endereco(configuracao)
    progresso(0, 1, "Definindo o webhook")
    corpo = {"url": url, "name": "StarHub", "subscriptions": assinados}
    nosso = next((w for w in _webhooks(cliente.get("webhooks"))
                  if str(w.get("url") or "").rstrip("/") == url.rstrip("/")), None)
    gravado = _webhook(cliente.patch(f"webhooks/{nosso['id']}", corpo) if nosso
                       else cliente.post("webhooks", corpo))
    segredo = gravado.get("secret")
    if not segredo:
        segredo = _webhook(cliente.get(f"webhooks/{gravado['id']}")).get("secret")
    if not segredo:
        raise StarChatsErro("O StarChats nao devolveu o segredo do webhook: sem ele o hub "
                            "nao confere a assinatura. Use o token de um administrador.")
    configuracao.segredo_app = segredo
    configuracao.save(update_fields=["segredo_criptografado", "updated_at"])
    progresso(1, 1, "Webhook definido")
    return f"Webhook definido em {url} com {len(assinados)} eventos."
