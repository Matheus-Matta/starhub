"""Transporte HTTP da API do StarChats (catalogo e pedidos); nenhuma regra de negocio aqui.

    cliente = StarChatsClient(configuracao)     # dominio_loja = endereco da conta
    cliente.get("catalog/products/15")
    for pedido in cliente.paginas("catalog/orders", status="open"):
        ...

Doc: https://app.starchats.com.br/doc/swagger.json. Dinheiro vai e volta como texto
("2499.00"); numero solto do JSON e lido como Decimal: preco nunca passa por float.
"""

import json
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from apps.starchats_loja.endereco import raiz_da_api


class StarChatsErro(RuntimeError):
    def __init__(self, mensagem, status=None):
        super().__init__(mensagem)
        self.status = status


def lista(resposta):
    """Itens da resposta: a API devolve {"payload": [...]} e, em algumas rotas, a lista."""
    if isinstance(resposta, dict):
        resposta = resposta.get("payload")
    return resposta if isinstance(resposta, list) else []


class StarChatsClient:
    def __init__(self, configuracao, timeout=30):
        self.timeout = timeout
        self.base = raiz_da_api(configuracao.dominio_loja)
        self.token = configuracao.token_acesso

    def requisitar(self, metodo, caminho, corpo=None):
        dados = json.dumps(corpo, default=str).encode() if corpo is not None else None
        # O header antigo vai junto: algumas rotas da doc so citam o api_access_token.
        requisicao = Request(f"{self.base}{caminho}", data=dados, method=metodo, headers={
            "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "StarHub/1.0", "Authorization": f"Bearer {self.token}",
            "api_access_token": self.token})
        try:
            with urlopen(requisicao, timeout=self.timeout) as resposta:
                return json.loads(resposta.read().decode() or "null", parse_float=Decimal)
        except HTTPError as erro:
            raise _erro_http(erro) from erro
        except (URLError, TimeoutError, json.JSONDecodeError) as erro:
            raise StarChatsErro(f"Nao foi possivel falar com o StarChats: {erro}") from erro

    def get(self, caminho, **filtros):
        consulta = f"?{urlencode(filtros)}" if filtros else ""
        return self.requisitar("GET", f"{caminho}{consulta}")

    def post(self, caminho, corpo=None):
        return self.requisitar("POST", caminho, corpo if corpo is not None else {})

    def patch(self, caminho, corpo):
        return self.requisitar("PATCH", caminho, corpo)

    def delete(self, caminho):
        return self.requisitar("DELETE", caminho)

    def paginas(self, caminho, **filtros):
        """Itens de todas as paginas. A doc nao diz o tamanho da pagina: para na vazia
        ou na que so repete ids (rota que ignora o `page`)."""
        vistos, pagina = set(), 1
        while True:
            novos = [i for i in lista(self.get(caminho, **filtros, page=pagina))
                     if i.get("id") not in vistos]
            if not novos:
                return
            vistos |= {i.get("id") for i in novos}
            yield from novos
            pagina += 1


DICAS = {401: " Confira o token em Integracoes > StarChats Loja.",
         403: " Use o token de um administrador da conta do StarChats.",
         404: " Confira o endereco da conta em Integracoes > StarChats Loja."}


def _erro_http(erro):
    detalhe = erro.read().decode(errors="replace")[:500]
    try:
        corpo = json.loads(detalhe)
    except json.JSONDecodeError:
        corpo = None
    if isinstance(corpo, dict):
        detalhe = corpo.get("message") or corpo.get("error") or corpo.get("errors") or detalhe
    return StarChatsErro(f"StarChats respondeu HTTP {erro.code}: {detalhe}."
                         f"{DICAS.get(erro.code, '')}", status=erro.code)
