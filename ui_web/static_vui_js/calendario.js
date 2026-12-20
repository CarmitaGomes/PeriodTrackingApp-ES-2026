import { cliente, mostrarEstado } from "./comum.js";

// Sem data-id, o formulário cria um lembrete; com data-id, edita o existente.
for (const formulario of document.querySelectorAll(".form-lembrete")) {
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const { id } = formulario.dataset;
    const dados = Object.fromEntries(new FormData(formulario));
    if (id) dados.ativo = formulario.elements.ativo.checked;
    try {
      await cliente.enviarPedidoHTTP(
        id ? `/api/lembretes/${id}` : "/api/lembretes",
        dados,
        { method: id ? "PUT" : "POST" },
      );
      location.reload();
    } catch (erro) {
      mostrarEstado(formulario.querySelector(".estado"), erro.message, true);
    }
  });
}
