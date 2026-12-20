import { cliente, mostrarEstado } from "./comum.js";

const formulario = document.getElementById("form-lembrete");

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await cliente.enviarPedidoHTTP("/api/lembretes", Object.fromEntries(new FormData(formulario)));
    location.reload();
  } catch (erro) {
    mostrarEstado(document.getElementById("estado"), erro.message, true);
  }
});
