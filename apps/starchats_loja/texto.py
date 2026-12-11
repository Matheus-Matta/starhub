"""Descricao do produto em texto puro: o cliente le no WhatsApp, sem HTML."""

import re
from html import unescape

_QUEBRA = re.compile(r"<\s*(?:br|/p|/div|/li|/h[1-6]|/tr)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")


def texto_simples(html):
    texto = unescape(_TAG.sub("", _QUEBRA.sub("\n", html or ""))).replace("\xa0", " ")
    linhas = (" ".join(linha.split()) for linha in texto.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()
