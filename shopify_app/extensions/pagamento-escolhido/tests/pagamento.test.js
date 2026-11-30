// Atributo do pagamento: segue a forma escolhida e barra o atributo de outra antes de pagar.
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ATRIBUTO, bloqueio, handleEscolhido, mudanca, situacao, valorAtual,
} from "../src/pagamento.js";

test("pega o handle da forma escolhida", () => {
  assert.equal(handleEscolhido([{ type: "offsite", handle: "h-pix" }]), "h-pix");
  assert.equal(handleEscolhido([]), "");
  assert.equal(handleEscolhido(undefined), "");
});

test("grava o handle ao escolher e troca ao mudar, sem regravar o mesmo valor", () => {
  assert.deepEqual(mudanca("h-pix", ""), { type: "updateAttribute", key: ATRIBUTO,
    value: "h-pix" });
  assert.deepEqual(mudanca("h-cartao", "h-pix"), { type: "updateAttribute", key: ATRIBUTO,
    value: "h-cartao" });
  assert.equal(mudanca("h-pix", "h-pix"), null);
  assert.deepEqual(mudanca("", "h-pix"), { type: "removeAttribute", key: ATRIBUTO });
  assert.equal(mudanca("", ""), null);
});

test("atributo de outra forma bloqueia o pagamento", () => {
  // Defeito que impede: atributo do Pix gravado no carrinho e pagamento no cartao.
  assert.equal(bloqueio("h-cartao", "h-pix").behavior, "block");
  assert.equal(bloqueio("h-pix", "h-pix").behavior, "allow");
  assert.equal(bloqueio("h-pix", "").behavior, "allow");
});

test("le o atributo atual e a situacao do desconto no carrinho", () => {
  assert.equal(valorAtual([{ key: "x", value: "1" }, { key: ATRIBUTO, value: "h" }]), "h");
  const item = (value) => ({ metafield: { namespace: "starhub", key: "descontos_pagamento",
    value } });
  const regras = JSON.stringify([{ formas: ["Appmax Pix"], handles: ["h-pix"] }]);
  assert.deepEqual(situacao([item("[]"), item(regras)], "h-pix"),
    { temDesconto: true, aplicado: true, formas: ["Appmax Pix"] });
  assert.equal(situacao([item(regras)], "h-cartao").aplicado, false);
  assert.equal(situacao([item("quebrado")], "h-pix").temDesconto, false);
});
