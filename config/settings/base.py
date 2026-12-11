"""Configuracao comum a dev e prod. O que muda entre ambientes fica em dev.py/prod.py."""

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(nome, padrao=None):
    return os.environ.get(nome, padrao)


def env_lista(nome, padrao=""):
    return [item.strip() for item in env(nome, padrao).split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-inseguro-nao-use-em-producao")
DEBUG = False
ALLOWED_HOSTS = env_lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
CSRF_TRUSTED_ORIGINS = env_lista("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    # daphne primeiro: assim o runserver sobe o servidor ASGI (HTTP + WebSocket).
    "daphne",
    # Substitui django.contrib.admin: mesmo admin, com o site e o tema do StarHub.
    "apps.core.admin_app.StarHubAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "simple_history",
    # auditlog com o nome da secao em portugues (apps/core/auditoria.py).
    "apps.core.auditoria.AuditoriaConfig",
    "rest_framework",
    "rest_framework_simplejwt",
    "channels",
    # Barra de progresso das tarefas (ProgressRecorder + celery_progress.js); a rota
    # publica dela nao e usada: o admin serve o progresso com login (admin_tarefas.py).
    "celery_progress",
    "apps.core",
    "apps.loja",
    "apps.woo_api",
    "apps.integracoes",
    "apps.logistica",
    "apps.shopify",
    "apps.woocommerce",
    "apps.suri",
    "apps.starchats",
    "apps.starchats_loja",
    "apps.notificacoes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.shopify.avaliacoes_cors.AvaliacoesCorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.tenant.middleware.TenantMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "auditlog.middleware.AuditlogMiddleware",
    # Origem de cada log (admin, woo_api, integracoes): apps/core/origem.py.
    "apps.core.origem.OrigemMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

# O padrao do Django (DENY) impede ate o proprio site de mostrar o admin num
# iframe. O modal dos botoes "+"/lapis dos campos de relacao abre a pagina num
# iframe (static/starhub/js/modal-relacionado.js). SAMEORIGIN libera so o proprio
# site: outro dominio continua sem poder embutir o admin (protecao contra clickjacking).
X_FRAME_OPTIONS = "SAMEORIGIN"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # templates/ vem antes dos apps: e ele que sobrescreve os templates do admin.
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Sino do cabecalho: contador e ultimas notificacoes do usuario.
                "apps.notificacoes.contexto.notificacoes",
            ],
            # Tags do tema ({% icone %}, {% componente %}...) sem {% load %} em todo template.
            "builtins": ["apps.core.templatetags.starhub"],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "core.User"
AUTHENTICATION_BACKENDS = ["apps.core.tenant.auth_backend.AccessProfileBackend"]
LOGIN_URL = "admin:login"

AUDITLOG_INCLUDE_ALL_MODELS = True
AUDITLOG_STORE_JSON_CHANGES = True
# Sessao de login nao e dado da loja: o log so enchia a lista e guardava a chave da sessao.
# A tarefa e o proprio rastro (requisicao, resposta, falhas): logar ela copiava o corpo.
AUDITLOG_EXCLUDE_TRACKING_MODELS = (
    "sessions.session", "integracoes.execucaointegracao", "integracoes.tarefaregistro",
)

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    # Avaliacoes e catalogo publico limitam o IP de quem faz a leitura.
    "DEFAULT_THROTTLE_RATES": {
        "jwt_login": "20/min",
        "avaliacoes": "10/hour",
        "catalogo_publico": "120/min",
    },
}

# Endereco publico do hub (https://hub.suaempresa.com.br): o e-mail de notificacao leva o
# link do registro. Vazio, o e-mail vai sem link.
STARHUB_URL_PUBLICA = env("STARHUB_URL_PUBLICA", "")

# Corpo dos webhooks e das cotacoes de frete no log (apps/integracoes/log_corpo.py).
# Traz dado de cliente: ligue so enquanto investiga uma integracao em prod.
LOG_CORPO_INTEGRACOES = env("LOG_CORPO_INTEGRACOES", "0") == "1"

# Cada faixa de CEP da tabela de frete manda ~7 campos no POST do admin: com o padrao
# (1000) uma tabela com mais de ~140 faixas respondia 400 e nao salvava. 10000 cobre
# ~1400 faixas; acima disso, "Importar planilha" na lista de tabelas.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=int(env("JWT_ACESSO_DIAS", "7"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "UPDATE_LAST_LOGIN": True,
}

CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60
# Webhook perdido nao deixa pedido fora do hub: confere a janela recente de cada loja
# (apps/integracoes/conferencia.py). A subida do beat confere na hora (config/celery.py).
CELERY_BEAT_SCHEDULE = {
    "enviar-alteracoes-pendentes": {
        "task": "apps.integracoes.tasks.despachar_envios_pendentes",
        "schedule": timedelta(seconds=3),
    },
    "conferir-pedidos-das-lojas": {
        "task": "apps.integracoes.conferencia.conferir_pedidos_das_lojas",
        "schedule": timedelta(minutes=30),
    },
}

from .menu import *  # noqa: E402, F403 - menu lateral (config/settings/menu.py)
