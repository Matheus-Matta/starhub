"""Excel do relatorio "Uso de cupons" no layout da planilha de cupons de influenciadora.

E a planilha que a loja montava a mao a partir do export de pedidos do WooCommerce: um
bloco por cupom (do pedido mais novo ao mais antigo), linha TOTAL com as vendas liquidas
do bloco e uma linha em branco entre blocos. Cupom com um pedido so nao tem linha TOTAL:
o proprio valor sai em negrito, como na planilha original.

Pedido com dois cupons entra no bloco de cada um: cada influenciadora ve a venda dela.
"""

from io import BytesIO

from django.db.models import Min
from django.db.models.functions import Coalesce, Lower
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.core.relatorios.base import local
from apps.loja.dinheiro import somar

COLUNAS = ["Data", "Pedido #", "Status", "Cliente", "Tipo de cliente", "Produto(s)",
           "Itens vendidos", "Cupom(ns)", "Vendas líquidas"]
DATA, VALOR = 1, len(COLUNAS)  # colunas da planilha (1 = A)
MOEDA = '"R$" #,##0.00'
MESES = ("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO",
         "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO")
NEGRITO = Font(bold=True)


def _titulo(de, ate):
    if de and ate and (de.year, de.month) == (ate.year, ate.month):
        return f"RELATÓRIO CUPOM - {MESES[de.month - 1]} {de.year}"
    if de or ate:
        partes = [d.strftime("%d/%m/%Y") if d else "..." for d in (de, ate)]
        return f"RELATÓRIO CUPOM - {partes[0]} A {partes[1]}"
    return "RELATÓRIO CUPOM - TODOS OS PEDIDOS"


def _quando(pedido):
    return pedido.placed_at or pedido.created_at


def _liquido(pedido):
    # "Vendas liquidas" do Woo: sem frete, sem imposto e sem o que foi devolvido.
    return (pedido.total - pedido.total_frete - pedido.total_impostos
            - pedido.total_reembolsado)


def _primeiras_compras(pedidos, anteriores):
    """Data da primeira compra de cada cliente (pelo cadastro, ou pelo e-mail sem ele)."""
    base = anteriores.order_by().annotate(quando=Coalesce("placed_at", "created_at"))
    clientes = {p.cliente_id for p in pedidos if p.cliente_id}
    emails = {p.email.casefold() for p in pedidos if not p.cliente_id and p.email}
    por_cliente = dict(base.filter(cliente_id__in=clientes).values("cliente_id")
                       .annotate(primeira=Min("quando")).values_list("cliente_id", "primeira"))
    por_email = dict(base.annotate(caixa=Lower("email")).filter(caixa__in=emails)
                     .values("caixa").annotate(primeira=Min("quando"))
                     .values_list("caixa", "primeira"))
    return por_cliente, por_email


def _tipo(pedido, primeiras):
    por_cliente, por_email = primeiras
    if pedido.cliente_id:
        primeira = por_cliente.get(pedido.cliente_id)
    else:
        primeira = por_email.get((pedido.email or "").casefold())
    return "Recorrente" if primeira and primeira < _quando(pedido) else "Novo"


def _blocos(pedidos, usos):
    grupos = {}
    for pedido in pedidos:
        # "BLACK10" e "black10" sao o mesmo cupom: o pedido entra uma vez no bloco.
        codigos = {}
        for codigo, _ in usos(pedido):
            codigos.setdefault(codigo.casefold(), codigo)
        pedido.codigos_cupom = ", ".join(codigos.values())
        for chave, codigo in codigos.items():
            grupos.setdefault(chave, (codigo, []))[1].append(pedido)
    for chave in sorted(grupos):
        codigo, lista = grupos[chave]
        yield codigo, sorted(lista, key=lambda p: (_quando(p), p.pk), reverse=True)


def _linha(pedido, primeiras):
    itens = list(pedido.itens.all())
    numero = int(pedido.number) if pedido.number.isdigit() else pedido.number
    return [local(_quando(pedido)), numero, pedido.get_status_display(),
            str(pedido.cliente) if pedido.cliente_id else pedido.email, _tipo(pedido, primeiras),
            ", ".join(f"{item.quantidade} × {item.nome}" for item in itens),
            sum(item.quantidade for item in itens), pedido.codigos_cupom, _liquido(pedido)]


def _cabecalho(aba, de, ate):
    aba.append([_titulo(de, ate)])
    aba.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(COLUNAS))
    aba["A1"].font = Font(bold=True, size=12)
    aba.append(COLUNAS)
    for celula in aba[2]:
        celula.font = NEGRITO
    aba.freeze_panes = "A3"


def _larguras(aba):
    for coluna in aba.iter_cols(min_row=2):
        maior = max(len(str(celula.value or "")) for celula in coluna)
        aba.column_dimensions[coluna[0].column_letter].width = min(maior + 2, 60)


def gerar(pedidos, usos, anteriores, de, ate):
    """pedidos: com cupom no periodo; anteriores: todos os pedidos que contam como compra."""
    pedidos = list(pedidos)
    primeiras = _primeiras_compras(pedidos, anteriores)
    livro = Workbook()
    aba = livro.active
    aba.title = "Cupons"
    _cabecalho(aba, de, ate)
    for indice, (_, lista) in enumerate(_blocos(pedidos, usos)):
        if indice:
            aba.append([])
        for pedido in lista:
            aba.append(_linha(pedido, primeiras))
            aba.cell(row=aba.max_row, column=DATA).number_format = "dd/mm/yyyy"
            aba.cell(row=aba.max_row, column=VALOR).number_format = MOEDA
        if len(lista) > 1:
            aba.append([None] * (VALOR - 2) + ["TOTAL", somar(_liquido(p) for p in lista)])
            aba.cell(row=aba.max_row, column=VALOR - 1).font = NEGRITO
            aba.cell(row=aba.max_row, column=VALOR).number_format = MOEDA
        aba.cell(row=aba.max_row, column=VALOR).font = NEGRITO
    _larguras(aba)
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
