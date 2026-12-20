# Period Tracking App: instalação e execução

Aplicação local de monitorização do ciclo menstrual. Os registos ficam guardados
apenas no computador onde é executada.

## Requisitos

- Python 3.11 ou superior
- Um navegador atual. O registo por voz exige um navegador com reconhecimento de
  voz, como o Chrome ou o Edge. Nos restantes, o registo faz-se por toque ou teclado.

## Instalação

Na pasta do projeto, em Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Em macOS ou Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Se o PowerShell bloquear a ativação, execute antes
`Set-ExecutionPolicy -Scope Process RemoteSigned`.

## Execução

```bash
python main.py
```

Abra <http://localhost:5000> e crie o perfil. Para terminar, prima `Ctrl+C`.

Se a porta 5000 estiver ocupada, escolha outra: `python main.py --porta 5050`.

A base de dados `dados_locais.sqlite` é criada no primeiro arranque. Para recomeçar
do zero, termine a aplicação e apague esse ficheiro: todos os registos são perdidos.

### Usar outra base de dados

A opção `--db` escolhe o ficheiro, que é criado se não existir (a pasta tem de existir):

```bash
python main.py --db outra.sqlite
```

Para experimentar a aplicação com cerca de 3 meses de registos fictícios, incluindo
um ciclo que aciona os alertas:

```bash
python scripts/seed_demo.py --db demo.sqlite
python main.py --db demo.sqlite
```

O script recusa ficheiros que já tenham dados.

## Testes

```bash
pytest -v
pytest --cov=dominio --cov=controlo --cov=dados --cov-report=term-missing
```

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
