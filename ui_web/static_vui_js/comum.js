// Cliente partilhado por todas as páginas e botão de silenciar a voz.

import { ClienteBrowserHTML5 } from "./cliente_browser.js";

export const cliente = new ClienteBrowserHTML5(document.body.dataset.vozAtiva === "true");

export function mostrarEstado(elemento, mensagem, erro = false) {
  elemento.textContent = mensagem;
  elemento.classList.toggle("erro", erro);
}

const botao = document.getElementById("botao-voz");

function atualizarBotao() {
  if (!cliente.suportaTTS && !cliente.suportaSTT) {
    botao.textContent = "Voz indisponível";
    botao.disabled = true;
  } else {
    botao.textContent = cliente.vozAtiva ? "Silenciar voz" : "Voz silenciada: ativar";
  }
}

botao.addEventListener("click", () => {
  if (cliente.vozAtiva) cliente.silenciarVozImediatamente();
  else cliente.vozAtiva = true;
  atualizarBotao();
  // Só memoriza a preferência: se falhar, o efeito local mantém-se.
  cliente
    .enviarPedidoHTTP("/api/perfil/voz", { ativa: cliente.vozAtiva }, { method: "PUT" })
    .catch(() => {});
});

atualizarBotao();
