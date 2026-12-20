// Alerta de sintomas no ecrã do ciclo: fechar durante a sessão e reabrir.

import { CHAVE_ALERTA_FECHADO } from "./comum.js";

const alerta = document.getElementById("alerta-ciclo");
const botaoReabrir = document.getElementById("botao-reabrir-alerta");
const botaoFechar = alerta.querySelector(".fechar");
const motivo = alerta.querySelector(".texto").textContent;

function mostrar(aberto) {
  alerta.hidden = !aberto;
  botaoReabrir.hidden = aberto;
}

botaoFechar.addEventListener("click", () => {
  sessionStorage.setItem(CHAVE_ALERTA_FECHADO, motivo);
  mostrar(false);
  botaoReabrir.focus();
});

botaoReabrir.addEventListener("click", () => {
  sessionStorage.removeItem(CHAVE_ALERTA_FECHADO);
  mostrar(true);
  botaoFechar.focus();
});

// Fechar um alerta não esconde outro com um motivo diferente.
mostrar(sessionStorage.getItem(CHAVE_ALERTA_FECHADO) !== motivo);
