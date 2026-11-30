// Mantem o atributo do checkout igual ao pagamento escolhido. Sem nada da Shopify:
// testavel com `node --test`. A Function desconto-pagamento le o mesmo atributo e o StarHub
// aprende, pelo pedido, que handle e qual forma (apps/shopify/formas_pagamento.py).

export const ATRIBUTO = "_starhub_pagamento";

// Handle do pagamento escolhido (o primeiro: cartao-presente + Pix usa o do Pix so se
// vier primeiro; a Shopify lista o principal antes).
export function handleEscolhido(selecionados) {
  const opcao = (selecionados ?? []).find((item) => item?.handle);
  return opcao ? String(opcao.handle) : "";
}

export function valorAtual(atributos) {
  return (atributos ?? []).find((atributo) => atributo?.key === ATRIBUTO)?.value ?? "";
}

// null = nada a mudar; evita gravar o mesmo valor a cada render (cada gravacao roda a
// Function de novo e recalcula o checkout).
export function mudanca(handle, atual) {
  if (handle && atual !== handle) return { type: "updateAttribute", key: ATRIBUTO, value: handle };
  if (!handle && atual) return { type: "removeAttribute", key: ATRIBUTO };
  return null;
}

// Ultima barreira antes de pagar: atributo de uma forma com outra escolhida daria o
// desconto errado (ex.: atributo gravado pelo carrinho com /cart/update.js).
export function bloqueio(handle, atual) {
  if (!atual || atual === handle) return { behavior: "allow" };
  return {
    behavior: "block",
    reason: "desconto de outra forma de pagamento",
    errors: [{ message: "O total ainda esta sendo atualizado para a forma de pagamento "
      + "escolhida. Aguarde um instante e tente de novo." }],
  };
}

function regrasDe(entrada) {
  const { namespace, key, value } = entrada?.metafield ?? {};
  if (namespace !== "starhub" || key !== "descontos_pagamento") return [];
  try {
    const lista = typeof value === "string" ? JSON.parse(value) : value;
    return Array.isArray(lista) ? lista : [];
  } catch {
    return [];
  }
}

// { temDesconto, aplicado }: ha item com regra no carrinho; a forma escolhida tem regra.
export function situacao(metafields, handle) {
  const regras = (metafields ?? []).flatMap(regrasDe);
  return {
    temDesconto: regras.length > 0,
    aplicado: Boolean(handle) && regras.some((regra) => (regra?.handles ?? []).includes(handle)),
    formas: [...new Set(regras.flatMap((regra) => regra?.formas ?? []))],
  };
}
