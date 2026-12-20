// Criação de conta: preenchimento tátil ou por voz, campo a campo.

import { cliente, mostrarEstado } from "./comum.js";
import { interpretarData, interpretarNome, querSaltar } from "./interpretar_perfil.js";

const MS_VALOR_VISIVEL = 800; // mostra o valor reconhecido antes de avançar

const formulario = document.getElementById("form-perfil");
const estado = document.getElementById("estado");
const botaoRetomar = document.getElementById("botao-retomar-voz");
const { primeiroNome, dataNascimento, dataReferenciaCiclo, vozAtiva } = formulario.elements;

const PERGUNTAS = [
  {
    entrada: primeiroNome,
    texto: "Qual é o seu nome?",
    interpretar: interpretarNome,
  },
  {
    entrada: dataNascimento,
    texto: "Qual é a sua data de nascimento? Diga o dia, o mês e o ano.",
    interpretar: (resposta) => interpretarData(resposta, dataNascimento.max),
  },
  {
    entrada: dataReferenciaCiclo,
    texto: "Em que dia começou a sua última menstruação? Se não souber, diga: não sei.",
    interpretar: (resposta) => interpretarData(resposta, dataReferenciaCiclo.max, true),
    opcional: true,
  },
];

const campoDe = (entrada) => entrada.closest(".campo");

function atualizarVazios() {
  for (const { entrada } of PERGUNTAS) {
    campoDe(entrada).classList.toggle("vazio", !entrada.value);
  }
}

// --- Escuta sequencial ---

let dialogo = 0; // muda a cada interrupção, para a escuta anterior saber que parou
let aDecorrer = false;

function destacar(entrada) {
  formulario.classList.toggle("em-escuta", Boolean(entrada));
  for (const pergunta of PERGUNTAS) {
    const campo = campoDe(pergunta.entrada);
    campo.classList.toggle("campo-a-ouvir", pergunta.entrada === entrada);
    campo.querySelector(".texto-a-ouvir").hidden = true;
  }
}

function interromper() {
  dialogo += 1;
  aDecorrer = false;
  cliente.interromperVoz();
  destacar(null);
}

// Devolve o valor reconhecido, "" para saltar, ou null se não foi percebido.
async function perguntar({ entrada, texto, interpretar, opcional }, ativo) {
  const indicador = campoDe(entrada).querySelector(".texto-a-ouvir");
  for (let tentativa = 0; tentativa < 2 && ativo(); tentativa += 1) {
    const pergunta = tentativa ? `Não percebi. ${texto}` : texto;
    mostrarEstado(estado, pergunta);
    await cliente.sintetizarPerguntaTTS(pergunta);
    if (!ativo()) return null;
    indicador.hidden = false; // só com o microfone ligado
    try {
      const resposta = await cliente.capturarRespostaSTT();
      if (opcional && querSaltar(resposta)) return "";
      const valor = interpretar(resposta);
      if (valor) return valor;
    } catch (erro) {
      if (erro.definitivo) throw erro;
    } finally {
      if (ativo()) indicador.hidden = true;
    }
  }
  return null;
}

async function ouvirCampos() {
  interromper();
  botaoRetomar.hidden = true;
  if (!cliente.suportaSTT) {
    mostrarEstado(estado, "Este navegador não reconhece voz. Preencha por toque ou teclado.");
    return;
  }
  const este = dialogo;
  const ativo = () => este === dialogo;
  let porPerceber = false;
  aDecorrer = true;
  try {
    for (const pergunta of PERGUNTAS) {
      if (pergunta.entrada.value) continue; // já preenchido: não se substitui
      destacar(pergunta.entrada);
      const valor = await perguntar(pergunta, ativo);
      if (!ativo()) return;
      if (valor) {
        pergunta.entrada.value = valor;
        atualizarVazios();
        await new Promise((resolver) => setTimeout(resolver, MS_VALOR_VISIVEL));
        if (!ativo()) return;
      } else if (valor === null) {
        porPerceber = true;
      }
    }
  } catch (erro) {
    if (!ativo()) return;
    interromper();
    mostrarEstado(
      estado,
      "Não foi possível usar o microfone. Continue por toque ou teclado: os dados já preenchidos mantêm-se.",
    );
    return;
  }
  aDecorrer = false;
  destacar(null);
  botaoRetomar.hidden = !porPerceber;
  const fim = porPerceber
    ? "Não percebi todas as respostas. Complete os campos em falta."
    : "Reveja os dados e escolha Criar perfil.";
  mostrarEstado(estado, fim);
  await cliente.sintetizarPerguntaTTS(fim);
}

document.addEventListener("voz-alterada", () => {
  vozAtiva.value = String(cliente.vozAtiva);
  if (cliente.vozAtiva) {
    ouvirCampos();
  } else {
    interromper();
    botaoRetomar.hidden = true;
    mostrarEstado(estado, "Voz silenciada. Os dados preenchidos mantêm-se.");
  }
});

botaoRetomar.addEventListener("click", ouvirCampos);

// O toque e o teclado têm prioridade: param a escuta sem desligar o modo de voz.
function darPrioridadeAoToque(evento) {
  if (!aDecorrer || !evento.target.matches("input")) return;
  interromper();
  botaoRetomar.hidden = false;
  mostrarEstado(estado, "Escuta em pausa. Continue por toque ou teclado.");
}
for (const tipo of ["pointerdown", "focusin", "input"]) {
  formulario.addEventListener(tipo, darPrioridadeAoToque);
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden || !aDecorrer) return;
  interromper();
  botaoRetomar.hidden = false;
  mostrarEstado(estado, "Escuta em pausa.");
});

// --- Formulário ---

formulario.addEventListener("input", atualizarVazios);

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  interromper();
  botaoRetomar.hidden = true;
  const botao = formulario.querySelector("[type=submit]");
  botao.disabled = true;
  mostrarEstado(estado, "A criar o perfil…");
  const { vozAtiva: preferencia, ...dados } = Object.fromEntries(new FormData(formulario));
  try {
    await cliente.enviarPedidoHTTP("/api/perfil", dados);
  } catch (erro) {
    botao.disabled = false;
    mostrarEstado(estado, erro.message, true);
    return;
  }
  // Só agora existe utilizadora. Se falhar, o perfil fica criado com a voz desligada.
  if (preferencia === "true") {
    await cliente
      .enviarPedidoHTTP("/api/perfil/voz", { ativa: true }, { method: "PUT" })
      .catch(() => {});
  }
  location.assign("/ciclo");
});

vozAtiva.value = String(cliente.vozAtiva);
atualizarVazios();
