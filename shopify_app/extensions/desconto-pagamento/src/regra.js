// Regra do desconto por forma de pagamento, sem nada da Shopify: testavel com
// `node --test`.
//
// Metafield do produto (vem do StarHub, apps/shopify/envio/produtos_descontos.py):
//   [{"tipo": "preco", "valor": "1200.00", "formas": ["Appmax Pix"], "handles": ["..."]}]
// Atributo do checkout (extensao pagamento-escolhido): handle do pagamento escolhido.
//
// Conta em centavos inteiros (nunca float): o bloco do tema faz a mesma conta em Liquid
// e o preco mostrado na pagina tem que bater com o do checkout, centavo por centavo.

export const ATRIBUTO = "_starhub_pagamento";

// "99.9" -> 9990; "7.5" -> 750. Texto invalido -> 0.
export function inteiro(texto, casas = 2) {
  const limpo = String(texto ?? "").trim();
  if (!/^\d+(\.\d+)?$/.test(limpo)) return 0;
  const [parte, fracao = ""] = limpo.split(".");
  return Number(parte) * 10 ** casas + Number(fracao.padEnd(casas, "0").slice(0, casas));
}

// Desconto por unidade em centavos.
// percentual: arredonda para baixo (o cliente nunca ganha mais que o anunciado e o
//   Liquid, com divisao inteira, chega no mesmo valor). 99,90 x 7,5% = 7,49.
// preco: preco final da unidade; variacao que ja custa menos que ele fica sem desconto.
export function descontoPorUnidade(precoCentavos, regra) {
  const valor = inteiro(regra?.valor);
  if (regra?.tipo === "percentual") {
    if (valor <= 0 || valor >= 10000) return 0;
    return Math.floor((precoCentavos * valor) / 10000);
  }
  if (regra?.tipo === "preco") {
    if (valor <= 0) return 0;
    return Math.max(precoCentavos - valor, 0);
  }
  return 0;
}

function reais(centavos) {
  return `${Math.floor(centavos / 100)}.${String(centavos % 100).padStart(2, "0")}`;
}

function regrasDaLinha(linha) {
  const lista = linha?.merchandise?.product?.descontosPagamento?.jsonValue;
  return Array.isArray(lista) ? lista : [];
}

// Duas regras na mesma forma (ex.: 5% e preco final): vale a que da mais desconto.
export function melhorDesconto(precoCentavos, regras, handle) {
  let melhor = { desconto: 0, regra: null };
  for (const regra of regras) {
    if (!Array.isArray(regra?.handles) || !regra.handles.includes(handle)) continue;
    const desconto = descontoPorUnidade(precoCentavos, regra);
    if (desconto > melhor.desconto) melhor = { desconto, regra };
  }
  return melhor;
}

function mensagem(regra) {
  const forma = (regra.formas ?? [])[0] ?? "pagamento";
  return regra.tipo === "percentual"
    ? `${(inteiro(regra.valor) / 100).toString().replace(".", ",")}% off no ${forma}`
    : `Preco especial no ${forma}`;
}

export function candidatos(entrada) {
  const carrinho = entrada?.cart ?? {};
  const handle = carrinho.pagamento?.value;
  if (!handle) return [];
  const resultado = [];
  for (const linha of carrinho.lines ?? []) {
    const preco = inteiro(linha?.cost?.amountPerQuantity?.amount);
    const { desconto, regra } = melhorDesconto(preco, regrasDaLinha(linha), handle);
    if (desconto <= 0) continue;
    resultado.push({
      message: mensagem(regra),
      targets: [{ cartLine: { id: linha.id } }],
      value: { fixedAmount: { amount: reais(desconto), appliesToEachItem: true } },
    });
  }
  return resultado;
}

export function executar(entrada) {
  const classes = entrada?.discount?.discountClasses ?? [];
  // Desconto criado sem a classe PRODUCT: a Shopify recusaria productDiscountsAdd.
  if (!classes.includes("PRODUCT")) return { operations: [] };
  const lista = candidatos(entrada);
  if (!lista.length) return { operations: [] };
  // ALL: cada linha marcada ganha o seu desconto; FIRST/MAXIMUM dariam a um item so.
  return { operations: [{ productDiscountsAdd: { candidates: lista, selectionStrategy: "ALL" } }] };
}
