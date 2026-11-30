// Ponto de entrada da Function (target cart.lines.discounts.generate.run).
// A regra fica em regra.js para rodar nos testes sem o runtime da Shopify.
import { executar } from "./regra.js";

export function cartLinesDiscountsGenerateRun(input) {
  return executar(input);
}
