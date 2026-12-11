from django.urls import path

from apps.starchats_loja.views import webhook

urlpatterns = [
    # uuid: o id inteiro deixaria testar as lojas em sequencia (1, 2, 3...).
    path("webhook/<uuid:configuracao_uuid>/", webhook, name="starchats_webhook"),
]
