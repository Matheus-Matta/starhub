"""Endereco da conta no StarChats, como o operador copia do navegador.

    normalizar("https://app.starchats.com.br/app/accounts/3/inbox/9")
    -> "https://app.starchats.com.br/app/accounts/3"
    raiz_da_api("https://app.starchats.com.br/app/accounts/3")
    -> "https://app.starchats.com.br/api/v1/accounts/3/"
"""

import re
from urllib.parse import urlsplit

_CONTA = re.compile(r"/accounts/(\d+)(?:/|$)")


class EnderecoInvalido(ValueError):
    pass


def _partes(endereco):
    partes = urlsplit((endereco or "").strip())
    conta = _CONTA.search(partes.path)
    # So https: o token de administrador vai em toda chamada.
    if partes.scheme != "https" or not partes.hostname or not conta:
        raise EnderecoInvalido(
            "Cole o endereco da conta com https, como aparece no navegador: "
            "https://app.starchats.com.br/app/accounts/1.")
    return f"https://{partes.netloc}", conta.group(1)


def normalizar(endereco):
    if not (endereco or "").strip():
        return ""
    servidor, conta = _partes(endereco)
    return f"{servidor}/app/accounts/{conta}"


def raiz_da_api(endereco):
    servidor, conta = _partes(endereco)
    return f"{servidor}/api/v1/accounts/{conta}/"
