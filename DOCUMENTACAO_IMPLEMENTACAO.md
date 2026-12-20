# Documentação da implementação: Period Tracking App

## 1. Organização da implementação

A aplicação é executada localmente, em Python, com uma interface HTML5/CSS/JavaScript
servida por Flask e persistência em SQLite. O código segue a separação
Modelo-Vista-Controlador e recorre à injeção de dependências, de acordo com a
organização de pacotes definida na arquitetura (I4).

### 1.1. Árvore de ficheiros

```text
PeriodTrackingApp-ES-2026/
├── main.py                          # Ponto de entrada e injeção de dependências
├── requirements.txt                 # flask, fpdf2, pytest, pytest-cov
├── pytest.ini                       # Configuração dos testes
├── README_INSTALACAO.md             # Guia de instalação, execução e demonstração
├── DOCUMENTACAO_IMPLEMENTACAO.md    # Este documento
├── ui_web/                          # Vista
│   ├── __init__.py
│   ├── servidor_web.py
│   ├── anel_ciclo.py
│   ├── templates_html/
│   │   ├── base.html
│   │   ├── _banner.html
│   │   ├── ciclo.html
│   │   ├── registo.html
│   │   ├── calendario.html
│   │   ├── recomendacao.html
│   │   ├── relatorio.html
│   │   └── admin.html
│   └── static_vui_js/
│       ├── cliente_browser.js
│       ├── comum.js
│       ├── perfil.js
│       ├── interpretar_perfil.js
│       ├── registo.js
│       ├── interpretar_registo.js
│       ├── lembretes.js
│       ├── ciclo.js
│       ├── calendario.js
│       ├── recomendacao.js
│       └── estilos.css
├── controlo/                        # Controladores
│   ├── __init__.py
│   ├── ctrl_perfil_sintomas.py
│   ├── ctrl_acomp_relatorios.py
│   └── ctrl_admin.py
├── dominio/                         # Modelo
│   ├── __init__.py
│   ├── interfaces.py
│   ├── entidades.py
│   └── servicos_clinicos.py
├── dados/                           # Persistência e adaptadores
│   ├── __init__.py
│   ├── contexto_db.py
│   ├── repositorios_sqlite.py
│   └── adaptadores_externos.py
├── scripts/
│   └── seed_demo.py
└── tests/
    ├── test_dominio_calculos.py
    ├── test_dados_sqlite.py
    ├── test_controladores.py
    └── test_api_web.py
```

As bases de dados (`*.sqlite`) são geradas durante a execução e não fazem parte do
código-fonte.

### 1.2. Papel de cada pacote

| Pacote | Papel | Depende de |
| --- | --- | --- |
| `dominio/` | Entidades, regras clínicas e contratos abstratos. Não conhece a web nem a base de dados. | Apenas da biblioteca padrão |
| `controlo/` | Coordena os casos de utilização e a sessão de registo diário. | `dominio/` |
| `dados/` | Implementa os contratos do domínio: repositórios SQLite e exportação PDF. | `dominio/`, `sqlite3`, `fpdf2` |
| `ui_web/` | Páginas, API JSON, voz e interação no navegador. | `controlo/`, `dominio/`, `flask` |
| `main.py` | Classe `AplicacaoPeriodTracking`: único ponto da aplicação que instancia as classes concretas de `dados/` e as injeta nos controladores. | Todos |
| `scripts/` | Criação de dados fictícios para demonstração. | `main.py`, `dominio/` |
| `tests/` | Testes de unidade, persistência, integração e sistema. | Todos |

O isolamento das camadas é verificado automaticamente: dois testes analisam as
importações e falham se `dominio/` depender de uma camada externa
(`test_dominio_nao_importa_camadas_externas`) ou se `controlo/` depender de algo além
de `dominio/` (`test_controlo_depende_apenas_de_dominio`).

## 2. Descrição da implementação na relação com a especificação de requisitos e a arquitetura elaborada

### 2.1. Âmbito

A implementação cobre o núcleo funcional, centrado na monitorização do ciclo menstrual:

1. **Registo diário multimodal.** A utilizadora regista sintomas por toque, teclado ou
   voz, na escala `Ausente`, `Ligeiro`, `Moderado` e `Severo`, podendo acrescentar
   medicação e notas.
2. **Cálculos de ciclo e triagem imediata.** Cada submissão é guardada, avaliada pela
   triagem e usada para recalcular a próxima menstruação e a janela fértil.
3. **Relatórios e recomendações.** A aplicação gera um relatório PDF para a consulta e,
   perante um alerta, sugere profissionais de saúde da região indicada.

Ficaram fora desta validação, representados por contratos ou _stubs_ explícitos:

| Elemento | Estado na implementação |
| --- | --- |
| Sincronização cifrada E2EE (R3.1) | `ClienteSincronizacaoE2EE` devolve sempre `False`: nenhum dado sai do dispositivo |
| Análise trimestral de padrões (R8) | `analisarPadroesTrimestrais` lança `NotImplementedError` |
| Painel de administração (CU07 e CU08) | Página informativa e controlador _stub_; os catálogos são preenchidos com dados iniciais |
| Criação automática de lembretes a partir da medicação (CU02, alternativa 3) | Não implementada; os lembretes são criados manualmente |

### 2.2. Rastreabilidade

Os nomes dos ficheiros de teste estão abreviados: **D** = `test_dominio_calculos.py`,
**P** = `test_dados_sqlite.py`, **C** = `test_controladores.py`, **W** = `test_api_web.py`.

| Requisito | Caso de utilização | Classe/Serviço | Ficheiro | Teste |
| --- | --- | --- | --- | --- |
| R1, R2: registo por voz e por toque | CU02 | `ClienteBrowserHTML5`, `InterfaceVisualVocalWeb` | `cliente_browser.js`, `registo.js`, `interpretar_registo.js`, `servidor_web.py` | W: `test_criar_conta_tem_campos_etiquetados_e_voz_disponivel`, `test_preferencia_de_voz_enviada_apos_criar_perfil` (parcial, ver 2.6) |
| R4: registo diário | CU02 | `ControladorSintomas` | `ctrl_perfil_sintomas.py` | C: `test_cu02_persiste_tria_e_recalcula`, `test_sessao_submetida`, `test_sessao_pausada_expira_e_descarta_rascunho` |
| R4.1: data atual por omissão | CU02 | `ControladorSintomas.obterDadosParaData` | `ctrl_perfil_sintomas.py` | C: `test_data_por_omissao_e_hoje`, `test_data_futura_rejeitada`; W: `test_formulario_assume_hoje_e_avisa_sobre_privacidade` |
| R4.2, R4.3: silenciar a voz sem perder dados e alternativa tátil | CU02 | `InterfaceVisualVocalWeb.silenciarVozImediatamente`, `ClienteBrowserHTML5` | `servidor_web.py`, `cliente_browser.js`, `comum.js` | W: `test_silenciar_voz_nao_perde_o_rascunho`, `test_paginas_tem_botao_de_silenciar_e_advertencia` |
| R4.4: sintomas por fase | CU02 | `RepositorioCatalogosSQLite.obterSintomasAtivos`, `ControladorSintomas` | `repositorios_sqlite.py`, `ctrl_perfil_sintomas.py` | P: `test_seed_sintomas_por_fase`; C: `test_mudar_de_fase_filtra_sintomas`, `test_sintomas_base_aceites_durante_o_periodo` |
| R5: escala ordinal | CU02 | `EscalaIntensidade`, `RegistoSintoma` | `entidades.py`, `contexto_db.py` | D: `test_escala_aceita_valores_r5`, `test_escala_rejeita_valores_invalidos`; P: `test_base_de_dados_rejeita_intensidade_fora_da_escala` |
| R6: previsão do ciclo e janela fértil | CU03/CU04 | `MotorPrevisoes`, `ControladorPrevisoes` | `servicos_clinicos.py`, `ctrl_acomp_relatorios.py`, `anel_ciclo.py` | D: `test_previsao_com_ciclos_regulares_de_28_dias`, `test_fronteiras_de_duracao_plausivel`; W: `test_calendario_mostra_registos_e_previsao`, `test_anel_mostra_janela_fertil_estimada` |
| R7: lembretes | CU02 (notas do registo) | `Lembrete`, `ControladorLembretes` | `entidades.py`, `ctrl_acomp_relatorios.py`, `lembretes.js`, `calendario.js` | D: `test_lembrete_ocorre_segundo_a_frequencia`; C: `test_lembrete_de_aproximacao_do_ciclo`; W: `test_editar_lembrete_pelo_calendario`, `test_lembretes_de_hoje_para_o_verificador_do_navegador` |
| R8.1: alerta no ciclo atual | CU03/CU04 | `ServicoTriagem`, `ControladorSintomas.obterAlertaAtivo` | `servicos_clinicos.py`, `ctrl_perfil_sintomas.py`, `ciclo.js` | D: testes `test_triagem_*`; C: `test_alerta_ativo_acompanha_os_registos_guardados`; W: `test_submissao_valida_com_alerta`, `test_banner_de_alerta_no_ciclo_mostra_o_motivo` |
| R9: relatório PDF de 3, 6, 9 ou 12 meses | CU06 | `ControladorRelatorios`, `AdaptadorRelatorioPDF` | `ctrl_acomp_relatorios.py`, `adaptadores_externos.py` | C: `test_cu06_gera_pdf_real`, `test_cu06_rejeita_janela_invalida_sem_criar_ficheiro`; W: `test_descarregar_pdf_real` |
| R9.1: conteúdo do relatório | CU06 | `GeradorRelatorioClinico`, `AdaptadorRelatorioPDF` | `servicos_clinicos.py`, `adaptadores_externos.py` | D: `test_relatorio_consome_apenas_dados_anonimizados`; C: `test_cu06_entrega_ao_gerador_o_relatorio_compilado`; P: `test_pdf_real_a_partir_do_sqlite` |
| R10: recomendação de profissionais e advertência clínica | CU05 | `ServicoRecomendacoes`, `ControladorRecomendacoes`, `Recomendacao` | `servicos_clinicos.py`, `ctrl_acomp_relatorios.py`, `recomendacao.js` | D: `test_recomendacoes_filtram_regiao_e_especialidade`, `test_advertencia_clinica_obrigatoria`; W: `test_recomendacao_antes_e_depois_do_consentimento` |
| R11: resposta em menos de 2 segundos | CU02 | Fluxo completo de submissão | `servidor_web.py`, `ctrl_perfil_sintomas.py`, `repositorios_sqlite.py` | W: `test_registo_triagem_e_previsao_em_menos_de_2_segundos` |
| R13: anonimização e consentimento da região | CU05, CU06 | `IHistoricoClinico`, `Utilizadora`, `ControladorPerfil` | `interfaces.py`, `entidades.py`, `ctrl_perfil_sintomas.py` | D: `test_relatorio_de_utilizadora_nao_expoe_identidade`; C: `test_regiao_exige_consentimento_e_filtra_profissionais`; W: `test_regiao_sem_consentimento_explicito_nao_e_guardada` |

### 2.3. Concretização da arquitetura

**Inversão de dependências.** Os controladores recebem no construtor os contratos
definidos em `dominio/interfaces.py` (`IRepositorioRegistos`, `IRepositorioCatalogos`,
`IRepositorioPerfil` e `IGeradorPDF`). As implementações em SQLite e fpdf2 podem ser
substituídas sem alterar o domínio nem os controladores.

**Barreira de privacidade.** O gerador de relatórios só conhece a interface
`IHistoricoClinico` e o método `obterDadosAnonimizados(meses)`. O resultado contém
registos clínicos, sem identificador, nome, data de nascimento ou região. As notas livres
são incluídas tal como foram escritas, pelo que a interface avisa a utilizadora para não
introduzir dados identificativos.

**Sessão de registo.** `ControladorSintomas` implementa a máquina de estados do registo
diário:

```text
SemSessao ──> EmRegisto <──> Pausado ──> Expirado
                  │
                  └──> Submetido
```

Quando a página fica em segundo plano, a sessão é pausada e um `threading.Timer` descarta
o rascunho ao fim de 5 minutos. A partir de qualquer estado, abrir uma data volta a
colocar a sessão em registo.

**Previsões.** `MotorPrevisoes` calcula a média das durações dos últimos seis ciclos
plausíveis (entre 15 e 45 dias). Sem ciclos completos, usa a duração padrão de 28 dias; sem
qualquer data de menstruação, não apresenta previsão.

**Triagem.** `ServicoTriagem` avalia três regras sobre o ciclo atual e gera um alerta
quando pelo menos uma se verifica:

1. fluxo ou cólicas com intensidade severa em todos os dias de período registados;
2. fluxo durante mais de 7 dias consecutivos;
3. o mesmo sintoma base com intensidade severa em mais de 3 dias, seguidos ou não.

As regras e os limiares são de demonstração e carecem de validação clínica.

**Extensões à arquitetura inicial.** Durante a implementação foram acrescentados os
seguintes elementos:

| Extensão | Motivo |
| --- | --- |
| `IRepositorioPerfil` e `RepositorioPerfilSQLite` | Guardar o perfil único do dispositivo sem quebrar a inversão de dependências |
| `obterRegisto` e `atualizarLembrete` em `IRepositorioRegistos`; `obterProfissionais` em `IRepositorioCatalogos` | Operações necessárias à edição de registos e lembretes e às recomendações |
| Parâmetros opcionais `medicacao` e `emFaseMenstrual` em `submeterRegistoDiario` | Registar a medicação em separado e mudar a fase, mantendo a assinatura original válida |
| `anel_ciclo.py`, `ciclo.html` e `recomendacao.html` | Ecrã inicial com a representação gráfica do ciclo e página própria para a recomendação |

### 2.4. Interface _mobile-first_

A interface foi desenhada primeiro para smartphone, por ser o dispositivo mais adequado a
um registo diário rápido. O dispositivo de referência para a visualização é o iPhone 16
Pro Max (440 × 956 píxeis CSS). Num computador, recomenda-se o modo responsivo do navegador.

As principais decisões são:

- uma única coluna com largura máxima de 400 píxeis, centrada em ecrãs maiores;
- navegação inferior fixa, ao alcance do polegar, entre Ciclo, Calendário e Relatório;
- botões principais, opções da escala e botões de fecho com altura mínima de 44 píxeis;
- botão do modo de voz fixo no topo, visível durante o deslocamento da página;
- ações principais ("Registar sintoma" e "Registar") em destaque, com o botão "Registar"
  sempre visível no formulário;
- indicação textual da intensidade, dos tipos de aviso e das marcas do calendário, para não
  depender apenas da cor;
- ícones e estilos servidos localmente, sem recursos externos.

O ecrã **Ciclo** é o ponto de entrada e apresenta um anel com o dia atual, os dias de
período segundo a intensidade do fluxo, a janela fértil estimada e os dias com sintomas.

As notificações são apresentadas em faixas coloridas dentro da aplicação:

| Notificação | Comportamento |
| --- | --- |
| Hidratação e medicação | Surgem à hora definida, com frequência diária, semanal ou única, e fecham-se no × |
| Aproximação do período | Calculada a partir da previsão, do 3.º dia anterior até ao dia previsto |
| Alerta de sintomas | Surge no resultado do registo e no ecrã Ciclo, onde pode ser fechado e reaberto; dá acesso à recomendação médica |

No modo de voz, a aplicação lê cada pergunta, reconhece a resposta e avança para o sintoma
seguinte. Se o microfone não existir ou for recusado, o registo prossegue por toque ou
teclado, mantendo as respostas já dadas.

### 2.5. Privacidade e segurança

- O servidor aceita apenas ligações do próprio computador e rejeita outros nomes de
  anfitrião.
- A região nunca é pedida na criação do perfil. Só é solicitada perante um alerta ativo,
  com consentimento explícito, e pode ser apagada a qualquer momento.
- O PDF é gerado numa pasta temporária, eliminada após a resposta.
- A advertência de que a triagem não substitui o diagnóstico médico presencial é obrigatória
  nas entidades `AlertaTriagem`, `Recomendacao` e `Relatorio`: sem ela, o objeto não é criado.

### 2.6. Verificação e teste

Resultado da execução de `pytest -v` em Windows 11, com Python 3.13.3 e pytest 9.2.0, a 20 de
dezembro de 2026:

```text
collected 278 items
...
============================ 278 passed in 22.42s =============================
```

Os 278 casos correspondem a 160 funções de teste, algumas executadas com vários conjuntos de
dados:

| Ficheiro | Tipo de teste | Funções | Casos | Resultado |
| --- | --- | ---: | ---: | --- |
| `test_dominio_calculos.py` | Unidade: caixa fechada, caixa aberta (IF-IF), positivos e negativos | 43 | 88 | Todos passam |
| `test_dados_sqlite.py` | Persistência: CRUD em SQLite e geração de PDF | 28 | 29 | Todos passam |
| `test_controladores.py` | Transição de estados e integração por caso de utilização | 39 | 69 | Todos passam |
| `test_api_web.py` | Sistema, negativos, desempenho e PDF | 50 | 92 | Todos passam |
| **Total** | | **160** | **278** | **Todos passam** |

Cobertura obtida com
`pytest --cov=dominio --cov=controlo --cov=dados --cov-report=term-missing`:

| Módulo | Instruções | Não executadas | Cobertura |
| --- | ---: | ---: | ---: |
| `controlo/ctrl_acomp_relatorios.py` | 86 | 1 | 99% |
| `controlo/ctrl_admin.py` | 7 | 0 | 100% |
| `controlo/ctrl_perfil_sintomas.py` | 177 | 2 | 99% |
| `dados/adaptadores_externos.py` | 70 | 0 | 100% |
| `dados/contexto_db.py` | 38 | 0 | 100% |
| `dados/repositorios_sqlite.py` | 126 | 0 | 100% |
| `dominio/entidades.py` | 163 | 1 | 99% |
| `dominio/interfaces.py` | 12 | 0 | 100% |
| `dominio/servicos_clinicos.py` | 105 | 0 | 100% |
| **Total** | **784** | **4** | **99%** |

As quatro instruções não executadas são lançamentos de exceção: falha ao guardar um lembrete,
falha ao guardar o perfil, região vazia e período inválido na criação direta de um `Relatorio`.
O código Python de `ui_web/`, medido à parte, tem cobertura de 100% (309 instruções).

O teste de desempenho (R11) mede uma submissão completa, com persistência em ficheiro, triagem
e previsão, sobre uma base de dados com um ano de registos, e exige menos de 2 segundos.

**Limites da verificação automática.** Os testes exercitam o servidor e o conteúdo das páginas,
mas não executam JavaScript num navegador. O diálogo por voz, o aparecimento e fecho das
notificações e o aspeto visual exigem verificação manual, segundo os passos descritos no
`README_INSTALACAO.md`.

### 2.7. Instruções de execução

```bash
pip install -r requirements.txt
python main.py
pytest -v
```

Para uma demonstração com cerca de 3 meses de histórico fictício:

```bash
python scripts/seed_demo.py --db demo.sqlite
python main.py --db demo.sqlite
```

A aplicação fica disponível em <http://localhost:5000>.

## 3. Listagem do código-fonte

O código completo é entregue no ficheiro `.zip`. As tabelas seguintes indicam todos os ficheiros
de código-fonte e de teste, com o respetivo número de linhas.

### 3.1. Raiz, configuração e scripts

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `main.py` | 112 | `AplicacaoPeriodTracking` (criação e injeção de dependências), leitura de `--porta` e `--db`, arranque do servidor |
| `requirements.txt` | 4 | Dependências do projeto |
| `pytest.ini` | 3 | Localização dos testes e caminho de importação |
| `scripts/seed_demo.py` | 97 | Criação de uma base de dados fictícia com cerca de 3 meses de registos, lembretes e um ciclo com alertas |

### 3.2. Domínio (`dominio/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `__init__.py` | 1 | Descrição do pacote |
| `interfaces.py` | 72 | Contratos abstratos: histórico clínico, repositórios, gerador de PDF e sincronização |
| `entidades.py` | 237 | Entidades e objetos de valor: `Utilizadora`, `RegistoDiario`, `RegistoSintoma`, `NotaClinica`, `SintomaBase`, `Lembrete`, `Relatorio`, `Recomendacao`, `ProfissionalSaude`, `PrevisaoCiclo`, `AlertaTriagem`; escala de intensidade e respetivas validações |
| `servicos_clinicos.py` | 249 | `MotorPrevisoes`, `ServicoTriagem`, `GeradorRelatorioClinico` e `ServicoRecomendacoes` |

### 3.3. Controlo (`controlo/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `__init__.py` | 1 | Descrição do pacote |
| `ctrl_perfil_sintomas.py` | 355 | `ControladorPerfil` (perfil, voz e região) e `ControladorSintomas` (sessão de registo, pausa com temporizador, submissão e alerta ativo) |
| `ctrl_acomp_relatorios.py` | 183 | `ControladorPrevisoes`, `ControladorLembretes`, `ControladorRecomendacoes` e `ControladorRelatorios` |
| `ctrl_admin.py` | 16 | _Stub_ da administração de catálogos (CU07 e CU08) |

### 3.4. Dados (`dados/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `__init__.py` | 1 | Descrição do pacote |
| `contexto_db.py` | 139 | `ContextoBaseDadosLocal`: ligação SQLite, esquema, migração, dados iniciais e transações |
| `repositorios_sqlite.py` | 346 | `RepositorioRegistosSQLite`, `RepositorioPerfilSQLite` e `RepositorioCatalogosSQLite` |
| `adaptadores_externos.py` | 110 | `AdaptadorRelatorioPDF` (fpdf2) e `ClienteSincronizacaoE2EE` (_stub_) |

### 3.5. Interface: servidor (`ui_web/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `__init__.py` | 1 | Descrição do pacote |
| `servidor_web.py` | 457 | `InterfaceVisualVocalWeb`: páginas, API JSON, validação dos pedidos, tratamento de erros e cabeçalhos de segurança |
| `anel_ciclo.py` | 142 | Cálculo da geometria e do estado do anel do ciclo apresentado em SVG |

### 3.6. Interface: páginas (`ui_web/templates_html/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `base.html` | 56 | Estrutura comum: botão de voz, zona de notificações, advertência e navegação inferior |
| `_banner.html` | 18 | Componente reutilizável das faixas de lembrete e de alerta |
| `ciclo.html` | 66 | Ecrã inicial: anel do ciclo, alerta de sintomas e acesso ao registo |
| `registo.html` | 102 | Criação do perfil (primeiro arranque) e formulário de registo diário |
| `calendario.html` | 102 | Previsão, calendário mensal e gestão de lembretes |
| `recomendacao.html` | 53 | Recomendação médica e pedido de consentimento para a região |
| `relatorio.html` | 37 | Escolha do período, transferência do PDF e eliminação da região |
| `admin.html` | 10 | Página informativa da administração (_stub_) |

### 3.7. Interface: JavaScript e estilos (`ui_web/static_vui_js/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `cliente_browser.js` | 114 | `ClienteBrowserHTML5`: síntese e reconhecimento de voz (Web Speech API) e pedidos HTTP |
| `comum.js` | 42 | Cliente partilhado, mensagens de estado e botão do modo de voz |
| `perfil.js` | 188 | Criação do perfil por toque ou por voz, campo a campo |
| `interpretar_perfil.js` | 85 | Conversão de respostas faladas em nomes e datas |
| `registo.js` | 402 | Formulário de registo, diálogo por voz, pausa e apresentação do resultado |
| `interpretar_registo.js` | 46 | Conversão de respostas faladas em intensidades e ações |
| `lembretes.js` | 70 | Verificação periódica dos lembretes do dia, apresentação e fecho dos avisos |
| `ciclo.js` | 28 | Fecho e reabertura do alerta de sintomas |
| `calendario.js` | 21 | Criação e edição de lembretes |
| `recomendacao.js` | 21 | Consentimento e eliminação da região |
| `estilos.css` | 441 | Estilos _mobile-first_ de todas as páginas |

### 3.8. Testes (`tests/`)

| Ficheiro | Linhas | Conteúdo |
| --- | ---: | --- |
| `test_dominio_calculos.py` | 501 | Escala R5, entidades, previsões, regras de triagem, frequência dos lembretes, anonimização do relatório, recomendações e isolamento do domínio |
| `test_dados_sqlite.py` | 361 | Dados iniciais, CRUD de registos, lembretes, catálogos e perfil, migração, reversão em caso de falha e geração de PDF |
| `test_controladores.py` | 546 | Transições da sessão de registo, CU02, CU05, CU06, perfil, lembretes, alerta ativo, opção `--db` e dados de demonstração |
| `test_api_web.py` | 596 | Páginas, anel do ciclo, API com pedidos válidos e inválidos, voz, consentimento, lembretes, PDF e desempenho |
