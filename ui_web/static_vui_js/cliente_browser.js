// Acesso à Web Speech API (TTS/STT) e à API HTTP local.

export class ErroPedido extends Error {
  constructor(mensagem, codigo, estado) {
    super(mensagem);
    this.codigo = codigo; // código HTTP
    this.estado = estado; // estado da sessão de registo, nos conflitos 409
  }
}

// Motivos que não se resolvem repetindo a pergunta: passa-se a toque/teclado.
const FALHAS_DEFINITIVAS = [
  "not-allowed",
  "service-not-allowed",
  "audio-capture",
  "network",
  "language-not-supported",
];

export class ErroVoz extends Error {
  constructor(motivo) {
    super(motivo);
    this.definitivo = FALHAS_DEFINITIVAS.includes(motivo);
  }
}

export class ClienteBrowserHTML5 {
  constructor(vozAtiva) {
    this.Reconhecimento = window.SpeechRecognition || window.webkitSpeechRecognition;
    this.suportaTTS = "speechSynthesis" in window;
    this.suportaSTT = Boolean(this.Reconhecimento);
    this.vozAtiva = vozAtiva;
    // Muda a cada silenciamento, para os diálogos em curso saberem que pararam.
    this.geracao = 0;
    this.reconhecimento = null;
    this.terminarFala = null;
  }

  // Resolve quando a frase termina, falha ou é silenciada; nunca rejeita,
  // porque a pergunta também é sempre mostrada por escrito.
  sintetizarPerguntaTTS(texto) {
    if (!this.vozAtiva || !this.suportaTTS) return Promise.resolve();
    return new Promise((resolver) => {
      const fala = new SpeechSynthesisUtterance(texto);
      fala.lang = "pt-PT";
      const vozes = speechSynthesis.getVoices().filter((v) => v.lang.startsWith("pt"));
      fala.voice =
        vozes.find((v) => v.localService && v.lang === "pt-PT") ||
        vozes.find((v) => v.localService) ||
        null;
      // Há navegadores que, sem vozes instaladas, nunca emitem "end".
      const limite = setTimeout(() => this.terminarFala?.(), 4000 + texto.length * 120);
      this.terminarFala = () => {
        clearTimeout(limite);
        this.terminarFala = null;
        resolver();
      };
      fala.onend = fala.onerror = () => this.terminarFala?.();
      speechSynthesis.speak(fala);
    });
  }

  capturarRespostaSTT() {
    if (!this.vozAtiva) return Promise.reject(new ErroVoz("aborted"));
    if (!this.suportaSTT) return Promise.reject(new ErroVoz("service-not-allowed"));
    return new Promise((resolver, rejeitar) => {
      const reconhecimento = new this.Reconhecimento();
      this.reconhecimento = reconhecimento;
      reconhecimento.lang = "pt-PT";
      reconhecimento.onresult = (e) => resolver(e.results[0][0].transcript.trim());
      reconhecimento.onerror = (e) => rejeitar(new ErroVoz(e.error));
      reconhecimento.onend = () => {
        if (this.reconhecimento === reconhecimento) this.reconhecimento = null;
        rejeitar(new ErroVoz("no-speech")); // sem efeito se já houve resposta
      };
      try {
        reconhecimento.start();
      } catch {
        rejeitar(new ErroVoz("audio-capture"));
      }
    });
  }

  // Corta o som e o microfone já, antes de qualquer pedido ao servidor.
  // Não altera o formulário.
  silenciarVozImediatamente() {
    this.vozAtiva = false;
    this.geracao += 1;
    this.interromperVoz();
  }

  // Para a fala e a escuta em curso, sem desligar o modo de voz.
  interromperVoz() {
    if (this.suportaTTS) speechSynthesis.cancel();
    this.terminarFala?.();
    this.reconhecimento?.abort();
  }

  async enviarPedidoHTTP(endpoint, dados, opcoes = {}) {
    let resposta;
    try {
      resposta = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(dados),
        ...opcoes,
      });
    } catch {
      throw new ErroPedido("Sem ligação à aplicação. Confirme que continua em execução.", 0);
    }
    const corpo = await resposta.json().catch(() => ({}));
    if (!resposta.ok) {
      throw new ErroPedido(corpo.erro || "Ocorreu um erro inesperado.", resposta.status, corpo.estado);
    }
    return corpo;
  }
}
