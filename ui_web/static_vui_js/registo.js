// Registo diário: formulário tátil, diálogo por voz, pausa e recomendações.

import { cliente, mostrarEstado } from "./comum.js";

const ESCALA = ["Ausente", "Ligeiro", "Moderado", "Severo"];
const $ = (id) => document.getElementById(id);

const formulario = $("form-registo");
let dataAtual = formulario.dataset.data;
let sintomas = [];
let intensidades = new Map(); // guarda também as respostas da outra fase
let sessaoAberta = false;
let alterado = false;
let motivoAlerta = "";

// --- Comunicação: os pedidos da sessão seguem em fila, pela ordem das ações ---

let fila = Promise.resolve();
function emFila(tarefa) {
  const resultado = fila.then(tarefa);
  fila = resultado.catch(() => {});
  return resultado;
}

const abrir = (data) => cliente.enviarPedidoHTTP("/api/registo/abrir", { data });

// Se a sessão se perdeu (ex.: outro separador), reabre-a e repete uma vez.
async function comSessao(pedido) {
  try {
    return await pedido();
  } catch (erro) {
    if (erro.codigo !== 409) throw erro;
    await abrir(dataAtual);
    return pedido();
  }
}

function lerFormulario() {
  const respostas = {};
  for (const { codigo } of sintomas) {
    if (intensidades.has(codigo)) respostas[codigo] = intensidades.get(codigo);
  }
  return {
    data: dataAtual,
    emFaseMenstrual: $("fase").checked,
    sintomas: respostas,
    notas: $("notas").value,
    medicacao: $("medicacao").value,
  };
}

function desenharSintomas(lista) {
  sintomas = lista;
  $("sintomas").replaceChildren(
    ...lista.map(({ codigo, designacao }) => {
      const grupo = document.createElement("fieldset");
      grupo.className = "sintoma";
      grupo.dataset.codigo = codigo;
      const legenda = document.createElement("legend");
      legenda.textContent = designacao;
      const escala = document.createElement("div");
      escala.className = "escala";
      for (const valor of ESCALA) {
        const rotulo = document.createElement("label");
        const opcao = document.createElement("input");
        opcao.type = "radio";
        opcao.name = codigo;
        opcao.value = valor;
        opcao.checked = intensidades.get(codigo) === valor;
        opcao.addEventListener("change", () => responderPorToque(grupo, codigo, valor));
        rotulo.append(opcao, valor);
        escala.append(rotulo);
      }
      grupo.append(legenda, escala);
      return grupo;
    }),
  );
}

function responder(codigo, valor) {
  intensidades.set(codigo, valor);
  alterado = true;
}

function responderPorToque(grupo, codigo, valor) {
  grupo.classList.remove("por-voz");
  responder(codigo, valor);
  // A escuta continua no próximo sintoma por responder.
  if (guiado) guiarPorVoz();
  else atualizarBotoesVoz();
}

function preencher(dados) {
  dataAtual = dados.data;
  $("data").value = dados.data;
  $("fase").checked = dados.emFaseMenstrual;
  $("notas").value = dados.notas;
  $("medicacao").value = dados.medicacao;
  intensidades = new Map(
    dados.sintomas.filter((s) => s.intensidade).map((s) => [s.codigo, s.intensidade]),
  );
  desenharSintomas(dados.sintomas);
  alterado = false;
  sessaoAberta = true;
  $("botao-guardar").disabled = false;
}

const falhou = (erro) => mostrarEstado($("estado"), erro.message, true);

// --- Formulário tátil ---

for (const id of ["notas", "medicacao"]) {
  $(id).addEventListener("input", () => (alterado = true));
}

$("data").addEventListener("change", () => {
  const nova = $("data").value;
  if (!nova || nova === dataAtual) return;
  if (alterado && !confirm("Tem alterações por guardar. Mudar de data e perdê-las?")) {
    $("data").value = dataAtual;
    return;
  }
  cancelarDialogo();
  emFila(async () => {
    preencher(await abrir(nova));
    $("resultado").hidden = true;
    mostrarEstado($("estado"), "");
    guiarPorVoz();
  }).catch((erro) => {
    $("data").value = dataAtual;
    falhou(erro);
  });
});

$("fase").addEventListener("change", () => {
  const retomarEscuta = guiado;
  cancelarDialogo();
  alterado = true;
  const fase = $("fase").checked;
  emFila(() =>
    comSessao(() =>
      // sem sintomas: fluxo e cólicas não se aplicam fora do período
      cliente.enviarPedidoHTTP("/api/registo/rascunho", { ...lerFormulario(), emFaseMenstrual: fase, sintomas: {} }),
    ),
  )
    .then((dados) => {
      desenharSintomas(dados.sintomas);
      if (retomarEscuta) guiarPorVoz();
      else atualizarBotoesVoz();
    })
    .catch((erro) => {
      $("fase").checked = !fase;
      falhou(erro);
    });
});

formulario.addEventListener("submit", (evento) => {
  evento.preventDefault();
  cancelarDialogo();
  $("botao-guardar").disabled = true;
  mostrarEstado($("estado"), "A guardar…");
  emFila(async () => {
    const resultado = await comSessao(() =>
      cliente.enviarPedidoHTTP("/api/registo", lerFormulario()),
    );
    sessaoAberta = false;
    mostrarResultado(resultado);
    mostrarEstado($("estado"), "Registo guardado.");
    preencher(await abrir(dataAtual)); // permite continuar a editar
    mostrarEstado($("estado-voz"), "");
    atualizarBotoesVoz();
    $("resultado").scrollIntoView();
  })
    .catch(falhou)
    .finally(() => ($("botao-guardar").disabled = false));
});

const formatarData = (iso) => iso.split("-").reverse().join("/");

function mostrarResultado({ alerta, previsao }) {
  $("resultado").hidden = false;
  $("alerta").hidden = !alerta;
  motivoAlerta = alerta ? alerta.motivo : "";
  if (alerta) {
    $("alerta").textContent = `${alerta.motivo} ${alerta.advertenciaClinica}`;
    pedirRecomendacoes();
  }
  $("previsao").textContent = previsao.proximaMenstruacao
    ? `Próxima menstruação estimada: ${formatarData(previsao.proximaMenstruacao)}. ` +
      `Janela fértil: ${formatarData(previsao.inicioJanelaFertil)} a ${formatarData(previsao.fimJanelaFertil)}.`
    : "Registe um dia de menstruação para obter uma previsão.";
}

// --- Pausa quando a página fica escondida ---

document.addEventListener("visibilitychange", () => {
  if (!sessaoAberta) return;
  if (document.hidden) {
    cancelarDialogo();
    const rascunho = lerFormulario();
    emFila(() => cliente.enviarPedidoHTTP("/api/registo/pausa", rascunho, { keepalive: true })).catch(() => {});
  } else {
    emFila(retomar).catch(falhou);
  }
});

async function retomar() {
  try {
    const dados = await cliente.enviarPedidoHTTP("/api/registo/retoma", {});
    if (dados.data !== dataAtual) await abrir(dataAtual);
  } catch (erro) {
    if (erro.codigo !== 409) throw erro;
    const dados = await abrir(dataAtual);
    if (erro.estado === "Expirado") {
      preencher(dados);
      mostrarEstado($("estado"), "A sessão expirou por inatividade e o rascunho foi descartado.", true);
    }
  }
}

// --- Voz ---

const PADROES = [/\bausente|\bnenhum/, /\bligeir/, /\bmoderad/, /\bsever/];

function interpretarIntensidade(texto) {
  const simples = texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const encontradas = ESCALA.filter((_, i) => PADROES[i].test(simples));
  return encontradas.length === 1 ? encontradas[0] : null; // ambíguo: repetir
}

const MS_VALOR_VISIVEL = 800; // mostra a opção reconhecida antes de avançar

let dialogo = 0; // muda a cada interrupção, para o diálogo anterior saber que parou
let emDialogo = false;
let guiado = false; // diálogo em curso sobre os sintomas (e não o ditado de notas)
let microfoneFalhou = false;

const porResponder = () => sintomas.filter(({ codigo }) => !intensidades.has(codigo));

// Com a voz desligada, o ecrã é só tátil.
function atualizarBotoesVoz() {
  const disponivel = cliente.vozAtiva && cliente.suportaSTT && !microfoneFalhou && !emDialogo;
  $("botao-ditar").hidden = !disponivel;
  $("botao-guiado").hidden = !disponivel || porResponder().length === 0;
}

function cancelarDialogo() {
  dialogo += 1;
  emDialogo = guiado = false;
  cliente.interromperVoz();
  document.querySelector(".sintoma.atual")?.classList.remove("atual");
  mostrarEstado($("estado-voz"), "");
  atualizarBotoesVoz();
}

// Executa um diálogo; devolve o controlo ao toque se o microfone falhar.
async function dialogar(conduzir, sobreSintomas = false) {
  cancelarDialogo();
  const este = dialogo;
  const ativo = () => este === dialogo;
  emDialogo = true;
  guiado = sobreSintomas;
  atualizarBotoesVoz();
  let mensagem;
  try {
    mensagem = await conduzir(ativo);
  } catch (erro) {
    microfoneFalhou ||= ativo() && Boolean(erro.definitivo);
    mensagem = erro.definitivo
      ? "Não foi possível usar o microfone. Continue por toque ou teclado: as respostas já dadas mantêm-se."
      : "Não percebi. Tente de novo ou responda por toque.";
  }
  if (!ativo()) return;
  cancelarDialogo();
  mostrarEstado($("estado-voz"), mensagem ?? "");
}

async function ouvirIntensidade(pergunta, ativo) {
  for (let tentativa = 0; tentativa < 2 && ativo(); tentativa += 1) {
    mostrarEstado($("estado-voz"), tentativa ? `Não percebi. ${pergunta}` : pergunta);
    await cliente.sintetizarPerguntaTTS(pergunta);
    if (!ativo()) return null;
    try {
      const valor = interpretarIntensidade(await cliente.capturarRespostaSTT());
      if (valor) return valor;
    } catch (erro) {
      if (erro.definitivo) throw erro;
    }
  }
  return null;
}

// Percorre os sintomas ainda sem resposta, um a um.
function guiarPorVoz() {
  if (!cliente.vozAtiva) return;
  if (!cliente.suportaSTT) {
    mostrarEstado($("estado-voz"), "Este navegador não reconhece voz. Responda por toque ou teclado.");
    return;
  }
  if (microfoneFalhou || porResponder().length === 0) {
    cancelarDialogo();
    return;
  }
  dialogar(async (ativo) => {
    for (const { codigo, designacao } of porResponder()) {
      const grupo = document.querySelector(`[data-codigo="${CSS.escape(codigo)}"]`);
      grupo.classList.add("atual");
      grupo.scrollIntoView({ block: "center", behavior: "smooth" });
      const valor = await ouvirIntensidade(
        `${designacao}: ausente, ligeiro, moderado ou severo?`,
        ativo,
      );
      if (!ativo()) return null;
      if (valor) {
        grupo.querySelector(`[value="${valor}"]`).checked = true;
        grupo.classList.add("por-voz");
        responder(codigo, valor);
        await new Promise((resolver) => setTimeout(resolver, MS_VALOR_VISIVEL));
        if (!ativo()) return null;
      }
      grupo.classList.remove("atual");
    }
    return porResponder().length
      ? "Nem todas as respostas foram percebidas. Complete por toque e escolha Registar."
      : "Respostas prontas. Reveja e escolha Registar.";
  }, true);
}

$("botao-guiado").addEventListener("click", guiarPorVoz);

$("botao-ditar").addEventListener("click", () =>
  dialogar(async (ativo) => {
    mostrarEstado($("estado-voz"), "A ouvir a sua nota…");
    const texto = await cliente.capturarRespostaSTT();
    if (!ativo()) return;
    $("notas").value = [$("notas").value.trim(), texto].filter(Boolean).join(" ");
    alterado = true;
  }),
);

document.addEventListener("voz-alterada", () => {
  cancelarDialogo();
  if (cliente.vozAtiva) {
    microfoneFalhou = false; // a permissão pode ter sido dada entretanto
    if (sessaoAberta) guiarPorVoz();
  } else {
    mostrarEstado($("estado-voz"), "Voz silenciada. As respostas já dadas mantêm-se.");
  }
});

// Quem começa a escrever não deve ser interrompido pelas perguntas.
for (const id of ["notas", "medicacao"]) {
  $(id).addEventListener("focus", () => {
    if (guiado) cancelarDialogo();
  });
}

// --- Especialistas: a região só é pedida aqui, após alerta ou pedido (R10) ---

async function pedirRecomendacoes() {
  try {
    const dados = await cliente.enviarPedidoHTTP("/api/recomendacoes", { motivo: motivoAlerta });
    $("recomendacoes").replaceChildren(
      ...dados.recomendacoes.map(({ tipoRecomendacao, profissional, advertenciaClinica }) => {
        const item = document.createElement("div");
        item.className = "alerta cartao";
        const titulo = document.createElement("strong");
        titulo.textContent = profissional ? profissional.nome : tipoRecomendacao;
        const detalhe = document.createElement("p");
        detalhe.textContent = profissional
          ? `${profissional.especialidade}, ${profissional.clinica} (${profissional.regiao}). Contacto: ${profissional.contacto}`
          : "Fale com o seu médico ou centro de saúde.";
        const aviso = document.createElement("p");
        aviso.className = "ajuda";
        aviso.textContent = advertenciaClinica;
        item.append(titulo, detalhe, aviso);
        return item;
      }),
    );
    $("form-regiao").hidden = !dados.necessitaRegiao;
    $("botao-revogar").hidden = dados.necessitaRegiao;
    mostrarEstado($("estado-especialistas"), "");
  } catch (erro) {
    mostrarEstado($("estado-especialistas"), erro.message, true);
  }
}

$("botao-especialistas").addEventListener("click", pedirRecomendacoes);
$("botao-recusar").addEventListener("click", () => ($("form-regiao").hidden = true));

$("form-regiao").addEventListener("submit", async (evento) => {
  evento.preventDefault();
  try {
    await cliente.enviarPedidoHTTP(
      "/api/perfil/regiao",
      { regiao: $("regiao").value, consentimento: $("consentimento").checked },
      { method: "PUT" },
    );
    await pedirRecomendacoes();
  } catch (erro) {
    mostrarEstado($("estado-especialistas"), erro.message, true);
  }
});

$("botao-revogar").addEventListener("click", async () => {
  try {
    await cliente.enviarPedidoHTTP("/api/perfil/regiao", {}, { method: "DELETE" });
    $("form-regiao").reset();
    $("recomendacoes").replaceChildren();
    $("botao-revogar").hidden = true;
    mostrarEstado($("estado-especialistas"), "A sua região foi apagada.");
  } catch (erro) {
    mostrarEstado($("estado-especialistas"), erro.message, true);
  }
});

emFila(async () => {
  preencher(await abrir(dataAtual));
  guiarPorVoz();
}).catch(falhou);
