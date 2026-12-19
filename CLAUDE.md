# CLAUDE.md — Period Tracking App (Protótipo Final)

## Objetivo e Âmbito (Núcleo Primeiro)

Implementar o núcleo funcional da **Period Tracking App** em Python +
HTML5/CSS/JS (_local-first_, sem nuvem obrigatória), focado exclusivamente na
**monitorização do ciclo menstrual** (não incluir lógica nem campos de
gestação):

1. **Registo diário multimodal (voz e tátil com fallback)** — CU02 (R1, R2,
   R4–R4.4, R5)
2. **Cálculos de ciclo e triagem imediata** — CU03/CU04 (R6) e alerta no ciclo
   atual (R8.1)
3. **Relatórios PDF e avisos/recomendações de profissionais de saúde** — CU05 e
   CU06 (R9, R9.1, R10, R13)

Deixar fora da primeira validação (apenas como stubs ou seed inicial na base de
dados):

- `ClienteSincronizacaoE2EE` (R3.1)
- Painel de administrador (`ctrl_admin.py` e `admin.html` — CU07/CU08)
- Análise trimestral de padrões/bem-estar (R8) e criação automática de lembretes
  a partir de notas de medicação (CU02 alt. 3), salvo pedido posterior após
  todos os testes do núcleo passarem.

## Arquitetura e Estrutura Obrigatória (MVC + Injeção de Dependências)

Respeitar estritamente a organização física de pacotes definida na Secção 4.1 do
documento `I4`:

```text
period_tracking_app/
├── CLAUDE.md
├── main.py                        # AplicacaoPeriodTracking (único sítio que instancia e injeta dependências)
├── requirements.txt               # Dependências mínimas (flask, fpdf2, pytest, pytest-cov)
├── README_INSTALACAO.md           # Guia rápido de instalação e execução
├── dados_locais.sqlite            # Gerado automaticamente no arranque (ignorado pelo git)
├── ui_web/
│   ├── servidor_web.py            # Servidor HTTP local (Flask) + rotas JSON
│   ├── templates_html/            # registo.html, calendario.html, relatorio.html (e admin.html stub)
│   └── static_vui_js/             # Web Speech API (TTS/STT), botão silenciar voz e fallback tátil
├── controlo/
│   ├── ctrl_perfil_sintomas.py    # ControladorPerfil, ControladorSintomas (com threading.Timer)
│   ├── ctrl_acomp_relatorios.py   # ControladorPrevisoes, ControladorLembretes, ControladorRecomendacoes, ControladorRelatorios
│   └── ctrl_admin.py              # Stub/seed para SintomaBase e ProfissionalSaude
├── dominio/
│   ├── interfaces.py              # Contratos abc.ABC
│   ├── entidades.py               # Entidades do modelo de domínio
│   └── servicos_clinicos.py       # MotorPrevisoes, ServicoTriagem, GeradorRelatorioClinico, ServicoRecomendacoes
├── dados/
│   ├── contexto_db.py             # ContextoBaseDadosLocal (sqlite3)
│   ├── repositorios_sqlite.py     # RepositorioRegistosSQLite, RepositorioCatalogosSQLite
│   └── adaptadores_externos.py    # AdaptadorRelatorioPDF, ClienteSincronizacaoE2EE (stub)
└── tests/
    ├── test_dominio_calculos.py   # Unidade: Caixa Fechada, Caixa Aberta (IF-IF), Positivo/Negativo
    ├── test_dados_sqlite.py       # Persistência: CRUD em SQLite (:memory: / tmp_path)
    ├── test_controladores.py      # Transição de Estados e Integração guiada por Casos de Utilização
    └── test_api_web.py            # Sistema, Negativo, Desempenho (R11) e PDF real (R9)
```

## Contratos e Assinaturas Obrigatórias (`I4`)

### `dominio/interfaces.py`

- `IHistoricoClinico(ABC)`:
  `obterDadosAnonimizados(meses: int) -> list[RegistoDiario]`
- `IRepositorioRegistos(ABC)`:
  - `guardarRegisto(registo: RegistoDiario) -> bool`
  - `obterHistorico(meses: int) -> list[RegistoDiario]`
  - `obterRegistosCicloAtual() -> list[RegistoDiario]`
- `IRepositorioCatalogos(ABC)`:
  `obterSintomasAtivos(faseMenstrual: bool) -> list[SintomaBase]`
- `IGeradorPDF(ABC)`: `exportarPDF(relatorio: Relatorio, destino: str) -> str`
- `ISincronizacaoRemota(ABC)`: apenas interface/stub (R3.1)

### `dominio/entidades.py`

- `Utilizadora` (realiza `IHistoricoClinico`): `id`, `primeiroNome`,
  `dataNascimento`, `objetivoSaude` ("Monitorização Menstrual"),
  `dataReferenciaCiclo`, `regiao` (opcional), `modoArmazenamento`,
  `permissaoVoz`, `canalDefault`.
- `RegistoDiario`: `data`, `emFaseMenstrual`.
- `RegistoSintoma`: `intensidade`, `foraDaNorma`.
- `NotaClinica`: `textoLivre`, `medicacao`.
- `SintomaBase`: `codigo`, `designacao`, `categoria`, `faseAplicavel` (menstrual
  vs. intermenstrual — R4.4), `limiarAlerta`.
- `Lembrete`: `tipo` (hidratação, medicação, aproximação do ciclo — R7),
  `horario`, `frequencia`, `mensagem`, `ativo`.
- `Relatorio`: `periodoMeses` (3, 6, 9 ou 12 — R9), `dataEmissao`,
  `graficosGerados`, `caminhoFicheiro`.
- `Recomendacao`: `data`, `tipoRecomendacao`, `motivoTriagem`,
  `advertenciaClinica` (obrigatória — R10).
- `ProfissionalSaude`: `numCedula`, `nome`, `especialidade`, `clinica`,
  `contacto`, `regiao`.

### `dominio/servicos_clinicos.py`

- `MotorPrevisoes`:
  `recalcularEstimativas(historico: list[RegistoDiario], objetivo: str) -> PrevisaoCiclo`
- `ServicoTriagem`:
  - `avaliarSintomatologiaCicloAtual(registosCiclo: list[RegistoDiario], catalogo: list[SintomaBase]) -> Optional[AlertaTriagem]`
  - `analisarPadroesTrimestrais(historico: list[RegistoDiario]) -> list[SugestaoBemEstar]`
- `GeradorRelatorioClinico`:
  `compilarRelatorio(fonte: IHistoricoClinico, meses: int) -> Relatorio`
- `ServicoRecomendacoes`: cruza `especialidade` e `regiao` com
  `ProfissionalSaude` e anexa `advertenciaClinica`.

### `controlo/`

- `ControladorSintomas`:
  - atributos privados: `-rascunhoAtual: Optional[RegistoDiario]`,
    `-timerAbandono: Optional[Timer]`
  - métodos: `obterDadosParaData(dataAlvo: date) -> dict`,
    `submeterRegistoDiario(dataAlvo: date, sintomas: dict, notas: str) -> dict`,
    `pausarSessaoTemporaria(segundosTimeout: int) -> None`,
    `-descartarSessaoExpirada() -> None`
- `ControladorRelatorios`:
  `solicitarRelatorio(fonte: IHistoricoClinico, periodoMeses: int, caminhoSaida: str) -> str`

### `ui_web/`

- `InterfaceVisualVocalWeb`: `renderizarFormularioRegisto(data: str) -> str`,
  `receberSubmissaoJSON(payload: dict) -> dict`,
  `silenciarVozImediatamente() -> None`
- `ClienteBrowserHTML5` (JS): `sintetizarPerguntaTTS(texto)`,
  `capturarRespostaSTT()`, `enviarPedidoHTTP(endpoint, dados)`

## Regras Arquiteturais e de Negócio Invioláveis

1. **Isolamento de `dominio/`:** Nenhum ficheiro em `dominio/` pode importar
   `ui_web/`, `controlo/`, `dados/`, `flask` ou `sqlite3`.
2. **Inversão de dependência:** `controlo/` depende apenas de `dominio/`. Só
   `main.py` conhece as classes concretas de `dados/`.
3. **Barreira RGPD (R13):**
   `GeradorRelatorioClinico.compilarRelatorio(fonte: IHistoricoClinico, meses: int)`
   só pode aceder aos dados via
   `IHistoricoClinico.obterDadosAnonimizados(meses)`. Nunca aceder diretamente a
   `id`, `primeiroNome`, `dataNascimento` ou `regiao` da `Utilizadora`.
4. **Região opcional (RGPD):** Nunca pedir `regiao` no arranque; solicitar
   apenas após consentimento explícito quando ocorre alerta R8.1 ou pedido
   clínico R10.
5. **Escala ordinal obrigatória (R5):** Aceitar apenas `Ausente`, `Ligeiro`,
   `Moderado`, `Severo`. Rejeitar outros valores.
6. **Data por omissão (R4.1):** Assumir a data atual no registo diário,
   permitindo trocar para outra data.
7. **Filtro por fase (R4.4):** Se `emFaseMenstrual == True`, apresentar fluxo e
   cólicas; caso contrário, sintomas intermenstruais (corrimento, energia,
   digestão, humor).
8. **Advertência clínica obrigatória (R10):** Todas as recomendações/alertas e
   relatórios PDF devem incluir o aviso explícito de que a triagem não substitui
   o diagnóstico médico presencial.
9. **Relatório PDF (R9 / R9.1):** Aceitar janelas de `3, 6, 9, 12` meses e
   incluir histograma de frequência de sintomas, lista de anomalias fora da
   norma, histórico cronológico de medicação/notas e lembretes associados.
10. **Voz e contingência (R1, R2, R4.2, R4.3):** Usar _Web Speech API_ no
    navegador com botão sempre visível para silenciar a voz sem perder dados
    preenchidos, e fallback tátil/textual completo caso o microfone não exista
    ou seja recusado.
11. **Desempenho (R11):** Submissão + persistência SQLite + triagem + cálculo
    devem executar em **menos de 2 segundos**.
12. **Stack tecnológica:** Python nativo (`str`, `int`, `bool`, `date`, `UUID`,
    `dict`, `list`, `Optional`), `abc.ABC`, `sqlite3`, `threading.Timer`, Flask
    em `servidor_web.py` e `fpdf2` para PDF real.

## Estratégia de Verificação e Teste (ISEL — Verificação e Teste)

### Processo Obrigatório para Cada Funcionalidade

1. **Especificação do teste antes da conclusão:** definir entradas, estado
   inicial e resultados esperados exatos (tanto para casos válidos como
   inválidos).
2. **Implementação** respeitando os contratos MVC e as regras acima.
3. **Execução automática:** correr `pytest -v` e só avançar para a
   funcionalidade seguinte quando todos os testes passarem.
4. **Inspeção rápida (_desk checking_):** rever declarações e tipos de dados,
   referências antes de atribuição, divisões por zero, limites de listas,
   comparações lógicas e terminação de ciclos.

### Suites de Teste Obrigatórias em `tests/`

1. **`tests/test_dominio_calculos.py` (Teste de Unidades — Caixa Fechada, Caixa
   Aberta/IF-IF, Positivo/Negativo):**
   - Aceitar exatamente a escala R5 (`Ausente`, `Ligeiro`, `Moderado`, `Severo`)
     e lançar erro para valores fora da escala.
   - `MotorPrevisoes.recalcularEstimativas`: validar datas de próxima
     menstruação e janela fértil (R6), incluindo histórico mínimo/vazio.
   - `ServicoTriagem.avaliarSintomatologiaCicloAtual`: testar todos os ramos
     `IF-IF` (com alerta ativo vs. sem alerta — R8.1; `emFaseMenstrual=True` vs.
     `False`).
   - `GeradorRelatorioClinico.compilarRelatorio`: verificar que consome apenas
     `IHistoricoClinico.obterDadosAnonimizados(meses)` e nunca expõe `id`,
     `primeiroNome`, `dataNascimento` ou `regiao` (R13).
   - `ServicoRecomendacoes`: confirmar filtro por `regiao` e presença
     obrigatória de `advertenciaClinica` (R10).

2. **`tests/test_dados_sqlite.py` (Teste de Persistência — CRUD Testing):**
   - Testar Create, Read, Update e Delete em `RepositorioRegistosSQLite` e
     `RepositorioCatalogosSQLite` usando SQLite em memória (`:memory:`) ou
     ficheiro temporário (`tmp_path`).
   - Confirmar filtro `obterSintomasAtivos(faseMenstrual=True/False)` (R4.4) e
     seed inicial de `SintomaBase` e `ProfissionalSaude`.

3. **`tests/test_controladores.py` (Teste de Transição de Estados e Integração
   por Caso de Utilização):**
   - _State Transition Testing_ em `ControladorSintomas`: validar
     `SemSessao -> EmRegisto -> Pausado -> Expirado/Descartado` (via
     `threading.Timer` com timeout curto no teste, ex.: `0.2s`) e
     `EmRegisto -> Submetido/Persistido`.
   - Integração **CU02**: `obterDadosParaData` + `submeterRegistoDiario` →
     persistência SQLite → triagem imediata R8.1 → recálculo R6.
   - Integração **CU06**: `ControladorRelatorios.solicitarRelatorio` aceita
     `3, 6, 9, 12`, rejeita janelas inválidas (ex.: `5`) e gera PDF real em
     `tmp_path` usando stub/adaptador.

4. **`tests/test_api_web.py` (Teste de Sistema, Negativo, Desempenho e PDF
   Real):**
   - Testar rotas Flask via `test_client()` com payloads válidos e inválidos
     (HTTP 400 em dados malformados).
   - **Desempenho (R11):** medir com `time.perf_counter()` o fluxo completo de
     registo + persistência SQLite + triagem + previsão e validar `< 2.0`
     segundos.
   - **Exportação PDF (R9):** confirmar HTTP 200 e cabeçalho binário `%PDF` no
     ficheiro devolvido.

### Comandos de Verificação

```bash
pytest -v
pytest --cov=dominio --cov=controlo --cov=dados --cov-report=term-missing
```

## Saída Final para o Relatório

Ao concluir o código e os testes, gerar um resumo em **Português Europeu
(PT-PT)** pronto para o relatório final com:

1. **Organização da implementação** (árvore de ficheiros e papel de cada
   pacote/módulo).
2. **Tabela de rastreabilidade** (Requisito → Caso de Utilização →
   Classe/Serviço → Ficheiro → Teste).
3. **Instruções de execução** (`pip install -r requirements.txt`,
   `python main.py`, `pytest -v`).
