"""Fotos do produto do hub indo para o StarChats (`image_urls` e `image_source_url`)."""

from decimal import Decimal

import pytest

from apps.loja.models import MidiaProduto, Produto, VarianteProduto
from apps.starchats_loja.envio.marketplace import StarChatsMarketplace
from apps.starchats_loja.tests.loja_falsa import StarChatsFalso, configuracao

pytestmark = pytest.mark.django_db
ENVIA = [("produtos", "create"), ("produtos", "update")]


@pytest.fixture
def loja(conta, monkeypatch):
    return StarChatsFalso().instalar(monkeypatch)


@pytest.fixture
def mercado(conta, loja):
    return StarChatsMarketplace(configuracao(conta, enviar=ENVIA))


def _foto(produto, url, posicao=0, variante=None, tipo=MidiaProduto.Tipo.IMAGEM):
    return MidiaProduto.objects.create(produto=produto, variante=variante, url=url,
                                       posicao=posicao, tipo=tipo)


def _simples():
    produto = Produto.objects.create(nome="Mesa")
    variante = produto.variante_padrao
    variante.sku, variante.price = "MESA-1", Decimal("100")
    variante.save()
    return produto


def _enviado(mercado, loja, produto):
    mercado.enviar("produtos", "create", produto.pk)
    return loja.escritas()[-1][2]["product"]


def test_produto_leva_as_fotos_com_a_capa_primeiro_e_o_media_local_vira_link(mercado, loja):
    """Sem `image_urls` o produto chegava ao StarChats sem nenhuma foto. A capa (1a da
    variante padrao) tem que ir primeiro: o StarChats usa a primeira como principal. O
    MEDIA local ("/media/...") so e baixavel pelo endereco publico do hub."""
    produto = _simples()
    _foto(produto, "https://cdn.test/lado.jpg", posicao=1)
    _foto(produto, "/media/produtos/frente.jpg", posicao=0)
    _foto(produto, "https://cdn.test/video.mp4", posicao=2, tipo=MidiaProduto.Tipo.VIDEO)

    corpo = _enviado(mercado, loja, produto)

    assert corpo["image_urls"] == ["https://hub.test/media/produtos/frente.jpg",
                                   "https://cdn.test/lado.jpg"]
    assert "image_source_url" not in corpo["variants_attributes"][0]


def test_variante_leva_a_propria_foto_e_a_sem_foto_nao_leva_o_campo(mercado, loja):
    """A foto da variante vai em `image_source_url`; a mesma foto em duas variantes
    aparece uma vez so na galeria do produto (o StarChats baixaria duas vezes)."""
    produto = Produto.objects.create(nome="Camiseta", tipo=Produto.Tipo.VARIAVEL)
    azul = VarianteProduto.objects.create(produto=produto, sku="CAM-A", titulo="Azul",
                                          price=Decimal("50"), is_default=True, posicao=0)
    verde = VarianteProduto.objects.create(produto=produto, sku="CAM-V", titulo="Verde",
                                           price=Decimal("50"), posicao=1)
    VarianteProduto.objects.create(produto=produto, sku="CAM-P", titulo="Preta",
                                   price=Decimal("50"), posicao=2)
    _foto(produto, "https://cdn.test/verde.jpg", variante=verde)
    _foto(produto, "https://cdn.test/azul.jpg", variante=azul)
    _foto(produto, "https://cdn.test/azul.jpg", posicao=1, variante=verde)

    corpo = _enviado(mercado, loja, produto)

    assert corpo["image_urls"] == ["https://cdn.test/azul.jpg", "https://cdn.test/verde.jpg"]
    por_sku = {v["sku"]: v.get("image_source_url") for v in corpo["variants_attributes"]}
    assert por_sku == {"CAM-A": "https://cdn.test/azul.jpg",
                       "CAM-V": "https://cdn.test/verde.jpg", "CAM-P": None}
    assert "image_source_url" not in corpo["variants_attributes"][2]


def test_produto_sem_foto_nao_manda_a_lista_e_nao_mexe_nas_de_la(mercado, loja):
    """Lista vazia poderia apagar as fotos cadastradas direto no StarChats."""
    corpo = _enviado(mercado, loja, _simples())

    assert "image_urls" not in corpo


def test_foto_local_sem_endereco_publico_fica_de_fora_e_o_produto_vai(conta, loja):
    """Link que nao e http(s) faz o StarChats recusar o produto inteiro (422): sem
    endereco publico do hub a foto local fica de fora e o resto do produto vai."""
    cfg = configuracao(conta, enviar=ENVIA)
    cfg.url_webhook = ""
    cfg.save()
    mercado = StarChatsMarketplace(cfg)
    produto = _simples()
    _foto(produto, "/media/produtos/frente.jpg")
    _foto(produto, "https://cdn.test/lado.jpg", posicao=1)

    corpo = _enviado(mercado, loja, produto)

    assert corpo["image_urls"] == ["https://cdn.test/lado.jpg"]
