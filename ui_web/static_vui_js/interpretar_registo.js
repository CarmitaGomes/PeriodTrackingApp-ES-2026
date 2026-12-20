// Interpreta as respostas faladas do registo diário.
// Cada função devolve null quando a resposta é ambígua, para a pergunta ser repetida.

export const ESCALA = ["Ausente", "Ligeiro", "Moderado", "Severo"];
const PADROES = [/\bausente|\bnenhum/, /\bligeir/, /\bmoderad/, /\bsever/];

// Palavras das designações que não identificam o sintoma.
const GENERICAS = ["falta", "alteracoes", "desconforto"];

const simplificar = (texto) =>
  texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

export function interpretarIntensidade(texto) {
  const simples = simplificar(texto);
  const encontradas = ESCALA.filter((_, i) => PADROES[i].test(simples));
  return encontradas.length === 1 ? encontradas[0] : null;
}

// O início da palavra basta, para aceitar "cólica" ou "digestão".
const raizes = (designacao) =>
  simplificar(designacao)
    .split(/\s+/)
    .filter((p) => p.length > 4 && !GENERICAS.includes(p))
    .map((p) => p.slice(0, 5));

// Resposta a "quer alterar algum sintoma ou guardar?".
// Devolve { acao: "guardar" | "alterar" | "parar", codigo? }.
export function interpretarAcaoFinal(texto, sintomas) {
  const palavras = simplificar(texto).split(/[^a-z0-9]+/);
  const comeca = (...inicios) => palavras.some((p) => inicios.some((i) => p.startsWith(i)));

  const nomeados = sintomas.filter(({ designacao }) => comeca(...raizes(designacao)));
  const guardar = comeca("guard", "regist", "confirm", "submet");
  const alterar = palavras.some((p) => ["alterar", "altera", "mudar", "corrigir"].includes(p));
  const negar = palavras.includes("nao");

  // Guardar exige uma resposta inequívoca: "não guardes" ou "alterar ou guardar" não servem.
  if (guardar) {
    return alterar || negar || nomeados.length ? null : { acao: "guardar" };
  }
  if (nomeados.length === 1) return { acao: "alterar", codigo: nomeados[0].codigo };
  if (nomeados.length > 1) return null;
  if (alterar && !negar) return { acao: "alterar" };
  if (comeca("cancel", "parar", "sair")) return { acao: "parar" };
  return null;
}
