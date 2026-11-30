// Roda um GraphQL da pasta scripts/ na loja com o token do proprio app.
//
// Por que nao `shopify app execute`: o CLI so acha loja de desenvolvimento/teste da
// organizacao; loja de producao da erro "Could not find store". O client credentials
// grant vale para app do Dev Dashboard instalado em loja da mesma organizacao.
//
// Uso (PowerShell):
//   $env:SHOPIFY_CLIENT_SECRET = "segredo do Dev Dashboard > app > Configuracoes"
//   node scripts/executar.mjs --store loja.myshopify.com --query scripts/x.graphql [--variables scripts/x.json]
// O segredo fica so na variavel do terminal: nunca grave em arquivo do projeto.
import { readFileSync } from "node:fs";

const VERSAO_API = "2026-10";

// process.exit logo apos um fetch derruba o Node no Windows (assert do libuv): a saida
// e por excecao e exitCode, deixando o processo terminar sozinho.
class Parada extends Error {}

function parar(mensagem) {
  throw new Parada(mensagem);
}

function argumento(nome) {
  const i = process.argv.indexOf(`--${nome}`);
  return i > -1 ? process.argv[i + 1] : undefined;
}

async function principal() {
  const loja = (argumento("store") || "").replace(/^https?:\/\//, "").replace(/\/.*$/, "");
  const consulta = argumento("query");
  const variaveis = argumento("variables");
  if (!loja.endsWith(".myshopify.com")) parar("informe --store sua-loja.myshopify.com");
  if (!consulta) parar("informe --query scripts/arquivo.graphql");

  const toml = readFileSync("shopify.app.toml", "utf8");
  const clientId = (toml.match(/^client_id\s*=\s*"([^"]+)"/m) || [])[1];
  if (!clientId) parar("client_id vazio no shopify.app.toml: rode `shopify app config link`.");
  const segredo = process.env.SHOPIFY_CLIENT_SECRET;
  if (!segredo) {
    parar("defina o segredo do app antes: $env:SHOPIFY_CLIENT_SECRET = \"...\" "
      + "(Dev Dashboard > StarHub Checkout > Configuracoes > Segredo).");
  }

  const resposta = await fetch(`https://${loja}/admin/oauth/access_token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "client_credentials", client_id: clientId, client_secret: segredo,
    }),
  });
  if (!resposta.ok) {
    const texto = await resposta.text();
    // A Shopify responde erro de OAuth em pagina HTML: so a frase do motivo interessa.
    const motivo = (texto.match(/Oauth error[^<]*/i) || [texto.slice(0, 300)])[0].trim();
    parar(`a loja recusou o token (${resposta.status}): ${motivo}\n`
      + `Confira se o app esta instalado nesta loja e se o segredo e do app com client_id ${clientId}.`);
  }
  const { access_token: token } = await resposta.json();

  const api = await fetch(`https://${loja}/admin/api/${VERSAO_API}/graphql.json`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Shopify-Access-Token": token },
    body: JSON.stringify({
      query: readFileSync(consulta, "utf8"),
      variables: variaveis ? JSON.parse(readFileSync(variaveis, "utf8")) : {},
    }),
  });
  const dados = await api.json();
  console.log(JSON.stringify(dados, null, 2));

  const erros = [...(dados.errors || [])];
  for (const resultado of Object.values(dados.data || {})) {
    erros.push(...((resultado && resultado.userErrors) || []));
  }
  if (!api.ok || erros.length) parar("a Shopify devolveu erro (ver acima).");
}

try {
  await principal();
} catch (erro) {
  if (!(erro instanceof Parada)) throw erro;
  console.error(`\nERRO: ${erro.message}\n`);
  process.exitCode = 1;
}
