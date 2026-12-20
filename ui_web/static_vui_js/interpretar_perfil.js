// Converte respostas faladas nos valores dos campos da criação de conta.
// Cada função devolve null quando não percebe, para a pergunta ser repetida.

const MESES = [
  "janeiro", "fevereiro", "marco", "abril", "maio", "junho",
  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
];

const NUMEROS = {
  primeiro: 1, um: 1, dois: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, sete: 7,
  oito: 8, nove: 9, dez: 10, onze: 11, doze: 12, treze: 13, catorze: 14, quatorze: 14,
  quinze: 15, dezasseis: 16, dezesseis: 16, dezassete: 17, dezessete: 17, dezoito: 18,
  dezanove: 19, dezenove: 19, vinte: 20, trinta: 30, quarenta: 40, cinquenta: 50,
  sessenta: 60, setenta: 70, oitenta: 80, noventa: 90, novecentos: 900,
};

const DIAS_ATRAS = { hoje: 0, ontem: 1, anteontem: 2 };

const simplificar = (texto) =>
  texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim();

export function interpretarNome(texto) {
  const nome = texto
    .trim()
    .replace(/^(olá[,\s]+)?((o\s+)?(meu\s+)?nome\s+é|(eu\s+)?chamo[-\s]me|(eu\s+)?sou)\s+((o|a)\s+)?/i, "")
    .replace(/[.,!?]+$/, "")
    .trim();
  if (!/\p{L}/u.test(nome) || nome.length > 80) return null;
  return nome.replace(/(^|[\s-])\p{L}/gu, (letra) => letra.toLocaleUpperCase("pt-PT"));
}

// "12", "doze" ou "mil novecentos e noventa e cinco"; ignora palavras soltas ("dia").
function lerNumero(parte) {
  let total = null;
  for (const palavra of parte.split(/\s+/)) {
    if (/^\d+[ºoª]?$/.test(palavra)) total = (total ?? 0) + parseInt(palavra, 10);
    else if (palavra === "mil") total = (total || 1) * 1000;
    else if (Object.hasOwn(NUMEROS, palavra)) total = (total ?? 0) + NUMEROS[palavra];
  }
  return total;
}

function paraISO(ano, mes, dia) {
  const data = new Date(Date.UTC(ano, mes - 1, dia));
  const existe = data.getUTCMonth() === mes - 1 && data.getUTCDate() === dia;
  return existe && ano >= 1900 ? data.toISOString().slice(0, 10) : null;
}

// `hoje` em AAAA-MM-DD. Sem ano falado, `anoOpcional` assume a data passada mais recente.
export function interpretarData(texto, hoje, anoOpcional = false) {
  const simples = simplificar(texto).replace(/[.,!?]+$/, "");
  const anoAtual = Number(hoje.slice(0, 4));

  const relativo = simples.split(/\s+/).find((p) => Object.hasOwn(DIAS_ATRAS, p));
  if (relativo) {
    const data = new Date(`${hoje}T00:00:00Z`);
    data.setUTCDate(data.getUTCDate() - DIAS_ATRAS[relativo]);
    return data.toISOString().slice(0, 10);
  }

  const partes = simples
    .replace(/^(\d{2})(\d{2})(\d{4})$/, "$1/$2/$3")
    .replace(new RegExp(`\\b(${MESES.join("|")})\\b`, "g"), "/$1/")
    .replace(/\b(de|do)\b|[-.]/g, "/")
    .replace(/(\d)\s+(?=\d)/g, "$1/")
    .split("/")
    .map((p) => p.trim())
    .map((p) => (MESES.includes(p) ? MESES.indexOf(p) + 1 : lerNumero(p)))
    .filter((n) => n !== null);

  if (partes.length !== 3 && !(anoOpcional && partes.length === 2)) return null;
  const [dia, mes, anoFalado] = partes;

  if (anoFalado === undefined) {
    const desteAno = paraISO(anoAtual, mes, dia);
    return desteAno && desteAno <= hoje ? desteAno : paraISO(anoAtual - 1, mes, dia);
  }
  let ano = anoFalado;
  if (ano < 100) ano += 2000 + ano > anoAtual ? 1900 : 2000;
  const data = paraISO(ano, mes, dia);
  return data && data <= hoje ? data : null;
}

export const querSaltar = (texto) =>
  /\b(nao sei|nao me lembro|saltar|passar|nenhuma)\b/.test(simplificar(texto));
