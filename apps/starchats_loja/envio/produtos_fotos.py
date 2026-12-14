"""Fotos do produto do hub -> `image_urls` do produto e `image_source_url` da variante.

    links, da_variante = fotos(configuracao, produto)
    # (["https://hub/media/frente.jpg", ...], {pk da variante: "https://.../azul.jpg"})

O StarChats baixa cada link uma vez so, entao a lista inteira vai em todo envio sem
duplicar foto. O campo da variante nao e `image_url` porque esse ja volta na resposta
como miniatura: quem le e reenvia o produto reimportaria a propria miniatura.
"""

from urllib.parse import urlsplit

from apps.integracoes.url_publica import url_publica
from apps.loja.models import MidiaProduto


def _link(configuracao, url):
    # Link que nao e http(s) faz o StarChats recusar o produto inteiro (422): sem
    # endereco publico do hub, a foto local fica de fora e o resto do produto vai.
    link = url_publica(configuracao, url)
    return link if urlsplit(link).scheme in ("http", "https") else ""


def _ordem(midia):
    # A mesma ordem de Produto.imagens: a 1a e a capa, e o StarChats usa a 1a como principal.
    variante = midia.variante
    da_padrao = variante is None or variante.is_default
    return (not da_padrao, variante.posicao if variante else 0, midia.posicao, midia.pk)


def fotos(configuracao, produto):
    """(links do produto, capa primeiro, sem repetir; {pk da variante: link da 1a foto dela})."""
    midias = produto.midias.filter(tipo=MidiaProduto.Tipo.IMAGEM).select_related("variante")
    links, da_variante = [], {}
    for midia in sorted(midias, key=_ordem):
        link = _link(configuracao, midia.url)
        if not link:
            continue
        if link not in links:
            links.append(link)
        if midia.variante_id:
            da_variante.setdefault(midia.variante_id, link)
    return links, da_variante
