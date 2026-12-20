// Consentimento da região: guardar (recomendação) e apagar (recomendação e relatório).

import { cliente, mostrarEstado } from "./comum.js";

async function alterarRegiao(dados, metodo) {
  try {
    await cliente.enviarPedidoHTTP("/api/perfil/regiao", dados, { method: metodo });
    location.reload();
  } catch (erro) {
    mostrarEstado(document.getElementById("estado"), erro.message, true);
  }
}

const formulario = document.getElementById("form-regiao");
formulario?.addEventListener("submit", (evento) => {
  evento.preventDefault();
  const { regiao, consentimento } = formulario.elements;
  alterarRegiao({ regiao: regiao.value, consentimento: consentimento.checked }, "PUT");
});

document.getElementById("botao-revogar")?.addEventListener("click", () => alterarRegiao({}, "DELETE"));
