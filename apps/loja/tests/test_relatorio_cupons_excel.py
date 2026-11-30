"""Excel do "Uso de cupons" no layout da planilha de cupons de influenciadora da loja."""

from datetime import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.loja.models import Cliente, ItemPedido, Pedido

pytestmark = pytest.mark.django_db
BASE = reverse("admin:relatorio", args=["uso-cupons"])
OUTUBRO = BASE + "?de=2026-10-01&ate=2026-10-31&formato=xlsx"
CABECALHO = ["Data", "Pedido #", "Status", "Cliente", "Tipo de cliente", "Produto(s)",
             "Itens vendidos", "Cupom(ns)", "Vendas líquidas"]


def _pedido(numero, dia, cupons, total="100.00", itens=(("Mesa", 1),), mes=10, **campos):
    pedido = Pedido.objects.create(
        number=numero, total=Decimal(total), status=Pedido.Status.CONCLUIDO,
        email=campos.pop("email", f"{numero}@cliente.test"),
        placed_at=timezone.make_aware(datetime(2026, mes, dia, 15, 0)),
        linhas_cupom=[{"id": i, "code": c, "discount": "10.00", "meta_data": []}
                      for i, c in enumerate(cupons, start=1)],
        **campos,
    )
    for nome, quantidade in itens:
        ItemPedido.objects.create(pedido=pedido, nome=nome, quantidade=quantidade)
    return pedido


def _aba(cliente, url=OUTUBRO):
    livro = load_workbook(BytesIO(cliente.get(url).content))
    return livro.worksheets[0]


def _valores(aba):
    return [list(linha) for linha in aba.iter_rows(min_row=3, values_only=True)]


def test_um_bloco_por_cupom_com_total_e_linha_em_branco_entre_blocos(admin_logado):
    """Layout da planilha da loja: titulo, cabecalho, blocos por cupom e TOTAL."""
    _pedido("11865", 20, ["saramaxxx"], total="749.99")
    _pedido("11798", 25, ["saramaxxx"], total="548.00")
    _pedido("10745", 12, ["femaxxx"], total="648.00")

    aba = _aba(admin_logado)

    assert aba["A1"].value == "RELATÓRIO CUPOM - OUTUBRO 2026"
    assert "A1:I1" in [str(faixa) for faixa in aba.merged_cells.ranges]
    assert [celula.value for celula in aba[2]] == CABECALHO
    linhas = _valores(aba)
    # Cupom em ordem alfabetica; dentro dele, do pedido mais novo ao mais antigo.
    assert [(linha[1], linha[7]) for linha in linhas] == [
        (10745, "femaxxx"), (None, None), (11798, "saramaxxx"), (11865, "saramaxxx"),
        (None, "TOTAL")]
    total = linhas[-1]
    assert total[7] == "TOTAL" and Decimal(str(total[8])) == Decimal("1297.99")
    assert aba.cell(row=7, column=9).font.b and aba.cell(row=7, column=8).font.b


def test_cupom_com_um_pedido_so_tem_o_valor_em_negrito_e_sem_linha_total(admin_logado):
    _pedido("11127", 15, ["rafaelamaxxx"], total="1099.99")

    aba = _aba(admin_logado)

    assert _valores(aba) == [[datetime(2026, 10, 15, 15, 0), 11127, "Concluido",
                              "11127@cliente.test", "Novo", "1 × Mesa", 1, "rafaelamaxxx", 1099.99]]
    assert aba["I3"].font.b
    assert aba["A3"].number_format == "dd/mm/yyyy"
    assert aba["I3"].number_format == '"R$" #,##0.00'


def test_vendas_liquidas_tiram_frete_imposto_e_reembolso(admin_logado):
    """Vendas liquidas do Woo: o influenciador nao ganha sobre frete nem devolucao."""
    _pedido("9001", 3, ["femaxxx"], total="1000.00", total_frete=Decimal("80.00"),
            total_impostos=Decimal("20.00"), total_reembolsado=Decimal("100.00"),
            itens=(("Guarda roupa", 1), ("Colchao", 2)))

    linha = _valores(_aba(admin_logado))[0]

    assert Decimal(str(linha[8])) == Decimal("800.00")
    assert linha[5] == "1 × Guarda roupa, 2 × Colchao"
    assert linha[6] == 3


def test_tipo_de_cliente_e_recorrente_quando_ja_comprou_antes(admin_logado):
    """Pedido anterior sem cupom tambem conta: o cliente ja era da loja."""
    tati = Cliente.objects.create(nome="Tati", sobrenome="Oliveira", email="tati@cliente.test")
    _pedido("8000", 5, [], mes=9, cliente=tati)
    _pedido("8001", 10, ["euquerodesconto"], cliente=tati)
    _pedido("8002", 11, ["euquerodesconto"], email="nova@cliente.test")
    _pedido("8003", 12, ["euquerodesconto"], email="NOVA@cliente.test")

    linhas = {linha[1]: linha for linha in _valores(_aba(admin_logado)) if linha[1]}

    assert linhas[8001][3:5] == ["Tati Oliveira", "Recorrente"]
    assert linhas[8002][4] == "Novo"
    assert linhas[8003][4] == "Recorrente"  # mesmo e-mail, outra caixa


def test_pedido_com_dois_cupons_entra_no_bloco_de_cada_um(admin_logado):
    _pedido("7001", 8, ["femaxxx", "saramaxxx"])

    linhas = _valores(_aba(admin_logado))

    assert [(linha[1], linha[7]) for linha in linhas] == [
        (7001, "femaxxx, saramaxxx"), (None, None), (7001, "femaxxx, saramaxxx")]


def test_titulo_com_as_datas_quando_o_periodo_passa_de_um_mes(admin_logado):
    aba = _aba(admin_logado, BASE + "?de=2026-10-15&ate=2026-11-14&formato=xlsx")

    assert aba["A1"].value == "RELATÓRIO CUPOM - 15/10/2026 A 14/11/2026"
