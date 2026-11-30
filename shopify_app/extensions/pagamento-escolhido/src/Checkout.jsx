// Passo de pagamento (abaixo da lista de formas de pagamento). Mantem o atributo
// _starhub_pagamento com o handle do pagamento escolhido; a Function desconto-pagamento le
// esse atributo e desconta so os itens com regra para essa forma.
import "@shopify/ui-extensions/preact";
import { render } from "preact";
import { useEffect } from "preact/hooks";

import { bloqueio, handleEscolhido, mudanca, situacao, valorAtual } from "./pagamento.js";

export default async () => {
  render(<PagamentoEscolhido />, document.body);
};

function PagamentoEscolhido() {
  const configuracao = shopify.settings.value;
  const handle = handleEscolhido(shopify.selectedPaymentOptions.value);
  const atual = valorAtual(shopify.attributes.value);
  const { temDesconto, aplicado, formas } = situacao(shopify.appMetafields.value, handle);

  useEffect(() => {
    const alteracao = mudanca(handle, atual);
    if (alteracao) shopify.applyAttributeChange(alteracao);
  }, [handle, atual]);

  useEffect(() => {
    let desligar;
    shopify.buyerJourney
      .intercept(({ canBlockProgress }) => (canBlockProgress ? bloqueio(handle, atual)
        : { behavior: "allow" }))
      .then((teardown) => { desligar = teardown; });
    return () => desligar?.();
  }, [handle, atual]);

  const convite = (configuracao.texto_convite || "").replace("[formas]", formas.join(", "));
  return (
    <s-stack gap="base">
      {temDesconto && !aplicado && convite ? <s-banner tone="info">{convite}</s-banner> : null}
      {aplicado && configuracao.texto_aplicado ? (
        <s-banner tone="success">{configuracao.texto_aplicado}</s-banner>
      ) : null}
    </s-stack>
  );
}
