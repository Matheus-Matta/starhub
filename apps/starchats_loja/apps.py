from django.apps import AppConfig


class StarChatsLojaConfig(AppConfig):
    name = "apps.starchats_loja"
    verbose_name = "StarChats Loja"

    def ready(self):
        from apps.starchats_loja import frete_sinais, servicos_sinais
        from apps.starchats_loja.envio import marketplace  # noqa: F401 - se registra

        servicos_sinais.conectar()
        frete_sinais.conectar()
