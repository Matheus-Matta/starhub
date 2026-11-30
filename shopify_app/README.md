# StarHub Checkout (app da Shopify)

App proprio da loja que da **desconto por forma de pagamento so nos produtos com regra
no StarHub**, mostra o **preco em cada forma na pagina do produto** e entrega os dados
ao tema para ele trocar o layout.

Nao passa pela revisao da Shopify App Store: o app e de **distribuicao personalizada**,
instalado so na loja da sua organizacao. A Shopify exige loja **Plus** para Function e
extensao no passo de pagamento em app personalizado (loja de desenvolvimento tambem
funciona, para testar).

## Como funciona (exemplo)

Mesa de R$ 1.400,00 e Cadeira de R$ 80,00 (sem regra) no carrinho.

1. No StarHub, Produtos > Mesa > **Desconto por forma de pagamento**:
   - regra 1: formas **Appmax Pix**, tipo **Preco final**, valor **1200**;
   - regra 2: formas **Appmax Boleto** e **PagBank - PIX e Boleto**, tipo **Percentual**,
     valor **5**.

   As formas saem de um multi-select: os nomes vem da Shopify, ninguem digita.
2. O produto vai para a Shopify com o metafield `starhub.descontos_pagamento`:
   ```json
   [{"tipo": "preco", "valor": "1200.00", "formas": ["Appmax Pix"], "handles": ["1a2b..."]},
    {"tipo": "percentual", "valor": "5.00",
     "formas": ["Appmax Boleto", "PagBank - PIX e Boleto"], "handles": ["3c4d..."]}]
   ```
3. Pagina da Mesa (bloco **Preco no pagamento**): `R$ 1.200,00 no Appmax Pix` e
   `R$ 1.330,00 no Appmax Boleto ou PagBank - PIX e Boleto`.
4. Checkout: o cliente escolhe Appmax Pix. A extensao `pagamento-escolhido` grava o
   codigo (handle) do pagamento no atributo `_starhub_pagamento`; a Function
   `desconto-pagamento` acha a regra com esse handle e desconta R$ 200,00 **so na Mesa**.
   Total: R$ 1.280,00. Trocou para cartao: a Mesa volta a R$ 1.400,00.

Conta em centavos inteiros, igual no tema e no checkout:
- preco final: desconto = preco - valor. Variacao que ja custa menos que o valor fica
  sem desconto (o preco final vale para todas as variacoes do produto).
- percentual: arredonda o desconto para baixo. R$ 99,90 com 7,5% = R$ 7,49 de desconto.
- duas regras para a mesma forma: vale a que da mais desconto.

## De onde vem cada forma (sem digitar)

A Shopify nao tem consulta que liste as formas do checkout com o nome. O StarHub junta
os dois lados pelos pedidos:

| O que | De onde | Quando |
| --- | --- | --- |
| Nome (`Appmax Pix`) | `paymentGatewayNames` dos pedidos da Shopify | botao **Buscar na Shopify** (Loja > Formas de pagamento) e cada pedido novo |
| Handle do checkout | atributo `_starhub_pagamento` que a extensao grava no pedido | primeiro pedido feito com aquela forma, depois do app instalado |

Na lista **Loja > Formas de pagamento** a coluna "no checkout" mostra
`Pronta` ou `Aguardando 1 pedido com esta forma`. Enquanto aguarda, a pagina do produto
ja mostra o preco, mas o checkout ainda nao desconta. Para liberar logo: faca um pedido
de teste com cada forma (um Pix gerado e nao pago serve) e cancele depois. Quando o
handle chega, os produtos com regra naquela forma vao de novo para a Shopify sozinhos.

## Pecas

| Pasta | O que e |
| --- | --- |
| `extensions/desconto-pagamento/` | Shopify Function (desconto de produto). Regra em `src/regra.js`. |
| `extensions/pagamento-escolhido/` | Extensao abaixo da lista de pagamentos. Regra em `src/pagamento.js`. |
| `extensions/preco-pagamento/` | Bloco de tema "Preco no pagamento" da pagina do produto. |
| `scripts/` | GraphQL para criar e listar o desconto automatico. |

## Instalar (uma vez)

Precisa de Node 20+ e do Shopify CLI (`npm install -g @shopify/cli`).

1. **Criar o app** no [Dev Dashboard](https://dev.shopify.com/dashboard) com a mesma
   organizacao dona da loja. Nome: "StarHub Checkout".
2. Nesta pasta:
   ```powershell
   cd shopify_app
   npm install
   shopify app config link      # escolha o app criado; preenche o client_id
   npm test                     # testes da Function e da extensao
   npm run deploy               # envia Function, extensao e bloco do tema
   ```
3. **Instalar o app na loja**: Dev Dashboard > app > Distribuicao > Personalizada >
   dominio `sua-loja.myshopify.com` > abra o link de instalacao e aceite os escopos.
4. **Criar o desconto automatico** (liga a Function ao checkout):
   O script usa o token do proprio app (client credentials): pegue o segredo em Dev
   Dashboard > app > Configuracoes e deixe so na variavel do terminal, nunca em arquivo.
   (`shopify app execute` nao serve: so acha loja de desenvolvimento.)
   ```powershell
   $env:SHOPIFY_CLIENT_SECRET = "segredo-do-app"
   npm run criar-desconto -- --store sua-loja.myshopify.com
   npm run ver-desconto -- --store sua-loja.myshopify.com   # confere que ficou ACTIVE
   ```
   Uma vez so: rodar de novo cria um segundo desconto igual. Ele aparece em Shopify >
   Descontos como "Desconto por forma de pagamento" (la da para pausar ou apagar).
5. **Checkout**: Shopify > Configuracoes > Checkout > Personalizar > passo
   **Pagamento** > Adicionar bloco do app > **Pagamento escolhido**. Textos opcionais:
   convite (`Pague com [formas] e ganhe desconto`) e aviso de desconto aplicado.
6. **Tema**: Loja virtual > Temas > Personalizar > modelo de produto > Adicionar bloco >
   **Preco no pagamento**, logo abaixo do preco.
7. **StarHub**: Loja > Formas de pagamento > **Buscar na Shopify**. Depois faca um
   pedido de teste por forma com desconto (ver a secao acima).

## Uso no dia a dia

No produto do StarHub, secao **Desconto por forma de pagamento**: adicione a regra,
escolha as formas, o tipo e o valor, e salve. O produto vai para a Shopify com o
metafield e pronto. Apagou a regra: o hub grava `[]` e o desconto sai da loja.

## Layout diferente no tema

O metafield `starhub.descontos_pagamento` e uma lista; cada item tem `tipo`
(`preco` ou `percentual`), `valor` (texto, `"1200.00"`), `formas` (nomes) e `handles`.

```liquid
{%- comment -%} 1. Liquid, em qualquer secao ou card de produto {%- endcomment -%}
{%- assign regras = product.metafields.starhub.descontos_pagamento.value -%}
{%- if regras.size > 0 -%}
  {%- for regra in regras -%}
    {%- liquid
      assign valor = regra.valor | times: 100 | round
      assign desconto = 0
      if regra.tipo == 'percentual'
        assign desconto = product.price | times: valor | divided_by: 10000
      elsif product.price > valor
        assign desconto = product.price | minus: valor
      endif
    -%}
    {%- if desconto > 0 -%}
      <p class="preco-forma">{{ product.price | minus: desconto | money }} no {{ regra.formas | join: ' ou ' }}</p>
    {%- endif -%}
  {%- endfor -%}
{%- endif -%}
```

```css
/* 2. CSS: o bloco poe a classe starhub-tem-desconto-pagamento no <html> */
.starhub-tem-desconto-pagamento .price { opacity: .7; }
```

```js
// 3. JS: evento a cada troca de variacao (valores em centavos)
document.addEventListener("starhub:pagamento", (e) => console.log(e.detail));
// { variante: 4455, preco: 140000,
//   regras: [{ tipo: "preco", formas: "Appmax Pix", desconto: 20000, precoFinal: 120000 }] }
```

Use sempre a conta do exemplo 1 (centavos e divisao inteira): outra conta pode dar um
centavo diferente do checkout.

## Limites

- **Checkout expresso** (Shop Pay, Apple Pay, Google Pay pelos botoes rapidos) pula o
  passo de pagamento: a extensao nao roda e nao ha desconto. Se o atributo de uma forma
  chegar num pedido pago com outra, o StarHub registra no log
  `apps.shopify.formas_pagamento`: `Pedido #...: desconto de pagamento pelo handle ...,
  mas pago com ...`.
- **Pix e boleto no mesmo metodo** (ex.: "PagBank - PIX e Boleto"): a Shopify ve um
  pagamento so; regra nele vale para os dois.
- O desconto por pagamento **nao soma** com outro desconto de produto no mesmo item
  (`productDiscounts: false` no `criar-desconto.json`): vale o maior. Soma com cupom do
  pedido e frete gratis.
- O hub e a fonte das regras: editar o metafield direto na Shopify vale ate o proximo
  envio do produto.
