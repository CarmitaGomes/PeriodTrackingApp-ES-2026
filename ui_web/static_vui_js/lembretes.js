// Lembretes em tempo real: avisa quando a hora local coincide com um lembrete do dia.

import { cliente } from "./comum.js";

const INTERVALO_MS = 15_000;
const MODELOS = {
  Hidratação: "modelo-hidratacao",
  Medicação: "modelo-medicacao",
  "Aproximação do ciclo": "modelo-aproximacao",
};

const recipiente = document.getElementById("notificacoes");
// No ciclo ficam visíveis, até serem dispensados, os avisos cuja hora já passou.
const noCiclo = !recipiente.classList.contains("flutuante");

let lembretes = [];
let diaCarregado = null;
let desde = null; // último minuto verificado, para não saltar minutos com a página em segundo plano

const doisDigitos = (n) => String(n).padStart(2, "0");

function lerRelogio() {
  const agora = new Date();
  return {
    dia: [agora.getFullYear(), doisDigitos(agora.getMonth() + 1), doisDigitos(agora.getDate())].join("-"),
    hora: `${doisDigitos(agora.getHours())}:${doisDigitos(agora.getMinutes())}`,
  };
}

function mostrar({ tipo, mensagem }, chave) {
  const banner = document.getElementById(MODELOS[tipo]).content.firstElementChild.cloneNode(true);
  banner.dataset.chave = chave;
  banner.querySelector(".texto").textContent = mensagem;
  banner.querySelector(".fechar").addEventListener("click", () => {
    sessionStorage.setItem(chave, "1");
    banner.remove();
  });
  recipiente.append(banner);
}

async function verificar() {
  const { dia, hora } = lerRelogio();
  if (dia !== diaCarregado) {
    // A lista depende do dia (semanal, única), por isso é pedida de novo à meia-noite.
    const resposta = await cliente.enviarPedidoHTTP("/api/lembretes/hoje", undefined, { method: "GET" });
    lembretes = resposta.lembretes;
    desde = diaCarregado === null ? hora : "00:00";
    diaCarregado = dia;
    recipiente.replaceChildren();
  }
  for (const lembrete of lembretes) {
    const { id, tipo, horario } = lembrete;
    const chave = `lembrete-dispensado:${id ?? tipo}:${dia}T${horario}`;
    const automatico = id === null; // aproximação do ciclo: válido o dia inteiro
    const devido = noCiclo
      ? automatico || horario <= hora
      : horario >= desde && horario <= hora;
    const aberto = [...recipiente.children].some((b) => b.dataset.chave === chave);
    if (devido && !aberto && !sessionStorage.getItem(chave)) mostrar(lembrete, chave);
  }
  desde = hora;
}

// Se a aplicação não responder, volta a tentar no próximo intervalo.
const tentar = () => verificar().catch(() => {});
setInterval(tentar, INTERVALO_MS);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) tentar();
});
tentar();
