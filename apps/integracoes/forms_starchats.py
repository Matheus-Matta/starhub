"""Formulario da loja StarChats: catalogo, cupons e pedidos da conta no StarChats.

O endereco e o da conta, como aparece no navegador (https://app.starchats.com.br/app/
accounts/3/...): dele saem o servidor e o numero da conta. O token e o de um
administrador (Configuracoes do perfil); agente le o catalogo, mas nao grava.
O segredo que assina os webhooks vem do StarChats no cadastro deles: nao ha campo.
"""

from django import forms

from apps.integracoes.forms import SERVICOS, ConfiguracaoShopifyForm
from apps.starchats_loja.endereco import EnderecoInvalido, normalizar


class ConfiguracaoStarChatsLojaForm(ConfiguracaoShopifyForm):
    segredo_app = None
    segredo_avaliacoes = None

    token_acesso = forms.CharField(
        label="Token de acesso", required=False,
        widget=forms.PasswordInput(render_value=False, attrs={
            "placeholder": "Token de um administrador"}),
        help_text="StarChats > Configuracoes do perfil > Token de acesso, de um "
                  "administrador da conta.",
    )

    class Meta(ConfiguracaoShopifyForm.Meta):
        fields = ["dominio_loja", "url_webhook", "id_vendedor", "active", *SERVICOS]
        widgets = {
            "id_vendedor": ConfiguracaoShopifyForm.Meta.widgets["id_vendedor"],
            "dominio_loja": forms.URLInput(attrs={
                "placeholder": "https://app.starchats.com.br/app/accounts/1"}),
            "url_webhook": forms.URLInput(attrs={
                "placeholder": "https://seu-dominio.com/integracoes/starchats/webhook"}),
        }
        labels = {"active": "Integracao ativa", "dominio_loja": "Endereco da conta"}
        help_texts = {
            "dominio_loja": "Abra o StarChats e copie o endereco do navegador: ele traz o "
                            "numero da conta (.../app/accounts/1).",
            "enviar_servicos": "Cada servico do hub vira um servico do catalogo do StarChats, "
                               "com as regras dele. Vai junto ao exportar Produtos.",
            "receber_servicos": "Servico vendido no pedido entra como servico do item do "
                                "produto, com o valor somado nele. Desligado, entra como "
                                "item avulso.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.token_criptografado:
            self.fields["token_acesso"].help_text = (
                "Token ja configurado. Preencha somente para substitui-lo.")

    def clean_dominio_loja(self):
        try:
            return normalizar(self.cleaned_data["dominio_loja"])
        except EnderecoInvalido as erro:
            raise forms.ValidationError(str(erro)) from erro

    def clean(self):
        dados = forms.ModelForm.clean(self)
        if not self.instance.token_criptografado and not dados.get("token_acesso"):
            self.add_error("token_acesso", "Informe o token de acesso do StarChats.")
        return dados
