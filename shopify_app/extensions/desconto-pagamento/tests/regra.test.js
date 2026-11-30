// Regra do desconto por pagamento: so os itens com regra, so na forma escolhida.
import assert from "node:assert/strict";
import { test } from "node:test";

import { descontoPorUnidade, executar, inteiro, melhorDesconto } from "../src/regra.js";

const PIX = { tipo: "preco", valor: "1200.00", formas: ["Appmax Pix"], handles: ["h-pix"] };
const BOLETO = { tipo: "percentual", valor: "5.00", formas: ["Appmax Boleto"],
  handles: ["h-boleto"] };

function linha(id, preco, regras) {
  return {
    id, quantity: 1, cost: { amountPerQuantity: { amount: preco } },
    merchandise: { __typename: "ProductVariant", product: {
      descontosPagamento: regras === undefined ? null : { jsonValue: regras } } },
  };
}

function entrada({ pagamento = "h-pix", linhas, classes = ["PRODUCT"] }) {
  return {
    cart: { pagamento: pagamento ? { value: pagamento } : null, lines: linhas },
    discount: { discountClasses: classes },
  };
}

function valores(saida) {
  return saida.operations[0].productDiscountsAdd.candidates.map((c) => [
    c.targets[0].cartLine.id, c.value.fixedAmount.amount]);
}

test("preco final: 1400 sai por 1200 no Pix, so no item com a regra", () => {
  // Defeito que impede: desconto no pedido inteiro, dando o Pix a item sem regra.
  const saida = executar(entrada({ linhas: [
    linha("mesa", "1400.00", [PIX, BOLETO]), linha("cadeira", "80.00", []),
    linha("sofa", "50.00"),
  ] }));
  assert.deepEqual(valores(saida), [["mesa", "200.00"]]);
  const candidato = saida.operations[0].productDiscountsAdd.candidates[0];
  assert.equal(candidato.value.fixedAmount.appliesToEachItem, true);
  assert.equal(saida.operations[0].productDiscountsAdd.selectionStrategy, "ALL");
});

test("outra forma usa a regra dela: 5% no boleto", () => {
  const saida = executar(entrada({ pagamento: "h-boleto", linhas: [
    linha("mesa", "1400.00", [PIX, BOLETO]),
  ] }));
  assert.deepEqual(valores(saida), [["mesa", "70.00"]]);
});

test("forma sem regra ou sem pagamento escolhido nao desconta", () => {
  // Defeito que impede: desconto no cartao porque o produto tem regra de Pix.
  for (const pagamento of [null, "", "h-cartao"]) {
    const saida = executar(entrada({ pagamento, linhas: [linha("mesa", "1400", [PIX])] }));
    assert.deepEqual(saida, { operations: [] });
  }
});

test("variacao que ja custa menos que o preco final fica sem desconto", () => {
  assert.equal(descontoPorUnidade(110000, PIX), 0);
  assert.equal(descontoPorUnidade(120000, PIX), 0);
  assert.equal(descontoPorUnidade(140000, PIX), 20000);
});

test("duas regras na mesma forma: vale a que da mais desconto", () => {
  const cinco = { ...BOLETO, handles: ["h-pix"] };
  assert.equal(melhorDesconto(140000, [cinco, PIX], "h-pix").desconto, 20000);
  assert.equal(melhorDesconto(125000, [cinco, PIX], "h-pix").desconto, 6250);
});

test("percentual quebrado arredonda para baixo, igual a conta do tema", () => {
  // 99,90 x 7,5% = 7,4925 -> 7,49 (o Liquid faz 9990 * 750 / 10000 = 749).
  const regra = { tipo: "percentual", valor: "7.5", handles: ["h-pix"] };
  assert.deepEqual(valores(executar(entrada({ linhas: [linha("a", "99.9", [regra])] }))),
    [["a", "7.49"]]);
});

test("desconto sem a classe PRODUCT ou regra invalida nao devolve operacao", () => {
  assert.deepEqual(executar(entrada({ classes: ["ORDER"], linhas: [linha("a", "1400", [PIX])] })),
    { operations: [] });
  assert.equal(descontoPorUnidade(10000, { tipo: "percentual", valor: "100" }), 0);
  assert.equal(descontoPorUnidade(10000, { tipo: "outro", valor: "5" }), 0);
  assert.equal(descontoPorUnidade(10000, { tipo: "preco", valor: "abc" }), 0);
  assert.equal(inteiro("-5"), 0);
  assert.equal(inteiro("12.345"), 1234);
});
