import { cliente, mostrarEstado } from "./comum.js";

const formulario = document.getElementById("form-perfil");

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await cliente.enviarPedidoHTTP("/api/perfil", Object.fromEntries(new FormData(formulario)));
    location.reload();
  } catch (erro) {
    mostrarEstado(document.getElementById("estado"), erro.message, true);
  }
});
