"""StarChats em memoria no lugar do StarChatsClient: teste nunca fala com a conta real.

    loja = StarChatsFalso({"catalog/orders/7": pedido()}).instalar(monkeypatch)

GET responde o que esta em `respostas` (rota sem os filtros; lista vazia se faltar). POST
ganha id novo e PATCH devolve o que foi mandado, com as variantes ja com id.
"""

from itertools import count

from apps.integracoes import permissoes
from apps.integracoes.models import ConfiguracaoIntegracao
from apps.starchats_loja.cliente import StarChatsErro

MODULOS = ("cliente", "sincronizar", "webhooks", "webhooks_cadastro", "importar_cliente",
           "importar_itens", "frete", "envio.base")


class StarChatsFalso:
    def __init__(self, respostas=None):
        self.respostas = dict(respostas or {})
        self.chamadas = []
        self._ids = count(900)

    def instalar(self, monkeypatch):
        for modulo in MODULOS:
            monkeypatch.setattr(f"apps.starchats_loja.{modulo}.StarChatsClient",
                                lambda *_a, **_k: self)
        return self

    def escritas(self, metodo=None):
        return [(m, r, c) for m, r, c in self.chamadas
                if m != "GET" and metodo in (None, m)]

    def get(self, caminho, **filtros):
        self.chamadas.append(("GET", caminho, filtros))
        if caminho in self.respostas:
            return self.respostas[caminho]
        if caminho.rpartition("/")[2].isdigit():
            raise StarChatsErro("StarChats respondeu HTTP 404: nao achado.", status=404)
        return {"payload": []}

    def paginas(self, caminho, **filtros):
        resposta = self.get(caminho, **filtros)
        return iter(resposta["payload"])

    def _gravado(self, corpo, externo):
        dentro = next(iter(corpo.values())) if corpo else {}
        dados = dict(dentro) if isinstance(dentro, dict) else {}
        variantes = dados.pop("variants_attributes", None)
        if isinstance(variantes, list):
            dados["variants"] = [{"id": next(self._ids), **v} for v in variantes]
        return {**dados, "id": externo}

    def post(self, caminho, corpo=None):
        self.chamadas.append(("POST", caminho, corpo))
        return self._gravado(corpo if caminho != "webhooks" else None, next(self._ids))

    def patch(self, caminho, corpo):
        self.chamadas.append(("PATCH", caminho, corpo))
        externo = caminho.rpartition("/")[2]
        return self._gravado(corpo if "webhooks" not in caminho else None, int(externo))

    def delete(self, caminho):
        self.chamadas.append(("DELETE", caminho, None))


def configuracao(conta, receber=(), enviar=(), **extra):
    matriz = permissoes.matriz_vazia()
    for direcao, ligados in (("receber", receber), ("enviar", enviar)):
        for recurso, operacao in ligados:
            matriz[direcao][recurso][operacao] = True
    cfg = ConfiguracaoIntegracao(
        account=conta, plataforma=ConfiguracaoIntegracao.Plataforma.STARCHATS,
        nome="StarChats Loja", dominio_loja="https://chat.exemplo.test/app/accounts/3",
        permissoes=matriz, url_webhook="https://hub.test/integracoes/starchats/webhook",
        **extra)
    cfg.token_acesso = "token-teste"
    cfg.save()
    return cfg


def produto(**extra):
    return {"id": 15, "name": "Camiseta", "reference": "CAM", "product_type": "variable",
            "description": "Algodao", "track_stock": True, "active": True,
            "category": None, "brand": {"id": 1, "name": "Marca X"}, "payment_discounts": [],
            "variants": [
                {"id": 151, "sku": "CAM-AZ", "name": "Azul", "options": {"Cor": "Azul"},
                 "price": "49.90", "promotional_price": None, "stock_quantity": "3.0",
                 "active": True, "is_default": True, "weight": "0.25"},
                {"id": 152, "sku": "CAM-VD", "name": "Verde", "options": {"Cor": "Verde"},
                 "price": "59.90", "promotional_price": "55.00", "stock_quantity": "0",
                 "active": True, "is_default": False}],
            **extra}


ENDERECO = {"zip_code": "60824020", "street": "Rua 3", "number": "123", "complement": "",
            "district": "Centro", "city": "Fortaleza", "state": "CE"}


def item(**extra):
    return {"id": 71, "variant_id": 151, "parent_item_id": None, "kind": "product",
            "sku": "CAM-AZ", "name": "Camiseta Azul", "quantity": "2.0",
            "unit_price": "49.90", "total": "99.80", **extra}


def pedido(**extra):
    """Formato de GET catalog/orders/<id> (dados inventados)."""
    return {"id": 7, "number": "1007", "status": "confirmed", "payment_status": "paid",
            "fulfillment_status": "pending", "overall_status": "awaiting_picking",
            "delivers": True, "conversation_id": 33, "contact_id": 44,
            "seller_name": "Bia", "customer_name": "Ana Souza",
            "customer_document": "529.982.247-25", "delivery_address": dict(ENDERECO),
            "billing_address": None,
            "freight": {"table_id": 2, "name": "Expressa", "value": "10.00"},
            "subtotal": "99.80", "discount": "5.00", "freight_value": "10.00",
            "total": "104.80", "payment_method": "pix", "pay_on_delivery": False,
            "notes": "Deixar na portaria", "created_at": "2026-05-20T20:41:55Z",
            "history": [], "payments": [{"reference": "PIX-1",
                                         "paid_at": "2026-05-20T21:00:00Z"}],
            "items": [item()], "coupon_code": "PROMO5", **extra}


CONTATO = {"payload": {"id": 44, "email": "ana@exemplo.test",
                       "phone_number": "+5585912345678"}}
