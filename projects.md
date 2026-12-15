# StarHub: detalhes do projeto

Documento de referencia do projeto. `AGENTS.md` e `CLOUDE.md` apontam para ca.
Explica o que o sistema faz, como ele esta montado e onde mexer, com exemplos.

## 1. O que e

O StarHub e um **hub de integracao com marketplaces**. Ele guarda o catalogo
(produtos, categorias), os clientes e os pedidos num lugar so e conversa com:

- **o ERP**, por uma API **identica a do WooCommerce** (`apps/woo_api`). O ERP da
  empresa so sabe integrar com WooCommerce; entao o StarHub se passa por uma loja
  WooCommerce e o ERP funciona sem saber que do outro lado e outro sistema;
- **cada marketplace**, por um app Django proprio (um app por marketplace).

A interface e so o **admin do Django**, com um tema proprio (convertido do
template Metronic "store-inventory") e algumas paginas custom.

Exemplo do fluxo:

```text
ERP --(POST /wp-json/wc/v1/products)--> StarHub --(app do marketplace)--> Mercado Livre, Shopee...
ERP <--(GET /wp-json/wc/v1/orders)----- StarHub <--(pedido do marketplace)-- marketplaces
```

## 2. Stack

| Peca | Uso |
| --- | --- |
| Django 5.1 | admin, models, ORM |
| Django REST Framework + SimpleJWT | API Woo e login JWT |
| Channels + Daphne | servidor ASGI (HTTP + WebSocket) |
| Celery | tarefas em segundo plano (sincronizar com marketplaces) |
| Redis | fila do Celery, channel layer e cache em **prod** |
| PostgreSQL | banco em **prod** (SQLite em dev) |

## 3. Dev x prod

| | Dev (`config.settings.dev`) | Prod (`config.settings.prod`) |
| --- | --- | --- |
| Processos | **um terminal so**: `python manage.py runserver` | uvicorn, worker e beat em **containers separados** |
| Celery | roda a tarefa na hora, dentro do processo (`CELERY_TASK_ALWAYS_EAGER`) | worker lendo o Redis |
| Channels / cache | memoria | Redis |
| Banco | `db.sqlite3` | PostgreSQL (servico `postgres` do compose, ou de fora por `POSTGRES_HOST`) |
| Estaticos | runserver | WhiteNoise (no proprio app) |

Rodar em dev:

```powershell
python -m venv .venv                  # so na primeira vez
.\.venv\Scripts\Activate.ps1          # a cada terminal novo
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py criar_conta "Minha Loja"   # imprime o id da conta (tenant)
python manage.py createsuperuser           # pede esse id no campo "Account"
python manage.py runserver        # abre http://127.0.0.1:8000/admin/
```

Dados para testar (10+ por model, imagens `static/starhub/img/demos`): `python manage.py
gerar_demo` (conta do `ACCOUNT_ADMIN` do .env ou `--conta <slug>`). `--limpar` recria e
`--remover` apaga, mexendo so no que o demo criou (`apps/loja/demo/`). Recusa com
`DEBUG=False`.

Rodar em prod (Docker). A imagem sai do GitHub (`.github/workflows/docker.yml`): push
na `main` testa (ruff, pytest, checks) e publica `ghcr.io/matheus-matta/starhub:latest`
e `:sha-<commit>`; tag `v1.2.3` publica `:v1.2.3`. No servidor, com `docker-compose.yml`
e o `.env` (parte PRODUCAO do `.env.example`: banco, CORS, segredo, dominios):

```bash
docker login ghcr.io            # pacote privado: usuario do GitHub + token com read:packages
docker compose pull && docker compose up -d
docker compose logs -f web worker
docker compose run --rm web python manage.py criar_conta_inicial   # primeira vez
```

| Servico | O que roda |
| --- | --- |
| `web-blue`, `web-green` | os dois backends, iguais: ao subir, `criar_banco` (cria o `POSTGRES_DB` do `.env` se faltar) e `migrar` (migrate com trava no PostgreSQL, um por vez); se passar, `uvicorn config.asgi:application` (HTTP + WebSocket), `WEB_WORKERS` processos, portas `WEB_PORT_BLUE` (8001) e `WEB_PORT_GREEN` (8002) |
| `worker` | `celery -A config worker` (`CELERY_CONCURRENCY` tarefas); espera Redis saudavel e o container `web-blue` iniciar |
| `beat` | `celery -A config beat` (envios acumulados a cada 3s e conferencia de pedidos a cada 30 min e na subida); espera Redis saudavel e o container `web-blue` iniciar |
| `redis` | fila do Celery, cache e channel layer (volume `redis`) |
| `postgres` | PostgreSQL 16 (volume `postgres`); cria o usuario e o `POSTGRES_DB` na primeira subida |

- **Proxy na frente** (nginx, Caddy, Traefik) faz o TLS e repassa ao `web` com
  `X-Forwarded-Proto` e o `Upgrade` do WebSocket (`/ws/`). Sem proxy, so para teste:
  `DJANGO_SSL_REDIRECT=0`.
- **Keep-alive**: o uvicorn segura conexao parada por `WEB_KEEPALIVE` (130 s), mais que o
  proxy (nginx 60 s, Traefik 90 s, Caddy 120 s). Proxy com valor maior: suba o
  `WEB_KEEPALIVE` acima dele. Com o padrao do uvicorn (5 s) o proxy pode mandar a
  requisicao numa conexao que o uvicorn esta fechando: ela volta 502 sem chegar ao
  Django (nenhuma tarefa nem log no hub; so o log do proxy mostra). Falha avulsa de
  escrita do ERP sem tarefa: confira isso primeiro.
- **Estaticos**: WhiteNoise serve `/static/` (gerado no build da imagem). **Media**
  (`/media/`, volume `media` compartilhado por web e worker) e servida pelo app com
  `SERVIR_MEDIA=1`; com o nginx servindo a pasta, ponha `0`.
- **CORS geral**: `CORS_ALLOWED_ORIGINS` e `CORS_URLS_REGEX` para outras rotas;
  avaliacoes usam o dominio cadastrado na conta. **Banco**: `POSTGRES_*`,
  `POSTGRES_SSLMODE`.
- **Logs** saem no `docker compose logs` (`LOG_LEVEL`). Teto no compose (`x-logs`):
  2 arquivos de 8 MB por container, 80 MB no total (5 containers); o mais velho e
  apagado sozinho. Container novo: refaca a conta, o teto do servidor e 100 MB.
- **Blue/green:** o balanceador de fora (o do servidor ou da nuvem) reparte entre as
  portas dos dois backends, com checagem de saude (porta aberta) ou "tentar o outro em
  caso de erro": sem isso, a requisicao que cai num backend parado espera o timeout.
  Atualizar sem tirar do ar: `docker compose pull`, depois
  `docker compose up -d --no-deps web-blue`; confira nos logs que o Uvicorn iniciou,
  repita para `web-green` e por fim `worker beat`. Sessao e
  WebSocket nao precisam de "sticky": a sessao fica no banco e o channel layer no Redis.

## 4. Estrutura

```text
config/                 settings (base/dev/prod), urls, asgi, celery, routing (WebSocket)
apps/core/              tema do admin + nucleo multi-tenant: Account, User, AccessProfile,
                        BaseModel, Address, ExternalReference e tabelas legadas ocultas
apps/core/tenant/       conta ativa (ContextVar), TenantManager, middleware, validators
apps/integracoes/       configuracao comum das lojas + historico das tarefas de integracao
apps/shopify/           cliente, consultas, webhooks e tarefas Celery do Shopify
apps/woocommerce/       cliente REST v3, importacao, webhooks, envio e tarefas do WooCommerce
apps/starchats_loja/    StarChats Loja: catalogo, cupons, frete e pedidos (o apps/starchats e so mensagem)
apps/suri/              Suri Shop (by Totvs, venda pelo WhatsApp): catalogo, pedidos e envio
apps/starchats/         StarChats: mensagens de WhatsApp por templates oficiais e regras
apps/notificacoes/      SMTP de cada conta, configuracao de notificacoes e o sino do cabecalho
apps/loja/              dados do hub: Produto + VarianteProduto, Categoria, Tag, Cliente,
                        Pedido, ItemPedido, PagamentoPedido, EntregaPedido, Cupom
apps/woo_api/           API compativel com WooCommerce + login JWT + chaves ck_/cs_
templates/admin/        sobrescritas do admin (base, login, index, change_list, fieldset)
templates/components/   componentes reutilizaveis (card, forms, field, badge, sidebar...)
templates/layouts/      layouts fora do admin (auth.html: login e "voce saiu")
static/starhub/         CSS por assunto, JS da casca e sprite de icones
scripts/                check_tamanho_de_arquivo.py (regra das 200 linhas)
shopify_app/            app da Shopify (CLI/Node): desconto por forma de pagamento + bloco do tema
```

`example_templetes_react_to_convert_html/` e o template comprado, so para
consulta. Esta no `.gitignore` e **nao** vai para o repositorio (licenca).

## 5. Tema do admin

### 5.1 Como funciona

- `apps.core.admin_app.StarHubAdminConfig` troca o `admin.site` pelo
  `StarHubAdminSite`. Todo `@admin.register` cai nele sozinho.
- `templates/admin/base.html` substitui a casca do Django, mas **mantem todos os
  blocks** (`breadcrumbs`, `content`, `object-tools`, `sidebar`, `extrastyle`...).
  Qualquer tela nativa do admin continua funcionando.
- O CSS do tema carrega **depois** do `extrastyle`: o CSS de cada tela do Django
  entra ali e, no empate, quem carrega por ultimo ganha.
- As cores ficam em `static/starhub/css/tokens.css`, com seletor
  `:root[data-theme]`. Esse arquivo tambem aponta as variaveis do Django
  (`--body-bg`, `--primary`...) para as nossas. Assim listagem, formulario e
  widgets nativos mudam de cor junto, sem CSS por tela.
- Tema claro/escuro/automatico: o botao usa o `admin/js/theme.js` do proprio Django.

Cuidado: `{% block %}` dentro de `{% include %}` **nao** pode ser sobrescrito
pelos templates filhos. Por isso o header (com a trilha `breadcrumbs`) esta
escrito direto no `base.html`, e nao num componente. O teste
`test_trilha_do_change_list_aparece_no_header` pega esse erro.

### 5.2 Componentes

Dois jeitos de usar:

```django
{# 1. Sem conteudo livre: include normal #}
{% include "components/stat_card.html" with rotulo="Pedidos" valor=12 icone="shopping-cart" tom="primary" %}

{# 2. Com conteudo livre ("slot"): tag {% componente %} do apps/core #}
{% componente "card" titulo="Pedidos recentes" icone="clipboard-list" flush=True %}
  {% slot "acoes" %}<a class="btn btn-sm btn-outline" href="...">Ver todos</a>{% endslot %}
  <table class="table">...</table>
{% endcomponente %}
```

| Componente | Para que serve |
| --- | --- |
| `card` | caixa com titulo, acoes (`slot "acoes"`), corpo e rodape (`slot "rodape"`) |
| `alert` | aviso com icone (`tom`: info, success, warning, destructive) |
| `stat_card` | numero de destaque do painel (`eh_moeda=True` formata em reais) |
| `badge` | etiqueta colorida; use `tom=status\|tom_status` |
| `forms` | renderiza **qualquer** form do Django (erros, ocultos, campos) |
| `field` | um campo (rotulo, input, ajuda, erros) |
| `empty_state`, `page_header`, `messages`, `sidebar`, `header_busca`, `user_menu`, `theme_toggle` | pecas da casca |

Tags e filtros (ja carregados em todo template, sem `{% load %}`):
`{% icone "package" "icon-lg" %}`, `{% componente %}`, `{% slot %}`,
`{{ valor|moeda }}` (R$ 1.234,50), `{{ status|tom_status }}`, `{{ user|iniciais }}`.

Icone novo: copie o `<symbol>` do lucide para `static/starhub/img/icones.svg`.

### 5.3 Formularios e widgets

Todo ModelAdmin herda de `TemaModelAdmin` (inline: `TemaTabularInline`),
de `apps/core/admin_base.py`. Com isso, sem configurar campo a campo:

| Campo do Django | Vira |
| --- | --- |
| select comum (`ForeignKey`, `choices`) | botao com lista flutuante; busca a partir de 8 opcoes (`select.js`) |
| select multiplo (`ManyToMany`) | etiquetas com "x" + lista com busca e caixinhas (`multiselect.js`) |
| `DateField` / `DateTimeField` | calendario pt-BR (`dd/mm/aaaa`) + hora (`datas.js`) |
| par inicio/fim | seletor de periodo com dois meses: `periodos = [("promocao_inicio", "promocao_fim")]` |
| `BooleanField` | switch |
| `TextoHTMLField` | editor visual de texto rico, com opcao de editar o HTML |
| checkbox de lista | checkbox do template (azul com check) |

O `<select>`/`<input>` do Django continua no form, escondido e sincronizado:
validacao, "+" de adicionar relacionado e linhas novas de inline funcionam.
Para um campo NAO virar widget do tema: `attrs={"data-sem-tema": ""}`.
Autocomplete do admin (`autocomplete_fields`) segue o select2, so com o visual do tema.

Rotulo fica EM CIMA do campo (6px); campos na mesma tupla do `fieldsets` viram
colunas iguais. Em form comum use `components/forms.html` e os widgets de
`apps/core/widgets.py` (`DataTema`, `DataHoraTema`, `SwitchTema`):

```django
<form method="post">{% csrf_token %}
  {% include "components/forms.html" with form=form %}
  <button class="btn btn-primary">Salvar</button>
</form>
```

Criacao e edicao usam a mesma estrutura generica de
`templates/admin/change_form.html`: cabecalho com contexto e acoes, cards de
campos empilhados em uma coluna, inlines abaixo e rodape de salvamento fixo.
Todas as secoes com `collapse` iniciam abertas, mas ainda podem ser fechadas.
No celular tambem os campos pareados viram uma coluna. O ModelAdmin continua
definindo os grupos em `fieldsets`;
nao se cria um template diferente para cada model.

#### Botoes "+", lapis e olho dos campos de relacao

Abrem num modal com a pagina do Django num iframe, nao numa janela nova
(`static/starhub/js/modal-relacionado.js`). Ao salvar, o registro ja fica
selecionado no campo e o modal fecha; "Cancelar" dentro do modal so fecha.
Pecas que dependem disso: `X_FRAME_OPTIONS = "SAMEORIGIN"` (settings) e
`templates/admin/popup_response.html` (avisa o `window.parent`). Vale sozinho para
todo campo de relacao do admin, sem configurar nada.

#### Lista de filhos com modal (ex.: variantes do produto)

Em vez de um inline longo, a pagina mostra uma lista; linha e botoes com
`data-modal-url` abrem o form do filho num modal (`static/starhub/js/modal-lista.js`,
contrato em `apps/core/admin_lista_modal.py`). Exemplo real: `lista_variantes` em
`apps/loja/admin/variantes.py` + `templates/admin/loja/lista_variantes.html`.
Salvou no modal: a pagina recarrega (ou salva o pai, se ele foi editado).
No admin do filho, `pai_da_lista = "produto"` esconde nesse modal o campo do pai
e a secao "Conta" (a conta vem do pai).

Inline curto (poucas colunas) com a mesma cara de lista: `template =
"admin/edit_inline/lista.html"` no inline, com `relacao_so_adicionar` nos selects
(so o "+", sem lapis/olho). Exemplos: `OpcoesInline` e `ComponenteInline` (loja).

#### Grupos fixos e perfis iniciais

`apps/core/perfis_padrao.py` define os grupos fixos (Administrador, Gerente, Vendas,
Catalogo, Estoque, Financeiro, Atendimento, Somente leitura, Integracao API) e as
permissoes de cada um. A migration `core.0003` cria os grupos e os perfis das contas
que ja existiam; conta nova ganha os perfis (`is_system`) pelo sinal `post_save`; e
todo `migrate` reacerta as permissoes dos grupos (model novo entra sem migration).
Perfil do sistema nao e excluido nem troca de codigo/grupo no admin.

#### Botoes "Logs", "Tarefas" e "Historico" da edicao

Toda pagina de edicao (TemaMixin) mostra os tres para quem tem permissao. **Logs** e
**Tarefas** abrem a lista filtrada pelo registro E pelo que pertence a ele
(`?registro=<tipo>-<pk>`; `?registro=so:<tipo>-<pk>` e so ele): filhos com FK CASCADE
ate 2 niveis (variantes, midias, itens do pedido) e os vinculos `ExternalReference`.
Quem decide: `apps/core/registros.py`. A variante abre num modal sem botoes; e pelo
produto que se chega nos logs e tarefas dela.

- **Logs** (`apps/core/admin_logs.py`, tela em `log_detalhe.py`): quem fez (usuario,
  origem `admin`/`woo_api`/`shopify`/`importacao`/`sistema`, chave ou loja), a
  requisicao (metodo, caminho, IP), a tarefa, o "antes -> depois" com o rotulo do campo
  e o valor legivel (`log_valores.py`: FK pelo nome, Sim/Nao, data local) e o registro
  inteiro como ficou (`serialized_data`, ligado em `apps/core/auditoria.py`, sem campos
  de credencial). O id de correlacao junta o que uma requisicao (ou `tarefa-<id>`)
  alterou. Versao do historico, sessao e a propria tarefa nao viram log.
- **Tarefas**: `TarefaRegistro` liga a tarefa aos registros que ela tocou; nasce
  sozinha de cada log gravado com `tarefa_id` (`apps/integracoes/registros_tarefa.py`)
  e, no envio, do registro enviado. A tela da tarefa lista os "Registros afetados" e
  tem "Logs desta tarefa".
- **Historico** (`apps/core/admin_historico.py`, `historico.py`): as versoes do
  simple_history, inclusive de API, webhook e tarefa (autor e motivo
  `"woo_api - ERP (...a1b2) - tarefa #12"` vem de `origem.marcar_historico`), com o que
  mudou e **Reverter** (tela de confirmacao; grava pelo `save()`, entao log, historico
  e envio as lojas acontecem como numa edicao; registro excluido volta com o mesmo id).

Usuario comum so ve logs da conta dele (a conta vai no `additional_data` do log).
Integracao nova envolve o trabalho em
`with origem("shopify", via="Loja X", tarefa=execucao.pk):` (o `executar` comum ja faz).

**API Woo vira tarefa** (`apps/woo_api/registro_tarefa.py`): toda escrita abre uma
tarefa "Requisicao da API Woo" antes de processar (corpo com senha mascarada,
resposta, status); leitura so vira tarefa se falhar. 4xx/5xx = Falhou com o codigo do
Woo; item recusado no lote = Concluida com falhas. Requisicao sem credencial valida nao
tem conta e fica so no log do servidor. Webhook recusado (assinatura, JSON invalido)
do Shopify e do WooCommerce tambem vira tarefa Falhou (`apps/integracoes/recusas.py`).

#### Campos que so aparecem conforme outro

Declare no ModelAdmin (ou no inline, com campos da mesma linha) o atributo
`condicoes` (`apps/core/admin_condicoes.py`); o `static/starhub/js/condicoes.js`
mostra e esconde na hora:

```python
condicoes = {
    "#componentes-group": {"campo": "tipo", "em": ["bundle"]},        # inline inteiro
    "url_externa": {"campo": "tipo", "em": ["external"]},             # campo
    "inventory_quantity": {"campo": "manage_inventory", "marcado": True},
    "sale_starts_at": {"campo": "sale_price", "preenchido": True},
    "tags": [regra_a, regra_b],                                        # basta uma valer
}
```

- Esconder e so visual: o campo continua no POST. A obrigatoriedade de cada escolha
  (CNPJ quando o tipo e CNPJ, URL no produto externo, lista na elegibilidade do cupom)
  e validada no servidor, com erro no campo. Campo com erro nunca fica escondido.
- Nome errado numa regra faz o teste `test_toda_regra_aponta_para_campo_e_inline_que_existem` falhar.

#### Placeholder, mascara, validacao e colunas

Tudo automatico pelo `TemaMixin`, a partir de `apps/core/ui/entradas.py`:

| O que | Onde | Exemplo |
| --- | --- | --- |
| placeholder (exemplo do que digitar) | `PLACEHOLDERS` (`"campo"` ou `"Model.campo"`) | CEP `00000-000`, SKU `CAM-AZUL-M` |
| mascara ao digitar | `MASCARAS` + `static/starhub/js/mascaras.js` | cep, cpf, cnpj, cpf-cnpj, telefone, uf, pais, moeda, digitos |
| largura (colunas de 12) | `LARGURAS` ou `larguras = {...}` no ModelAdmin | `("postal_code", "address_1", "number")` = 3 + 7 + 2 |

- Campo comum ocupa 6 colunas (meia linha). No celular tudo vira uma coluna.
- A mascara so ajuda: o admin usa `novalidate`, entao quem valida e o servidor
  (`apps/core/validators.py`: CPF, CNPJ, telefone, GTIN, UF), com erro no campo.
  CPF/CNPJ chegam com pontos e sao gravados so com digitos (`CampoSoDigitos`).
- Endereco estrangeiro passa: CEP com letras e telefone com `+` nao sao mascarados,
  e CEP/UF so sao conferidos quando o pais e BR.
- Campo novo sem placeholder: o teste `test_todo_campo_de_digitar_tem_placeholder` falha.
- Conta e origem nao aparecem para o usuario comum; o superusuario as ve na secao
  "Conta" (`apps/core/admin_conta.py`).

#### Campos JSON (tags, imagens, metadados, listas, objetos)

JSON cru nao aparece para o usuario. Cada campo JSON ganha o tratamento do
seu tipo, declarado no ModelAdmin com `campos_json`
(`apps/core/json_widgets.py`; configuracoes da loja em `apps/loja/admin/campos.py`):

| Widget | Para que | Exemplo |
| --- | --- | --- |
| `TagsTema(sugestoes=...)` | etiquetas criadas na hora (Enter, virgula, Tab, colar "a, b") | (livre; `Produto.tags` agora e M2M de `Tag`) |
| `ImagensTema(multiplas=True, pasta=...)` | galeria: enviar (arrastar/clicar), colar URL, alt, reordenar, remover | `Categoria.imagem` (produto usa `MidiaProduto`) |
| `ChaveValorTema()` | linhas chave = valor | `metadados` |
| `ListaTema(colunas, com_id)` | tabela com colunas `texto`, `numero`, `dinheiro`, `switch`, `tags`, `escolha` (select de `opcoes`) e `valor` (`10`, `true`, `["a"]` viram numero/booleano/lista) | frete, taxas, cupons, atributos |
| `ObjetoTema(campos, extras)` | grade de campos fixos; `extras=True` guarda o que o ERP mandar a mais (numero e objeto continuam do tipo que eram). Sem `campos`: dicionario livre chave = valor | endereco, dimensoes, `SalesChannel.settings` |
| `TagsTema(simples=True)` | etiquetas gravadas como lista de textos `["read", "write"]` | `ChaveApi.scopes` |
| `RegrasTema()` (`apps/core/json_regras.py`) | uma linha por condicao (grupo, campo, operador, valor); grava `{"all": [...], "any": [...]}` do motor de regras | `PublicationPolicy.rules` |

Sem declarar nada, o `TemaMixin` usa o `widget_padrao`: `metadados` vira chave = valor e
todo JSON com `default=dict` vira dicionario livre. Lista com formato proprio precisa
ser declarada; o teste `test_nenhum_campo_json_do_admin_aparece_cru` falha se faltar.

```python
@admin.register(Produto)
class ProdutoAdmin(TemaModelAdmin):
    campos_json = {"tags": TagsTema(), "metadados": ChaveValorTema()}
```

- O valor enviado continua sendo o JSON (textarea escondido); o servidor
  revalida e normaliza por tipo (`apps/core/json_normalizar.py`): tag sem
  repetir e mantendo `id`, metadado sem chave descartado, dinheiro `"15,9"` ->
  `"15.90"` (texto, formato Woo), valor invalido volta como erro no campo.
- Imagem enviada: conferida pela assinatura do arquivo (PNG/JPG/GIF/WEBP, ate
  5 MB; um `.exe` renomeado para `.png` e recusado), gravada em
  `MEDIA_ROOT/<pasta>/` com nome aleatorio. A API Woo devolve a URL completa.
  Em producao o nginx precisa servir `/media/`. Limitacao: se OUTRO campo do
  mesmo formulario der erro, o arquivo ja gravado fica orfao no MEDIA.

### 5.4 Listagem, filtros e busca

- A listagem inteira e um data grid: toolbar, busca, acoes em massa, tabela e
  paginacao ficam no mesmo card (`templates/admin/change_list.html`). Em tela
  estreita a toolbar empilha e somente a tabela ganha rolagem horizontal.
- No desktop o card ocupa a altura disponivel da janela. Toolbar, acoes e
  paginacao ficam fixas; somente o corpo da tabela rola e o cabecalho das
  colunas continua visivel.
- A busca da listagem nao tem botao: envia sozinha 600 ms depois da ultima
  tecla e devolve o foco ao campo depois do recarregamento.
- **Exportar** ao lado de Filtros existe em toda lista do tema. Ele preserva busca,
  filtros e ordenacao, ignora somente a pagina e cria a tarefa **Exportar relatorio**.
  O worker reconstroi o mesmo `ChangeList` com o usuario e a conta que pediram,
  exporta todas as linhas filtradas pelas colunas de `list_display` e, ao concluir,
  mostra na tarefa os botoes **Baixar Excel** e **Baixar PDF**. Os arquivos ficam no
  storage em `relatorios/<conta>/<uuid da tarefa>/` e so saem por uma view autenticada.
  Dois ganchos opcionais no ModelAdmin (`apps/core/relatorios/modelos.py`):
  `colunas_exportacao` troca as colunas da lista por um dado por coluna, e
  `linhas_da_exportacao(obj)` abre um registro em varias linhas; metodo com
  `em_reais = True` sai como dinheiro. Produtos (`apps/loja/admin/produtos_exportar.py`):
  ID, Nome, Variacao, SKU, Codigo de barras, Codigo externo, Tipo, Preco, Preco
  promocional, Estoque, Situacao do estoque, Status, Ativo e Alterado em; o variavel
  sai com uma linha por variacao (cada uma com o seu SKU, preco e estoque).
- **Agrupar produtos simples** (botao dentro do produto simples,
  `apps/loja/admin/produtos_agrupar.py` + `apps/loja/services/agrupar.py`): o ERP so
  cadastra simples, entao a Camiseta P, M e G chega como tres produtos. Abra um deles e
  troque o tipo para Variavel: a secao Variantes mostra o botao. O dialog
  (`_dialog_agrupar.html`, `js/agrupar-produtos.js`) ja abre buscando pelo nome sem a
  ultima palavra; busque por nome ou SKU e marque os outros (os marcados ficam no topo).
  Na etapa Conferir vem sugerido o nome do pai (palavras iguais no comeco dos nomes) e o
  valor de cada um (o resto do nome); informe a opcao (Tamanho, Cor). Exige permissao de
  alterar e de excluir produto. O produto aberto vira o pai: fica Variavel e recebe as
  variantes dos outros **sem recriar**
  (mesmo id, SKU, preco, estoque e codigo de barras). Pedidos, fotos (presas a variante
  que veio do simples), avaliacoes, cupons, regras de servico, categorias e tags passam
  ao pai; os simples vazios sao excluidos. Nas lojas: o pai e atualizado com as
  variantes novas (no Shopify o produto simples ganha a opcao, ver 7.2) e os antigos
  saem onde `Enviar > Produtos > Excluir` esta ligado; desligado, a tela avisa para
  apagar la. Recusa (e nada muda): produto que nao e simples, valor vazio ou repetido,
  cliente que avaliou dois dos produtos.
- Produto aparece em uma celula rica com miniatura, nome e SKU. Pedido mostra
  avatar, nome e e-mail do cliente, alem da quantidade de itens. Sem imagem,
  os componentes usam icone ou iniciais como alternativa.
- Filtros ficam numa **gaveta** (drawer) pela direita, aberta pelo botao
  "Filtros" (com contador) ao lado do "Adicionar". Altura da tela inteira,
  so o miolo rola. Depois de clicar num filtro a gaveta volta aberta.
- Filtro de data: `list_filter = [("criado_em", FiltroPeriodo), ...]`
  (`apps/core/filtros.py`). Usa `__date__gte/__date__lte`: "ate 30/09" inclui o dia 30 inteiro.
  Toda lista do tema ja ganha o periodo da **data de criacao** sozinha (`TemaMixin.get_list_filter`,
  campo `auto_now_add` do model, primeiro da gaveta). Outro campo: `campo_criacao = "date_joined"`.
  Declarar `("created_at", FiltroPeriodo)` no `list_filter` so serve para mudar a posicao.
- Coluna **codigo externo** (`apps/loja/admin/codigo_externo.py`): o id do vinculo do
  marketplace de origem (`gid://shopify/Product/123` aparece `123`; pedido usa
  `external_number`); sem vinculo, `-`. Todo registro tem `uuid` (BaseModel), mas ele
  so aparece no detalhe, somente leitura; a chave primaria e o `id` da API Woo seguem
  inteiros. Onde usar qual: **uuid** no endereco dos webhooks, em que o id em sequencia
  deixaria testar 1, 2, 3 (avaliacoes do tema ficaram com o id, a pedido), e
  em identificador que vai para outro sistema e precisa ser estavel (handle
  `avaliacao-<uuid>` na Shopify). **id inteiro** na API Woo (contrato do ERP), no admin
  e nas tarefas internas.
- Busca do header (Ctrl+K): procura em todo ModelAdmin que tem `search_fields`
  (`apps/core/busca.py`). Model novo com `search_fields` entra sozinho.

### 5.5 Espacamento

Uma regra so (`static/starhub/css/layout.css`): pagina, `#content`,
`#content-main` e o form do admin sao colunas com `gap: var(--gap-pagina)`
(20px; 30px a partir de 1024px). Card, `.module`, aviso e cabecalho **nao tem
margem**. Nao ponha `margin-top`/`margin-bottom` em card: ajuste o gap.

### 5.6 Pagina custom no tema

Exemplo real: `ChaveApiAdmin.guia_view` (`apps/woo_api/admin.py`).

1. Acrescente a URL no `get_urls()` do ModelAdmin, com `self.admin_site.admin_view(...)`.
2. Monte o contexto com `**self.admin_site.each_context(request)` (menu, usuario, tema).
3. O template estende `admin/base_site.html` e preenche `breadcrumbs`, `content_title` e `content`.
4. Para aparecer no menu lateral: `STARHUB_MENU_PAGINAS` no `config/settings/base.py`.

Pagina fora do admin (ex.: login): estenda `layouts/auth.html`.

### 5.7 Relatorios (`apps/core/relatorios`)

Dropdown **Relatorios** no menu lateral, logo abaixo do Painel (o unico grupo que
abre e fecha; `static/starhub/css/menu-grupo.css`). Os subitens sao so texto, sem
icone; com o menu recolhido eles somem. Cada item abre `/admin/relatorios/<chave>/`
no padrao do Painel: seletor de periodo (o mesmo calendario do filtro da lista) e
botoes **Excel**/**PDF**, mini cards (`components/stat_card.html`), graficos e a
lista no padrao `list-card` da listagem do admin (nao card com tabela dentro),
com previa de 50 linhas.

- **Graficos:** Chart.js 4.5.1 servido pelo hub (`static/starhub/vendor/chart.umd.min.js`,
  licenca MIT, sem CDN). O servidor monta os dados (`apps/core/relatorios/graficos.py`:
  `indicador`, `grafico`, `eixo_do_tempo`) e o `js/relatorio-graficos.js` so desenha,
  com as cores dos tokens do tema (redesenha ao trocar claro/escuro). Dinheiro vai ao
  JS em texto ("200.00"). Eixo do tempo dia a dia ate 62 dias; acima, mes a mes.
- **Generico** (`painel_modelo.py`): registros no periodo, media por dia (com o pico),
  soma da primeira coluna em reais da lista (com grafico por dia), ativos e rosca do
  primeiro filtro de escolhas (status). Agrega sobre os mesmos registros da lista, mas
  sem as anotacoes do admin: a lista de pedidos junta os itens, e agrupar por cima
  dela contava e somava cada pedido uma vez por item.
- `gerar(..., painel=True)` so na tela: o Excel e o PDF nao calculam os graficos.

- **Um por model, sem configurar:** todo ModelAdmin do tema vira relatorio (chave
  `app.model`) com as **colunas da `list_display`** e o queryset do proprio admin
  (conta e superusuario valem igual a lista). Periodo pela data de criacao
  (`campo_criacao`, ver 5.4). Tela de configuracao unica por conta desliga com
  `relatorio = False` no ModelAdmin.
- **Valor da coluna:** HTML de badge/avatar vira texto, sem o que o tema marca com
  `aria-hidden` (iniciais, icones). Coluna-metodo com `ordering` num campo numerico
  ou de data (`total_fmt` -> `total`) exporta o valor do campo, entao o Excel soma;
  se a tela mostra "R$", a coluna sai em reais.
- **Relatorio especial:** classe com `chave`, `titulo`, `permitido(request)` e
  `gerar(request, de, ate, limite)` (`apps/core/relatorios/base.py`), listada em
  `STARHUB_RELATORIOS` (`config/settings/menu.py`). Hoje: **Uso de cupons**
  (`apps/loja/relatorios.py`), uma linha por cupom usado em pedido (data do pedido
  na loja, `placed_at`; sem ela, a criacao), mais o resumo por cupom (usos, desconto
  total, total dos pedidos). Rascunho e lixeira ficam fora; cancelado entra com o
  status. Exige ver pedidos e cupons.
- **Arquivos** (`exportar.py`, `pdf.py`): Excel com numero e data de verdade (aba
  "Resumo" quando ha resumo); PDF A4 deitado (reportlab, Python puro). Sao gerados
  na requisicao, com teto: 50.000 linhas no Excel e 5.000 no PDF; acima disso a tela
  pede periodo menor. Sem `de`/`ate` na URL abre no mes atual.
- **Quem ve:** so o relatorio do que a pessoa pode ver no admin; URL direta sem a
  permissao da 403.

## 6. API WooCommerce (`apps/woo_api`)

### 6.1 Autenticacao

| Jeito | Como o ERP usa | Quem pode |
| --- | --- | --- |
| Chave ck_/cs_ (padrao Woo) | Basic Auth `ck_...:cs_...` ou `?consumer_key=&consumer_secret=` | a permissao da chave: leitura, escrita ou as duas |
| JWT (plugin do WordPress) | `POST /wp-json/jwt-auth/v1/token` e depois `Authorization: Bearer <token>` | usuario com a permissao `woo_api.usar_api` (ou superusuario) |

A chave pertence a **conta** (nao a um usuario) e e criada no admin (Nucleo >
Chaves de API). Quem entra com ela so enxerga os dados daquela conta. Ela aparece
inteira **uma vez so**; o banco guarda apenas o hash SHA-256.

```bash
curl -X POST https://hub.exemplo.com/wp-json/jwt-auth/v1/token \
  -H "Content-Type: application/json" -d '{"username": "erp", "password": "..."}'
# {"token": "...", "user_email": "...", "user_nicename": "erp", "user_display_name": "ERP"}
```

O token vale `JWT_ACESSO_DIAS` dias (7, como no plugin). O login tem limite de
20 tentativas por minuto.

### 6.2 Rotas

Base: `/wp-json/wc/v1/`. Sem barra no final, como no WordPress (com barra tambem funciona).
A integracao tambem aceita produtos e categorias em `/wp-json/wc/v3/products`: consulta,
categorias podem ser criadas e alteradas, mas produtos existentes aceitam somente alteracao
de `regular_price`, `sale_price`, `stock_quantity` e `name`. Filtros/corpos aparecem no terminal.
O `name` (`apps/woo_api/recursos/produtos_nome.py`) vai para o que o SKU/id acha: produto
de uma variante so ou PUT pelo id do produto -> nome do produto; produto com mais de uma
variante -> titulo da variante do SKU, tirando do comeco o nome do produto ("SOFA X -
Veludo Azul" -> "Veludo Azul"; "SOFA X-" nao sobra nada e o titulo fica). Conta as
variantes, nao o tipo. Nome vazio nao apaga nada.
O SKU localiza o produto (`apps/woo_api/recursos/produtos_sku.py`): `POST products`
(o ERP manda `id` 0 quando nao sabe o id) com um `sku` que o hub tem atualiza preco e
estoque daquela variante e devolve 201 com o produto e o `id`. SKU que o hub nao tem
cria um produto **simples, inativo e em rascunho** so com nome, SKU, precos e estoque
(201 com o `id`); inativo nao vai a loja nenhuma ate o operador completar e ativar
(secao 7.2). Sem `sku`, continua 404 `rest_no_route`. No `PUT products/<id>` o `sku`
escolhe a variante so dentro do produto da URL; SKU de fora (ex.: o codigo do ERP) cai
na variante padrao, como antes. O lote (`batch`) continua recusando `create`.

**Variacao de produto variavel tem id proprio** (`apps/woo_api/recursos/produtos_variacao.py`),
como no Woo: `1000000000 + id da variante` (produto e variante tem sequencias separadas no
hub, o 7 pode ser os dois). A variante padrao segue com o id do produto. Assim:
`POST products {"id": "0", "sku": "<da variacao>"}` e `GET products?sku=<da variacao>` devolvem
a variacao (`type: "variation"`, `parent_id` do pai, sku/preco/estoque dela), e o
`PUT products/<id da variacao>` (v1, v3 e lote) altera so ela. Antes devolvia o id do pai e o
PUT seguinte gravava na variante padrao. `DELETE` com id de variacao da 400 (nao manda o
produto inteiro para a lixeira). ERP que ja guardou o id do pai para o SKU de uma variacao:
o `PUT` no pai com o `sku` dela ainda acha a variacao e responde com o id certo; sem o `sku`
no corpo, refaca o vinculo do SKU no ERP (consulta por `?sku=` ou `POST` com `id` 0).
**Id de simples agrupado num variavel** (botao "Agrupar produtos simples", secao 5.4):
o id do simples que foi excluido continua valendo em `GET`/`PUT products/<id>` (v1, v3 e
lote) e cai na variacao que veio dele (resposta com o id da variacao e o `parent_id`). O
desvio fica em `ExternalReference` (`platform="api"`, `entity_type="produto_agrupado"`,
`external_id` = id antigo, `object_id` = variante) e so e consultado quando o id nao
existe. Id que nunca existiu segue com 404.
Rotas de variacao do Woo na v3 (`apps/woo_api/views/variacoes_v3.py`):
`products/<pai>/variations` (GET lista; POST da 404), `products/<pai>/variations/<id>`
(GET/PUT/PATCH/POST; DELETE da 400) e `products/<pai>/variations/batch` (so `update`). O
`<id>` pode ser o id da API (`1000000000 + variante`), o id da variante ou o id do pai
(= variante padrao), sempre dentro do produto da URL; fora dele, 404
`woocommerce_rest_product_variation_invalid_id`. Como no produto da v3, so preco,
promocao, estoque e o `name` (titulo da variante) mudam. E o que o ERP chama depois de
receber o id da variacao.

| Recurso | Lista / cria | Le / altera / exclui | Lote |
| --- | --- | --- | --- |
| Produtos | `products` | `products/<id>` | `products/batch` |
| Categorias | `products/categories` | `products/categories/<id>` | `products/categories/batch` |
| Clientes | `customers` | `customers/<id>` | `customers/batch` |
| Pedidos | `orders` | `orders/<id>` | `orders/batch` |

- Alterar aceita `PUT`, `PATCH` e `POST`, e so mexe no campo enviado.
- Lista: `page`, `per_page` (1 a 100), `offset`, `search`, `include`, `exclude`,
  `after`, `before`, `modified_after`, `orderby`, `order`, alem dos filtros de cada
  recurso (`sku`, `status`, `category`, `email`, `customer`...). Totais nos
  cabecalhos `X-WP-Total` e `X-WP-TotalPages`.
- Excluir: produto e pedido vao para a lixeira sem `force=true`; cliente e
  categoria exigem `force=true` (501 sem ele, igual ao Woo). No lote, sempre `force`.
- Lote: ate 100 objetos; cada item roda na sua transacao, e o item com erro
  volta como `{"id": ..., "error": {...}}` sem desfazer os outros.
- Datas: `date_created` no horario da loja (America/Sao_Paulo) e `date_created_gmt` em UTC.
- Dinheiro sai como texto com 2 casas (`"19.90"`). Numero no JSON de entrada
  (`19.9`) e lido como Decimal, nunca como float.
- `billing`/`shipping` guardam campos extras (cpf, cnpj, number, neighborhood)
  do plugin Brazilian Market e os devolvem iguais. Na saida as chaves seguem o Woo
  com o plugin (`apps/woo_api/recursos/enderecos.py`): billing sempre com
  persontype (F/J), cpf, rg, cnpj, ie, birthdate, gender, cellphone; shipping so
  com phone, number e neighborhood. CPF vazio no endereco sai o do cliente.
- Telefone do pedido para a FDC (`/orders`): `phone` e `cellphone` de billing e
  shipping saem sem o `+55` do inicio (`"+55 21 99999-8888"` vira `"21 99999-8888"`).
  O hub guarda como veio; o envio a loja WooCommerce (`pedidos_legado.py`) e o
  `/customers` mantem o `+55`. Outro DDI (`+351...`) sai como esta.
- Texto do pedido para a FDC (`/orders`, v1 e v3) sai sem acento e sem cedilha
  (`apps/woo_api/recursos/sem_acento.py`): o ERP dela grava como vem e o acento
  chegava quebrado. Numeros nao mudam. O hub guarda com acento; o envio a loja
  WooCommerce (`pedidos_legado.py`) mantem o acento.
- Pedido do Shopify: o CPF/CNPJ do checkout vem de `Order.localizationExtensions`
  (purpose TAX, BR), que o webhook e a sincronizacao nao trazem.
  `apps/shopify/pedidos_documento.py` busca na API 2024-01 a cada pedido importado,
  grava no billing do pedido e, se o cadastro do cliente nao tem documento, nele.
  Pedidos antigos sem CPF: acao "Buscar CPF no Shopify (segundo plano)" na lista de
  pedidos cria a tarefa "Buscar CPF dos pedidos" (`pedidos_documento_lote.py`), que
  consulta de 20 em 20 no worker e so preenche o que esta vazio.
- Pedido do Shopify gravado errado no hub (ex.: sem itens, o ERP acusa "Total calculado
  R$ 0.00 difere do total do pedido"): acao "Reimportar do Shopify (segundo plano)" na
  lista de pedidos, tarefa "Reimportar pedidos do Shopify" (`apps/shopify/
  pedidos_reimportar.py`, mesmos campos da sincronizacao, 3 por consulta). So leitura na
  loja; status, itens e totais voltam a ser os do Shopify, entao confira o status de
  pedido que o operador mudou a mao (cancelado no hub e pago na loja volta a pago).
- Pedido desativado no hub (secao 8) sai da lista do ERP (nao e importado de novo). Pelo
  id, GET, PUT, lote e DELETE respondem 200 com o pedido como esta e nao gravam nada: o
  ERP que ja o conhecia (ex.: mandando o cancelamento) nao fica registrando erro.
- Servicos do pedido (montagem, impermeabilizacao...) ficam em
  `starhub.servicos` do pedido. No GET de `orders` cada servico sai no
  `line_items[].meta_data` do seu item como `{"key": "starhub", ...}`. O formato
  EPOFW (`epofw_field_<n>`) **nao sai** no GET: o ERP soma o `epofw_price` no item, e
  o item ja traz o servico somado (switch abaixo), entao o total dobrava o servico.
  Na volta (PUT) os dois formatos sao aceitos; vindo os dois, vale o `starhub`.
- **Servico fora do item, formato fixo da FDC Sistemas** (`pedidos_saida.pedido_para_woo`,
  sem switch): o servico que o hub somou no item (`"somado": true`: linha propria no
  Shopify/Suri, opcao com preco nas propriedades do item no Shopify e servico posto na
  tela) sai do `subtotal`, `total` e `price` do item no GET; o `total` do pedido continua
  cheio e a FDC soma o `preco` do `starhub`. Pedido 2379: item 2199.99 + servico 499.99
  + frete 39.90 = total 2739.88. O PUT soma de volta no `subtotal`/`total` recebido,
  mantendo a marca `somado` (`pedidos_meta._manter_somado`), entao reenviar o que o GET
  deu nao baixa o total. Servico so informado (sem `somado`, ex.: automatico) nao muda o
  item. O envio a loja WooCommerce (`pedidos_legado.py`) pede `servico_no_item=True`.
  Pedido do Shopify importado antes da 1.3.41 tem o servico das propriedades sem
  `somado`: reimporte-o (acao "Reimportar do Shopify") para o item sair sem o servico.
- Cada servico sai com `id`, `nome`, `sku`, `preco` e `opcao`. `id` e `sku` sao do
  **cadastro de Servicos** (`Servico`, Loja > Servicos), nao de Produto (produto
  vai para a loja como item a venda). Servico sem cadastro nasce na hora
  (`apps/loja/services/servicos.vincular`, SKU `SERV-<NOME>`) na importacao do
  Shopify e no PUT. Propriedade do item do Shopify no formato do app Easify
  (`{"name": "_IMPER ATÉ 2,5M_2432", "value": "IMPERMEABILIZAÇÃO [ +R$ 499,99 ]"}`,
  `apps/shopify/pedidos_servicos.py`) traz o SKU depois do ultimo `_`: o servico e
  achado pelo SKU (`servicos._pelo_sku`) e, sem cadastro, nasce com esse SKU, o nome
  e o preco do pedido; nome ja usado por outro SKU ganha o sufixo ` (2432)`. O
  servico guardado leva `servico_id`, e o antigo sem ele e
  achado pelo nome (a migration `loja.0019` cadastrou os dos pedidos existentes).
- **Preco e regras do servico** (`Servico.preco`, `RegraServico`, Loja > Servicos): o
  preco padrao veio do ultimo preco pago em pedido (migration `loja.0021`; nunca
  vendido fica em zero). Na pagina do servico, a secao "Regras" e uma lista com
  modal (mesmo mecanismo das variantes, classe `secao-lista`): uma regra por linha,
  com `ordem` editavel. A regra e de um **tipo so** (`RegraServico.tipo`): **por
  categoria** (as categorias E, opcional, a faixa de preco pelo preco normal da
  variante padrao) ou **por produto** (so os produtos escolhidos). No modal as
  categorias e os produtos entram um por linha, com "Adicionar" (inline da tabela
  M2M, igual as opcoes da variante, `apps/loja/admin/servico_regra.py`); as linhas
  do outro tipo saem ao salvar. Regra sem categoria (ou sem produto) e recusada.
  Regra antiga que misturava os dois virou duas (migration `loja.0023`). Para cada produto vale a primeira
  regra ativa pela ordem: o preco dela, ou o padrao do servico
  (`apps/loja/services/servicos_regras.servicos_do_produto`). A pagina do produto
  mostra, so para consulta, os servicos que valem para ele (secao "Servicos"). A API
  Woo continua mandando o preco **pago** no pedido, nao o da regra.
- **Servico automatico e ignorado nas integracoes** (`Servico.inclusao`,
  `Servico.fora_das_integracoes`, `apps/loja/services/servicos_automaticos.py`).
  *Incluir no pedido*: "So quando o cliente escolhe" (padrao), "Sempre, nos produtos
  das regras" ou "Sempre, em todo item do pedido". Com "Sempre", o pedido que chega da
  Shopify, do Suri ou da loja WooCommerce ganha o servico em cada item que ainda nao o
  tem, com `"automatico": true` e o preco da regra que pega o produto (ou o padrao)
  vezes a quantidade. O valor **nao soma no item**: o cliente nao pagou o servico na
  loja e o total do pedido continua o dela (por isso sem `"somado"`, e o pedido legado
  nao desconta nada). A parte automatica e refeita a cada importacao (reimportar nao
  duplica; item que saiu perde o servico). *Ignorar nas integracoes* (multi-select,
  lista de plataformas no JSON): na FDC o servico nao sai no `starhub` do item e, se
  estava somado, permanece no valor do item; PUT da API tambem nao o localiza por ID,
  SKU ou nome. No Suri nao vira variacao (o reenvio a remove); na Shopify some do
  bloco do tema e o produto escondido dele vai como rascunho. O WooCommerce nao esta
  na lista: a loja Woo nao recebe servico como produto. Exemplo: montagem gratis "em
  todo item" pode ser ignorada na FDC, no Suri e na Shopify sem apagar o vinculo que
  veio no webhook.
- **Servicos na tela do pedido** (card "Servicos do pedido", `apps/loja/admin/pedidos_servicos.py`
  + `apps/loja/services/servicos_pedido.py`): uma linha por servico (item, servico do
  cadastro, opcao, preco) para adicionar, trocar ou remover. Servico novo ou alterado
  na tela soma no item (marca `somado`, igual ao que veio da loja): Sofa 1500 + Montagem
  80 = item 1580; remover tira os 80; mudar o preco aplica a diferenca. Servico so
  informado pela loja (sem `somado`) muda sem mexer no total. Grava com lock no pedido e
  nos itens; se os servicos mudaram depois que a tela abriu (webhook, outra aba), recusa
  e pede para recarregar. Servico automatico removido volta na proxima importacao
  enquanto a regra do servico o incluir. Item novo precisa ser salvo antes de ganhar
  servico. **O vinculo com o item e obrigatorio**: linha nova comeca em "Escolha o
  item", e servico cujo item saiu do pedido aparece vazio; o pedido so salva depois de
  escolher o item (ou remover o servico). Item excluido na tela com servico ligado gera
  aviso para religar.
- **Preco do item na tela do pedido** (`apps/loja/admin/pedidos_inlines.py`): item ja
  gravado nao muda subtotal nem total (e o que o cliente pagou). Mudar a quantidade
  recalcula pelo preco pago por unidade, nao pelo de hoje (1 x 59,90 -> 3 = 179,70); o
  servico somado no item fica fora da conta (Sofa 1580 com Montagem 80 -> 2 = 3080).
  Item novo vem com o
  preco em branco ("Automatico") e o hub calcula pelo preco da variante. SKU e nome
  vem da variante.
- **Planilha de servicos** (Loja > Servicos, `apps/loja/services/servicos_planilha.py`):
  **Exportar planilha** baixa um .xlsx com uma linha por regra (o servico se repete;
  servico sem regra sai com as colunas da regra vazias). **Importar planilha** le o
  mesmo formato numa tarefa: servico pelo `sku`, regra pela `regra_ordem` dentro dele,
  entao exportar, editar e importar de volta atualiza sem duplicar. Sem `sku`, o
  servico e achado pelo nome. Categorias por nome; produtos por SKU, handle ou titulo
  (titulo repetido e recusado), separados por `|`.
  A exportacao tem a aba **Produtos** (so consulta): cada produto que o servico
  pega, com SKU, preco e categorias do produto, a regra que vale (a primeira ativa
  pela ordem) e o preco do servico para ele (`servicos_planilha_produtos.py`).
- **Update de pedido** (PUT/PATCH/lote, v1 e v3) aceita o servico como o GET mostra:
  reconhece pelo `id`, depois `sku`, depois `nome` (`loja.services.servicos.do_erp`,
  antes de salvar o item); id/SKU inexistente e 400 `rest_invalid_param`. Sem `preco`,
  vale o da regra para o produto do item, ou o padrao do servico.
- `starhub` do pedido na saida (`recursos/pedidos_starhub.py`): `entrega.agendamento`
  sempre `dd-mm-aaaa` (texto que nao e data sai como veio) e `idVendedor` inteiro, o
  `ConfiguracaoIntegracao.id_vendedor` da plataforma de origem do pedido
  (`pedido.origin`); sem numero, o campo nao sai. No PUT o `idVendedor` e ignorado.
- O JSON completo explicado para o ERP fica em `docs/pedido-json-erp.md`, conferido
  por `apps/woo_api/tests/test_doc_pedido_json.py` (rode com `ATUALIZAR_EXEMPLOS=1`
  para regravar depois de mudar a saida).

### 6.3 Erros

Mesmo formato e mesmos codigos do Woo, porque o ERP decide pelo `code`:

```json
{"code": "product_invalid_sku", "message": "SKU invalido ou repetido.", "data": {"status": 400, "resource_id": 12}}
```

Codigos usados: `rest_invalid_param`, `rest_missing_callback_param`,
`woocommerce_rest_<recurso>_invalid_id` (404), `product_invalid_sku`,
`registration-error-email-exists`, `term_exists`,
`woocommerce_rest_invalid_product_id`, `woocommerce_rest_invalid_customer_id`,
`woocommerce_rest_trash_not_supported` (501), `woocommerce_rest_already_trashed` (410),
`woocommerce_rest_authentication_error` (401), `jwt_auth_invalid_token` (403),
`[jwt_auth] incorrect_password` (403),
`woocommerce_rest_request_entity_too_large` (413),
`woocommerce_rest_product_exists` (400: POST de criacao em `wc/v1/products`, ou
`create` do lote, com `id` preenchido no corpo; o Woo recusa e o hub tambem, em vez
de criar um produto duplicado).

Rota que o hub nao tem (`/wp-json/wc/v2/...`, `/wc-api/...` da Legacy REST API, caminho
com erro de digitacao) responde 404 `rest_no_route` em JSON, como o WordPress, e vira
tarefa "Falhou" com metodo, URL e corpo (`RotaInexistenteView`, ultima rota de
`apps/woo_api/urls.py`). Antes voltava o 404 em HTML do Django sem deixar rastro.
Sem credencial valida nao ha conta: fica so o log do servidor.

**Excecao deliberada a regra "409 para conflito":** SKU, e-mail e categoria
repetidos voltam **400**, como no WooCommerce. O ERP foi feito para o Woo e
espera 400 com esses codigos. A regra do 409 continua valendo para o resto do projeto.

### 6.4 Modo "encaminhar pedidos a loja WooCommerce"

Opcao em Integracoes > WooCommerce, no topo da tela, que so o superusuario ve e muda
(`ConfiguracaoIntegracao.encaminhar_pedidos`, padrao desligado). Desligada, nada muda.
Ligada, as rotas de pedido (`wc/v1/orders...` e `wc/v3/orders...`, lista, detalhe e
lote) autenticam o ERP como sempre e depois repassam a requisicao inteira para a loja
Woo: mesma rota depois de `/wp-json/`, mesma query (sem a credencial do ERP), mesmo
corpo, autenticada com a chave `ck_/cs_` da configuracao. A resposta da loja volta ao
ERP como veio: status, JSON, `X-WP-Total`, `X-WP-TotalPages` e `Link` (reescrito para o
endereco do hub). Erro da loja volta igual; loja sem resposta = 502
`starhub_loja_indisponivel`. Cada encaminhamento vira uma tarefa "Encaminhar pedido a
loja" com a requisicao e a resposta. Codigo: `apps/woo_api/views/encaminhar.py` (gancho
no `initial` das views de pedido) e `apps/woocommerce/encaminhar.py` (o repasse HTTP).
Produtos, clientes e categorias nao sao encaminhados.

**Base do id do pedido** (`ConfiguracaoFdc.base_id_pedido`, tela Integracoes > FDC
Sistemas, uma por conta, criada ao abrir; o usuario da conta com permissao de alterar
"FDC Sistemas" muda, padrao 0; a migracao `woo_api.0009` copiou a base que estava na
configuracao WooCommerce): nas rotas de pedido da API do hub (v1 e v3), id da API = id do hub
+ base. Com 13000, o pedido 1 sai como `id: 13001` e `number: "13001"`, e o ERP o chama por
`/orders/13001`, no lote e em `include`/`exclude`. Id ate a base da 404: e pedido antigo do
ERP. Serve ao ERP legado, que importa em sequencia pelo id. Mudar a base renumera todos os
pedidos para o ERP. Desligar a integracao nao muda a base. Com o encaminhamento ligado, quem
responde e a loja e a base nao entra. Codigo: `apps/woo_api/recursos/pedidos_id.py`.

### 6.4.1 Pedidos das outras lojas criados no WooCommerce (formato legado)

Switch em Integracoes > WooCommerce > Servicos (`ConfiguracaoIntegracao.pedido_legado`,
padrao desligado). Ligado, cada pedido novo que chega de outra loja (Shopify, Suri) e
criado na loja Woo (`POST orders`) como `docs/exemplos/pedido-completo.json`: item com o
produto e a variacao da loja (vinculo); o valor do servico que o hub somou no item
(`"somado"`) sai do preco do produto e vai como linha de taxa (`fee_lines`, "Montagem
(Sofa)" 80.00), entao o total do pedido tem o servico uma vez so (o Woo soma itens +
taxas). Servico so informado pela loja (sem `"somado"`) nao vira taxa. O servico continua
no meta do item (`starhub.servicos`) so para consulta; EPOFW nao sai (o ERP somaria o
`epofw_price` em cima da taxa). Meta `starhub` do pedido com origem, `entrega.agendamento` (dd-mm-aaaa), cupons e
`idVendedor`; frete e taxas como linhas; sem `coupon_lines` (o Woo aplicaria o cupom de
novo). O switch vale no lugar de Enviar > Pedidos > Criar da matriz (o distribuidor
pergunta ao marketplace, `distribuidor._habilitado`). O pedido leva o meta
`starhub_pedido` (uuid do hub): o webhook/sincronizacao do Woo o ignora, entao o eco nao
duplica nem muda o pedido do hub. Atualizar segue so status e endereco. Codigo:
`apps/woocommerce/envio/pedidos_legado.py`.

### 6.5 O que ainda nao existe

- variacoes de produto (`products/<id>/variations`): `variations` sai sempre `[]`;
- reembolsos, notas de pedido, webhooks, tags e atributos como rotas proprias,
  `system_status` e `reports`;
- cupom e so registrado em `coupon_lines`: o desconto precisa vir no `total` de cada item;
- criar pedido pela API **nao baixa estoque** nem soma `total_sales`;
- autenticacao OAuth 1.0a (Woo sobre HTTP): use HTTPS com Basic ou JWT.

## 7. Integracoes com marketplaces

### 7.1 Configuracao da loja

`apps/integracoes` guarda a parte comum a qualquer marketplace. Existe uma
`ConfiguracaoIntegracao` por conta e plataforma (Shopify, WooCommerce, Suri Shop, StarChats Loja). Cada uma tem
uma entrada na secao Integracoes da barra lateral, com o logo da plataforma, que abre
uma pagina unica (a mesma tela, `templates/admin/integracoes/configuracao.html`; o que
muda por plataforma fica em `TELAS`, `apps/integracoes/admin.py`).

A pagina tem dominio permanente da loja, token de acesso, segredo do app
e URL publica dos webhooks. Nome (`Shopify`) e versao da API sao internos e fixos;
o URL de webhook inicia com protocolo e dominio da pagina aberta. Token e segredo
ficam criptografados e nunca voltam preenchidos para o navegador. A matriz de
permissoes separa **Receber** e **Enviar**, por recurso e operacao amigavel: Buscar,
Criar, Atualizar e Excluir.

Os botoes da pagina fazem o seguinte:

- **Sincronizar loja:** enfileira uma tarefa Celery, consulta somente os recursos
  com `Receber > Buscar` habilitado e cadastra localmente. Produtos vem 10 por pagina
  ate a ultima (custo 923 de 1000); produto com mais de 10 variantes, colecoes ou fotos
  e completado por uma busca por id (`apps/shopify/produtos_busca.py`). Nesta
  importacao o produto que ja existe no hub e **sobrescrito** pelo da loja (nome,
  textos, SEO, status, slug, tags, categorias, variantes); webhook, produto faltante
  de pedido e eco de exportacao mantem o do hub. Item que da erro nao derruba a
  sincronizacao: vai para a lista de falhas e os outros seguem (erro de credencial ou
  rede com a loja continua derrubando);
- **Cadastrar webhooks:** usa a Admin GraphQL API para registrar somente os eventos
  `Receber > Criar/Atualizar/Excluir` habilitados. Antes, remove as assinaturas que
  ja usam os mesmos endpoints para que o recadastro seja seguro;
- **Ver tarefas:** abre `ExecucaoIntegracao`, com estado, progresso, etapa e mensagem.
  Tarefa que terminou com 1+ item com erro ou aviso fica **Concluida com falhas**
  (`completed_errors`); a tela mostra a tabela "Falhas por item" (recurso, item no hub,
  id no marketplace, motivo), vinda do campo `falhas` (`apps/integracoes/falhas.py`).
  Tudo falhou ou erro geral continua **Falhou**.

Pedido de marketplace: `number` e sempre do hub (`SH-...`); o numero da loja (ex.
`1001` do Shopify) fica em `external_number`. A migracao `loja.0014` moveu os pedidos
importados antes dessa regra.

O receptor fica em
`/integracoes/shopify/webhook/<uuid da configuracao>/<recurso>/`. O endereco antigo,
com o id inteiro no lugar do uuid, continua aceito para os webhooks cadastrados antes
da troca; "Cadastrar webhooks" remove os antigos e cadastra com o uuid. Ele valida o HMAC com
o segredo do app e devolve `202` depois de enfileirar o processamento. Assim a
requisicao do Shopify nao espera a gravacao do catalogo. A matriz **Enviar** e
usada pelo envio do hub para os marketplaces (secao 7.2).
Se chegar `update` antes do `create`, o item ausente e criado e vinculado somente
quando `Receber > Criar` estiver habilitado para aquele recurso. **Pedido e excecao**
nas tres lojas (Shopify, WooCommerce, Suri): `update` de pedido que o hub nao conhece
sempre cria, com a integracao ativa e `Receber > Pedidos > Atualizar` ligado, porque a
loja ja vendeu e o `create` perdido deixava o pedido fora do hub e do ERP.

**Conferencia de pedidos pelo beat** (`apps/integracoes/conferencia.py`): a cada 30 min
(`CELERY_BEAT_SCHEDULE`) e logo que o beat sobe (`beat_init` em `config/celery.py`),
cada loja ativa com `Receber > Pedidos > Buscar` ganha uma "Sincronizar loja" so de
pedidos (aparece em Tarefas, uma por vez por loja; se ja houver uma rodando, a loja e
pulada). Ela busca os pedidos **criados ou alterados** na janela e passa pelo mesmo
importador da sincronizacao (casa pelo id externo e pelo SKU, cria o que falta,
atualiza o resto; pedido desativado no hub nao muda). Janela: inicio = onde a ultima
conferencia concluida parou - 5 min (na primeira: ultimo pedido recebido daquela loja
- 5 min; sem nenhum, o ultimo dia); fim = agora + 5 min. Conferencia que falhou nao
avanca a janela, e o sistema que ficou fora recupera tudo na primeira rodada. Filtro por
loja: Shopify `updated_at` na query GraphQL; WooCommerce `modified_after/before` com
`dates_are_gmt` (WooCommerce 5.8 ou mais novo; versao antiga ignora o filtro e devolve
todos); Suri nao filtra por alteracao, entao busca os 30 dias padrao e confere aqui a
data de criacao, recebimento, finalizacao ou cancelamento. Em dev (`runserver`) nao ha
beat: a conferencia so roda em prod ou chamando
`conferir_pedidos_das_lojas()` no shell.
Produtos novos sao adaptados ao catalogo canonico com todas as variantes, opcoes,
SKU, preco, promocao, estoque e codigo de barras. Imagens de `create` e `update`
sao validadas, baixadas do CDN Shopify para `/media/produtos/` e vinculadas as
variantes; o ID externo evita baixar novamente em webhooks repetidos.
**Qual produto do hub e o da loja (Shopify e WooCommerce): SKU primeiro.** Webhook,
sincronizacao e item de pedido procuram 1) o SKU de alguma variante recebida, 2) o vinculo
do id da loja, 3) so entao criam (`apps/shopify/produtos_localizar.py`,
`apps/woocommerce/importar_produtos.py`). Achado pelo SKU, o vinculo passa a apontar para
ele, menos quando esse produto ja esta ligado a OUTRO produto da loja (SKU repetido
na loja: vale o id e o SKU vira aviso). Item de pedido do Shopify continua com o vinculo
antes do SKU (decisao anterior: SKU trocado na loja nao liga o item a outro produto).
Dentro do produto a variante segue a mesma ordem; variante que a loja criou depois
entra no produto (antes o update a ignorava). Produto do hub sem vinculo com a loja agora
recebe o update mesmo com Receber > Criar desligado. WooCommerce: o webhook de uma
variacao (`type: "variation"`) altera so ela; antes o preco e o estoque dela iam para a
variante padrao do pai. Variacao nova que o hub nao conhece: o pai e buscado na loja e
importado com ela.
Cupons sao identificados pelo **nome** na conta (indice unico `cupom_nome_conta_unico`);
o `code` nasce aleatorio, aparece no admin e pode ser trocado pelo codigo que o cliente
digitara no checkout. Codigo de pedido que o hub ainda nao conhece e consultado no
Shopify (`codeDiscountNodeByCode`) e o cupom
nasce completo (tipo, valor, datas, limites, minimo, clientes, produtos/colecoes,
combinacao) em `apps/shopify/cupons.py` + `cupons_mapa.py`; o que o Cupom nao tem vai
para `metadata["shopify"]`. O codigo usado fica numa `ExternalReference`
`cupons_codigos`, entao o proximo pedido com ele nao consulta o Shopify de novo.
Com `Enviar > Cupons > Criar` ligado, `discountCodeBasicCreate` e
`discountCodeFreeShippingCreate` publicam no checkout os cupons criados no hub. O
input leva codigo, valor, datas, limites, requisito minimo, clientes e itens ligados;
atualizacao nunca troca o codigo de uma campanha ja publicada. Regras que o desconto
nativo da Shopify nao representa com fidelidade (primeira compra, exclusoes, limite
maior que um por cliente e desconto de produto mais frete no mesmo codigo) falham com
uma explicacao, em vez de publicar um cupom diferente do cadastrado.
O card **Cupons no checkout**, em Integracoes > Shopify, tem o botao **Guia dos
cupons** (`admin_cupons_guia.py`): explica a criacao do app, os escopos
`read_discounts`/`write_discounts`, a matriz, a primeira sincronizacao, o teste no
checkout e quais regras exigem Shopify Function.
O motor canonico (`apps/loja/services/cupons.py`) tambem permite combinar subtotal e
quantidade minimos, definir maximos de subtotal/quantidade, faixa de produtos distintos,
faixa de preco dos itens e agenda por dias/horario (inclusive atravessando meia-noite).
O WooCommerce recebe `minimum_amount` e `maximum_amount`; regras sem equivalente no
desconto nativo do WooCommerce sao recusadas com a lista exata, pois ignora-las ampliaria a
campanha. Para essas regras avancadas no checkout Shopify sera necessaria uma Shopify
Function personalizada.
Em desenvolvimento (`DEBUG=True`), o terminal registra os cabecalhos de contexto e
o JSON recebido, sem registrar o HMAC ou qualquer credencial; em producao, nao.

As tabelas antigas de politica/estado/canal nao aparecem mais no admin. Elas foram
mantidas no banco nesta transicao para nao apagar dados existentes sem uma migracao
de conversao explicita.

### 7.2 Envio do hub para os marketplaces

Um unico ponto leva as alteracoes do hub aos marketplaces: os signals de
`apps/integracoes/sinais.py` (pre_save, post_save, post_delete e o M2M de
categorias/tags do produto) chamam o `Distribuidor`
(`apps/integracoes/envio/distribuidor.py`). O fluxo de um save:

1. **Recurso:** Produto -> `produtos`, Categoria -> `categorias`, Cliente ->
   `clientes`, Pedido -> `pedidos`, Cupom -> `cupons`, Avaliacao -> `avaliacoes`. Variante que so mudou
   `inventory_quantity`, `stock_status` ou `low_stock_amount` -> `estoque` (pk da
   variante); qualquer outra mudanca, variante nova ou excluida -> `produtos` update
   do produto pai. `inventory_policy` e `manage_inventory` contam como produto: no
   marketplace sao campos da variante, nao quantidade no local.
2. **Mudou de verdade?** O pre_save guarda a linha do banco e o post_save compara
   (ignora `updated_at`/`updated_by`; `"19.90"` e `Decimal("19.90")` sao iguais).
   Sem mudanca, nada sai.
3. **Destinos:** as `ConfiguracaoIntegracao` ativas da conta cuja plataforma tem
   enviador registrado, **menos a da origem** (`apps.core.origem.atual()`), e so as
   com `Enviar > recurso > operacao` ligado. O que veio do Shopify vai para os outros,
   nunca volta ao Shopify; o que nasceu no admin, na API Woo ou num comando vai para
   todos.
4. **Depois do commit, acumula no cache:** `envio/transacao.py` agenda com
   `transaction.on_commit` (rollback nao envia) e junta varias gravacoes do mesmo
   registro na mesma transacao num envio so (create + update = create; + delete =
   delete). `envio/lote.py` tambem junta as requisicoes de `web-blue` e `web-green`
   pela chave configuracao + recurso + registro. O beat entrega ate 1.000 eventos a
   cada 3 segundos numa unica tarefa; uma versao nova que chega durante o envio fica
   para o proximo lote. Assim cada PUT nao publica uma mensagem no broker.
5. **Tarefa:** `apps/integracoes/tasks.py::despachar_envios_pendentes` pega o lote e
   chama `enviar_alteracao` para cada estado final. Ela roda na conta da
   configuracao e com a origem = plataforma de destino (o que ela gravar no hub nao
   volta para ela), confere de novo a matriz e chama o marketplace. O rastro fica em
   **Tarefas** (menu Nucleo) (tipo *Enviar alteracao*): `produtos update 15:
   atualizado`. Operacao que o marketplace nao aceita (`EnvioNaoSuportado`) conclui
   como `ignorado: ...`; erro de rede/API repete 3 vezes com espera (30s, 60s, 120s)
   no worker e depois fica **Falhou** com a mensagem. Em dev (Celery eager) nao
   repete: falha na hora, sem travar a tela.

**Requisicao e resposta.** Tarefa de webhook recebido (Shopify, WooCommerce, Suri) e de
pedido encaminhado a loja (secao 6.4) mostra os cards "Requisicao recebida" (metodo,
caminho, query, cabecalhos e corpo em JSON) e "Resposta" (status, cabecalhos e corpo).
Ficam em `parametros["requisicao"]`/`["resposta"]` (`apps/integracoes/trafego.py`);
cabecalho ou query com credencial (Authorization, cookie, consumer_key) nao e guardado
e corpo acima de 200 mil caracteres e cortado.

**Tela da tarefa e Retomar.** A tarefa aberta mostra uma barra que anda sozinha
por WebSocket (`/ws/tarefas/<id>/`, `apps/integracoes/consumers.py`, exige login,
permissao e a conta da tarefa): cada gravacao de andamento da tarefa empurra o estado
(`apps/integracoes/tempo_real.py`), sem a tela perguntar. O formato e o do
`celery_progress` (`ProgressRecorder` no Celery + `websockets.js` na tela); o banco
continua sendo a verdade (`apps/integracoes/progresso.py`). A sincronizacao conta os itens da loja antes
(`ShopifyClient.contar`) e anda por item: "Produtos: 350 de 1200". Tarefa que
falhou volta para a fila na MESMA linha pelo botao **Retomar** ou pela acao em lote
(`apps/integracoes/retomar.py`). Envio e webhook guardam em
`parametros["reenvio"]` o que precisam para isso; webhook de antes dessa versao nao
guardou o corpo e nao pode ser retomado (use Sincronizar loja). No dev, a tarefa
roda dentro do runserver: parar ou reiniciar o servidor marca as abertas como
**Falhou** (`apps/integracoes/orfas.py`), em vez de deixar "Processando" para sempre.

Imagens da importacao sao baixadas para o MEDIA. Foto acima de 5 MB vem reduzida
pela CDN da Shopify (`width=2048`, depois 1600 e 1200); foto que nao baixa vira
aviso na tarefa e nao derruba o produto nem as outras fotos.
Os webhooks `products/create` e `products/update` tambem baixam imagens novas para
o MEDIA e reaproveitam a copia local quando a foto da CDN nao mudou.

Galeria alterada no hub (apagar, trocar, incluir ou reordenar foto) envia o produto
como update aos marketplaces, mesmo sem outro campo mudado
(`sincronizar_midias` -> `filhos_do_produto`). No Shopify o update acrescenta as fotos
novas e apaga da loja (`fileDelete`) a midia com vinculo cuja foto saiu do hub ou teve
a URL trocada; midia da loja sem vinculo fica. A Suri recebe a lista inteira no PUT.

**Foto repetida** (`apps/core/imagens_iguais.py`): igual = mesmo conteudo do arquivo. As
importacoes (Shopify, Woo, Suri) reaproveitam a foto que o produto ja tem; a do Shopify
trava o produto ao gravar (webhooks simultaneos). `sincronizar_midias` casa pelo id e
depois pelo arquivo, sem repetir. A mesma foto em duas variantes divide a url e sai uma
vez em `Produto.imagens` (API Woo) e nos envios. A migration `loja 0030` juntou as
repetidas antigas da mesma variante: nao apaga arquivo nem chama loja, leva os vinculos
para a linha que fica e anota as outras em `metadados["fotos_repetidas"]`.

**Fotos hub <-> Shopify pela referencia** (`apps/shopify/midias_apagadas.py`): o vinculo
"midias" (id da MediaImage <-> linha) diz o que os dois lados ja combinaram. Sem vinculo e
nova (o envio manda, a importacao baixa); com vinculo e faltando de um lado foi apagada
la, e sai do outro.
- Apagada no hub: o vinculo fica com `apagada_no_hub`, o update faz `fileDelete`, e nenhum
  webhook atrasado a importa de novo. Excluir o produto inteiro nao marca.
- Apagada na loja: a importacao pergunta a loja de novo (webhook pode ser velho) antes de
  tirar a linha; so sai a que ja foi vista pronta la. O arquivo fica no MEDIA.
- Sem laco: importar foto nao agenda envio; o eco nao grava nada (`visto` no vinculo: so o
  que a loja mudou vem) e o eco que chega antes do vinculo casa pelo nome do arquivo (uuid).
- Sem dobro: o envio reserva a foto (`produtos_midias_reserva.py`, indice unico) e a
  importacao confere o vinculo depois da trava do produto.

**Sincronizar refaz as fotos do zero** (so ele; webhook e edicao seguem pela referencia):
- Importar: saem as fotos do hub e entram as da loja, por variacao
  (`loja/services/midias_refazer.py`; `shopify/imagens_refazer.py`, `suri/imagens.py`,
  `woocommerce/imagens.py`). Baixa tudo antes de apagar; arquivo antigo fica no MEDIA e o
  igual e reaproveitado. Pedido que importa produto NAO refaz (`refazer_fotos`).
- Exportar e botao do produto, no Shopify (`envio/produtos_midias_refazer.py`): manda as do
  hub, espera ficarem prontas e apaga todas as antigas da loja; se nao ficam prontas, desfaz
  e mantem as antigas. Suri e Woo ja recebem a galeria inteira em todo envio (no Woo, a
  imagem que ja esta la vai pelo id: reenviar encheria a biblioteca de midia de copias).
- Origem sem foto, foto que nao baixou ou em processamento: nada e apagado.

**Simples na loja que virou variavel no hub** (`apps/shopify/envio/produtos_opcoes.py`):
o produto da loja so tem a opcao padrao "Title" e as variantes novas chegam com
"Tamanho". Antes do update das variantes, o `productOptionsCreate` (`LEAVE_AS_IS`) troca
o "Title" pela opcao do hub com o valor da variante ja ligada; as outras entram pelo
`productVariantsBulkCreate`. Produto da loja que ja tem opcao propria nao passa por isso.

**Produto no Shopify: canais, colecoes, foto da variacao e vendor** (`apps/shopify/envio/`):
- Canais (`produtos_publicar.py`): produto criado do zero entra em todos os canais de
  venda (`publications` + `publishablePublish`). So no create: canal tirado a mao na
  loja nao volta. Precisa dos escopos `read_publications`/`write_publications`; sem
  eles o produto e criado e o log avisa.
- Colecoes (`produtos_colecoes.py`): no create e no update, cada categoria do produto com
  vinculo de colecao entra por `collectionAddProducts` (uma por chamada: colecao
  automatica recusa e nao barra as outras). So adiciona; categoria sem colecao na loja
  vira aviso no log. Tirar a categoria no hub nao tira o produto da colecao.
- Foto da variacao (`produtos_midias_variantes.py`): produto com mais de uma variante liga
  a primeira foto de cada variacao do hub a variante da loja (`mediaId`). A foto recem
  enviada fica PROCESSING; a tarefa espera ate 5 x 2 s e a que nao ficar pronta liga no
  proximo envio.
- `vendor` e so o Fornecedor; a Marca nao vai para a Shopify.

**Variante no envio: SKU primeiro, depois o id.** Qualquer dado da variante alterado no
hub (preco, promocao, SKU, codigo de barras, opcao Cor/Tamanho, estoque) sai para os
marketplaces; trocar so a opcao (`ValorDaVarianteProduto`) tambem gera o envio
(`sinais._opcao_da_variante`). Na loja, cada variante e achada pelo SKU, depois pelo
vinculo, e so e criada se nao existe:
- Shopify (`shopify/envio/produtos_casar.py`): a resposta do productUpdate traz as
  variantes e as opcoes da loja; vinculo velho ou trocado e refeito. A opcao vai no
  lote so se a loja tem aquela opcao; variante nova com opcao que a loja nao tem fica de
  fora com aviso (antes "Option does not exist" derrubava o envio, preco junto).
  Estoque: vinculo para variante que sumiu acha a do mesmo SKU (`productVariants`).
- WooCommerce: lista `products/<id>/variations` e casa pelo SKU antes do vinculo;
  estoque com 404 acha pelo SKU (`products?sku=`, que devolve a variacao).
- Suri: o corpo ja vai inteiro com as variantes pelo SKU.
- Produto ligado a um id que sumiu da loja (Shopify "Product does not exist", Woo 404):
  acha o produto da loja pelo SKU de alguma variante e refaz o vinculo (variantes e fotos
  do velho saem); sem SKU la, cria de novo se Enviar > Produtos > Criar estiver ligado.
  Produto da loja que ja e de outro produto do hub nao e roubado (SKU repetido: erro
  explicando). Shopify: `shopify/envio/produtos_religar.py`; Woo: `ProdutoWoo.atualizar`.
- Shopify, id que existe mas e de OUTRO produto (vinculo trocado): antes de alterar,
  `produtos_religar.conferir` le os SKUs do produto do id (1 consulta por envio de
  produto). Algum bate -> segue pelo id. Nenhum bate -> busca pelo SKU; achou um produto
  so -> altera esse e corrige o vinculo. Nao achou -> segue pelo id (SKU trocado no hub,
  2822 -> 2822A: e o update que leva o novo). Produto da loja sem SKU: segue pelo id.
- Fotos ao refazer o vinculo do produto (`shopify/envio/produtos_midias_religar.py`):
  cada foto do hub procura a sua no produto achado pela referencia do vinculo antigo (URL
  da CDN sem `?v=`, ou o nome do arquivo enviado, com o sufixo `_xxxx` que a CDN poe em
  nome repetido). Casou: so religa. Foto da loja sem par sai (`fileDelete`); foto do hub
  sem par vai no update. Nunca duplica; no pior caso e apagar tudo e mandar de novo.
  So nesse momento: no envio normal a galeria nao e reenviada.

**Sincronizar com integracao** (`apps/loja/admin/produtos_sincronizar.py`): acao em
massa na lista de produtos e botao "Sincronizar" dentro do produto. Um dialog escolhe
a integracao ativa (Shopify, Suri, WooCommerce); vira uma tarefa de Exportar com
`parametros["produtos"]`, que envia so esses produtos (create se nao estao na loja,
update se estao) e depois o estoque das variantes deles (se Enviar > Estoque estiver
ligado). Mesmo `exportar_dados` da tela Sincronizar loja: uma por vez por loja,
progresso, falhas e Retomar iguais. Na lista, `sincronizar-produtos.js` leva a escolha
do dialog para o form da acao (campo `integracao`), mantendo "selecionar todos".

No marketplace, `EnviadorRecurso.enviar` (base) trava a linha canonica
(`select_for_update`) e rele o vinculo (`ExternalReference`) depois do lock: com
vinculo atualiza; sem vinculo cria e vincula (em `update`, so se `Enviar > criar`
estiver ligado); `delete` exclui e desfaz o vinculo.

**Inativo fica so no hub** (`apps/loja/services/inativos.py`): pedido desativado e
produto inativo (com as variantes e o estoque dele) nao entram na fila nem saem por
envio ja enfileirado ou Retomar ("ignorado: registro inativo no hub"). Ativar o produto
(switch "ativo" na edicao) e uma alteracao: o envio seguinte cria nas lojas com
`Enviar > produtos > criar` ligado. A entrada continua: a importacao do Shopify liga o
produto pelo slug e o ERP segue atualizando pela API Woo. Produto apagado no Shopify
(webhook de exclusao) tambem fica inativo e para de ir ao Suri e ao Woo.

Nao geram envio (nao disparam signal): `QuerySet.update()`, `bulk_create`,
`bulk_update`, `tag.produtos.add(...)` pelo lado da tag e filhos fora do mapa
(item do pedido, endereco do cliente, midia) enquanto o pai nao for salvo. Quem
precisa que a mudanca saia usa `save()`.

### 7.3 Avaliacoes de produto (tema Shopify)

O cliente logado avalia o produto pelo tema da loja; o hub guarda, o operador
modera e so a aprovada vai para a loja. O hub e a fonte da verdade.

```text
tema (Liquid assina o token) --POST multipart--> /integracoes/shopify/avaliacoes/<id da configuracao>/
  -> Avaliacao PENDENTE (apps/loja)  -> moderacao no admin (Loja > Avaliacoes)
  -> aprovar/rejeitar = save() -> Distribuidor -> recurso "avaliacoes" -> tarefa Celery
  -> metaobject avaliacao_produto + media/total/lista no produto da loja
```

- **Model:** `apps/loja/models/avaliacao.py` (`Avaliacao`, `FotoAvaliacao`). Uma por
  cliente e produto (indice unico `avaliacao_unica_por_cliente`), nota 1 a 5
  (check), ate 3 fotos, comentario ate 1500. `compra_verificada` = existe pedido
  do cliente com o produto em `Pedido.PAGOS`. Regras em `apps/loja/services/avaliacoes.py`.
- **Quem e o cliente:** token
  `"<customer.id>:<product.id>:<timestamp>:<first_name>:<last_name>"` assinado
  no Liquid com `hmac_sha256` e o segredo das configuracoes do tema
  (`settings.reviews_secret`). O mesmo segredo vai em Integracoes > Shopify >
  Segredo das avaliacoes (nao e o client secret do app). O nome vem da conta assinada,
  entao nao pode ser trocado no navegador; o formato antigo sem nome continua aceito
  durante a troca do tema. Vale 2 horas.
  Detalhes em `apps/shopify/avaliacoes_token.py`.
- **API** (`apps/shopify/avaliacoes_api.py`), o endereco aparece na tela da integracao:

| Metodo | Corpo / query | Respostas |
| --- | --- | --- |
| `POST` | multipart: `payload`, `sig`, `nota`, `comentario`, `fotos` (ate 3, PNG/JPG/GIF/WEBP ate 5 MB) | 201 criada; 400 entrada errada (`campo` diz qual); 401 token; 404 produto; 409 ja avaliou, produto fechado ou cliente ainda nao sincronizado; 429 limite |
| `GET` | `?payload=...&sig=...` | `{"avaliou": true, "status": "pendente"}` |

  Erro sai como `{"erro": "<codigo>", "mensagem": "...", "campo": "..."}`. Limite:
  10 envios por hora por IP (`DEFAULT_THROTTLE_RATES["avaliacoes"]`).
- **Importar planilha** (botao na lista de avaliacoes, `apps/loja/admin/avaliacoes_importar.py`):
  o lojista cria as proprias avaliacoes. .xlsx ou .csv (modelo para baixar na tela) com
  `email`, `nome`, `sobrenome`, `sku`, `nota`, `comentario` e, opcionais, `nome_publico`,
  `status` (vazio = aprovada) e `data`. Roda numa tarefa "Importar avaliacoes"
  (`apps/loja/tasks.py`) com barra, falhas por linha e Retomar. Cliente novo nasce so no
  hub (`_sem_envio`, nao vira conta na loja); mesmo cliente + produto atualiza em vez de
  duplicar (`apps/loja/services/avaliacoes_importacao.py`).
- **Moderacao:** acoes "Aprovar e publicar" e "Rejeitar" na lista, ou o campo
  status na edicao (motivo aparece ao rejeitar). O texto do cliente nao e editavel.
- **Envio** (`apps/shopify/envio/avaliacoes.py`): ligue Enviar > Avaliacoes >
  Criar, Atualizar e Excluir. Aprovada vira metaobject `avaliacao_produto` gravado por
  `metaobjectUpsert` com handle `avaliacao-<uuid>` (envio repetido nao duplica);
  fotos vao para Files (`fileCreate`, a Shopify baixa da URL publica do hub, a
  mesma dos webhooks). Rejeitada ou excluida que estava publicada sai da loja com
  as fotos. Na primeira vez o hub cria as definicoes. Escopos do app:
  `write_metaobject_definitions`, `write_metaobjects`, `write_files`, `write_products`.
- **O que o tema le** (contrato com o tema):

| Onde | Tipo | Conteudo |
| --- | --- | --- |
| `product.metafields.custom.reviews` | `list.metaobject_reference` | ate 50 aprovadas, as mais novas primeiro |
| `product.metafields.custom.rating_value` | `number_decimal` | media com 1 casa (`"4.3"`) |
| `product.metafields.custom.review_count` | `number_integer` | total de aprovadas |
| metaobject `avaliacao_produto` | campos | `product`, `author` ("Ana L."), `rating`, `body`, `photos` (`list.file_reference`), `verified`, `date` |

  Sem nenhuma aprovada os tres metafields sao apagados (o tema esconde o bloco).
- **Producao:** em Nucleo > Minha conta, o Administrador da conta cadastra os
  dominios exatos da vitrine em `dominio_avaliacoes`, separados por virgula (ex.:
  `minhaloja.com.br, www.minhaloja.com.br`, sem `https://`). O hub grava a lista em
  minusculas, sem repetidos. Ele tambem pode ajustar e-mail e telefone; identidade,
  status, fuso e moeda da conta continuam restritos ao superusuario.
  A rota libera CORS somente para `https://` de cada um desses dominios, sem depender do CORS
  geral do `.env`; o endereco do hub continua em `DJANGO_ALLOWED_HOSTS`.
  No nginx, `client_max_body_size 16m` permite 3 fotos de 5 MB.

**Servicos na pagina do produto (tema Shopify).** A Shopify so cobra item do carrinho:
cada servico do hub vira um **produto escondido** (tag `starhub-servico`, sem frete e
sem estoque, `seo.hidden`, publicado na Loja virtual), com uma variante por preco (o
padrao e o de cada regra ativa). Vinculos `servicos` (produto) e `servicos_variantes`
(variante, preco no metadata). Codigo: `apps/shopify/servicos_*.py`.

- Card **Servicos** em Integracoes > Shopify: *enviar servicos* (exporta e reenvia ao
  mudar servico ou regra, `servicos_sinais.py`; nao passa pela matriz), *receber
  servicos dos pedidos* e *oferecer servicos na pagina do produto*. Botao **Guia dos
  servicos**: passo a passo e o trecho do tema pronto (`admin_servicos_guia.py`).
- Loja > Servicos: **Exportar para a Shopify** (tarefa, com Retomar). A Shopify so
  recebe: o cadastro e do hub. Com uma Shopify ativa e com dominio configurado, o
  cadastro mostra a secao final **Layout na Shopify**: checkbox, radio, lista ou
  cartoes, rotulo, descricao, ordem, obrigatoriedade e opcao inicial. Radio, Lista e
  Cartoes usam o multiselect do tema para vincular varias alternativas; em cada
  produto o grupo leva somente os servicos cujas regras casaram.
- Tema: `GET /integracoes/shopify/servicos-publico/<uuid>/?produto=<product.id>` (CORS
  como o frete do tema) devolve os servicos do produto com a variante do preco da
  regra e a configuracao visual. `static/starhub/shopify/servicos-tema.js` monta os
  campos e troca o envio do formulario por um `/cart/add.js` com produto e servicos,
  todos com a propriedade `_starhub_vinculo`.
- Pedido: a linha do servico nao vira item; vira servico do item com o mesmo vinculo
  (sem ele, do primeiro item), com o valor somado no item (`pedidos_servicos_tema.py`).
  O produto-servico nunca entra no catalogo (`servicos_exportar.eh_servico`).
- Agendamento: `data-agendamento` no trecho do tema mostra um campo de data; o script
  grava o atributo `agendamento` do carrinho (`/cart/update.js`) e o pedido traz em
  `note_attributes` -> `starhub.entrega.agendamento`.
- Medidas: create e update mandam comprimento, largura e altura da variante nos
  metafields de texto do produto `custom.profundidade_cm`, `custom.largura_cm` e
  `custom.altura_cm` (`"71,5"`), as definicoes que o tema da loja ja usava. Vale a
  variante padrao; sem medida nela, a primeira variante com medida. Medida vazia ou zero
  nao vai (o update deixa a da loja). A Shopify nao tem campo nativo de medida e a
  importacao nao le esses metafields (`apps/shopify/envio/produtos_medidas.py`).
- Escopos do app: `write_products`, `read_publications`, `write_publications`,
  `read_discounts` e `write_discounts`.
- **Nao verificado na Shopify real:** `productSet` com `identifier`, a publicacao no
  canal pelo nome ("Online Store"/"Loja virtual") e o metafield `seo.hidden`.

### 7.3.1 Desconto por forma de pagamento no checkout Shopify (`shopify_app/`)

Desconto so nos produtos com regra, so na forma de pagamento escolhida (ex.: Mesa de
R$ 1.400 sai por R$ 1.200 no Pix e com 5% no boleto), preco de cada forma na pagina do
produto e os dados no metafield para o tema. Instalacao, exemplos de Liquid/CSS/JS e
limites em `shopify_app/README.md`.

- **Hub:** `FormaPagamento` (nome do gateway da Shopify, unico por conta) e
  `DescontoPagamento` (produto, formas M2M, tipo `price`/`percent`, valor; constraint
  `desconto_pagamento_faixa`), em `apps/loja/models/pagamento.py`. Inline no produto e
  lista em Loja > Formas de pagamento (`apps/loja/admin/pagamentos.py`).
- **Nomes sem digitar:** a tarefa "Buscar formas de pagamento" le `paymentGatewayNames`
  dos ultimos 1000 pedidos da loja e o webhook de pedido acrescenta a do pedido.
  **Handle do checkout:** a Shopify nao lista as formas com nome; a extensao grava o
  handle escolhido no atributo `_starhub_pagamento` e o import do pedido liga handle e
  gateway num ExternalReference `formas_pagamento` (indice unico = um handle numa forma
  so). Handle novo reenvia os produtos com regra na forma (origem "sistema", para o
  distribuidor nao pular a Shopify). Atributo de uma forma em pedido de outra gera
  warning em `apps.shopify.formas_pagamento`. Codigo: `apps/shopify/formas_pagamento.py`.
- **Envio:** create e update do produto mandam sempre o metafield
  `starhub.descontos_pagamento` (json; `[]` sem regra, para apagar a antiga):
  `apps/shopify/envio/produtos_descontos.py`. Regra salva, apagada ou com formas trocadas
  reenvia o produto (`_desconto_pagamento` em `apps/integracoes/sinais.py`), porque o
  inline salva depois do produto. A importacao Shopify -> hub nao le o metafield.
- **App separado** (Shopify CLI, distribuicao personalizada, sem revisao da App Store;
  exige loja Plus): Function `desconto-pagamento` (desconto de produto, valor fixo por
  unidade, `selectionStrategy: ALL`), extensao `pagamento-escolhido` no passo de
  pagamento (grava o atributo e bloqueia o pagamento se ele for de outra forma) e bloco
  de tema `preco-pagamento`.
- **Conta:** centavos inteiros. Preco final: `preco - valor` (variacao mais barata fica
  sem desconto). Percentual: `preco x pontos-base // 10000`. Duas regras na mesma forma:
  a de maior desconto. Igual em `regra.js`, no bloco do tema e no snippet do README.
- **Testes:** `npm test` em `shopify_app/`; `apps/shopify/tests/test_envio_produto_descontos.py`,
  `test_formas_pagamento.py`, `apps/loja/tests/test_desconto_pagamento.py`,
  `apps/integracoes/tests/test_envio_desconto_pagamento.py`.
- **Nao verificado na Shopify real:** deploy, instalacao, o handle que cada gateway
  recebe no checkout e a Function rodando de novo depois da troca do atributo.

### 7.4 WooCommerce (`apps/woocommerce`)

Mesmo formato do Shopify: tela em Integracoes > WooCommerce, matriz Receber/Enviar,
Sincronizar loja, Cadastrar webhooks, Tarefas e Retomar. Nao tem relacao com
`apps/woo_api` (a API que o hub expoe ao ERP): aqui o hub e cliente de uma loja Woo.

- **Conexao:** endereco da loja (`https://sualoja.com.br`), chave `ck_` e segredo `cs_`
  de WooCommerce > Configuracoes > Avancado > API REST (leitura e escrita). O cliente
  (`cliente.py`) usa a REST v3 com Basic Auth; no primeiro 401 passa a chave na query
  string (hospedagem que descarta o cabecalho Authorization). Paginacao por
  `X-WP-TotalPages`, contagem da barra por `X-WP-Total`.
- **Sincronizar loja** (`sincronizar.py`): categorias (todas a mao, a pai entra antes
  da filha), produtos (variavel busca `products/<id>/variations`), clientes
  (`role=all`), cupons, pedidos e "estoque" (so a quantidade das variantes ja
  vinculadas). A loja manda no texto do produto e do cliente; webhook so atualiza
  preco, estoque e logistica. Item com erro vira falha e os outros seguem.
- **Vinculos** (`vinculos.py`): `produtos`, `variantes` (pai no
  `external_parent_id`), `categorias`, `clientes`, `cupons`, `pedidos`,
  `itens_pedido`, `midias`. Sem vinculo, slug (categoria), SKU (produto/variante),
  e-mail (cliente) e nome (cupom) reaproveitam o registro do hub.
- **Pedido** (`importar_pedidos.py`): status do Woo = status do hub; valores de cada
  linha (subtotal/total/impostos) como vieram, frete/taxas/cupons em
  `linhas_frete/linhas_taxa/linhas_cupom`, totais por `recalcular_totais`. Item cujo
  produto o hub nao tem: o produto e buscado na loja e importado inteiro. Item que
  sumiu do pedido na loja sai do pedido do hub.
- **Webhooks:** "Cadastrar webhooks" cria um por topico ligado (`product.*`,
  `customer.*`, `order.*`, `coupon.*`; Woo nao tem webhook de categoria nem de
  estoque) em `/integracoes/woocommerce/webhook/<uuid>/<recurso>/`, com o segredo `cs_`
  assinando. O receptor confere `X-WC-Webhook-Signature` (HMAC-SHA256 base64),
  responde 200 ao ping do cadastro (`webhook_id=...`) e 202 depois de enfileirar.
  `create` e `update` baixam a galeria do produto para o MEDIA; `delete` desativa o
  registro no hub.
- **Frete:** zonas de entrega a partir das tabelas por faixa de CEP (secao 7.7).
- **Envio** (`envio/`): produtos (variacoes em lote por `variations/batch`; imagens
  ja na loja vao pelo id, novas pela URL publica do hub), estoque (produto simples no
  produto, variacao na rota dela), categorias, clientes, cupons e pedidos (so status
  e endereco de entrega; pedido nasce na loja). Tags nao vao: a API do Woo so aceita
  tag por id.
- **Execucao comum:** `apps/integracoes/execucao.py` roda as tarefas do Shopify e do
  Woo (progresso, falhas, Concluida com falhas); cada app passa o proprio contexto.

### 7.5 Suri Shop (`apps/suri`)

Loja do Suri (by Totvs), que vende pelo WhatsApp. Referencia: colecao Postman
"Suri" (pasta Shop), em https://sejasuri.gitbook.io/manual-de-integracao/api.
Mesma tela, matriz, Sincronizar, Tarefas e Retomar das outras lojas.

- **Conexao:** endpoint do chatbot (`https://cbxxxx.azurewebsites.net`; o `/api` e
  do hub) e token, ambos do Portal do Suri > Configuracoes. Bearer token. Resposta em
  envelope `{"success", "data", "error"}`. Numero do JSON e lido como `Decimal` e
  escrito de volta com o texto exato (`cliente._json`): preco nao passa por float.
- **Receber** (`sincronizar.py`): categorias (a arvore `children`), produtos (lista
  paginada por `token`), estoque (so das variantes ja vinculadas) e pedidos (os dos
  ultimos 30 dias, padrao da API). Produto com `attributes` e variavel; cada
  `dimensions[]` (um SKU) vira variante. Estoque do hub = soma das lojas do Suri.
- **Pedido** (`importar_pedidos.py`): status 0 (carrinho) nao entra; 1 pendente,
  2 processando, 3 cancelado, 4 falhou; logistica 4 (entregue) com pago = concluido.
  Frete em `linhas_frete`, `feeAmount` e o desconto do pedido inteiro
  (`orderDiscountAmount`, taxa negativa) em `linhas_taxa`. Total diferente do
  `totalAmount` do Suri vira aviso na tarefa. Comprador sem e-mail (WhatsApp) fica sem
  Cliente, com nome/telefone/endereco no pedido. Quantidade fracionada (quilo) vira
  aviso: o item do hub e inteiro.
- **Webhook:** "Cadastrar webhooks" define o endereco unico da loja (`POST shop/hook`)
  como `/integracoes/suri/webhook/<uuid>/`. O Suri nao assina e a doc nao traz o
  corpo: o receptor so tira o id do pedido (`id`, `orderId`, `order.id`...) e rele o
  pedido pela API com o token. Um POST forjado so faria reler um pedido verdadeiro.
- **Enviar** (`envio/`): categorias (a arvore da raiz, POST ou PUT), produtos (objeto
  inteiro, PUT do Suri e substituicao total; id `sh-<pk>` para o que nasceu no hub;
  produto sem categoria ganha e fica vinculado a **default** (`get_or_create` pelo slug
  `default`), enviada antes; categoria sem descricao vai com o nome no lugar; produto
  sem foto publica vai com `static/starhub/img/logo-600.png` e variante ou servico sem
  foto propria usam a primeira foto do produto (lista ou url vazia dava HTTP 400
  `Value cannot be null (source)`);
  produto sem variante ganha uma variante padrao), estoque (`PUT
  shop/products/<id>/stocks`, todo o estoque na primeira loja de `shop/stores`) e
  pedidos (pago, cancelado e logistica "entregue"; o estado do Suri fica no metadata
  do vinculo para nao repetir a chamada). Clientes nao vao: a API do Suri exige o
  canal de WhatsApp do contato.
- **Servicos** (card "Servicos" da tela, `apps/suri/servicos.py` e
  `apps/suri/servicos_dimensoes.py`): o Suri nao tem servico. Com "enviar servicos
  como variantes", cada servico que vale para o produto (`Produto.servicos`, regras
  acima, menos os ignorados no Suri) vai no PUT do produto como **uma dimension
  propria, com o SKU do servico exatamente como esta no cadastro**, sem combinar com
  as cores. Cada **categoria de servico** (Loja > Categorias de servico,
  `CategoriaServico`, pela `ordem`) e um atributo; servico sem categoria vai no
  atributo `Serviço`. Exemplo: Cor | Instalação: Sem serviço, Completa (R$ 40,00),
  Simples (R$ 20,00) | Impermeabilização: Sem serviço, Imper (R$ 30,00). Regras:
  - o nome da opcao leva o preco ("Imper (R$ 30,00)"): o Suri nao mostra quanto a
    opcao soma;
  - "Sem serviço" e a primeira opcao (o Suri abre marcado nela) e existe em **toda**
    categoria: o Suri exige valor em todo atributo, e a dimension das cores e a dos
    servicos das outras categorias usam esse valor;
  - nunca "Qualquer": a dimension do servico leva as opcoes da variante padrao
    (Cor: Azul), e variantes com opcoes diferentes vao pelo titulo, no atributo
    `Variação` (`envio/produtos_atributos.py`). Consequencia: no Suri o servico so
    aparece junto da cor da variante padrao.

  A dimension do servico vende a variante padrao com o servico: preco = variante
  padrao + servico, com as medidas e a foto dela (a do servico, se tiver). Estoque
  do servico = o maior entre as pecas: simples, o do produto; variavel, a variacao
  com mais; kit (bundle), o item com mais (`servicos_dimensoes.estoque`).
  SKU do servico igual ao de uma variante do produto nao vai (derrubaria o PUT). Os
  attributes saem das dimensions: o Suri recusa com
  `ProductAttributtesAndDimensionsMustMatch` dimension sem todos os atributos. Toda
  dimension leva `image`, `measurements`, `priceTables`, `price` e `stocks`; omitir
  esses blocos causava HTTP 400 `Value cannot be null (source)`. O vinculo `servicos`
  ("<produto>:<sku do servico>" -> Servico, metadata `{"variante", "preco"}`) guarda
  o que foi. A baixa de qualquer variacao (`EstoqueSuri`) manda no mesmo PUT de
  stocks o estoque novo dos servicos do produto; a de um item de kit, o dos servicos
  dos kits que o levam, mesmo com o item fora do Suri. Mudou servico, regra, as linhas dela ou a categoria
  (`servicos_sinais.py`): reenvia os produtos que a regra pega e os que levam o
  servico hoje; o PUT sem o servico o apaga no Suri. Ligar o envio nao reenvia
  sozinho: exporte os produtos. Servico nunca e enviado sozinho: a exportacao exige
  **Enviar servicos** e **Enviar > Produtos** ligados; alteracoes de servico so
  reenviam produtos quando **Produtos > Atualizar** esta ligado.

  No pedido, a linha com o SKU do servico vira o item da variante padrao. Com
  "receber servicos dos pedidos", o valor do servico **sai do item** (preco unitario,
  subtotal e total) e vai para `starhub.servicos`, sem `somado`: o item fica com o
  preco do produto. Desligado, o item fica com o valor inteiro da linha. Linha de
  servico sem esse vinculo (envio antigo, so com o preco do servico) continua
  somando no item do mesmo produto (`"somado": true`). O catalogo vindo do Suri nunca
  cria variante de servico (pelo vinculo ou, em banco novo, pelo valor de um
  atributo de servico diferente de "Sem serviço").
- **Frete:** resposta de orcamento do pedido em montagem (secao 7.7).
- **Nao verificado contra o Suri real** (sem credencial no desenvolvimento): o corpo
  do webhook de pedidos, a lista de metodos de pagamento alem de cartao (0) e Pix (3)
  e se o Suri aceita o SKU do servico repetido em varios produtos. O envio sempre
  inclui `images`; sem foto publica vai a foto padrao do hub.

### 7.6 Novo marketplace

Cada marketplace e um app: `apps/<marketplace>/` (ex.: `apps/mercado_livre/`).

```text
apps/mercado_livre/
  cliente.py     chamadas HTTP a API do marketplace (so isso)
  sincronizar.py regras de ida e volta (produto, estoque, preco, pedido)
  tasks.py       @shared_task que o Celery roda (descoberto sozinho)
  webhooks.py    normalizacao dos eventos recebidos
  envio/         um EnviadorRecurso por recurso + o Marketplace registrado
  tests/
```

Para **enviar** ao marketplace basta herdar e registrar; o Distribuidor e a tarefa
nao mudam:

```python
from apps.integracoes.envio.base import EnviadorRecurso, EnvioNaoSuportado, Marketplace
from apps.integracoes.envio.registro import registrar


class ProdutoML(EnviadorRecurso):
    recurso = "produtos"
    modelo = Produto

    def criar(self, obj):            # devolve o id externo; a base grava o vinculo
        ...
    def atualizar(self, obj, external_id):
        ...
    # excluir nao implementado: a base levanta EnvioNaoSuportado (vira "ignorado")


@registrar
class MercadoLivreMarketplace(Marketplace):
    plataforma = "mercado_livre"      # igual a ConfiguracaoIntegracao.Plataforma
    recursos = (ProdutoML,)
```

O `ready()` do app importa o modulo com o `@registrar`, e a plataforma entra em
`ConfiguracaoIntegracao.Plataforma` (migration). O codigo de origem que o app usa em
`with origem(...)` tem que ser o mesmo `plataforma`: e ele que impede o eco.

- Credenciais, matriz de permissoes e execucoes ficam em `apps/integracoes`; o
  app do marketplace implementa somente as diferencas da API externa.
- Os dados canonicos ficam em `apps/loja`. O app do marketplace le e grava la;
  ele nao cria um catalogo paralelo.
- Chamada externa sempre em tarefa do Celery, nunca dentro da requisicao do admin.
  Em dev ela roda na hora; em prod vai para o worker.
- Tempo real (se precisar): rotas em `config/routing.py`.

Onde ligar o app novo (o WooCommerce e o exemplo completo):

| O que | Onde |
| --- | --- |
| plataforma e origem | `ConfiguracaoIntegracao.Plataforma` + `Origin` (migrations) |
| app e URLs | `INSTALLED_APPS`, `config/urls.py` (`integracoes/<app>/`) |
| tela | `TELAS` em `apps/integracoes/admin.py` + rota `<app>_view` + form |
| menu com logo | `STARHUB_MENU_PAGINAS` (`"marca:<app>"`) + `static/starhub/img/marcas/<app>.svg` (ou `.png` em `IMAGENS`, `apps/core/admin_utils.py`, como o Suri) |
| Sincronizar loja | `IMPORTADORES` em `apps/integracoes/sincronizacao.py` |
| Retomar | `POR_PLATAFORMA` em `apps/integracoes/retomar.py` |
| tarefas | `tasks.py` com `apps.integracoes.execucao.executar(..., canal="<app>")` |

**Importar planilha em qualquer tela.** `ImportarPlanilhaMixin`
(`apps/integracoes/admin_importar.py`) poe o botao na lista, a pagina com as colunas, o
modelo .csv para baixar e cria a tarefa; `apps/integracoes/importar_planilha.executar`
roda a importacao (barra, falhas por linha, Retomar). Quem usa so declara as colunas e a
regra de uma linha (`importar_linha(dados) -> (obj, criado)` ou `LinhaInvalida`). Hoje:
avaliacoes e faixas de frete. A leitura (.xlsx/.csv) fica em `apps/core/planilha.py`.

### 7.7 Logistica: cotacao de frete (`apps/logistica`)

Cadastro e calculo do frete, levado ao checkout das lojas pela marca "oferecer no
checkout das lojas" de cada tabela (Shopify, WooCommerce e Suri, abaixo). Menu
**Logistica > Tabelas de frete**; a tela muda pela forma de cobranca (`condicoes`).

- **Por distancia (km):** CEP de origem, preco por km, taxa fixa, valor minimo e
  distancia maxima opcional. Valor = taxa + km x preco/km (cada parte arredondada ao
  centavo), nunca abaixo do minimo. Ex.: 12,3 km x R$ 2,35 + R$ 10 = R$ 38,91.
- **Por faixa de CEP:** lista de faixas (CEP inicial, final, valor, prazo). Faixas que se
  cruzam sao recusadas no cadastro; se mesmo assim mais de uma contiver o CEP, vale a
  mais estreita (excecao de bairro vence a faixa da cidade).
- **APIs gratuitas** (`apps/logistica/geo.py`): CEP -> coordenada pela AwesomeAPI
  (reserva: BrasilAPI v2; depois a cidade, pelo Nominatim), guardada em `CoordenadaCep` (cada CEP e consultado uma vez);
  distancia de carro pelo OSRM publico. Sem OSRM, linha reta x 1,3 e a cotacao avisa que e
  estimativa. O OSRM publico e de demonstracao: com volume, use servidor proprio (`ROTA`).
- **Importar planilha** (botao na lista de tabelas): faixas em massa com `tabela`,
  `cep_inicial`, `cep_final`, `valor` e `prazo_dias`. Tabela que nao existe nasce "Por
  faixa de CEP"; mesma faixa atualiza; faixa que cruza outra e recusada na linha. A opcao
  "substituir" apaga antes as faixas das tabelas da planilha (`apps/logistica/importacao.py`).
- **Frete no checkout da Shopify (CarrierService):** o nome da calculadora e configuravel
  em Integracoes > Shopify (vazio usa "StarHub Frete"). Marque "oferecer no checkout" nas
  tabelas e clique **Cadastrar frete no checkout** em Integracoes > Shopify (tarefa;
  escopo `write_shipping`; loja com calculadora de terceiros liberada). A Shopify chama
  `POST /integracoes/shopify/frete/<uuid>/` a cada CEP do checkout. CarrierService nao
  envia o HMAC de webhook; o UUID aleatorio identifica a configuracao. A Shopify
  espera ate 10 s (menos de 1500 cotacoes/min; 5 s e 3 s acima) e erro ou tempo
  estourado vira backup rate: cada tabela que atende vira uma opcao (`service_code` `HUB_<id>`,
  valor em centavos, prazo em dias uteis). Mesmo com a exibicao do prazo desligada,
  o callback mantem uma `description` generica, pois a Shopify rejeita a tarifa sem
  esse campo obrigatorio e usa o backup rate. No checkout cada API externa tem ate 3 s e
  todas juntas 7 s (`geo.limite`); nenhuma tabela nova comeca depois de 6 s. Com 0,8 s
  por chamada (antes) o CEP novo nao era localizado na primeira consulta e a Shopify
  usava o backup rate (pedido #3186). Tabela que fica de fora deixa o motivo no log
  (`apps.shopify.frete`, warning). Erro de rede vira "CEP nao localizado", nunca 500.
  **Motor de CEP** (`apps/logistica/geo*.py`), do mais preciso ao mais grosso, cada
  camada com retentativa e as fontes de uma camada em paralelo: banco
  (`CoordenadaCep`, ~0,02 s) -> AwesomeAPI -> endereco (ViaCEP, OpenCEP, BrasilAPI v1)
  e a rua geocodificada com o **bairro conferido** (Photon, Nominatim; sem o bairro a
  Nominatim devolveu outra Rua das Tulipas a 35 km) -> aproximados: BrasilAPI v2 (sem o
  ponto do CEP ela devolve o centro da cidade), centro do bairro, centro da cidade, o CEP
  vizinho ja conhecido (sem rede) e a cidade do checkout -> `valor_reserva` da tabela.
  Ponto aproximado fica marcado (`aproximada`) e a tarefa `refinar_cep` procura o exato
  depois. Rota: OSRM publico e o da FOSSGIS em paralelo; sem rota, linha reta x fator
  aprendido das rotas reais da origem (`geo_local.fator`, 1,3 sem amostras), guardada
  (`DistanciaCep.exata=False`) para o preco nao mudar no meio do checkout, e
  `refinar_distancia` troca pela rota. `python manage.py aquecer_ceps` pre-consulta os
  CEPs dos enderecos ja cadastrados (1 por segundo). Erro inesperado numa tabela fica no
  log e nao tira as outras. O frete escolhido volta no `orders/create` em
  `linhas_frete[].method_id` (`HUB_<id>`). Codigo: `apps/shopify/frete*.py`.
  Card **Frete no checkout** em Integracoes > Shopify: checklist com o que falta
  (escopos, plano, cadastro, zona de envio, CEP dos locais, origem das tabelas, peso,
  tabelas marcadas, embalagem). **Verificar configuracao** roda numa tarefa so de leitura
  na loja (`frete_diagnostico.py`); a tela le o ultimo resultado (`frete_checklist.py`).
- **Frete no WooCommerce (zonas de entrega):** card **Frete do hub** em Integracoes >
  WooCommerce, botoes Ligar/Desligar (tarefa "Cadastrar frete no checkout"). O Woo nao
  cota fora; o hub cria zonas `StarHub <cep>-<cep>` com um metodo "taxa fixa" por
  tabela (`apps/woocommerce/frete*.py`). O Woo usa uma zona por CEP, entao o CEP e
  cortado nos limites de todas as faixas e cada pedaco e cotado pelo `cotar` (faixas
  sobrepostas de tabelas diferentes aparecem juntas; dentro da tabela vale a mais
  estreita, como no hub). So faixa de CEP: tabela por distancia fica de fora, com aviso.
  Com o frete ligado, salvar ou apagar tabela/faixa reenvia as zonas (uma tarefa por
  commit); a importacao de planilha reenvia uma vez no fim (`apps/logistica/sinais.py`).
  Zonas criadas a mao na loja nao sao tocadas.
- **Frete no Suri:** card **Frete do hub** em Integracoes > Suri Shop. A API de logistica
  (`apps/suri/logistica_api.py`) mostra na tela a URL e o header para copiar no Portal do
  Suri. O Suri valida por GET, que responde a lista vazia `[]` porque algumas versoes
  tentam ler o corpo como `List<ShopLogistic>`, e consulta por POST; o StarHub autentica
  com o mesmo token da API da loja e devolve todas as tabelas (CEP ou distancia) que
  atendem o endereco no formato `ShopLogistic`. Sem cotacao (frete desligado, CEP invalido
  ou fora das tabelas), responde `200` com `[]`: o cliente real tenta desserializar ate
  respostas vazias como `List<ShopLogistic>`. Erros (401 token, 400 corpo, 404 URL)
  tambem respondem `[]` com o status do erro e o motivo no log
  (`Frete do Suri recusado`): um objeto `{"error"}` na raiz quebrava o checkout com
  `could not be converted to List<ShopLogisticDTO>`. O fluxo anterior continua como
  alternativa: pedido em montagem (status 0) que chega pelo webhook com CEP e sem entrega
  recebe a cotacao mais barata por `POST shop/orders/budget` (`apps/suri/frete.py`). Mesmo
  CEP e mesmos itens nao reenviam. O endpoint direto esta coberto pelo contrato fornecido,
  mas ainda precisa ser conferido no checkout de uma loja Suri real.
  **Baixar planilha** (mesmo card) gera o .xlsx de politicas de frete para importar no
  Portal do Suri (`apps/suri/frete_planilha.py`, modelo `template_politicas.xlsx` do Suri):
  uma aba por tabela ativa por faixa de CEP marcada "oferecer no checkout", uma linha por
  faixa (CEP como texto, prazo da faixa ou da tabela em dias, valor). RETIRADA `N`,
  SELLER_ID `-1` (todas as lojas) e FORMATO_TEMPO_ENTREGA `0` (dias) vao so na primeira
  linha, como o modelo pede. Peso e valor do pedido ficam vazios. Tabela por distancia
  fica de fora. Nao foi conferida numa importacao real no Suri.
- **Usar no codigo:** `apps.logistica.cotacao.cotar(tabela, "20040-020")` devolve
  `Cotacao(valor, prazo_dias, distancia_km, detalhe)` ou levanta `FreteIndisponivel` com
  o motivo. Botao **Simular cotacao** na tabela para conferir um CEP.

### 7.8 Notificacoes e e-mail (SMTP) da conta (`apps/notificacoes`)

Toda conta nasce com um **E-mail (SMTP)** e uma configuracao de **Notificacoes**
(post_save da `Account`; as que ja existiam ganharam pela migration `notificacoes.0002`).
As duas ficam no Nucleo do menu e abrem direto a da conta ativa.

- **E-mail (SMTP):** servidor, porta, STARTTLS/SSL/nenhuma, usuario, senha
  (criptografada, nunca volta para a tela; vazio mantem a salva) e remetente. Todo
  e-mail da conta sai por ele (`email.py`), nunca pelo `EMAIL_*` do settings. O switch
  "enviar e-mail de teste ao salvar" manda um teste para o e-mail de quem salvou; o
  resultado (ou o erro exato do servidor) chega no sino.
- **Notificacoes:** chave geral, **e-mails alvo** (so eles recebem os e-mails; obrigatorio
  quando algum switch de e-mail esta ligado; cada um validado) e um switch **Navegador**
  e um **E-mail** por evento: criado, alterado e excluido de
  pedido, produto, cliente, categoria, cupom e avaliacao, e "tarefa de integracao falhou
  ou terminou com falhas". Tudo comeca desligado. Catalogo em `eventos.py`: evento novo
  ali aparece sozinho na tela.
- **Como sai:** post_save/post_delete dos models (`sinais.py`) -> um aviso por registro por
  commit (`agenda.py`: criado + alterado = criado; + excluido = excluido; rollback nao
  avisa) -> tarefa `notificacoes.tasks.notificar` -> `EnviadorNotificacao` (`entrega.py`),
  que rele a configuracao e: no navegador, cria uma `Notificacao` so para os usuarios
  ativos da conta com permissao de ver o registro do evento (`loja.view_pedido` para
  aviso de pedido, `integracoes.view_execucaointegracao` para tarefa; superusuario ve
  tudo) e empurra no WebSocket `/ws/notificacoes/` (grupo do usuario); no e-mail, manda
  pelo SMTP da conta so para os e-mails alvo (sem alvo ou SMTP sem servidor, nem conecta). A tarefa que termina com falha avisa por
  `apps/integracoes/tempo_real.publicar`. SMTP fora do ar nao derruba o aviso do navegador.
- **Sino do cabecalho** (`components/notificacoes_menu.html`, `js/notificacoes.js`):
  contador de nao lidas, as 8 ultimas, "Marcar como lidas" e "Ver todas" (so as do
  proprio usuario). Aviso novo entra na lista e aparece num aviso rapido na tela, sem a
  pagina perguntar; conexao que cai tenta de novo com espera crescente.
- `STARHUB_URL_PUBLICA` (`.env`): endereco do hub para o link no e-mail; vazio, o e-mail
  vai sem link.

### 7.9 Mensagens de WhatsApp e StarChats (`apps/starchats`)

A configuracao da integracao aparece em **Integracoes > StarChats**. Modelos de
mensagem, conjuntos e historico ficam na secao generica **Mensagens**; cada
modelo registra a plataforma que o sincronizou, preparando o cadastro comum para
outros provedores de WhatsApp. O motor escolhe o adaptador registrado em
`apps/starchats/provedores.py`, portanto uma integracao nova reaproveita eventos,
regras, renderizacao e historico e implementa somente disponibilidade e envio.
O StarChats usa a Application API
compativel com Chatwoot para conversar com uma caixa de WhatsApp oficial; `url_base`, ID
da conta e token ficam na configuracao da conta do StarHub, e o token e criptografado.

- Marque **Buscar caixas e modelos ao salvar**: uma tarefa Celery lista as caixas, mantem
  somente as de WhatsApp e sincroniza os templates aprovados da caixa selecionada. Se
  houver varias caixas, volte a configuracao e escolha uma; salvar a escolha sincroniza
  os modelos dela automaticamente.
- **Regras de envio** sao cadastradas dentro do **Conjunto de envio**, numa lista com
  modal como as regras dos servicos. O conjunto escolhe se todas ou qualquer regra
  deve valer, o evento e o modelo da mensagem. A migration transforma cada regra
  antiga em filha; se ela era reutilizada, cria uma copia para cada conjunto.
- **Controles do conjunto:** limite maximo de envios por dia (zero = sem limite) e
  numeros permitidos num campo de etiquetas (Enter ou virgula). Lista vazia libera
  todos; preenchida, o telefone do cliente precisa estar nela. Formatos com ou sem
  `+55` sao comparados pelo mesmo numero. A reserva do limite trava o conjunto no
  banco, portanto dois eventos simultaneos nao ultrapassam a ultima vaga.
- **Envio de teste:** na edicao do conjunto, informe um WhatsApp e marque para enviar
  ao salvar. Uma tarefa envia o modelo para esse numero com dados de exemplo, sem
  fazer a chamada externa dentro da requisicao do admin.
- Os parametros `{{1}}` ou nomeados apontam para dados do cliente/pedido, por exemplo
  `cliente.nome_completo`, `pedido.numero` e `pedido.total`. Cabecalho com texto/midia e
  botao de copiar codigo tambem sao enviados em `template_params.processed_params`.
- Salvar cliente ou pedido apenas agenda a tarefa depois do commit. O worker cria/reusa
  contato e conversa no StarChats e envia o template. `EnvioStarChats` guarda sucesso ou
  erro e uma chave unica no banco impede duplicacao em tarefas concorrentes.

### 7.10 StarChats Loja (`apps/starchats_loja`)

Catalogo e pedidos do StarChats (`https://<servidor>/doc/swagger.json`, rotas `catalog/*`).
Plataforma `starchats`. Nao confundir com `apps/starchats` (7.9), que so manda mensagem.

- **Configuracao** (Integracoes > StarChats Loja): endereco da conta como no navegador
  (`https://app.starchats.com.br/app/accounts/3`, de onde saem servidor e conta,
  `endereco.py`) e token de um administrador.
- **Webhook** (`webhooks_cadastro.py`, `views.py`): o botao Cadastrar webhooks cria um so,
  em `/integracoes/starchats/webhook/<uuid>/`, e guarda o segredo que o StarChats devolve.
  Assinatura HMAC-SHA256 de `<timestamp>.<corpo>`; errada = 401. Do corpo so sai o id: o
  registro e relido pela API. Evento de pedido sem id reconhecido dispara a busca de pedidos.
- **Pedido** (`importar_pedidos.py`): confirmado e pago (ou a pagar na entrega) =
  processando; `completed` = concluido; cancelado = cancelado; o resto = pendente. So anda
  para a frente. E-mail e telefone vem do contato. Desconto entra como taxa negativa, e o
  total diferente do StarChats vira aviso. Item sem produto no hub importa o produto inteiro.
- **Servico**: produto `service` do StarChats, com grupo (categoria de servico) e regras
  (`envio/servicos.py`); nada de variacao como no Suri. Vai com "enviar servicos" + Enviar >
  Produtos. Regra sem produto ou categoria vinculada nao vai (valeria para tudo). No pedido,
  com "receber servicos", vira `starhub.servicos` do item dono (`parent_item_id`), somado.
- **Produto** (`envio/produtos*.py`): procura por SKU antes de criar. Variante que saiu do hub
  fica inativa la (pedido antigo aponta para ela); sem preco, nao fica a venda. Kit vai como
  simples, com o estoque dos componentes. Desconto por forma de pagamento vai pelo nome da
  forma ("Appmax Pix" = pix); nome nao reconhecido vira aviso.
- **Fotos** (`envio/produtos_fotos.py`): vao por link no proprio produto. `image_urls` leva a
  galeria com a capa primeiro (mesma ordem de `Produto.imagens`) e cada variante do produto
  variavel leva a 1a foto dela em `image_source_url`. O StarChats baixa cada link uma vez,
  entao reenviar nao duplica. Foto local (`/media/...`) vira link pela URL publica dos
  webhooks; sem ela, fica de fora, porque link que nao e http(s) faz o StarChats recusar o
  produto inteiro (422). Produto sem foto no hub nao manda a lista (as de la ficam).
- **Cupom** (`envio/cupons.py`): regra que o StarChats nao tem (variante, tag, cliente
  escolhido, produtos distintos, desconto + frete gratis) nao vai; se ja estava la, fica inativo.
- **Frete** (card Frete do hub, `frete.py`): tabelas "oferecer no checkout", por faixa de CEP
  e por km, viram `freight_tables`. As criadas direto no StarChats ficam como estao.
- **Pedido de volta** (`envio/pedidos.py`): cancelar, confirmar e as etapas ate entregue.
  O pagamento nunca e registrado pelo hub.
- **Limites da API:** nao recebe componentes de kit nem filtro de pedido por data (o
  Sincronizar le do mais novo ate 30 dias atras). A importacao do catalogo nao traz fotos.
- **Nao verificado contra uma conta real:** formato do corpo do webhook, tamanho da pagina das
  listas, a troca de produto simples para variavel e se foto tirada do hub sai do StarChats.

## 8. Regras que valem aqui

- **Multi-tenant:** todo model de negocio herda `apps.core.models.BaseModel` e o
  `objects` so enxerga a conta ativa. Requisicao do admin ativa a conta pelo
  `TenantMiddleware`; a API Woo ativa depois de autenticar (`WooView.initial`).
  Celery, script e comando: `with tenant_context(conta): ...`. Sem conta ativa, a
  consulta levanta `TenantContextMissing` (de proposito). `all_objects` ignora a
  conta: so em rotina interna explicita (ex.: achar a chave ck_ antes de saber a conta).
- **Admin, usuario comum x superusuario** (`apps/core/admin_conta.py`): o comum ve so
  a conta dele e o form nao tem o campo conta (o registro recebe a dele). O
  superusuario ve todas as contas (coluna e filtro "Conta"), escolhe a conta ao
  criar e so a ve ao editar. Isso vale SO em `/admin/`: na API ele fica na conta dele.
  Todo ModelAdmin que herda `TemaModelAdmin` ganha esse comportamento sozinho.
- **Produto:** preco, SKU e estoque ficam na `VarianteProduto`; produto simples tem
  uma variante padrao (`criar_produto(nome, sku=..., price=...)`).
- **Pedido:** enderecos sao copias proprias (`core.Address`), nunca o endereco vivo
  do cliente; o item guarda nome/SKU/preco vendidos. O botao **JSON** na edicao do
  pedido (`apps/loja/admin/pedidos_json.py`) mostra, so leitura, o JSON que o ERP recebe
  no GET `/wc/v3/orders/<id>`, o `metadata` de cada vinculo e os 20 webhooks de pedido
  mais recentes cujo corpo traz o id externo (corpo so para quem ve Tarefas). Na lista,
  as acoes **Mudar status para ...** (`apps/loja/admin/pedidos_status.py`) salvam um
  pedido por vez com `mudar_status` (`apps/loja/services/pedidos_status.py`): lock,
  datas iguais as da API Woo e `save()`, entao StarChats, notificacoes e o envio as
  lojas ficam sabendo.
- **Pedido desativado** (`active=False`): fica so no hub, fora de toda integracao
  (`apps/loja/services/pedidos_ativos.py`). Nao vai a nenhum marketplace (Distribuidor
  e `EnviadorRecurso.enviar`, inclusive envio que ja estava na fila e Retomar), sai
  da lista da API Woo do ERP (pelo id responde como esta e o PUT nao grava),
  webhook e sincronizacao das lojas nao o alteram (a tarefa diz "Pedido desativado no
  hub: webhook ignorado"), a busca de CPF do Shopify o pula e StarChats e avisos nao
  disparam. Na lista: acoes **Desativar pedidos** e **Reativar pedidos**, que criam a
  tarefa "Desativar/reativar pedidos" (`pedidos_ativos_lote.py`, no worker, com barra,
  falhas e Retomar); filtro "ativo" e badge "Desativado" no status. Reativar nao
  reenvia nada (o hub pode estar velho, os webhooks foram ignorados): a proxima
  alteracao real sai normalmente. Pedido apagado na loja (webhook de exclusao do
  Shopify/Woo) tambem fica desativado, entao segue a mesma regra.

- Dinheiro: `apps/loja/dinheiro.py`. `dinheiro()` arredonda uma vez, na entrada,
  e recusa float. O total do pedido e a soma das linhas ja arredondadas
  (`apps/loja/totais.py`). Exemplo: 2 x R$ 10,05 com 10% = 9,05 + 9,05 = 18,10.
- Unicidade (SKU, e-mail, slug, chave) e garantida pelo **banco**. A conferencia
  antes de gravar serve so para dar a mensagem certa.
- Escrita na API: `transaction.atomic` + `select_for_update` e releitura depois do lock
  (`Recurso.obter_para_escrita`).

## 9. Verificacao

```powershell
python -m pytest                              # todos os testes
ruff check .
python scripts/check_tamanho_de_arquivo.py    # regra das 200 linhas
python manage.py check
python manage.py makemigrations --check --dry-run
```
