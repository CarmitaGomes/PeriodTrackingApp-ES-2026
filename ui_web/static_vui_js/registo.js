// Registo diário: formulário tátil, diálogo por voz e pausa.

import { CHAVE_ALERTA_FECHADO, cliente, mostrarEstado } from "./comum.js";
import { ESCALA, interpretarAcaoFinal, interpretarIntensidade } from "./interpretar_registo.js";

const $ = (id) => document.getElementById(id);

const formulario = $("form-registo");
let dataAtual = formulario.dataset.data;
let sintomas = [];
let intensidades = new Map(); // guarda também as respostas da outra fase
let sessaoAberta = false;
let alterado = false;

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
    iniciarVoz();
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
    cliente.sintetizarPerguntaTTS(
      resultado.alerta ? "Registo guardado. Há um alerta de sintomas no ecrã." : "Registo guardado.",
    );
  })
    .catch(falhou)
    .finally(() => ($("botao-guardar").disabled = false));
});

const formatarData = (iso) => iso.split("-").reverse().join("/");

function mostrarResultado({ alerta, previsao }) {
  $("resultado").hidden = false;
  $("alerta").hidden = !alerta;
  $("alerta").querySelector(".texto").textContent = alerta ? alerta.motivo : "";
  // Um novo registo que dispare a triagem volta a mostrar o alerta no ciclo.
  if (alerta) sessionStorage.removeItem(CHAVE_ALERTA_FECHADO);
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
  $("botao-guiado").hidden = !disponivel;
  $("botao-guiado").textContent = porResponder().length ? "Responder por voz" : "Alterar ou guardar por voz";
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

// Faz a pergunta até duas vezes; devolve null se a resposta não for percebida.
async function perguntar(pergunta, interpretar, ativo) {
  for (let tentativa = 0; tentativa < 2 && ativo(); tentativa += 1) {
    mostrarEstado($("estado-voz"), tentativa ? `Não percebi. ${pergunta}` : pergunta);
    await cliente.sintetizarPerguntaTTS(pergunta);
    if (!ativo()) return null;
    try {
      const valor = interpretar(await cliente.capturarRespostaSTT());
      if (valor) return valor;
    } catch (erro) {
      if (erro.definitivo) throw erro;
    }
  }
  return null;
}

// Pergunta a intensidade de um sintoma e regista-a; null se não foi percebida.
async function ouvirSintoma({ codigo, designacao }, ativo) {
  const grupo = document.querySelector(`[data-codigo="${CSS.escape(codigo)}"]`);
  grupo.classList.add("atual");
  grupo.scrollIntoView({ block: "center", behavior: "smooth" });
  const valor = await perguntar(
    `${designacao}: ausente, ligeiro, moderado ou severo?`,
    interpretarIntensidade,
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
  return valor;
}

// Última pergunta, repetida até guardar, parar ou deixar de perceber as respostas.
async function concluirPorVoz(ativo) {
  while (ativo()) {
    const emFalta = porResponder().map(({ designacao }) => designacao);
    const aviso = emFalta.length ? `Sem resposta: ${emFalta.join(", ")}. ` : "";
    const decisao = await perguntar(
      `${aviso}Quer alterar algum sintoma ou guardar o registo?`,
      (resposta) => interpretarAcaoFinal(resposta, sintomas),
      ativo,
    );
    if (!ativo()) return null;
    if (decisao?.acao === "guardar") {
      formulario.requestSubmit(); // termina este diálogo
      return null;
    }
    if (decisao?.acao !== "alterar") break;

    let sintoma = sintomas.find(({ codigo }) => codigo === decisao.codigo);
    if (!sintoma) {
      const escolha = await perguntar(
        "Que sintoma quer alterar?",
        (resposta) => {
          const { codigo } = interpretarAcaoFinal(resposta, sintomas) ?? {};
          return sintomas.find((s) => s.codigo === codigo);
        },
        ativo,
      );
      if (!ativo()) return null;
      sintoma = escolha;
    }
    if (sintoma) await ouvirSintoma(sintoma, ativo);
  }
  return "Reveja as respostas e escolha Registar.";
}

// Percorre os sintomas ainda sem resposta, um a um, e termina sem exigir toque.
function guiarPorVoz() {
  if (!cliente.vozAtiva) return;
  if (!cliente.suportaSTT) {
    mostrarEstado($("estado-voz"), "Este navegador não reconhece voz. Responda por toque ou teclado.");
    return;
  }
  if (microfoneFalhou) {
    cancelarDialogo();
    return;
  }
  dialogar(async (ativo) => {
    for (const sintoma of porResponder()) {
      await ouvirSintoma(sintoma, ativo);
      if (!ativo()) return null;
    }
    return concluirPorVoz(ativo);
  }, true);
}

// Ao abrir um dia já completo não se pergunta nada: fica o botão para o fazer.
function iniciarVoz() {
  if (porResponder().length) guiarPorVoz();
  else atualizarBotoesVoz();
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

emFila(async () => {
  preencher(await abrir(dataAtual));
  iniciarVoz();
}).catch(falhou);
