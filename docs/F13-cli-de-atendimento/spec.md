# Spec: F13. CLI de Atendimento

**Complexity:** simple

## 1. Technical Overview

**What:** o subcomando `chat` do executável `sustenido-sdr`: um laço de conversa no terminal que chama o agente do F05 no mesmo processo, sem HTTP. Ao abrir, monta o agente com a mesma partida da aplicação (`start_agent`: verificações do F01, dados, manual, índices de políticas e de produtos); uma falha mostra a mensagem da verificação e sai com código 1. Sem `--session`, abre uma sessão nova e mostra `Sessão: <id> (use --session <id> para retomar)`; com `--session`, retoma a sessão (desconhecida: `Não encontrei essa conversa.` e código 2). Lê as linhas do cliente com o prompt `Você: `, mostra `Morgana está digitando...` enquanto espera e exibe `Morgana: <resposta>` exatamente como o F05 devolveu, inclusive a mensagem de instabilidade. Tem os comandos `/novo`, `/sair` e `/ajuda`, encerra com `Até mais! 🎶` em `/sair`, Ctrl+C e Ctrl+D, e, com `--save <caminho.md>`, grava a transcrição em Markdown ao fim de cada turno. Entrada e saída em UTF-8 em qualquer terminal, inclusive Windows.

**Why:** a ADR-001 (§3) troca a CLI sobre HTTP pela CLI no mesmo processo: o desafio pede "o agente funcionando", e assim ele fica utilizável logo depois do F05, sem esperar a API opcional (F12). A transcrição com `--save` é a matéria-prima das conversas de exemplo (F14), e por isso grava só o texto mascarado que o F05 devolve (Regra 10) e é reescrita a cada turno, para não perder a conversa numa interrupção.

**Zona vermelha (adjacente).** O F13 não decide nada de segurança: a validação do ID de sessão (Regra 15) e a máscara do telefone (Regra 10) são do F11, do F04 e do F05. Ele precisa só não contorná-las: retomar pelo ID que o F05 valida, sem criar arquivo para um ID recusado, e gravar na transcrição a mensagem mascarada (`AgentReply.customer_text`), nunca a linha digitada. Os itens que provam isso são marcados no contrato.

**Scope:**

**Included:**
- Subcomando `chat` no executável existente (`sustenido_sdr.cli`), com as opções `--session <id>` e `--save <caminho.md>`.
- Partida pelo `start_agent` do F05; configuração inválida ou verificação que falha → mensagem da origem e código 1.
- Sessão nova ou retomada; ID desconhecido ou malformado → `Não encontrei essa conversa.` e código 2, sem criar arquivo.
- Laço de conversa: prompt `Você: `, indicador `Morgana está digitando...` substituído pela resposta, prefixo `Morgana: `, texto do F05 sem reescrita, linhas vazias ignoradas.
- Comandos `/novo` (sessão nova), `/sair` (despedida e código 0) e `/ajuda` (lista os comandos); outro texto começando com `/` recebe uma linha de comando desconhecido.
- Encerramento com a despedida e código 0 em Ctrl+C (no prompt ou durante a espera) e em Ctrl+D (fim da entrada).
- `--save`: transcrição em Markdown com cabeçalho (ID da sessão, data de referência quando há, data da geração) e os turnos `**Cliente:**` / `**Morgana:**`, reescrita ao fim de cada turno; `/novo` abre uma seção nova no mesmo arquivo.
- Entrada e saída em UTF-8.
- Documentação: como rodar o chat, decisões e limitações no `README.md`, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`.

**Deferred (Full Scope, ADR-001 §3 e PRD §6 F13):**
- Exibir as últimas 6 mensagens antes do prompt ao retomar com `--session` (o critério "(Full Scope)" do PRD §9 F13 acompanha esse item).

**Excluded (owned by other features):**
- O pipeline, a persona, os textos fixos, a política de tempo e a mensagem de instabilidade (F05).
- Emissão e validação do ID, histórico e estado em disco (F11).
- As verificações de partida em si (F01, F02, F03, F06).
- API HTTP (F12, opcional) e conversas de exemplo (F14).

**Input contracts (Consumes):**
- F05: `start_agent(settings)`, `Agent.open_session()`, `Agent.resume_session(session_id)`, `Agent.reply(session_id, message)` → `AgentReply` (`text`, `customer_text`, `status`, `session_id`), `SessionStart`, e os erros de sessão reexportados (`InvalidSessionIdError`, `SessionNotFoundError`).
- F01 (base, no fecho do F05): `load_settings`/`ConfigError`, `configure_logging`, `StartupError`, `SystemClock`, `format_date`/`format_time`, o parser e o `main` do executável.

**Output contracts (Provides):**
- Para o F14: a transcrição em Markdown da sessão (data de referência, ID da sessão e turnos), no formato da §6.

### PRD Traceability

| PRD block (F13) | Where it lands |
|---|---|
| Consumes | §1 Input contracts; §5 Interfaces |
| Provides | §1 Output contracts; §6 Transcrição |
| Core Scope | §1 Scope → Included |
| Full Scope additions | §1 Scope → Deferred |
| Capabilities | §3 Decisions; §5 Comando, Laço e Comandos |
| Experience | §5 Textos exibidos |
| Error Handling | §5 Error Handling (o PRD não tem bloco próprio para o F13; vêm das Capabilities) |

## 2. Architecture Impact

Dois módulos novos no pacote `src/sustenido_sdr/cli/` (camada "CLI" de `.claude/rules/arquitetura.md`) e o registro do subcomando no parser existente. Importa o F05 (`sustenido_sdr.agent`) e a base do F01; não importa `session`, `router` nem a API (F12).

- `src/sustenido_sdr/cli/chat.py` (novo), `src/sustenido_sdr/cli/transcript.py` (novo), `src/sustenido_sdr/cli/__init__.py` (registra `chat`)
- `tests/unit/test_cli_chat.py`, `tests/unit/test_cli_chat_transcript.py`, `tests/unit/test_cli_chat_subprocess.py` e `tests/conftest.py` (entrada opcional para o `run_cli`)
- `README.md`, `DEVLOG.md`, `CHECKLIST.md`

```mermaid
graph TD
    U["Terminal (stdin e stdout em UTF-8)"] -->|"linhas do cliente e comandos"| CH["cli.chat.run"]
    CH -->|"start_agent(settings)"| AG["agent (F05)"]
    CH -->|"open_session, resume_session, reply"| AG
    AG -->|"AgentReply (texto, mensagem mascarada, situação)"| CH
    CH -->|"Você:, Morgana está digitando..., Morgana:"| U
    CH -->|"turno mascarado"| TR["cli.transcript.Transcript"]
    TR -->|"reescrita a cada turno"| MD["caminho.md (--save)"]
    MAIN["cli.main (F01)"] -->|"subcomando chat"| CH
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Onde fica | Subcomando `sustenido-sdr chat` no parser do F01, ao lado do `check` (a docstring do `cli/__init__.py` já prevê) | Executável separado | Um comando só, com a mesma ajuda em pt-BR, o mesmo tratamento de erro de uso e a saída em UTF-8 do `main` |
| Partida | `start_agent(settings)` do F05, sem imprimir as linhas das verificações; só a falha aparece | Imprimir as linhas como o `check` | A tela começa pela sessão, como no Experience do PRD; o `check` continua sendo o comando que lista as verificações |
| Seam de teste | `run(args, *, agent_factory=start_agent)`: a função do subcomando recebe a fábrica do agente; os testes passam uma fábrica com os dublês de chat do F05 | Variável de ambiente de teste; subprocesso para tudo | Prova a instabilidade e o contexto sem o Gemini e sem subprocesso (a suíte já passa de 60 s); só 2 testes abrem subprocesso (partida real e UTF-8) |
| Leitura | `input("Você: ")` sobre o `stdin` reconfigurado para UTF-8 (`errors="replace"`); `EOFError` é o Ctrl+D e `KeyboardInterrupt` o Ctrl+C | `sys.stdin.readline` com o prompt à mão | `input` escreve o prompt e lê a linha do mesmo jeito no terminal e no tubo. No Windows, o fim de entrada no console é Ctrl+Z e Enter (limitação no README) |
| Indicador de digitação | Escreve `Morgana está digitando...` sem quebra de linha, chama o agente e, na volta, apaga a linha com `\r`, espaços e `\r` antes de `Morgana: ` | Sequências ANSI | Funciona em qualquer terminal, inclusive o console legado do Windows; num tubo, as duas aparecem na saída, o que permite conferir |
| Texto da Morgana | Exibido exatamente como `AgentReply.text`, com o prefixo só na primeira linha | Quebrar ou formatar o texto | "Sem reescrita" (PRD §6 F13); os parágrafos do F05 vêm separados por linha em branco |
| ID recusado | `InvalidSessionIdError` e `SessionNotFoundError` dão a mesma mensagem e o código 2 | Mensagens diferentes | O PRD tem uma mensagem só; para quem digita, malformado e inexistente são o mesmo problema |
| Transcrição | Módulo próprio que guarda os turnos em memória e reescreve o arquivo inteiro a cada turno (arquivo temporário na mesma pasta e troca atômica); cada sessão é uma seção | Acrescentar no fim do arquivo | Uma interrupção nunca deixa o arquivo pela metade, e o arquivo sempre bate com o que foi exibido |
| O que vai para a transcrição | `AgentReply.customer_text` (mascarada pelo F04/F05) e `AgentReply.text`; os comandos não entram | A linha digitada | O telefone completo nunca vai para o disco (Regra 10), e a transcrição bate com o histórico do F11, que guarda a mesma mensagem mascarada |
| Log | Mantém o `LOG_LEVEL` configurado; durante o chat, o log vai para o arquivo `CHAT_LOG_FILE` (padrão `.logs/chat.log`, acrescentado), e os avisos do Python também (`logging.captureWarnings`, desde 07-12-2026: com o Gemini real, o SDK avisa a cada chamada que o modelo padrão ignora a temperatura). Um aviso emitido antes de o log ir para o arquivo, como na leitura da configuração, fica guardado e entra no arquivo assim que ele abre; se o chat não chega a abrir o arquivo, por configuração inválida ou erro inesperado, o aviso vai para o `stderr`, como antes e sem a máscara do log (desde a revisão da PR #61, `DEVLOG.md` §1.88). A conversa vai para o `stdout` e as falhas para o `stderr` | Log no `stderr` (a decisão original, revista em 10-11-2026: no teste do dono, os avisos de qualidade e as linhas INFO apareciam no meio da conversa); silenciar o log; arquivo dentro do `HISTORY_DIR` (um ID recusado não pode deixar arquivo lá, Regra 15) | Decisão do dono (etapa 1.54 do DEVLOG); o log continua mascarado, porque a máscara vale na criação de cada registro |

### Convenções fixadas para o F13

| Constante | Módulo | Valor | Origem |
|---|---|---|---|
| `EXIT_OK` / `EXIT_FAILURE` | `cli.chat` | `0` / `1` (os do `check`) | PRD §6 F01, F13 |
| `EXIT_SESSION_NOT_FOUND` | `cli.chat` | `2` | PRD §6 F13 |
| `CUSTOMER_PROMPT` | `cli.chat` | `Você: ` | PRD §6 F13 |
| `REPLY_PREFIX` | `cli.chat` | `Morgana: ` | PRD §6 F13 |
| `TYPING_TEXT` | `cli.chat` | `Morgana está digitando...` | PRD §6 F13 |
| `WELCOME_LINES` | `cli.chat` | `Boas-vindas à Empório da Música!` e `Converse com a Morgana sobre preço, disponibilidade, pedidos e regras da loja.` | PRD §6 F13 (decisão do dono, 27-11-2026) |
| `SESSION_LINE` | `cli.chat` | `Sessão: {id} (use --session {id} para retomar)` | PRD §6 F13 |
| `HELP_HINT` | `cli.chat` | `Digite /ajuda para ver os comandos.` | PRD §6 F13 |
| `FAREWELL` | `cli.chat` | `Até mais! 🎶` | PRD §6 F13 |
| `SESSION_NOT_FOUND_MESSAGE` | `cli.chat` | `Não encontrei essa conversa.` | PRD §6 F13 |
| `UNKNOWN_COMMAND_MESSAGE` | `cli.chat` | `Comando desconhecido. Digite /ajuda para ver os comandos.` | Suposição 6 |
| `TRANSCRIPT_WRITE_MESSAGE` | `cli.chat` | `Não consegui gravar a transcrição em {path}.` | Suposição 8 |
| `COMMANDS` | `cli.chat` | `/novo`, `/sair`, `/ajuda` | PRD §6 F13 |

| Item | Valor |
|---|---|
| Ponto de entrada | `sustenido-sdr chat [--session ID] [--save CAMINHO.md]` (também `python -m sustenido_sdr chat`) |
| Testes | `tests/unit/test_cli_chat.py`, `tests/unit/test_cli_chat_transcript.py` (no mesmo processo) e `tests/unit/test_cli_chat_subprocess.py` (2 testes em subprocesso), no padrão de `tests/unit/test_cli_check*.py` |
| Fixtures | Nenhum arquivo novo em `tests/fixtures/`; o subprocesso usa o bloqueio de rede de `tests/fixtures/no_network/` |
| Variáveis de ambiente novas | `CHAT_LOG_FILE` (padrão `.logs/chat.log`), acrescentada depois da entrega (`DEVLOG.md` §1.54): o log do chat vai para esse arquivo, e não para o terminal |
| Dependências novas | nenhuma |

### Suposições e decisões (o dono não respondeu às perguntas; respostas tiradas das fontes)

| # | Decisão | Escolha | Linha da política |
|---|---|---|---|
| 1 | Escopo | Só o Core Scope do PRD §6 F13; a exibição das últimas 6 mensagens na retomada fica em "Deferred", como a ADR-001 (§3) mantém só `/novo`, `/sair`, `/ajuda`, `--session` e `--save` | Scope (Core vs Core+Full) → Core only |
| 2 | Dependência ainda não implementada | O F05 só tem spec, plano e contrato (`docs/F05-persona-morgana-e-orquestracao/`); esta spec usa a interface pública definida lá (§5 da spec do F05). Implementar o F13 depois do F05 | Dependency not yet implemented (o dono aprovou seguir, ADR-001 §7) |
| 3 | Linhas da partida | Não são impressas; uma falha imprime só a mensagem da origem no `stderr` | Technical decisions with a clear recommendation |
| 4 | Linha da sessão na retomada | A mesma `Sessão: <id> (use --session <id> para retomar)`, seguida de `Digite /ajuda para ver os comandos.` | Partial PRD specifications |
| 5 | Mensagem de ID desconhecido | No `stderr`, como as outras falhas do executável | Partial PRD specifications |
| 6 | Comando desconhecido | Linha que começa com `/` e não é um dos três comandos (depois de tirar os espaços das pontas; maiúsculas contam) recebe `UNKNOWN_COMMAND_MESSAGE` e não vai ao agente | Description too vague |
| 7 | Linha vazia | Só espaços ou vazia: ignorada, sem chamar o agente (o F05 recusa mensagem vazia) | Technical decisions with a clear recommendation |
| 8 | `--save` que não pode ser gravado | Na abertura (antes da conversa), o cabeçalho é gravado; falha → `TRANSCRIPT_WRITE_MESSAGE` no `stderr` e código 1. Falha numa gravação durante a conversa → a mesma mensagem no `stderr`, e a conversa segue | Partial PRD specifications |
| 9 | Arquivo de `--save` já existente | É substituído na abertura: a transcrição é desta execução | Partial PRD specifications |
| 10 | `/novo` com `--save` | Nova seção `## Sessão <id>` no mesmo arquivo, com o próprio cabeçalho | Partial PRD specifications |
| 11 | "Limpa o contexto da tela" (`/novo`) | Lido como contexto novo (sessão nova) com a linha da sessão nova; a tela não é apagada (sequências de controle sujariam tubos e testes) | Partial PRD specifications |
| 12 | Data de referência no cabeçalho | `Data de referência (REFERENCE_DATE): dd/mm/aaaa HH:MM`, como a linha `Relógio` do `check`; ausente sem `REFERENCE_DATE` | Partial PRD specifications |
| 13 | Data da geração | `Gerada em: dd/mm/aaaa HH:MM`, pelo relógio do sistema do F01 no fuso da loja (`SystemClock`), e não pela data de referência | Partial PRD specifications |
| 14 | Turno de instabilidade | Exibido e gravado na transcrição como foi exibido; o F05 não o grava no histórico, e a diferença fica documentada (o F14 confere exemplos sem instabilidade) | Partial PRD specifications |
| 15 | Ctrl+C durante a espera | Despedida e código 0; o turno interrompido não é exibido nem gravado na transcrição | Partial PRD specifications |
| 16 | Erro inesperado no laço | O `run` do chat faz o papel da última linha de defesa do `main` enquanto o log ainda vai para o arquivo: mensagem genérica do F01 no `stderr` e código 1, com o detalhe só no arquivo de log (revisto em 10-11-2026, etapa 1.54 do DEVLOG; antes, a pilha saía no terminal) | Multiple conflicting patterns in the codebase (padrão existente) |
| 17 | Saída em UTF-8 | O `main` já reconfigura `stdout` e `stderr`; o `chat` reconfigura também o `stdin` | Technical decisions with a clear recommendation |
| 18 | Superfície do contrato | Só `## CLI`: o F13 é um comando de terminal; o consumidor da transcrição (F14) está fora do fecho, e o critério de integração F13 → F14 é do F14 | Contract surface set ambiguous |
| 19 | Testes no mesmo processo | A função do subcomando com a fábrica do agente substituível, `stdin` trocado por texto e `stdout`/`stderr` capturados; subprocesso só para a partida real em modo `fake` e para o UTF-8 sem `PYTHONIOENCODING` | Technical decisions with a clear recommendation |
| 20 | Quality gate | `make check`, detectado no `Makefile` e no `CLAUDE.md` | Quality gates clarification (detected gates) |

### Divergências encontradas

- **PRD × PRD:** o Experience do F01 diz que a aplicação mostra uma linha por verificação na partida; o Experience do F13 começa pela linha da sessão. Vale o F13 para o `chat` (Suposição 3); o `check` continua mostrando as linhas.
- **PRD × plataforma:** o PRD fala em Ctrl+D; no console do Windows, o fim de entrada é Ctrl+Z seguido de Enter. O comportamento é o mesmo (`EOFError`); fica documentado no README.
- **`core.md` e `CLAUDE.md`:** o "Comandos" de `core.md` e o `CLAUDE.md` dizem que `chat` ainda não existe; atualizar na entrega da implementação (o `.claude/` pelo rascunho e pelo `render`; o `CLAUDE.md` só com a permissão do dono).

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/cli/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/cli/__init__.py` | Modified | Parser do executável | Registra o subcomando `chat` ao lado do `check`; docstring atualizada |
| `src/sustenido_sdr/cli/chat.py` | New | Subcomando `chat` | `add_parser` (opções e ajuda em pt-BR); `run(args, *, agent_factory)`: configuração, log, partida, sessão, laço, comandos, indicador, encerramento e códigos de saída; constantes da §3 |
| `src/sustenido_sdr/cli/transcript.py` | New | Transcrição em Markdown | `Transcript(path, *, reference_date, clock)`: `start_session(session_id)`, `add_turn(customer_text, reply_text)` e a reescrita atômica do arquivo a cada mudança; `TranscriptWriteError` com mensagem fixa |

**Testes:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/test_cli_chat.py` | New | Laço, comandos, sessão e falhas | No mesmo processo, com a fábrica do agente de teste (componentes reais e dublês de chat do F05) |
| `tests/unit/test_cli_chat_transcript.py` | New | `--save` | Cabeçalho, turnos, reescrita a cada turno, máscara, caminho inválido |
| `tests/unit/test_cli_chat_subprocess.py` | New | Partida real e UTF-8 | 2 subprocessos em modo `fake`, rede bloqueada, sem `PYTHONIOENCODING` |
| `tests/conftest.py` | Modified | Helper do subprocesso | `run_cli` aceita a entrada padrão (bytes) |
| `README.md`, `DEVLOG.md`, `CHECKLIST.md` | Modified | Documentação | Como rodar o chat (comandos, `--session`, `--save`, o log em `CHAT_LOG_FILE`, Ctrl+Z no Windows), decisões e limitações |

## 5. API Contracts

O F13 não expõe HTTP. O contrato é a linha de comando.

### Comando

```
sustenido-sdr chat [--session ID] [--save CAMINHO.md]
```

| Opção | Obrigatória | Descrição |
|---|---|---|
| `--session ID` | Não | Retoma a sessão emitida `ID` |
| `--save CAMINHO.md` | Não | Grava a transcrição em Markdown, reescrita ao fim de cada turno |

| Código de saída | Quando |
|---|---|
| `0` | `/sair`, Ctrl+C ou fim da entrada |
| `1` | Configuração inválida, verificação de partida que falhou, `--save` que não pode ser gravado na abertura, erro inesperado |
| `2` | `--session` desconhecido ou malformado; erro de uso do parser (padrão do executável) |

### Fluxo

1. Reconfigura o `stdin` para UTF-8. Lê a configuração (`ConfigError` → mensagem no `stderr`, código 1) e configura o log.
2. `agent = agent_factory(settings)` (`StartupError` → mensagem no `stderr`, código 1).
3. Sessão: com `--session`, `agent.resume_session(id)` (`InvalidSessionIdError` ou `SessionNotFoundError` → `Não encontrei essa conversa.` no `stderr`, código 2); sem, `agent.open_session()`.
4. Com `--save`, abre a transcrição e grava o cabeçalho (falha → mensagem, código 1).
5. Mostra as duas linhas de `WELCOME_LINES`, uma linha vazia, `Sessão: <id> (use --session <id> para retomar)` e `Digite /ajuda para ver os comandos.` As boas-vindas são da CLI, não da Morgana, que continua se apresentando na primeira resposta (PRD §6 F05); não entram na transcrição do `--save`.
6. Laço: `input("Você: ")`.
   - Vazia → próxima linha.
   - `/sair` → despedida, código 0. `/ajuda` → lista. `/novo` → `open_session()`, linha da sessão nova e, com `--save`, nova seção. Outro `/...` → comando desconhecido.
   - Mensagem → escreve `Morgana está digitando...`, chama `agent.reply(session_id, linha)`, apaga a linha do indicador e mostra `Morgana: <text>`; com `--save`, `add_turn(customer_text, text)`.
   - `EOFError` ou `KeyboardInterrupt` (no prompt ou na espera) → despedida, código 0.

### Textos exibidos

| Momento | Saída | Texto |
|---|---|---|
| Sessão aberta ou retomada | `stdout` | `Boas-vindas à Empório da Música!`, `Converse com a Morgana sobre preço, disponibilidade, pedidos e regras da loja.`, uma linha vazia, `Sessão: <id> (use --session <id> para retomar)` e `Digite /ajuda para ver os comandos.` |
| Prompt | `stdout` | `Você: ` |
| Espera | `stdout` | `Morgana está digitando...`, apagado na volta |
| Resposta | `stdout` | `Morgana: <AgentReply.text>` |
| `/ajuda` | `stdout` | `Comandos:` e uma linha por comando: `/novo  começa uma conversa nova`, `/sair  encerra a conversa (também Ctrl+C ou Ctrl+D)`, `/ajuda mostra esta ajuda` |
| Encerramento | `stdout` | `Até mais! 🎶` |
| Comando desconhecido | `stdout` | `Comando desconhecido. Digite /ajuda para ver os comandos.` |
| ID recusado | `stderr` | `Não encontrei essa conversa.` |
| Falha de partida | `stderr` | A mensagem da origem (F01, F02, F03, F06), sem reescrita |
| `--save` sem gravação | `stderr` | `Não consegui gravar a transcrição em <caminho>.` |

### Error Handling

| Situação | Comportamento |
|---|---|
| Configuração inválida (por exemplo, sem `GOOGLE_API_KEY` no modo `gemini`) | Mensagem do F01 no `stderr`, código 1, nenhuma sessão criada |
| Verificação de partida que falha | Mensagem da verificação no `stderr`, código 1, nenhuma sessão criada |
| `--session` desconhecido ou malformado | `Não encontrei essa conversa.`, código 2, nenhum arquivo criado |
| Gemini indisponível | `Morgana: ` + a mensagem de instabilidade do F05, sem reescrita; o laço continua |
| `--save` sem gravação na abertura / durante a conversa | Código 1 antes da conversa / mensagem no `stderr` e a conversa segue |
| Ctrl+C no prompt ou na espera; fim da entrada | Despedida, código 0, sem rastro de pilha |
| Erro inesperado | `Algo deu errado na inicialização. Veja o log.` e código 1, com o detalhe só no arquivo de log (`CHAT_LOG_FILE`), mascarado |
| `CHAT_LOG_FILE` que não pode ser aberto | `Configuração inválida em CHAT_LOG_FILE. Veja .env.example.` e código 1, antes de qualquer sessão |

## 6. Data Model

Não há banco. O único arquivo do F13 é a transcrição de `--save`, em UTF-8.

### Transcrição (`--save`)

```markdown
# Conversa com a Morgana

## Sessão k3f9a2x7qm

- Data de referência (REFERENCE_DATE): 07/11/2026 10:00
- Gerada em: 02/11/2026 18:40

**Cliente:** quanto custa o Takamine GD20?

**Morgana:** O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05 (5% de desconto) e dá pra parcelar em até 12x de R$ 183,25 sem juros.
```

| Parte | Regra |
|---|---|
| Título | `# Conversa com a Morgana`, uma vez |
| Seção | `## Sessão <id>` por sessão da execução (a inicial e cada `/novo`) |
| Cabeçalho | `- Data de referência (REFERENCE_DATE): ...` só com `REFERENCE_DATE`; `- Gerada em: ...` sempre |
| Turno | `**Cliente:** <customer_text>` e `**Morgana:** <text>`, em parágrafos; o texto da Morgana mantém as quebras de linha do F05 |
| Gravação | Arquivo inteiro reescrito (temporário na mesma pasta e troca atômica) na abertura, em cada `/novo` e ao fim de cada turno |

## 7. Testing Strategy

**Nota (18-11-2026):** as funções de teste desta seção são o plano escrito antes do TDD, e alguns nomes finais diferem ou viraram mais de um teste. Do plano, não existem com esse nome: `test_end_of_input_and_ctrl_c`, `test_unknown_or_malformed_session_exits_2` e `test_startup_failure_exits_1`. Os testes em vigor são os de `tests/unit/test_cli_chat*.py` (`DEVLOG.md` §1.57).

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/test_cli_chat.py` | Integration (no mesmo processo) | `cli.chat.run` com o agente de teste | Laço, comandos, sessão, encerramento, instabilidade |
| `tests/unit/test_cli_chat_transcript.py` | Integration (no mesmo processo) | `--save` e `cli.transcript` | Formato, reescrita, máscara, falha |
| `tests/unit/test_cli_chat_subprocess.py` | Integration (subprocesso) | `sustenido-sdr chat` real em modo `fake` | Partida real sem API e UTF-8 |

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_new_session_line_and_help_hint` | Abrir e `/sair` | Linha da sessão com o mesmo ID, dica, código 0 |
| `test_the_welcome_opens_the_chat_before_the_session_line` | Abrir (nova e retomada) e `/sair` | As duas linhas de boas-vindas no topo, antes da linha da sessão |
| `test_message_shows_typing_then_reply_verbatim` | "oi" | Prompt, indicador antes da resposta, `Morgana: ` + texto do agente |
| `test_blank_lines_are_ignored` | "", "   " | Agente não chamado |
| `test_help_lists_the_three_commands` / `test_unknown_command` | `/ajuda`, `/xyz` | Lista; mensagem; agente não chamado |
| `test_new_command_opens_another_session` | `/novo` | IDs diferentes; mensagens na sessão nova |
| `test_exit_command_says_goodbye_and_stops_reading` | `/sair`, "oi" | Despedida, código 0, "oi" não enviado |
| `test_end_of_input_and_ctrl_c` | EOF; `KeyboardInterrupt` no prompt e na espera | Despedida, código 0, sem rastro de pilha |
| `test_resume_remembers_context` | `--session` de sessão gravada | Histórico do roteador com o turno anterior |
| `test_unknown_or_malformed_session_exits_2` | `aaaaaa`, `../x` | Mensagem, código 2, nenhum arquivo |
| `test_startup_failure_exits_1` | sem chave em `gemini`; CSV ausente | Mensagem da origem, código 1, nenhuma sessão |
| `test_unavailable_model_shows_f05_message` | Agente com o dublê que falha | `Morgana: ` + instabilidade, laço continua |
| `test_transcript_header_and_turns` / `test_transcript_without_reference_date` | `--save` | Cabeçalho, turnos, igual ao histórico |
| `test_transcript_is_rewritten_after_each_turn` | Leitura do arquivo entre turnos | 1º turno presente antes do 2º |
| `test_transcript_masks_the_phone` | Mensagem com telefone | `(67) *****-7821`, nenhum `99654` |
| `test_transcript_unwritable_path_exits_1` | Pasta inexistente | Mensagem, código 1 |
| `test_chat_starts_for_real_without_api` / `test_chat_output_and_input_are_utf8` | Subprocesso | Código 0, linha da sessão, bytes UTF-8 estritos, "olá" gravado no histórico |
