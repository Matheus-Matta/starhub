"""O que muda de uma plataforma para outra na tela de configuracao (admin.py)."""

from apps.integracoes.forms import ConfiguracaoShopifyForm
from apps.integracoes.forms_starchats import ConfiguracaoStarChatsLojaForm
from apps.integracoes.forms_suri import ConfiguracaoSuriForm
from apps.integracoes.forms_woocommerce import ConfiguracaoWooCommerceForm
from apps.integracoes.models import ConfiguracaoIntegracao, ExecucaoIntegracao
from apps.shopify.tasks import (
    cadastrar_frete_shopify,
    cadastrar_webhooks_shopify,
    verificar_frete_shopify,
)
from apps.starchats_loja.tasks import cadastrar_webhooks_starchats
from apps.suri.tasks import cadastrar_webhooks_suri
from apps.woocommerce.tasks import cadastrar_webhooks_woocommerce

# Botoes de acao da tela da Shopify: acao do POST -> (tipo da tarefa, shared_task).
ACOES = {
    "webhooks": (ExecucaoIntegracao.Tipo.WEBHOOKS, cadastrar_webhooks_shopify),
    "frete": (ExecucaoIntegracao.Tipo.FRETE_CHECKOUT, cadastrar_frete_shopify),
    "verificar_frete": (ExecucaoIntegracao.Tipo.VERIFICAR_FRETE, verificar_frete_shopify),
}
Plataforma = ConfiguracaoIntegracao.Plataforma
CAMPOS_API = ("dominio_loja", "token_acesso", "segredo_app", "segredo_avaliacoes",
              "url_webhook", "nome_frete", "exibir_prazo_frete", "id_vendedor", "active")
CAMPOS_SERVICOS = ("enviar_servicos", "receber_servicos", "pedido_legado", "servicos_no_tema")
# Encaminhar pedidos a loja so o superusuario. A base do ID e da FDC Sistemas (woo_api).
CAMPOS_SUPERUSUARIO = ("encaminhar_pedidos",)
# O que muda de uma plataforma para outra na mesma tela de configuracao.
TELAS = {
    Plataforma.SHOPIFY: {"nome": "Shopify", "form": ConfiguracaoShopifyForm, "acoes": ACOES},
    Plataforma.WOOCOMMERCE: {
        "nome": "WooCommerce", "form": ConfiguracaoWooCommerceForm,
        "acoes": {"webhooks": (ExecucaoIntegracao.Tipo.WEBHOOKS,
                               cadastrar_webhooks_woocommerce)},
    },
    Plataforma.SURI: {
        "nome": "Suri Shop", "form": ConfiguracaoSuriForm,
        "acoes": {"webhooks": (ExecucaoIntegracao.Tipo.WEBHOOKS, cadastrar_webhooks_suri)},
    },
    Plataforma.STARCHATS: {
        "nome": "StarChats", "form": ConfiguracaoStarChatsLojaForm,
        "acoes": {"webhooks": (ExecucaoIntegracao.Tipo.WEBHOOKS,
                               cadastrar_webhooks_starchats)},
    },
}
