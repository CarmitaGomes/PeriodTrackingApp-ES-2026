# Period Tracking App: instalação e execução

Aplicação local de monitorização do ciclo menstrual. Os registos ficam guardados
apenas no computador onde é executada.

> **Recomendação de visualização:** a interface foi desenhada _mobile-first_,
> para smartphone. Para a melhor experiência visual, use dimensões de telemóvel,
> por exemplo as do iPhone 16 Pro Max (440 × 956), no modo responsivo do
> navegador. Ver
> [Visualização em formato de smartphone](#visualização-em-formato-de-smartphone).

## Requisitos

- Python 3.11 ou superior
- Um navegador atual. O registo por voz exige um navegador com reconhecimento de
  voz, como o Chrome ou o Edge. Nos restantes, o registo faz-se por toque ou
  teclado.

## Instalação

Todos os comandos são executados na pasta do projeto (a que contém `main.py`).

### 1. Ambiente virtual (opcional, recomendado)

Evita conflitos com outros projetos Python. Em Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Se o PowerShell bloquear a ativação, execute antes
`Set-ExecutionPolicy -Scope Process RemoteSigned`.

Em macOS ou Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Dependências

```bash
pip install -r requirements.txt
```

## Execução

Há dois cenários. Em ambos, abra <http://localhost:5000> no navegador e prima
`Ctrl+C` no terminal para terminar.

### Cenário A: arranque limpo

```bash
python main.py
```

A aplicação começa sem dados e pede a criação do perfil. A base de dados
`dados_locais.sqlite` é criada no primeiro arranque. Para recomeçar do zero,
termine a aplicação e apague esse ficheiro: todos os registos são perdidos.

### Cenário B: demonstração com cerca de 3 meses de histórico

```bash
python scripts/seed_demo.py --db demo.sqlite
python main.py --db demo.sqlite
```

O primeiro comando cria um perfil fictício com 94 dias de registos (três ciclos
completos de 28 dias e o ciclo atual, no 10.º dia), dois lembretes e sintomas
que acionam o alerta de triagem. A base de dados do cenário A não é alterada.

As datas são calculadas a partir do dia em que o script é executado. O script
recusa ficheiros que já tenham dados: para repetir a demonstração, apague
`demo.sqlite` ou indique outro nome.

### Opções de `main.py`

| Opção               | Efeito                                                                  |
| ------------------- | ----------------------------------------------------------------------- |
| `--porta 5050`      | Usa outra porta, se a 5000 estiver ocupada                              |
| `--db outra.sqlite` | Usa outra base de dados, criada se não existir (a pasta tem de existir) |

## Visualização em formato de smartphone

No Chrome ou no Edge:

1. Abra <http://localhost:5000> e prima `F12` para abrir as DevTools.
2. Prima `Ctrl+Shift+M` (`Cmd+Shift+M` no macOS) para ativar o modo responsivo.
3. Escolha **iPhone 16 Pro Max** na lista de dispositivos. Se não constar da
   lista, escolha **Responsive** e indique **440 × 956**.

Num ecrã de computador a aplicação funciona na mesma, mas o conteúdo fica numa
coluna central estreita.

## Como testar as notificações

As notificações aparecem dentro da aplicação, com uma página aberta no
navegador. Não são notificações do sistema operativo.

| Notificação            | Cor            | Quando aparece                                                 |
| ---------------------- | -------------- | -------------------------------------------------------------- |
| Lembrete de hidratação | Verde-petróleo | À hora definida                                                |
| Lembrete de medicação  | Rosa           | À hora definida                                                |
| Aproximação do período | Rosa           | Do 3.º dia anterior até ao dia previsto da menstruação         |
| Alerta de sintomas     | Âmbar          | Logo após um registo que acione a triagem, e no ecrã **Ciclo** |

Todas se fecham no **×**. A exceção é o alerta mostrado no resultado do registo,
que não tem esse botão. O fecho é memorizado apenas no separador atual: para
rever um aviso já fechado, abra a aplicação num novo separador.

### Lembretes (hidratação e medicação)

1. Use o cenário B ou, no cenário A, faça primeiro o registo de hoje: cada
   lembrete fica associado a um dia já registado.
2. Em **Calendário → Lembretes → Adicionar lembrete**, escolha o tipo, escreva
   uma mensagem e defina a hora para daqui a um ou dois minutos.
3. Mantenha a aplicação aberta. O aviso surge até 15 segundos depois da hora
   marcada: sobreposto à página em **Calendário**, **Relatório** e **Registo**,
   ou no topo do ecrã **Ciclo**.
4. Feche-o no **×**.

O ecrã **Ciclo** mostra também os lembretes de hoje cuja hora já passou e que
ainda não foram fechados. Um lembrete criado com uma hora já ultrapassada só
toca no dia seguinte. Por isso, os dois lembretes da demonstração (hidratação às
11:00 e medicação às 21:00) só aparecem no próprio dia se o script tiver sido
executado antes dessas horas.

### Aproximação do período

Na demonstração a próxima menstruação está prevista para daí a 19 dias, pelo que
este aviso não aparece. Para o ver, crie um perfil numa base de dados nova:

```bash
python main.py --db aproximacao.sqlite
```

No campo **Última menstruação**, indique uma data entre 25 e 28 dias antes de
hoje. Com a duração padrão de 28 dias, o aviso aparece de imediato no ecrã
**Ciclo**.

### Alerta de sintomas (triagem imediata)

- **Com a demonstração:** o alerta está visível ao abrir o ecrã **Ciclo**, com
  dois motivos: falta de energia severa em 4 dias e fluxo durante 8 dias
  consecutivos.
- **Com arranque limpo:** em **Registar sintoma**, assinale **Período ativo**,
  escolha **Severo** em **Cólicas** e prima **Registar**. O alerta surge no
  resultado do registo e depois no ecrã **Ciclo**.

No ecrã **Ciclo**, o **×** fecha o alerta e **Mostrar alerta de sintomas** volta
a abri-lo. Um novo registo que acione a triagem também o reabre. O botão
**Recomendação médica** só pede a região nesse momento, com consentimento
explícito.

A triagem gera um alerta quando, no ciclo atual, se verifica pelo menos uma
destas regras:

1. fluxo ou cólicas com intensidade severa em todos os dias de período
   registados;
2. fluxo durante mais de 7 dias consecutivos;
3. o mesmo sintoma base (corrimento, energia, digestão ou humor) com intensidade
   severa em mais de 3 dias, seguidos ou não.

## Testes automáticos

```bash
pytest -v
pytest --cov=dominio --cov=controlo --cov=dados --cov-report=term-missing
```

Os testes usam bases de dados temporárias e não alteram `dados_locais.sqlite`
nem `demo.sqlite`.

## Privacidade e limitações

- O servidor só aceita ligações do próprio computador.
- Ao usar o microfone, alguns navegadores (como o Chrome) enviam o áudio ao seu
  fornecedor para o transcrever. Para evitar isso, use o registo por toque.
- As notas livres entram no relatório PDF tal como foram escritas.
- A base de dados não está cifrada.
- Os profissionais de saúde apresentados são fictícios e as regras de alerta são
  de demonstração.
- Os lembretes só aparecem com a aplicação aberta numa página do navegador.
- A triagem não substitui o diagnóstico médico presencial.
