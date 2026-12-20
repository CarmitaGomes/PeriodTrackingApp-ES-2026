// Cliente partilhado por todas as páginas e botão do modo de voz.

import { ClienteBrowserHTML5 } from "./cliente_browser.js";

export const cliente = new ClienteBrowserHTML5(document.body.dataset.vozAtiva === "true");

// sessionStorage: motivo do alerta de triagem que foi fechado no ecrã do ciclo.
export const CHAVE_ALERTA_FECHADO = "alerta-fechado";

export function mostrarEstado(elemento, mensagem, erro = false) {
  elemento.textContent = mensagem;
  elemento.classList.toggle("erro", erro);
}

const botao = document.getElementById("botao-voz");
const legenda = botao.querySelector(".legenda");
const temPerfil = document.body.dataset.temPerfil === "true";

function atualizarBotao() {
  const disponivel = cliente.suportaTTS || cliente.suportaSTT;
  const ativa = disponivel && cliente.vozAtiva;
  botao.disabled = !disponivel;
  botao.classList.toggle("ativo", ativa);
  botao.title = ativa ? "Silenciar a voz" : "";
  if (!disponivel) legenda.textContent = "Voz indisponível";
  else legenda.textContent = ativa ? "Modo de voz ativo" : "Ativar modo de voz";
}

botao.addEventListener("click", () => {
  if (cliente.vozAtiva) cliente.silenciarVozImediatamente();
  else cliente.vozAtiva = true;
  atualizarBotao();
  document.dispatchEvent(new CustomEvent("voz-alterada"));
  // Antes de haver perfil, a preferência segue com o formulário de criação.
  if (!temPerfil) return;
  // Só memoriza a preferência: se falhar, o efeito local mantém-se.
  cliente
    .enviarPedidoHTTP("/api/perfil/voz", { ativa: cliente.vozAtiva }, { method: "PUT" })
    .catch(() => {});
});

atualizarBotao();
