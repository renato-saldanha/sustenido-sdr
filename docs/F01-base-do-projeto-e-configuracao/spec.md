# Spec: F01. Base do Projeto e Configuração

**Complexity:** medium

## 1. Technical Overview

**What:** o esqueleto Python do projeto e a infraestrutura comum que todas as outras funcionalidades usam: `pyproject.toml` gerenciado pelo `uv`, pacote `src/sustenido_sdr/`, pasta de testes, lint e o alvo `make check`; a configuração central lida do `.env` e validada na partida; o relógio único da aplicação (fuso America/Campo_Grande ou `REFERENCE_DATE`); o contrato de fatos com as formas canônicas dos valores; os provedores injetáveis de chat e de embeddings (`gemini` ou `fake`); o logger que mascara telefone e e-mail; e o comando `sustenido-sdr check`, que valida configuração, chave e arquivos de dados e termina a inicialização com uma linha por verificação.

**Why:** é a funcionalidade de fundação. Sem ela, cada funcionalidade inventaria a própria leitura de configuração, o próprio relógio e o próprio formato de valor, e o validador anti-alucinação do F09 não teria um contrato único para conferir. Os provedores injetáveis são o que permite a camada de testes sem LLM (F15) rodar sem chave e sem rede, e a validação na partida faz o problema aparecer antes de um cliente ser atendido.

**Scope:**

**Included:**
- Estrutura do repositório: `src/sustenido_sdr/`, `tests/` (`unit/` e, a partir do F15, `eval/`; **superado pelo F15:** o executor fica em `tests/unit/eval/`, ver o item dos alvos `make` abaixo), `eval/cases/golden/`, `eval/cases/adversarial/`, `eval/reports/` (fora do git), `data/` (somente leitura), `.history/` (fora do git) e `examples/`.
- `pyproject.toml` para Python 3.11+, `uv.lock` versionado, configuração do pytest (marcadores `live`, `golden` e `adversarial`; `-m "not live"` como padrão) e do ruff, e o `Makefile` com `check`, `test`, `format` e `install`.
- Configuração central por `.env` com pydantic-settings; `.env.example` completo; `.env` e `eval/reports/` no `.gitignore`.
- Relógio único da aplicação, com `REFERENCE_DATE` opcional.
- Contrato de fatos (tipo, valor exato, rótulo, origem), forma canônica de cada tipo e lista de valores permitidos.
- Provedores injetáveis: Gemini (chat e embeddings via LangChain) e dublês determinísticos (`LLM_MODE=fake`).
- Logger com data-hora local, nível, módulo e ID da requisição, que mascara telefone e e-mail e nunca exibe a chave.
- Verificações de partida extensíveis e o comando `sustenido-sdr check`.
- Entradas do `README.md` ("Como rodar") para instalar, verificar e rodar o `check`.

**Excluded (owned by other features):**
- Carga, limpeza e consulta dos CSVs (F02); o F01 só confere que os arquivos existem e são legíveis.
- Extração do PDF e índice vetorial (F03). O leitor de PDF entra como dependência no F03 (ver §3).
- Subcomandos `serve` (F12) e `chat` (F13), e o servidor HTTP.
- Alvos `make golden` e `make adversarial`, e os runners em `tests/eval/` (F15). Os nomes ficam fixados aqui. **Superado pelo F15:** os casos são JSON, o executor fica em `tests/unit/eval/` e não há alvos `make golden` nem `make adversarial`; as camadas `live` rodam por `uv run pytest -m "live and golden" -n 0` e `uv run pytest -m "live and adversarial" -n 0` (`docs/F15-avaliacao-automatizada/spec.md`).
- Limite de chamadas simultâneas ao modelo (F12, Full Scope), que entra na mesma classe de configuração quando for implementado.

**Input contracts (Consumes):** nenhum; F01 não depende de outra funcionalidade.

**Output contracts (Provides):**
- Configuração central (usada por F02, F03, F04, F05, F06, F11, F12).
- Relógio da aplicação (usado por F07, F08, F11).
- Contrato de fatos e lista de valores permitidos (usados por F06, F07, F08, F09).
- Logger com máscara (usado por F05, F12).
- Provedores de chat e de embeddings (usados por F03, F04, F05, F06).
- Registro de verificações de partida, estendido por F02 e F03 e chamado pelo `lifespan` do F12.

### PRD Traceability

| PRD block (F01) | Where it lands |
|---|---|
| Provides | §1 Output contracts, §5 Interfaces |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model |
| Experience | §5 (comando `check` e mensagens) |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

Projeto novo: todos os componentes são criados.

- `pyproject.toml`, `uv.lock`, `Makefile`, `.env.example`, `.gitignore`
- `src/sustenido_sdr/config.py`, `clock.py`, `facts.py`, `providers.py`, `logging.py`, `startup.py`, `cli/__init__.py`, `cli/check.py`, `__main__.py`
- `tests/conftest.py`, `tests/unit/`

```mermaid
graph TD
    ENV[".env / variáveis de ambiente"] --> CFG["config.Settings"]
    CFG --> CLK["clock.AppClock"]
    CFG --> PRV["providers (gemini | fake)"]
    CFG --> LOG["logging (máscara)"]
    CFG --> STU["startup (verificações)"]
    STU --> DATA["data/ (6 CSVs + PDF)"]
    STU --> GEM["Gemini API (validação da chave)"]
    CLI["sustenido-sdr check"] --> STU
    FCT["facts (contrato e formas canônicas)"]
    PRV --> LATER["F03, F04, F05, F06"]
    FCT --> LATER2["F06, F07, F08, F09"]
    STU --> F12["F12 lifespan"]
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Ambiente e dependências | `uv` com `pyproject.toml` (PEP 621), grupo `dev` (PEP 735) e `uv.lock` versionado; instalação com `uv sync` | pip + venv sem lock | Exige `uv` instalado; em troca, o avaliador instala exatamente as versões testadas |
| Layout | src layout: `src/sustenido_sdr/` | pacote na raiz | Um nível a mais; os testes passam a rodar contra o pacote instalado, o que expõe erro de empacotamento |
| Configuração | pydantic-settings, uma única classe `Settings`, chave como `SecretStr` | dataclass + python-dotenv | Uma dependência a mais (já vem com o ecossistema do FastAPI); validação e ocultação da chave deixam de ser manuais |
| Comando de partida | executável `sustenido-sdr` (`[project.scripts]`) com subcomandos em argparse; F01 entrega `check`, F12 acrescenta `serve` e F13 `chat` | `python -m` por módulo | Um nome de comando único para tudo; argparse evita dependência de CLI |
| Verificação | `make check` = `ruff check .` + `ruff format --check .` + `pytest`; o README traz os comandos `uv run` equivalentes | só comandos `uv run` | Depende do GNU make, presente na máquina do dono; quem não tem make usa os comandos do README |
| Marcadores do pytest | `live` (Gemini real), `golden`, `adversarial` e `timing` (limite de tempo de parede, rodado em série pelo `make check`) registrados; `addopts = -m "not live" -n 4` (o `-n 4` desde a etapa 1.42 do `DEVLOG.md`, o `timing` desde a 1.51), então `pytest` sozinho é a camada sem LLM | marcador só no F15 | Os nomes ficam fixos desde já; `pytest -m live ...` sobrepõe o padrão porque o último `-m` vale |
| Fuso horário | `zoneinfo` com `ZoneInfo("America/Campo_Grande")` e a dependência `tzdata` | depender do banco de fusos do sistema | No Windows o sistema não traz o banco de fusos (`ZoneInfoNotFoundError` conferido na máquina do dono); `tzdata` resolve em qualquer sistema |
| Modelos Gemini | padrões `gemini-3.5-flash-lite` (chat) e `gemini-embedding-001` (embeddings), configuráveis por `.env` | `gemini-2.5-pro`; `gemini-2.5-flash` (o padrão de chat até 02-11-2026); `gemini-3.1-flash-lite` (o padrão de chat de 02-11-2026 a 06-11-2026) | Chat mais rápido e barato, adequado ao p95 de 10 s do PRD; os IDs vigentes devem ser conferidos no Google AI Studio. Decisão do dono em 02-11-2026: o padrão de chat passou de `gemini-2.5-flash` para `gemini-3.1-flash-lite`, porque o `gemini-2.5-flash` responde 404 ("no longer available to new users") para chaves novas. Decisão do dono em 06-11-2026: o padrão de chat passou de `gemini-3.1-flash-lite` para `gemini-3.5-flash-lite`, porque, em 5 chamadas por modelo (medidas em 02-11-2026), o `gemini-3.1-flash-lite` respondeu 3 de 5, com mediana de 10,1 s, um 503 e um timeout, e o `gemini-3.5-flash-lite` respondeu 5 de 5, com mediana de 1,1 s |
| Dublês | chat falso roteirizado que registra as requisições e embeddings determinísticos por hash (dimensão 64), via classes do `langchain_core` | mocks por teste | Determinísticos e sem rede; a busca semântica em modo `fake` não tem significado, só reprodutibilidade |
| Validação da chave | no modo `gemini`, a partida faz uma chamada autenticada leve (metadados do modelo de chat configurado) com timeout de 8 s (3 s até 10-11-2026), dentro do orçamento da partida e junto com o import do SDK (a janela efetiva da chamada é de cerca de 6,5 s) | só checar se a variável existe | Exigido pelo PRD ("chave rejeitada encerra"); custa uma chamada por partida e exige rede |
| Leitor de PDF | não entra no F01; o F03 escolhe a biblioteca e a acrescenta ao `pyproject.toml` | declarar já uma biblioteca | Desvio consciente do PRD (que lista "leitor de PDF" no F01): a escolha depende dos testes de extração e de tabelas que são do F03 |
| Mensagem de arquivo de dados | a frase do PRD (`Arquivo de dados não encontrado ou ilegível: <nome do arquivo>.`) seguida da dica `Confira se o arquivo está na pasta de dados.` | manter só a frase do PRD e tirar o `á` do CLI-CHECK-10; trocar a frase por `Arquivo de dados não está acessível: <nome>.` | Desvio consciente do PRD (que fixa só a primeira frase): o CLI-CHECK-10 usa `í`, `á` e `ã` como verificação padrão de acentos no terminal Windows, e a frase do PRD só tem `í` e `ã`. A dica deixa a frase do PRD intacta como prefixo e orienta o usuário; a troca de redação perderia "encontrado" e "ilegível" e mudaria o sentido (um CSV em Latin-1 existe, só não é legível) |
| Orçamento da partida | orçamento interno de 8,4 s: verificações leves de 0,1 s cada e a chave com 8 s, medido no pior caso (o Gemini nunca responde) | a chave com 3 s e o limite de 5 s (a decisão original, revista em 10-11-2026); contar o relógio desde o início do processo | O limite de 10 s é de relógio, e ficam fora do orçamento interno cerca de 0,5 s antes e 0,5 s depois; contar desde o início do processo exigiria um parâmetro novo nas verificações. O import do SDK (1,6 a 1,9 s, mais com a máquina fria) sai do mesmo orçamento: com a chave em 3 s, a chamada ficava com cerca de 1,5 s, e a primeira execução do dono em 10-11-2026 falhou com "não consegui validar"; com 8 s, ela fica com cerca de 6,5 s (decisão do dono, etapa 1.54 do DEVLOG) |
| `.env` fora de UTF-8 | mensagem `Arquivo .env ilegível. Salve-o em UTF-8.`, sem o detalhe do erro | deixar o traceback; tentar outras codificações | O `UnicodeDecodeError` guarda o arquivo inteiro, a chave inclusive, então só a mensagem sai; adivinhar a codificação aceitaria um arquivo que as outras ferramentas leem de outro jeito. O PowerShell 5 grava UTF-16 com `echo ... > .env` |

### Convenções fixadas para o projeto

Valores definitivos, para outras funcionalidades e para a configuração do assistente de código repetirem sem interpretação:

| Item | Valor |
|---|---|
| Pacote da aplicação | `src/sustenido_sdr/` (import `sustenido_sdr`) |
| Testes | `tests/`; testes unitários em `tests/unit/` espelhando o pacote; runners de avaliação em `tests/eval/` (F15; superado: o F15 os pôs em `tests/unit/eval/`) |
| Casos golden e adversariais | `eval/cases/golden/*.yaml` e `eval/cases/adversarial/*.yaml` (superado: o F15 usa `*.json`) |
| Relatórios de avaliação | `eval/reports/` (no `.gitignore`) |
| Fixtures de teste | `tests/fixtures/`; dados reais de exemplo vêm de `data/` copiado para diretório temporário |
| Marcadores | `live` (exige `GOOGLE_API_KEY` e rede), `golden`, `adversarial`; padrão `-m "not live"` |
| Verificação completa | `make check` |
| Testes sem LLM | `uv run pytest` |
| Golden e adversarial (F15) | `make golden` = `uv run pytest -m "live and golden"`; `make adversarial` = `uv run pytest -m "live and adversarial"` (superado: o F15 não criou os alvos, e os comandos levam `-n 0`) |
| Instalação | `uv sync` (ou `make install`) |
| Partida | `uv run sustenido-sdr check` |
| Dependência de fuso | `tzdata` |

### Suposições

- O tipo de fato `installments` (parcelas, forma canônica `12x`) é acrescentado aos 13 tipos do PRD, porque o exemplo de valor permitido do próprio PRD (`12x`) não pertence a nenhum deles.
- Falha de rede ou timeout ao validar a chave encerra a partida com código 1 e a mensagem `Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo.` (o PRD não define esse caso; falhar fechado segue a regra de segurança).
- `LLM_MODE` com valor diferente de `gemini` ou `fake` encerra com `LLM_MODE inválido. Use gemini ou fake.`; outra variável inválida encerra com `Configuração inválida em <VARIÁVEL>. Veja .env.example.`
- Os nomes das variáveis que o PRD não nomeia (modelos, diretórios, limites, nível de log) seguem a tabela da §6.
- "O comando de partida carrega configuração e dados" significa, no F01, validar a configuração e a presença e a legibilidade dos arquivos de dados; a carga dos CSVs é do F02, que registra a própria verificação.
- Os testes nunca leem o `.env` real do projeto: a configuração é montada sem arquivo de ambiente, e os testes do comando rodam em diretório temporário com `GOOGLE_API_KEY` removida do ambiente.
- Versões mínimas das dependências são fixadas na implementação com o que o `uv` resolver; o `uv.lock` é a referência exata.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/__init__.py` | New | Pacote | Versão do pacote |
| `src/sustenido_sdr/config.py` | New | Configuração central | Classe `Settings` (pydantic-settings); validação de `REFERENCE_DATE`, `LLM_MODE` e limites; caminhos dos 6 CSVs e do PDF derivados de `DATA_DIR`; tradução dos erros de validação para as mensagens em português |
| `src/sustenido_sdr/clock.py` | New | Relógio da aplicação | Interface `Clock` (`now()` sempre com fuso); `SystemClock` em America/Campo_Grande; `FixedClock` para `REFERENCE_DATE` e para testes, com avanço explícito; `build_clock(settings)` |
| `src/sustenido_sdr/facts.py` | New | Contrato de fatos | Enum `FactKind`; modelo imutável `Fact` com validação de valor por tipo; formas canônicas (`format_brl`, percentual, data, horário, parcelas); `allowed_values(facts, extra)` |
| `src/sustenido_sdr/providers.py` | New | Provedores injetáveis | `build_chat_model(settings, temperature)` e `build_embeddings(settings)`; `FakeChatModel` roteirizado que registra requisições; embeddings determinísticos; validação leve da chave do Gemini |
| `src/sustenido_sdr/logging.py` | New | Logger com máscara | `configure_logging(settings, *, stream=None)` (o `stream` existe desde a implementação do F01; desde o `DEVLOG.md` §1.54, o `chat` passa por ele o arquivo `CHAT_LOG_FILE`); máscara de telefone, e-mail e segredos registrados aplicada na criação do registro de log (fábrica de `LogRecord`, mais o `Logger.makeRecord` para o texto de `extra=`) e de novo no formatter, para valer em qualquer handler; `httpx` e `httpcore` silenciados abaixo de WARNING; ID da requisição por `contextvars` |
| `src/sustenido_sdr/startup.py` | New | Verificações de partida | Tipo `StartupCheck` e registro extensível; verificações do F01 (modo, chave definida, rastreamento do F16, arquivos de dados, chave aceita, relógio); `StartupError` com mensagem pronta; limite de 10 s de relógio (orçamento interno de 8,4 s) |
| `src/sustenido_sdr/cli/__init__.py` | New | Executável `sustenido-sdr` | `main()` com argparse e subcomandos; saída em UTF-8 em qualquer terminal; erro vira mensagem em português e código de saída |
| `src/sustenido_sdr/cli/check.py` | New | Subcomando `check` | Roda as verificações de partida e imprime uma linha por verificação |
| `src/sustenido_sdr/__main__.py` | New | `python -m sustenido_sdr` | Encaminha para `cli.main()` |

**Projeto e repositório:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `pyproject.toml` | New | Metadados e ferramentas | `requires-python = ">=3.11"`; dependências (fastapi, pydantic-settings, langchain-core, langchain-google-genai, pandas, tzdata), cada uma com piso de versão igual ao do `uv.lock` (major.minor), porque o `providers` depende do `client` da série 4.x do `langchain-google-genai`; grupo `dev` (pytest, ruff); `[project.scripts]`; `[tool.pytest.ini_options]`; `[tool.ruff]` |
| `uv.lock` | New | Versões exatas | Gerado e versionado |
| `Makefile` | New | Alvo único de verificação | `install`, `check`, `test`, `format` |
| `.env.example` | Modified | Modelo do `.env` | `GOOGLE_API_KEY=` sem valor; as demais 12 variáveis da §6 comentadas com o valor padrão, e `REFERENCE_DATE`, que não tem padrão, comentada sem valor |
| `.gitignore` | Modified | Ignorados | Acrescenta `eval/reports/` (`.env`, `.history/`, `.venv/` já estão) |
| `eval/cases/golden/.gitkeep`, `eval/cases/adversarial/.gitkeep` | New | Estrutura | Pastas dos casos do F15 versionadas desde já |
| `README.md` | Modified | "Como rodar" | `uv sync`, `.env`, `make check`, `uv run sustenido-sdr check` e equivalentes sem make |

## 5. API Contracts

O F01 não expõe HTTP. Os contratos públicos são o comando de linha e as interfaces Python consumidas pelas outras funcionalidades.

### Comando `sustenido-sdr check`

- **Invocação:** `uv run sustenido-sdr check` (também `python -m sustenido_sdr check`), no diretório do projeto; lê `.env` do diretório atual e as variáveis de ambiente (estas têm precedência).
- **Saída de sucesso (stdout, UTF-8), código 0**, uma linha por verificação, sem nenhum valor secreto:

Modo `fake`:
```text
Modo dos provedores: fake
Chave do Gemini: não exigida no modo fake
Rastreamento (Langfuse): desligado
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Relógio: 31/10/2026 10:00 (REFERENCE_DATE)
Inicialização concluída.
```

Modo `gemini`:
```text
Modo dos provedores: gemini
Chave do Gemini: definida
Rastreamento (Langfuse): desligado
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Chave do Gemini: aceita
Relógio: 01/11/2026 14:32 (relógio do sistema, America/Campo_Grande)
Inicialização concluída.
```

- **Depois do F02:** a composição do comando (`cli/check.py`) registra a verificação `Dados carregados` do F02 depois do relógio, então a linha `Dados carregados: ...` aparece antes de `Inicialização concluída.`, e o relatório de qualidade dos dados sai no stderr (linhas WARNING). O stderr do caso de sucesso deixa de ser vazio, e o item `CLI-CHECK-01` do contrato fica velho até a regeneração (F02 spec, Suposição 16; proposta com o dono como responsável).
- **Integrado com a onda 2:** o `check` mostra também as linhas das outras funcionalidades, na ordem em que `cli/check.py` as registra (`Dados carregados`, do F02, e depois `Manual de políticas` e `Índice de políticas`, do F03, entre o relógio e `Inicialização concluída.`), e o stderr do caso de sucesso traz as 6 linhas WARNING do relatório de qualidade do F02. Com a onda 3, entra também `Índice de produtos: 65 produtos, em memória` (F06), depois de `Índice de políticas`.
- **Com o F16 (onda 6, ADR-002):** o F01 registra também a verificação `Rastreamento`, logo depois da chave definida. A linha é `Rastreamento (Langfuse): desligado`, ou `ligado` com as duas chaves do Langfuse e `LLM_MODE=gemini`, e não faz chamada de rede; os blocos acima já a mostram.
- **Ordem das verificações:** configuração (inclui `REFERENCE_DATE` e `LLM_MODE`) → chave definida (modo `gemini`) → rastreamento (F16, sem chamada de rede) → arquivos de dados → chave aceita (modo `gemini`, rede) → relógio. A primeira falha encerra.
- **Tempo:** a sequência inteira termina em até 10 s de relógio, contando o início do processo e o encerramento (5 s até 10-11-2026). O orçamento interno é de 8,4 s (verificações leves 4 × 0,1 s e a chave 8 s), porque no pior caso (o Gemini aceita a conexão e nunca responde) o processo leva cerca de 0,5 s para começar e 0,5 s para encerrar; medido em 10-11-2026, o pior caso fica em 9,0 s. O import do SDK do Gemini (1,6 a 1,9 s, mais com a máquina fria) sai do mesmo orçamento, então a chamada de validação da chave tem uma janela de cerca de 6,5 s (8,3 s que a verificação vê, menos o import); com os 3 s de antes, a janela era de cerca de 1,5 s, e uma chave válida falhou fechada com a mensagem de "não consegui validar" na primeira execução do dono, com a máquina fria. Cada verificação vê só os orçamentos registrados até ela (a da chave vê 8,3 s; o relógio, registrado depois, completa os 8,4 s do total), para que verificações registradas depois, como a de dados e a do índice de políticas, não ampliem a janela da chave. O limite de 10 s vale para o caso medido (o servidor aceita a conexão e não responde): o orçamento é orçado, não imposto, porque o `elapsed > budget` só roda depois que a verificação retorna e o timeout do SDK não cobre a resolução de DNS. Simulado em 01-11-2026 um DNS parado por 8 s, a validação levou 8,1 s contra o orçamento de então, 3,4 s. Proposta (responsável: dono): prazo duro, com o validador numa thread e `join(timeout=restante)`; gatilho: antes de o `serve` (F12) reaproveitar a verificação de partida, ou antes da entrega, se o dono quiser o limite garantido com DNS lento. Registrado em 01-11-2026.

### Interfaces Python (consumidas por outras funcionalidades)

| Interface | Módulo | Contrato |
|---|---|---|
| `Settings` / `get_settings()` | `config` | Configuração validada e imutável; `google_api_key` é `SecretStr`; `csv_paths` (6 caminhos) e `policies_pdf_path` derivados de `data_dir` |
| `Clock`, `build_clock(settings)` | `clock` | `now()` devolve `datetime` com fuso America/Campo_Grande; congelado em `REFERENCE_DATE` quando definida |
| `FixedClock(instant)` | `clock` | Relógio de teste; `advance(timedelta)` muda o instante devolvido |
| `Fact`, `FactKind`, `allowed_values(facts, extra=())` | `facts` | Ver §6; `allowed_values` devolve o conjunto de formas canônicas mais os extras normalizados |
| `format_brl(Decimal)` e demais formatadores canônicos | `facts` | Formas da tabela da §6, sem `locale` |
| `build_chat_model(settings, temperature)`, `build_embeddings(settings)` | `providers` | Objetos `BaseChatModel` e `Embeddings` do LangChain; nenhuma chamada de rede na construção |
| `FakeChatModel` | `providers` | Respostas roteirizadas (fila ou resposta padrão), registro das mensagens recebidas, determinístico |
| `configure_logging(settings, *, stream=None)` (o `chat` passa o arquivo `CHAT_LOG_FILE` como `stream` desde o `DEVLOG.md` §1.54), `bind_request_id(id)`, `register_secret(value)` | `logging` | Formato e máscara da §6; segredo registrado é substituído por `***` em toda saída de log |
| `StartupCheck`, `register_check(check)`, `run_startup_checks(settings)` | `startup` | Verificações em ordem de registro; devolve as linhas de resultado ou levanta `StartupError(message)` |

### Error Handling

| Situação | Mensagem (stderr) | Código de saída |
|---|---|---|
| `GOOGLE_API_KEY` ausente ou vazia, modo `gemini` | `Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example).` | 1 |
| Chave recusada pelo Gemini | `A chave do Gemini foi recusada. Confira o valor no .env.` | 1 |
| Sem rede ou timeout ao validar a chave | `Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo.` | 1 |
| CSV ou PDF ausente, CSV fora de UTF-8, PDF que não começa com `%PDF-` | `Arquivo de dados não encontrado ou ilegível: <nome do arquivo>. Confira se o arquivo está na pasta de dados.` | 1 |
| `.env` que não está em UTF-8 (por exemplo, UTF-16 gravado pelo PowerShell 5) | `Arquivo .env ilegível. Salve-o em UTF-8.` | 1 |
| `REFERENCE_DATE` inválida | `REFERENCE_DATE inválida. Use AAAA-MM-DD ou AAAA-MM-DDTHH:MM.` | 1 |
| `LLM_MODE` inválido | `LLM_MODE inválido. Use gemini ou fake.` | 1 |
| Outra variável inválida | `Configuração inválida em <VARIÁVEL>. Veja .env.example.` | 1 |
| Erro inesperado | `Algo deu errado na inicialização. Veja o log.` (detalhe só no log, mascarado) | 1 |

Nenhuma mensagem de erro, rastro de pilha ou linha de log inclui o valor da chave, nem parcialmente; erros de validação do pydantic nunca são impressos crus.

## 6. Data Model

Não há banco de dados. Os modelos são a configuração e o contrato de fatos.

### Configuração (`Settings`)

| Variável de ambiente | Campo | Tipo | Padrão | Validação |
|---|---|---|---|---|
| `GOOGLE_API_KEY` | `google_api_key` | `SecretStr \| None` | — | Obrigatória e não vazia (após remover espaços) quando `LLM_MODE=gemini` |
| `LLM_MODE` | `llm_mode` | enum `gemini`, `fake` | `gemini` | Só esses dois valores |
| `GEMINI_CHAT_MODEL` | `chat_model` | `str` | `gemini-3.5-flash-lite` | Não vazio |
| `GEMINI_EMBEDDING_MODEL` | `embedding_model` | `str` | `gemini-embedding-001` | Não vazio |
| `REFERENCE_DATE` | `reference_date` | `datetime` com fuso `\| None` | — | Só `AAAA-MM-DD` (vira 10:00) ou `AAAA-MM-DDTHH:MM`; interpretada em America/Campo_Grande; sem fuso no texto |
| `DATA_DIR` | `data_dir` | caminho | `data` | — (existência é verificação de partida) |
| `HISTORY_DIR` | `history_dir` | caminho | `.history` | — |
| `API_HOST` | `api_host` | `str` | `127.0.0.1` | Não vazio |
| `API_PORT` | `api_port` | `int` | `8000` | 1 a 65535 |
| `MESSAGE_MAX_CHARS` | `message_max_chars` | `int` | `1000` | ≥ 1 |
| `RATE_LIMIT_SESSION_PER_MINUTE` | `rate_limit_session_per_minute` | `int` | `20` | ≥ 1 |
| `RATE_LIMIT_IP_PER_MINUTE` | `rate_limit_ip_per_minute` | `int` | `60` | ≥ 1 |
| `LOG_LEVEL` | `log_level` | enum `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` | Só esses valores |
| `CHAT_LOG_FILE` | `chat_log_file` | caminho | `.logs/chat.log` | Vazio vira o padrão; arquivo do log do `chat` (F13), fora do `HISTORY_DIR` (acrescentado em 10-11-2026, etapa 1.54 do DEVLOG) |

Arquivos de dados derivados de `data_dir`: `products.csv`, `categories.csv`, `promotions.csv`, `customers.csv`, `orders.csv`, `order_items.csv` e `políticas_da_loja.pdf`.

### Contrato de fatos (`Fact`)

| Campo | Tipo | Descrição |
|---|---|---|
| `kind` | `FactKind` | `price`, `stock`, `promotion`, `deadline`, `percent`, `date`, `time`, `contact`, `order_status`, `tracking`, `name`, `policy`, `protocol`, `installments` |
| `value` | depende do tipo | Valor exato; ver a tabela abaixo |
| `label` | `str` não vazio | Rótulo legível (por exemplo, "preço no PIX") |
| `source` | `str` não vazio | Origem: arquivo e linha (`products.csv:95`) ou seção do manual (`manual §4.1`) |

O modelo é imutável. Valores inválidos para o tipo são recusados na criação.

| Tipo | Valor aceito | Forma canônica | Exemplo |
|---|---|---|---|
| `price` | `Decimal` ≥ 0 (`float` é recusado) | `R$ ` + milhar com ponto, 2 casas com vírgula, `ROUND_HALF_UP` | `Decimal("2199")` → `R$ 2.199,00`; `Decimal("87.475")` → `R$ 87,48` |
| `percent` | `Decimal` ≥ 0 (`float` é recusado) | inteiro sem casas, fração com vírgula, seguido de `%` | `Decimal("20")` → `20%`; `Decimal("12.5")` → `12,5%` |
| `installments` | `int` ≥ 1 | `Nx` | `12` → `12x` |
| `date` | `date` | `dd/mm/aaaa` | `date(2026, 2, 28)` → `28/02/2026` |
| `time` | `time` | `HH:MM` | `time(9, 0)` → `09:00` |
| demais tipos | `str` não vazia | espaços das pontas removidos e espaços internos colapsados | `" 7 dias "` → `7 dias` |

`allowed_values(facts, extra)` devolve um conjunto imutável com a forma canônica de cada fato e cada item de `extra` normalizado como os tipos de texto. Os extras cobrem o que o F09 acrescenta: valores digitados pelo cliente, contagens do código e constantes dos textos fixos.

### Formato e máscara do log

- Linha: `<data-hora local ISO 8601 com deslocamento> <NÍVEL> <módulo> [req=<id ou ->] <mensagem>`.
- Telefone brasileiro em qualquer formato (`(67) 99789-0123`, `67 99789-0123`, `+55 (67) 99789-0123`, `5567997890123`, `99789-0123`) vira `(67) *****-0123`, ou `*****-0123` quando não há DDD.
- E-mail vira primeira letra + `***@` + domínio: `lucas.mendes@jmail.com` → `l***@jmail.com`.
- Todo segredo registrado (a chave, na partida) vira `***`. A máscara vale para mensagem, argumentos e texto de exceção, em todos os níveis.

## 7. Testing Strategy

Os testes vêm antes do código (TDD), não leem o `.env` real e não usam rede. O que exige o Gemini real tem o marcador `live`.

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/conftest.py` | Fixtures | Ambiente isolado (sem `GOOGLE_API_KEY`, sem `.env`), cópia de `data/` em diretório temporário, chave sentinela | — |
| `tests/unit/test_config.py` | Unit | `config` | 95% |
| `tests/unit/test_clock.py` | Unit | `clock` | 100% |
| `tests/unit/test_facts.py` | Unit | `facts` | 100% |
| `tests/unit/test_logging.py` | Unit | `logging` | 95% |
| `tests/unit/test_providers.py` | Unit | `providers` | 90% |
| `tests/unit/test_startup.py` | Unit | `startup` | 95% |
| `tests/unit/test_cli_check.py` | Integration (subprocesso) | `sustenido-sdr check` | Todos os caminhos de saída |
| `tests/unit/test_repository.py` | Integration | `.gitignore`, `.env.example`, `pyproject.toml` | — |
| `tests/unit/test_cli_check_live.py` | Live (`live`) | `check` com o Gemini real | Chave válida e chave inválida |

**`test_config.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_defaults_match_prd` | Configuração mínima no modo `fake` | host `127.0.0.1`, porta `8000`, `.history`, limites 1000/20/60, modelos padrão |
| `test_gemini_mode_requires_key` | Modo `gemini` sem chave | Erro com a mensagem exata do PRD |
| `test_blank_key_is_missing` | Chave só com espaços | Mesma mensagem de chave ausente |
| `test_fake_mode_needs_no_key` | Modo `fake` sem chave | Configuração válida |
| `test_reference_date_formats` | `2026-10-31` e `2026-11-07T14:00` | Instantes com fuso America/Campo_Grande, 10:00 e 14:00 |
| `test_reference_date_rejects_invalid` | `2026-13-45`, `31/10/2026`, `2026-10-31T25:00` | Mensagem de `REFERENCE_DATE` inválida |
| `test_invalid_llm_mode` | `LLM_MODE=openai` | Mensagem de `LLM_MODE` inválido |
| `test_key_hidden_in_repr` | `repr`/`str` da configuração | Chave sentinela ausente |

**`test_clock.py`:** `test_reference_date_only_is_ten_am`, `test_reference_datetime_is_frozen`, `test_system_clock_is_campo_grande_aware` (deslocamento −04:00), `test_fixed_clock_advance`.

**`test_facts.py`:** `test_format_brl_thousands_and_cents`, `test_format_brl_rounds_half_up` (87,475 → 87,48; 80,775 → 80,78), `test_price_rejects_float`, `test_percent_canonical`, `test_installments_canonical`, `test_date_and_time_canonical`, `test_text_kinds_normalized`, `test_allowed_values_union_with_extras`, `test_fact_is_immutable`.

**`test_logging.py`:** `test_masks_phone_formats` (os 5 formatos), `test_masks_email`, `test_redacts_registered_secret` (inteira e em exceção), `test_line_format_has_local_time_level_module_request_id`, `test_message_args_are_masked`.

**`test_providers.py`:** `test_fake_chat_is_deterministic`, `test_fake_chat_records_requests`, `test_fake_embeddings_deterministic_and_fixed_size`, `test_fake_mode_makes_no_network_call` (rede bloqueada no teste), `test_gemini_mode_builds_with_configured_models` (construção sem rede).

**`test_startup.py`:** `test_all_checks_pass_in_fake_mode`, `test_missing_csv_names_file`, `test_non_utf8_csv_names_file`, `test_missing_or_invalid_pdf_names_file`, `test_rejected_key_message` (validador de chave dublê), `test_network_failure_message`, `test_checks_run_in_registration_order`, `test_startup_within_ten_seconds`.

**`test_cli_check.py`:** `test_check_succeeds_in_fake_mode` (código 0, linhas da §5), `test_check_without_key_exits_1`, `test_check_with_removed_csv_exits_1`, `test_check_with_latin1_csv_exits_1`, `test_check_invalid_reference_date_exits_1`, `test_key_never_in_outputs` (chave sentinela ausente de stdout, stderr e log, inteira e em trechos de 6 caracteres), `test_output_is_utf8`.

**`test_repository.py`:** `test_env_is_gitignored` (`git check-ignore .env`), `test_env_example_has_empty_key_and_commented_defaults`, `test_eval_reports_is_gitignored`, `test_pytest_markers_registered_and_live_excluded_by_default`, `test_tzdata_declared`.
