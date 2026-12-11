"""Menu lateral do admin: icone de cada model, secoes agrupadas, ordem e paginas extras.

Lido por apps/core/ui/menu.py. Separado do base.py so por tamanho (regra das 200 linhas).
"""

# Menu lateral do admin (apps/core/ui/menu.py). Cada app vira uma SECAO com
# separador; cada model e um item com o proprio icone (id do simbolo em
# static/starhub/img/icones.svg). Chave: "app_label.model_name".
STARHUB_MENU_ICONES = {
    "loja.produto": "package",
    "loja.categoria": "layout-list",
    "loja.cliente": "users-round",
    "loja.pedido": "clipboard-list",
    "loja.tag": "star",
    "loja.servico": "sliders-horizontal",
    "loja.categoriaservico": "layout-grid",
    "loja.cupom": "wallet",
    "loja.formapagamento": "wallet",
    "loja.avaliacao": "message-square-text",
    "logistica.tabelafrete": "truck",
    "loja.tipovariante": "layout-grid",
    "loja.varianteproduto": "archive",
    "core.account": "house",
    "core.user": "user",
    "core.accessprofile": "shield",
    "core.address": "folder",
    "integracoes.configuracaointegracao": "marca:shopify",
    "integracoes.execucaointegracao": "history",
    "notificacoes.configuracaoemail": "mail",
    "notificacoes.configuracaonotificacao": "bell",
    "starchats.configuracaostarchats": "marca:starchats",
    "starchats.modelomensagem": "message-square-text",
    "starchats.conjuntoenvio": "sliders-horizontal",
    "starchats.enviostarchats": "mail",
    "woo_api.chaveapi": "key-round",
    "woo_api.configuracaofdc": "plug",
}
# Models de um app que aparecem na secao de outro: {"app_origem": "app_destino"} move o
# app inteiro; {"app.model": "app_destino"} move so aquele model.
# As chaves da API Woo sao credencial de acesso da conta, entao ficam junto de
# contas, usuarios e perfis de acesso (app core).
STARHUB_MENU_AGRUPAR = {
    # Antes do "woo_api" inteiro: as regras rodam em ordem e o app ja teria saido.
    # O ERP da FDC Sistemas e uma integracao como a loja WooCommerce e a Suri.
    "woo_api.configuracaofdc": "integracoes",
    "woo_api": "core",
    # Tarefas rodam integracoes e importacoes de planilha: ficam no Nucleo; a secao
    # Integracoes fica so com a configuracao de cada plataforma.
    "integracoes.execucaointegracao": "core",
    # E-mail (SMTP) e Notificacoes sao configuracao da conta: Nucleo.
    "notificacoes": "core",
    # A conexao e especifica do StarChats; modelos, regras e envios continuam na
    # secao generica Mensagens para receber outros provedores de WhatsApp depois.
    "starchats.configuracaostarchats": "integracoes",
}
# Fluxo operacional primeiro; auditoria fica no final para nao disputar atencao.
STARHUB_MENU_ORDEM = ["loja", "logistica", "integracoes", "starchats", "core", "auditlog"]
# Relatorios especiais do dropdown "Relatorios" (apps/core/relatorios), antes dos
# genericos (um por ModelAdmin do tema). Classe com chave, titulo, permitido e gerar.
STARHUB_RELATORIOS = ["apps.loja.relatorios.UsoCupons"]
# Paginas custom (sem model) no menu: {"app_label": [("Titulo", "admin:nome_url")]}.
# Pagina do admin sem model proprio: {app: [(titulo, nome da url, icone opcional)]}.
STARHUB_MENU_PAGINAS = {
    "integracoes": [("WooCommerce", "admin:integracoes_configuracaointegracao_woocommerce",
                     "marca:woocommerce"),
                    ("Suri Shop", "admin:integracoes_configuracaointegracao_suri",
                     "marca:suri"),
                    ("StarChats Loja", "admin:integracoes_configuracaointegracao_starchats",
                     "marca:starchats")],
}
