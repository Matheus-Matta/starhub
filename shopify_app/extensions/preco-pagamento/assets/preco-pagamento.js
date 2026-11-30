// Atualiza o preco de cada forma de pagamento quando o cliente troca a variacao, e
// avisa o tema.
//
// O tema descobre o desconto de tres jeitos (use o que for mais facil no seu tema):
// 1. Liquid: product.metafields.starhub.descontos_pagamento.value (lista de regras).
// 2. CSS: a classe "starhub-tem-desconto-pagamento" no <html> quando a pagina tem o bloco.
// 3. JS: o evento "starhub:pagamento" em document, com
//    { variante, preco, regras: [{ tipo, formas, desconto, precoFinal }] } em centavos.
//
// Conta igual a do checkout (extensions/desconto-pagamento/src/regra.js), em centavos.
(function () {
  function descontoPorUnidade(preco, tipo, valor) {
    if (tipo === "percentual") {
      return valor > 0 && valor < 10000 ? Math.floor((preco * valor) / 10000) : 0;
    }
    if (tipo === "preco") return valor > 0 ? Math.max(preco - valor, 0) : 0;
    return 0;
  }

  function iniciar(caixa) {
    if (caixa.dataset.starhubPronto) return;
    caixa.dataset.starhubPronto = "1";
    const formato = new Intl.NumberFormat(document.documentElement.lang || "pt-BR",
      { style: "currency", currency: caixa.dataset.moeda || "BRL" });
    const dinheiro = (centavos) => formato.format(centavos / 100);
    let precos = {};
    try {
      precos = JSON.parse(caixa.querySelector("[data-starhub-pagamento-precos]").textContent);
    } catch (erro) {
      return;
    }
    const regras = Array.from(caixa.querySelectorAll("[data-starhub-pagamento-regra]"));
    const secao = caixa.closest("section, .shopify-section") || document;
    let ultima = null;

    function aplicar(variante) {
      const preco = precos[variante];
      if (preco === undefined || variante === ultima) return;
      ultima = variante;
      const detalhes = regras.map((linha) => {
        const { tipo, formas, percentual } = linha.dataset;
        const desconto = descontoPorUnidade(preco, tipo, Number(linha.dataset.valor));
        const precoFinal = preco - desconto;
        linha.hidden = desconto <= 0;
        linha.querySelector("[data-starhub-pagamento-texto]").textContent = caixa.dataset.modelo
          .replace("[preco]", dinheiro(precoFinal)).replace("[formas]", formas);
        linha.querySelector("[data-starhub-pagamento-selo]").textContent = tipo === "percentual"
          ? caixa.dataset.seloPercentual.replace("[percentual]", percentual)
          : caixa.dataset.seloPreco.replace("[economia]", dinheiro(desconto));
        return { tipo, formas, desconto, precoFinal };
      });
      document.dispatchEvent(new CustomEvent("starhub:pagamento", {
        detail: { variante: Number(variante), preco, regras: detalhes },
      }));
    }

    function varianteAtual() {
      const campo = secao.querySelector('form[action*="/cart/add"] [name="id"]')
        || document.querySelector('form[action*="/cart/add"] [name="id"]');
      return (campo && campo.value) || new URLSearchParams(location.search).get("variant");
    }

    function conferir() {
      const variante = varianteAtual();
      if (variante) aplicar(String(variante));
    }

    // Cada tema troca a variacao de um jeito: change no campo id, troca da URL
    // (?variant=) ou o campo trocado por outro HTML. Os tres caem em conferir().
    document.addEventListener("change", conferir, true);
    new MutationObserver(conferir).observe(secao, {
      subtree: true, childList: true, attributes: true, attributeFilter: ["value"],
    });
    window.addEventListener("popstate", conferir);
    conferir();
  }

  function iniciarTodos() {
    const caixas = document.querySelectorAll("[data-starhub-pagamento]");
    if (caixas.length) document.documentElement.classList.add("starhub-tem-desconto-pagamento");
    caixas.forEach(iniciar);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarTodos);
  } else {
    iniciarTodos();
  }
  // Editor de tema: bloco adicionado ou movido sem recarregar a pagina.
  document.addEventListener("shopify:section:load", iniciarTodos);
})();
