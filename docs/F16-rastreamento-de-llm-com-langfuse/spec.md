# Spec: F16. Rastreamento de LLM com Langfuse

**Complexity:** medium

## 1. Technical Overview

**What:** uma camada opcional de rastreamento, decidida na ADR-002. Com `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` definidas e `LLM_MODE=gemini`, o comando `chat` manda ao Langfuse Cloud (região UE, `https://cloud.langfuse.com`) um trace por turno. Cada trace tem:
- **entrada:** a mensagem mascarada do cliente;
- **saída:** a resposta final, depois do guardrail;
- **metadados:** os números da linha de log do turno;
- **sessão:** os 16 primeiros caracteres hexadecimais do SHA-256 do ID da sessão;
- **gerações:** uma por chamada ao modelo de chat (roteador, redação e regeneração), com o modelo, a latência, os tokens, o prompt e a resposta.

Tudo o que sai passa pela máscara do logger do F01. Se a máscara falhar, o lote é descartado. O envio é em segundo plano, e a saída do chat espera por ele no máximo 5 s. Sem as duas chaves, nada muda: o SDK nem é importado. Em qualquer execução, o LangChain não envia nada ao LangSmith. O `check` ganha a linha `Rastreamento (Langfuse): ligado` ou `desligado`.

**Why:** a ADR-002 acrescenta o F16 por decisão do dono (portfólio e investigação da latência do roteador, limitação 1 do README). Nenhuma fonte do desafio pede observabilidade, então a spec fica na mínima que cumpre o PRD §6 F16:
- só o `chat` rastreia;
- não há painel, alerta, dataset nem avaliação do Langfuse.

**Zona vermelha.** O F16 mexe em três zonas de `.claude/rules/zonas-vermelhas.md`:
- "Configuração, chaves do Gemini e do Langfuse e `.env`" (Regras 14 e 28);
- "Rastreamento com Langfuse": máscara na saída, hash do ID de sessão, envio só com as duas chaves e LangSmith desligado (Regras 10, 11, 14 e 15);
- "Dados pessoais dos clientes", pelo logger do F01 que o F16 reaproveita (Regras 10, 11 e 14).

Valem a menor mudança possível, um teste que prove cada comportamento de segurança e a entrega marcada como zona vermelha. Os itens que provam esses comportamentos estão no contrato.

**Scope:**

**Included:**
- Configuração: três variáveis novas na `Settings` do F01, nos quatro lugares que `arquitetura.md` exige:
  - `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY`, segredos registrados na máscara;
  - `LANGFUSE_BASE_URL`, com o padrão `https://cloud.langfuse.com`.
  Uma chave sem a outra, em qualquer modo, encerra a partida com código 1 e `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).`
- Decisão de ligar: as duas chaves definidas e `LLM_MODE=gemini`. No modo `fake`, fica desligado mesmo com as chaves.
- A linha do `check` (`Rastreamento (Langfuse): ligado` ou `desligado`), sem rede e sem valor de chave.
- Pacote novo `src/sustenido_sdr/tracing/`:
  - rastreador sobre o SDK `langfuse` 5.x, importado só quando o rastreamento liga;
  - trace por turno e handler do LangChain que troca o texto do erro do modelo pelo tipo;
  - máscara de exportação com falha fechada;
  - log do SDK e do OpenTelemetry reduzido a um aviso fixo;
  - espera limitada na saída.
- `callbacks` opcionais em `build_chat_model` (F01), `build_router` (F04) e `start_agent` (F05), para o handler chegar às chamadas do roteador e da redação.
- LangSmith sempre desligado no código: `langsmith.configure(enabled=False)` dentro de `build_chat_model`.
- `AgentReply` (F05) com os números do turno (guardrail, chamadas ao modelo e duração), os mesmos da linha de log.
- `chat` (F13):
  - monta o rastreador quando liga;
  - abre o trace em volta de cada turno;
  - faz o envio pendente ao sair (`/sair`, Ctrl+C, Ctrl+D ou erro), com espera de até 5 s, sem mudar a tela nem o código de saída.
- Dependência obrigatória `langfuse` (5.x) e `langsmith` declarado, já instalado como dependência do `langchain-core`.
- Documentação:
  - **README:** configuração opcional e limitações (os dados de nível 2 no Langfuse e o hash de cerca de 50 bits);
  - **`DEVLOG.md` e `CHECKLIST.md`:** a etapa e o item 9;
  - **propostas para o `.claude/`:** `core.md` e `arquitetura.md`, pelo rascunho e pelo `render`.

**Excluded (owned by other features or out of the pilot, PRD §7):**
- Trace de embeddings, da construção dos índices, do `check`, dos testes sem LLM e da avaliação `live`.
- Painéis, alertas, gerenciamento de prompts, datasets e avaliações do Langfuse; Langfuse auto-hospedado.
- O pipeline, a política de tempo e o guardrail (F05, F09); a máscara do telefone antes do modelo (F04); a validação do ID de sessão (F11).

**Input contracts (Consumes):**
- **F01:**
  - `Settings` e `load_settings`/`ConfigError`, com o modo dos provedores;
  - `mask_sensitive`, que mascara segredos registrados, e-mail e telefone;
  - `register_secret`;
  - `configure_logging`;
  - o registro de verificações de partida (`register_check`, `StartupCheck`);
  - `build_chat_model`.
- **F05:**
  - `start_agent`, `Agent.reply`;
  - `AgentReply`: `session_id`, `customer_text` (mascarada pelo F04), `text`, `intents`, `sources`, `status` e, novo, `stats` com `guard`, `model_calls` e `duration_ms`.
- **F13:** o subcomando `chat` (`run`, o laço, os comandos de saída e a fábrica do agente substituível).

**Output contracts (Provides):** nenhum. O PRD não declara Provides para o F16.

### PRD Traceability

| PRD block (F16) | Where it lands |
|---|---|
| Consumes | §1 Input contracts; §5 Interfaces Python |
| Provides | não há |
| Core Scope / Full Scope | não há (o F16 é inteiro de uma prioridade) |
| Capabilities | §3 Decisions; §5 Configuração, Interfaces e Fluxo; §6 Formato do trace |
| Experience | §5 Linha do `check` e Fluxo do turno |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

Um pacote novo, `src/sustenido_sdr/tracing/`, que cai no glob `src/sustenido_sdr/**/*.py` das regras por caminho. Ele depende do F01 (configuração e máscara) e dos tipos do F05 (`AgentReply`), e só o `chat` (F13) o importa.

Para o desligado não carregar o SDK, o pacote é dividido em duas partes:
- o `tracing/__init__.py` e o `tracing/logs.py` não importam `langfuse` nem `opentelemetry`;
- os módulos que importam o SDK (`langfuse_tracer.py`, `masking.py`, `handler.py`) só são carregados por `build_tracer`, quando o rastreamento liga.

Mudanças nas outras camadas, todas opcionais e sem efeito quando o parâmetro novo falta:
- **F01:**
  - `config.py`: 3 campos, validação de par e propriedade `tracing_enabled`;
  - `startup.py`: a verificação "Rastreamento";
  - `providers.py`: `callbacks` e o desligamento do LangSmith.
- **F04:** `router/service.py` (`build_router(settings, callbacks)`).
- **F05:** `agent/assembly.py` (`start_agent(..., callbacks)`); `agent/models.py` e `agent/pipeline.py` (`TurnStats` na `AgentReply`, calculado uma vez e usado na linha de log e na resposta).
- **F13:** `cli/chat.py` (rastreador, trace por turno e envio na saída).

```mermaid
graph TD
    CFG["config.Settings (F01)"] -->|"tracing_enabled"| CH["cli.chat.run (F13)"]
    CFG -->|"tracing_enabled"| CK["startup: verificação Rastreamento (F01)"]
    CK -->|"Rastreamento (Langfuse): ligado ou desligado"| OUT["stdout do check"]
    CH -->|"build_tracer(settings), import tardio"| TR["tracing.LangfuseTracer (F16)"]
    TR -->|"callbacks: handler com erro sanitizado"| CH
    CH -->|"start_agent(settings, callbacks)"| AG["agent (F05)"]
    AG -->|"build_router, build_chat_model com callbacks"| CM["modelos de chat (F01, F04)"]
    CH -->|"tracer.turn(session_id)"| TT["observação chat-turn"]
    CM -->|"gerações aninhadas (contexto copiado para a thread)"| TT
    AG -->|"AgentReply com stats"| CH
    CH -->|"finish(reply): entrada mascarada, saída, metadados, sessão em hash"| TT
    TT -->|"BatchSpanProcessor em segundo plano"| MK["máscara de exportação: mask_sensitive (F01)"]
    MK -->|"lote mascarado; falha descarta o lote"| LF["Langfuse Cloud UE"]
    CH -->|"shutdown com espera de até 5 s"| TR
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Quem abre o trace | O `chat` abre a observação do turno em volta de `agent.reply()` e a fecha com a `AgentReply` (decisão do dono) | O agente recebe um rastreador e abre o trace dentro de `reply()` | O F05, zona vermelha, não depende do F16, e a avaliação e o gerador de exemplos, que usam o agente sem a CLI, nunca rastreiam. Custo: a `AgentReply` ganha os números do turno |
| Números do turno | `TurnStats(guard, model_calls, duration_ms)` na `AgentReply`. O pipeline calcula `duration_ms` uma vez e usa o mesmo valor na linha de log (`in %d ms`) e na resposta | Ler a linha de log | Os metadados batem com o log por construção. A linha de log continua com o mesmo texto, porque `round` e `%.0f` arredondam igual |
| Como o handler chega às chamadas | Parâmetro opcional `callbacks` em `build_chat_model`, `build_router` e `start_agent` (padrão: nenhum). Só o `chat` passa o handler (decisão do dono) | Gancho de contexto do LangChain (`register_configure_hook`) | É o caminho documentado do LangChain, e o handler só existe no processo do `chat`. Muda três assinaturas, sem mudar o comportamento sem o parâmetro |
| Gerações aninhadas no turno | Nada a fazer. A política de tempo do F05 roda cada chamada com `contextvars.copy_context()`, e o contexto do OpenTelemetry é um `ContextVar` | Passar o contexto à mão | Já funciona para o roteador, a redação e a regeneração, que rodam em outra thread |
| Máscara do que é enviado | O gancho `mask_otel_spans` do cliente aplica `mask_sensitive` a todo atributo de texto e a todo item de sequência de textos, inclusive aos valores que o SDK codifica em JSON (entrada, saída e metadados). A máscara não abre a aspa nem a chave do JSON, então o valor continua JSON válido | O gancho `mask`, aplicado só ao que passa pelas APIs do SDK | O gancho de exportação vê os atributos finais de todos os spans. Se ele levantar exceção, o SDK descarta o lote inteiro, que é a falha fechada do PRD |
| Falha da máscara | O gancho pega a própria falha, registra `Trace masking failed (<tipo>); batch dropped` no logger `sustenido_sdr.tracing` e levanta `TraceMaskError` com texto fixo | Deixar a exceção original subir | O SDK registra o texto da exceção (`error='%s'`), e a original poderia carregar o valor que falhou |
| Erro de chamada ao modelo | Subclasse do `CallbackHandler` do SDK que troca o erro de `on_llm_error` por `ModelCallError(<tipo do erro>)` antes de repassar | O handler do SDK puro | O handler do SDK põe `str(erro)` no status do span do OpenTelemetry, e esse campo o gancho de máscara não alcança. O erro do SDK do Gemini pode trazer a requisição (Regra 14) |
| Exceção dentro do turno | Nenhuma exceção atravessa a observação do turno. O rastreador pega a exceção, fecha a observação com nível `ERROR` e o tipo da exceção como mensagem, e a levanta de novo depois do `with` | Deixar a exceção atravessar o `with` | O OpenTelemetry gravaria a mensagem e a pilha como evento do span, fora do alcance da máscara |
| Sessão | `session_hash(id)` = 16 primeiros hexadecimais do SHA-256 do ID em UTF-8, aplicado com `propagate_attributes(session_id=...)` dentro do turno | Mandar o ID | O ID é chave de portador (F11, Regra 15) e nunca sai |
| Log do SDK e do OpenTelemetry | Quando o rastreamento liga, os loggers `langfuse` e `opentelemetry` ficam em WARNING e deixam de propagar. Um handler do F16 troca cada registro deles por um aviso fixo no logger `sustenido_sdr.tracing`, com o nome do logger de origem e o tipo da exceção, quando há | Deixar o log do SDK chegar ao arquivo | O exportador do OpenTelemetry registra o corpo da resposta numa falha de envio, e o PRD pede só o tipo do erro, sem corpo |
| Provedor do OpenTelemetry | O cliente recebe um `TracerProvider` próprio, com `shutdown_on_exit=False`, e não o registra como global | Deixar o SDK criar e registrar o provedor global | Sem o `atexit` do provedor, a única espera na saída é a nossa, de até 5 s. O `shutdown()` do cliente desregistra o `atexit` dele logo no início, e as threads do SDK são daemon |
| Espera na saída | `shutdown()` do rastreador roda o `shutdown()` do cliente numa thread daemon e espera até 5 s (`TRACE_FLUSH_TIMEOUT_SECONDS`). Passou disso, segue sem esperar, e os traces pendentes se perdem | Chamar o `flush()` direto | É o padrão de `agent/calls.py` para uma chamada que pode travar. Sem rede, o chat encerra em até 10 s |
| LangSmith | `build_chat_model` chama `langsmith.configure(enabled=False)` antes de montar qualquer modelo de chat, nos dois modos | Forçar as variáveis de ambiente | É a API pública de desligar, vale para o processo todo e passa na frente das variáveis, que o `langsmith` guarda em cache (`get_env_var` com `lru_cache`). Todo modelo de chat da aplicação passa por `build_chat_model` |
| Linha do `check` | Uma verificação "Rastreamento" no registro do F01 (`startup.py`), logo depois de "Chave definida". Ela só lê a configuração | Registrar no `cli/check.py`, depois dos índices | A base não pode importar o F16 e não precisa: a linha sai da configuração. Antes da "Chave aceita", ela aparece mesmo quando a rede falha |
| Par de chaves | Validador da `Settings`: chave vazia ou só com espaços conta como ausente; uma presente sem a outra é erro, em qualquer modo (decisão do dono). A falta da `GOOGLE_API_KEY` no modo `gemini` é conferida antes | Validar só no modo `gemini` | Uma regra só, e o erro aparece antes de alguém trocar de modo. O `.env.example` traz as duas vazias, e copiá-lo continua dando `desligado` |
| Dependência | `langfuse>=5.3,<6` em `dependencies` (decisão do dono), mais `langsmith` declarado | Extra opcional | O `uv sync` de sempre instala, e os testes com o rastreamento ligado rodam sem passo extra. O import continua tardio |
| Falha ao montar o rastreador | O erro vira aviso no log, só com o tipo, e o chat segue sem rastreamento | Encerrar o chat | O rastreamento é observabilidade, não controle. Sem ele, nada sai, e a falha do Langfuse não chega ao cliente (`integracoes.md`) |

### Convenções fixadas para o F16

| Constante | Módulo | Valor | Origem |
|---|---|---|---|
| `DEFAULT_LANGFUSE_BASE_URL` | `config` | `https://cloud.langfuse.com` | PRD §6 F16 |
| `LANGFUSE_KEYS_TOGETHER_MESSAGE` | `config` | `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).` | PRD §6 F16 |
| `TRACING_ON_LINE` / `TRACING_OFF_LINE` | `startup` | `Rastreamento (Langfuse): ligado` / `Rastreamento (Langfuse): desligado` | PRD §6 F16 |
| `SESSION_HASH_LENGTH` | `tracing` | `16` | PRD §6 F16; `limites-criticos.md` |
| `TRACE_FLUSH_TIMEOUT_SECONDS` | `tracing` | `5.0` | PRD §6 F16; `limites-criticos.md` |
| `TURN_TRACE_NAME` | `tracing` | `chat-turn` | Suposição 6 |
| `SDK_LOGGERS` | `tracing.logs` | `("langfuse", "opentelemetry")` | Decisão "Log do SDK" |
| `SDK_LOG_MESSAGE` | `tracing.logs` | `Langfuse SDK problem in %s (%s)`, com o logger de origem e o tipo da exceção (ou o nível, sem exceção) | Decisão "Log do SDK" |
| `MASK_FAILURE_MESSAGE` | `tracing.masking` | `Trace masking failed (%s); batch dropped` | PRD §6 F16 Error Handling |
| `TRACER_START_FAILED_MESSAGE` | `cli.chat` | `Tracer not started (%s); chat goes on without tracing` | Decisão "Falha ao montar o rastreador" |

| Item | Valor |
|---|---|
| Variáveis de ambiente novas | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (sem valor no `.env.example`) e `LANGFUSE_BASE_URL` (comentada com o padrão) |
| Dependências novas | `langfuse>=5.3,<6` (traz `opentelemetry-sdk` e o exportador OTLP) e `langsmith>=0.14` declarado |
| Testes | `tests/unit/tracing/` (novo), mais acréscimos em `test_config.py`, `test_startup.py`, `test_cli_check.py`, `test_providers.py`, `test_repository.py`, nos testes do agente e no `tests/conftest.py` |
| Fixtures | Nenhum arquivo novo em `tests/fixtures/`. Os subprocessos usam `tests/fixtures/no_network/` |

### Suposições e decisões

| # | Decisão | Escolha | Origem |
|---|---|---|---|
| 1 | Quality gate | Só `make check` | Dono (entrevista, 03-12-2026) |
| 2 | Dependência `langfuse` | Obrigatória | Dono (entrevista) |
| 3 | Quem abre o trace | O `chat` (F13), com os números do turno na `AgentReply` | Dono (entrevista) |
| 4 | Como o handler chega às chamadas | Parâmetro `callbacks` explícito | Dono (entrevista) |
| 5 | Uma chave só, no modo `fake` | Também encerra com código 1 | Dono (entrevista) |
| 6 | Nome da observação do turno | `chat-turn`. As gerações levam o nome que o handler do SDK dá (a classe do modelo de chat) | Recomendação, sem fonte; identificador em inglês (CLAUDE.md) |
| 7 | Chaves dos metadados | `intents` (lista), `sources` (lista), `status`, `guard`, `model_calls`, `duration_ms`. São os valores da linha de log, que traz as listas unidas por vírgula ou `-` | PRD §6 F16 ("os mesmos valores da linha de log") |
| 8 | Entrada do trace | `AgentReply.customer_text`, posta no fim do turno. A linha digitada nunca é posta no trace | PRD §6 F16 ("telefone já mascarado (F04)"); Regra 10 |
| 9 | Turno que levanta exceção | Observação com nível `ERROR`, mensagem = tipo da exceção, sem entrada nem saída. A exceção segue para o `chat` como hoje | Decisão "Exceção dentro do turno" |
| 10 | Endereço vazio | `LANGFUSE_BASE_URL=` vazio vale o padrão, como `DATA_DIR` e `HISTORY_DIR` | Padrão do F01 |
| 11 | Variáveis do SDK fora do PRD | O cliente recebe as chaves e o endereço explícitos, com `debug=False`. As outras variáveis `LANGFUSE_*` do SDK (amostragem, ambiente) não são tratadas | Mínimo que cumpre a fonte |
| 12 | Superfícies do contrato | `## CLI` (o `check` e o `chat`, no mesmo processo ou em subprocesso, com o que é enviado capturado em memória), `## Repository` (o `.env.example` e o isolamento dos testes) e `## Manual` (o critério com chaves reais). Não há `## Service`, porque o F16 não tem consumidor fora dele | Template do contrato |
| 13 | "Enviado capturado em memória" | O rastreador aceita, como mecanismo de teste do F16, um exportador de spans no lugar do exportador de rede, a função de máscara e o tamanho do lote (`flush_at`, 1 para enviar cada span assim que termina). O exportador recebe o lote depois do gancho de máscara, ou seja, exatamente o que seria enviado | PRD §9 F16 |

### Divergências encontradas

- **SDK × PRD (máscara):** o gancho de máscara do SDK não alcança o nome do span, o status do OpenTelemetry, os eventos e o recurso. A spec garante que nenhum desses campos carregue dado:
  - os nomes são fixos;
  - o status do erro do modelo vem sanitizado pelo handler;
  - nenhuma exceção atravessa o turno, então não há evento;
  - o recurso só tem os campos do SDK.

  O teste de chaves sentinela varre também esses campos.
- **SDK × PRD (log):** o exportador do OpenTelemetry registra o corpo da resposta numa falha de envio. O handler do F16 troca esses registros por um aviso fixo.
- **`.claude/` e `CLAUDE.md`:** na entrega da implementação, propor ao dono:
  - pelo rascunho e pelo `render`, `core.md` (stack e estrutura com `tracing/`) e `arquitetura.md` (a camada do rastreamento);
  - com a permissão do dono, o `CLAUDE.md` (estado do projeto e stack decidida).

## 4. Component Overview

**Backend:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/config.py` | Modified | Configuração (F01) | Campos `langfuse_public_key`, `langfuse_secret_key` (`SecretStr`, vazio = ausente) e `langfuse_base_url`; validação do par com `LANGFUSE_KEYS_TOGETHER_MESSAGE`; propriedade `tracing_enabled`; registro das duas chaves como segredo em `load_settings` |
| `src/sustenido_sdr/logging.py` | Modified | Logger (F01) | `configure_logging` registra também as duas chaves do Langfuse |
| `src/sustenido_sdr/startup.py` | Modified | Partida (F01) | Verificação "Rastreamento" logo depois de "Chave definida", com `TRACING_ON_LINE` ou `TRACING_OFF_LINE` |
| `src/sustenido_sdr/providers.py` | Modified | Provedores (F01) | `build_chat_model(settings, temperature, callbacks=())` passa os callbacks ao modelo nos dois modos e chama `langsmith.configure(enabled=False)` antes de montar |
| `src/sustenido_sdr/router/service.py` | Modified | Roteador (F04) | `build_router(settings, callbacks=())` |
| `src/sustenido_sdr/agent/models.py` | Modified | Tipos do agente (F05) | `TurnStats` (`guard`, `model_calls`, `duration_ms`) e o campo `stats` da `AgentReply`; exportado em `sustenido_sdr.agent` |
| `src/sustenido_sdr/agent/pipeline.py` | Modified | Pipeline (F05) | Calcula o `TurnStats` uma vez por turno, usa-o na linha de log e o devolve na `AgentReply` (respondido e instabilidade) |
| `src/sustenido_sdr/agent/assembly.py` | Modified | Montagem (F05) | `start_agent(settings, *, on_result=None, callbacks=())` repassa os callbacks ao roteador e à redação |
| `src/sustenido_sdr/tracing/__init__.py` | New | API leve do rastreamento | `session_hash`, as constantes, o protocolo `Tracer`/`TurnTrace`, `TracerFactory` e `build_tracer(settings)`, que importa `langfuse_tracer` só quando é chamado |
| `src/sustenido_sdr/tracing/logs.py` | New | Log do SDK | `quiet_sdk_logs()`: os loggers de `SDK_LOGGERS` em WARNING e sem propagar, com o handler que registra o aviso fixo no logger `sustenido_sdr.tracing` |
| `src/sustenido_sdr/tracing/langfuse_tracer.py` | New | Rastreador | `LangfuseTracer(settings, *, span_exporter=None, mask=mask_sensitive, flush_at=None)`: cliente com `TracerProvider` próprio e gancho de máscara; `callbacks`; `turn(session_id)`; `shutdown(timeout)` |
| `src/sustenido_sdr/tracing/masking.py` | New | Máscara de exportação | `build_span_mask(mask)`: o gancho `mask_otel_spans`, com a falha fechada e `TraceMaskError` |
| `src/sustenido_sdr/tracing/handler.py` | New | Handler do LangChain | `SanitizedCallbackHandler`, subclasse do `CallbackHandler` do SDK, e `ModelCallError` |
| `src/sustenido_sdr/cli/chat.py` | Modified | Chat (F13) | `run(args, *, agent_factory=None, tracer_factory=None)`: monta o rastreador quando liga, passa os callbacks à fábrica do agente, abre o trace por turno e faz o envio na saída, sem mudar a tela nem o código |
| `pyproject.toml`, `uv.lock` | Modified | Dependências | `langfuse` e `langsmith` |
| `.env.example` | Modified | Configuração | As duas chaves sem valor e o endereço comentado |

**Testes:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/conftest.py` | Modified | Isolamento | As três variáveis em `APP_ENV_VARS` |
| `tests/unit/test_repository.py` | Modified | Padrões | As três em `EXPECTED_DEFAULTS` e o conteúdo do `.env.example` |
| `tests/unit/test_config.py` | Modified | Configuração | Par de chaves, vazio, endereço padrão, `tracing_enabled` e registro dos segredos |
| `tests/unit/test_startup.py`, `tests/unit/test_cli_check.py` | Modified | Linha do `check` | Ligado, desligado, posição e uma chave só |
| `tests/unit/test_providers.py` | Modified | Provedores | Callbacks nos dois modos; LangSmith desligado depois de montar |
| `tests/unit/agent/test_turn.py`, `tests/unit/eval/test_runner.py` | Modified | Números do turno | `stats` igual à linha de log; a `AgentReply` roteirizada da avaliação com `stats` (Regra 25) |
| `tests/unit/chat_support.py` | Modified | Fábrica do agente | A fábrica recebe os callbacks e os põe nos dublês de chat |
| `tests/unit/tracing/conftest.py` | New | Apoio | Chaves sentinela do Langfuse e o rastreador de teste, com exportadores em memória, que falha ou que trava |
| `tests/unit/tracing/test_masking.py` | New | Gancho de máscara | Texto, sequência, JSON, tipos não textuais e falha fechada |
| `tests/unit/tracing/test_tracer.py` | New | Rastreador | Formato do trace, sessão, turno com exceção, handler sanitizado, log do SDK e espera da saída |
| `tests/unit/tracing/test_chat_tracing.py` | New | `chat` com rastreamento | Os itens `CLI-*` do contrato no mesmo processo |
| `tests/unit/tracing/test_chat_tracing_subprocess.py` | New | Import do SDK | `python -X importtime -m sustenido_sdr chat` em subprocesso, sem as chaves e no modo `fake` |
| `tests/unit/tracing/test_langsmith_off.py` | New | LangSmith | Variáveis do LangSmith ligadas, rede vigiada, nenhuma conexão |

**Documentação:** `README.md` (em inglês: configuração opcional, decisões e limitações), `DEVLOG.md` (etapa), `CHECKLIST.md` (item 9) e as propostas para o `.claude/` e o `CLAUDE.md` da §3.

## 5. API Contracts

O F16 não expõe HTTP. Os contratos são a configuração, as interfaces Python e as saídas dos comandos.

### Configuração

| Variável | Tipo | Obrigatória | Validação | Descrição |
|---|---|---|---|---|
| `LANGFUSE_PUBLIC_KEY` | segredo (`SecretStr`) | não | vazia ou só espaços = ausente; presente sem a secreta = erro | Chave pública do projeto no Langfuse; registrada na máscara |
| `LANGFUSE_SECRET_KEY` | segredo (`SecretStr`) | não | vazia ou só espaços = ausente; presente sem a pública = erro | Chave secreta; registrada na máscara |
| `LANGFUSE_BASE_URL` | texto | não | vazia = padrão | Endereço do Langfuse; padrão `https://cloud.langfuse.com` |

`.env.example`, acrescentado ao fim:

```
# Rastreamento opcional com o Langfuse (ADR-002). Com as duas chaves e LLM_MODE=gemini,
# o chat envia um trace por turno; sem elas, nada é enviado.
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
# LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

### Interfaces Python

| Interface | Assinatura | Comportamento |
|---|---|---|
| `Settings.tracing_enabled` | propriedade → `bool` | `True` só com as duas chaves e `llm_mode` = `gemini` |
| `build_chat_model` | `(settings, temperature, callbacks: Sequence[BaseCallbackHandler] = ()) -> BaseChatModel` | Desliga o LangSmith; monta o modelo do modo com os callbacks; sem rede |
| `build_router` | `(settings, callbacks=()) -> IntentRouter` | O roteador sobre `build_chat_model(..., callbacks)` |
| `start_agent` | `(settings, *, on_result=None, callbacks=()) -> Agent` | Repassa os callbacks ao roteador e à redação; embeddings e índices não recebem |
| `TurnStats` | dataclass congelada `(guard: GuardStatus, model_calls: int, duration_ms: int)` | Os números da linha de log do turno |
| `AgentReply.stats` | `TurnStats` | Preenchido nos dois caminhos (respondido e instabilidade) |
| `session_hash` | `(session_id: str) -> str` | 16 primeiros hexadecimais do SHA-256 do ID em UTF-8 |
| `build_tracer` | `(settings) -> Tracer` | Importa o SDK e monta o `LangfuseTracer`; chamada só com `tracing_enabled` |
| `Tracer.callbacks` | `tuple[BaseCallbackHandler, ...]` | O `SanitizedCallbackHandler` do cliente |
| `Tracer.turn` | `(session_id: str) -> ContextManager[TurnTrace]` | Abre a observação `chat-turn` como corrente, com a sessão em hash; nenhuma exceção a atravessa |
| `TurnTrace.finish` | `(reply: AgentReply) -> None` | Põe entrada, saída e metadados da §6 |
| `Tracer.shutdown` | `(timeout: float = TRACE_FLUSH_TIMEOUT_SECONDS) -> None` | Envio pendente com espera limitada; nunca levanta |
| `chat.run` | `(args, *, agent_factory=None, tracer_factory=None) -> int` | `agent_factory(settings, callbacks)` e `tracer_factory(settings)` substituem `start_agent` e `build_tracer` nos testes |

### Linha do `check`

Exemplo com as duas chaves e `LLM_MODE=gemini`. A linha nova vem depois da linha da chave do Gemini:

```
Modo dos provedores: gemini
Chave do Gemini: definida
Rastreamento (Langfuse): ligado
...
```

Sem as chaves, ou no modo `fake`, a linha é `Rastreamento (Langfuse): desligado`. A verificação não abre conexão e não lê o valor das chaves, só se existem.

### Fluxo do turno no `chat`

1. `load_settings`. Uma chave do Langfuse sem a outra dá `ConfigError` com a mensagem do par, impressa no `stderr`, e código 1, antes de qualquer arquivo de sessão.
2. `configure_logging(settings, stream=log_file)`, como hoje.
3. Com `settings.tracing_enabled`:
   - `quiet_sdk_logs()`;
   - `tracer = (tracer_factory or build_tracer)(settings)`.

   Sem rastreamento, ou se a montagem falhar (aviso com o tipo), `tracer = None`, e o import do SDK não acontece.
4. `agent = (agent_factory or start_agent)(settings, callbacks)`. `callbacks` é `tracer.callbacks` ou vazio.
5. Cada mensagem:
   - com rastreador, `with tracer.turn(session_id) as trace: reply = agent.reply(...)` e depois `trace.finish(reply)`;
   - sem rastreador, como hoje.

   O indicador de digitação, a exibição e a transcrição não mudam.
6. Saída (`/sair`, Ctrl+C, Ctrl+D ou erro inesperado):
   - a despedida sai como hoje;
   - no `finally` do `run`, antes de devolver o log ao `stderr`, `tracer.shutdown()`;
   - o código de saída é o de sempre.

### Error Handling

| Situação | Comportamento | Mensagem ou log |
|---|---|---|
| Só uma chave do Langfuse, em qualquer modo | Partida encerra com código 1 (`check` e `chat`), sem linha de verificação nem sessão | `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).` |
| Langfuse fora do ar, lento ou com a chave recusada | A resposta e o tempo do turno não mudam; os traces do período se perdem | Aviso fixo do handler do SDK: `Langfuse SDK problem in <logger> (<tipo>)`, sem corpo nem chave |
| Falha da máscara | Lote descartado, nada sai; a resposta é entregue | `Trace masking failed (<tipo>); batch dropped` |
| Chamada ao modelo falha | A política do F05 segue como hoje; a geração fica com nível `ERROR` e só o tipo do erro como mensagem | — |
| Exceção dentro do turno | Observação com nível `ERROR` e o tipo; a exceção segue para o `chat` | — |
| Montagem do rastreador falha | O chat segue sem rastreamento | `Tracer not started (<tipo>); chat goes on without tracing` |
| Saída sem rede ou com envio travado | Espera de até 5 s; o chat encerra em até 10 s, com o código normal | — |

## 6. Data Model

Não há tabela nem arquivo novo. O "modelo de dados" do F16 é o formato do que vai ao Langfuse, em atributos do OpenTelemetry.

### Observação do turno (raiz do trace)

| Atributo | Valor |
|---|---|
| nome do span | `chat-turn` |
| `langfuse.observation.type` | `span` |
| `session.id` | `session_hash(session_id)` (16 hexadecimais) |
| `langfuse.observation.input` | `AgentReply.customer_text`, codificado em JSON pelo SDK |
| `langfuse.observation.output` | `AgentReply.text`, codificado em JSON |
| `langfuse.observation.metadata.intents` | lista dos valores das intenções, em JSON |
| `langfuse.observation.metadata.sources` | lista dos valores das fontes, em JSON |
| `langfuse.observation.metadata.status` | `answered` ou `unavailable` |
| `langfuse.observation.metadata.guard` | valor do `GuardStatus` (`approved`, `approved_after_regeneration`, `safe_text`, `privacy_text` ou `fail_closed`) |
| `langfuse.observation.metadata.model_calls` | inteiro |
| `langfuse.observation.metadata.duration_ms` | inteiro |
| no turno com exceção | `langfuse.observation.level` = `ERROR`, `langfuse.observation.status_message` = tipo da exceção, sem entrada, saída nem metadados |

Exemplo do que o Langfuse recebe num turno de preço (valores ilustrativos):

```json
{
  "name": "chat-turn",
  "session.id": "3f9a1c0be27d4a85",
  "langfuse.observation.input": "\"quanto custa o Takamine GD20? meu tel é (67) *****-0123\"",
  "langfuse.observation.output": "\"O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00.\"",
  "langfuse.observation.metadata.intents": "[\"product\"]",
  "langfuse.observation.metadata.sources": "[\"data\"]",
  "langfuse.observation.metadata.status": "\"answered\"",
  "langfuse.observation.metadata.guard": "\"approved\"",
  "langfuse.observation.metadata.model_calls": "2",
  "langfuse.observation.metadata.duration_ms": "1834"
}
```

### Geração (uma por chamada ao modelo de chat)

| Atributo | Valor |
|---|---|
| pai | a observação `chat-turn` do mesmo turno |
| `langfuse.observation.type` | `generation` |
| `langfuse.observation.model.name` | o ID do modelo de chat (`GEMINI_CHAT_MODEL`) |
| `langfuse.observation.usage_details` | tokens de entrada, de saída e de raciocínio, quando o Gemini os informa |
| `langfuse.observation.input` / `output` | as mensagens do prompt e a resposta, mascaradas |
| erro | nível `ERROR`, mensagem = tipo do erro (pelo `SanitizedCallbackHandler`) |

A latência sai do início e do fim do span.

### O que nunca sai

- o ID da sessão;
- o valor de qualquer chave (Gemini e Langfuse), nem parcialmente;
- o telefone e o e-mail em claro;
- o texto de uma exceção.

Os dados de nível 2 e o bloco de fatos vão sem máscara no prompt e na resposta da redação, como o PRD aceita (dados fictícios, Regra 29). Isso fica como limitação no README.

## 7. Testing Strategy

TDD (Regra 21): cada teste nasce vermelho pelo motivo certo. Os testes rodam sem chave e sem rede, com `LLM_MODE=fake` ou com os dublês de chat. O rastreamento ligado usa o rastreador de teste, que captura o que seria enviado. Os testes que afirmam tempo de parede levam o marcador `timing`.

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/test_config.py` | Unit | Configuração do Langfuse | Todos os ramos do par e do padrão |
| `tests/unit/test_startup.py`, `tests/unit/test_cli_check.py` | Unit e subprocesso | Linha do `check` | Ligado, desligado, posição, uma chave |
| `tests/unit/test_providers.py` | Unit | `build_chat_model` | Callbacks e LangSmith |
| `tests/unit/agent/test_turn.py` | Unit | `TurnStats` | Igual à linha de log nos dois caminhos |
| `tests/unit/tracing/test_masking.py` | Unit | Gancho de máscara | Todos os tipos de atributo e a falha |
| `tests/unit/tracing/test_tracer.py` | Unit | Rastreador | Formato, sessão, erros, log e saída |
| `tests/unit/tracing/test_chat_tracing.py` | Integração no mesmo processo | `chat` com rastreamento | Os itens `CLI-*` do contrato |
| `tests/unit/tracing/test_chat_tracing_subprocess.py` | Subprocesso | Import do SDK desligado | Sem chaves e no modo `fake` |
| `tests/unit/tracing/test_langsmith_off.py` | Integração no mesmo processo | LangSmith | Nenhuma conexão |

**`tests/unit/test_config.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_langfuse_keys_absent_is_off` | Sem as variáveis | `tracing_enabled` falso; as chaves são `None` |
| `test_blank_langfuse_keys_are_absent` | As duas vazias, como no `.env.example` | Sem erro; `tracing_enabled` falso |
| `test_one_langfuse_key_is_an_error` | Parametrizado: só a pública, só a secreta, nos dois modos | `ConfigError` com a mensagem do par; nenhum valor de chave na mensagem |
| `test_tracing_enabled_needs_gemini_mode` | As duas chaves no modo `fake` e no `gemini` | Falso e verdadeiro |
| `test_langfuse_base_url_default_and_blank` | Ausente e vazia | `https://cloud.langfuse.com` |
| `test_langfuse_keys_are_registered_secrets` | Chaves sentinela | `mask_sensitive` troca as duas por `***` |

**`tests/unit/tracing/test_masking.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_masks_text_attributes` | Atributo com telefone, e-mail e segredo | `(67) *****-0123`, `l***@jmail.com`, `***` |
| `test_masks_json_encoded_values` | Valor de metadado em JSON | Continua JSON válido e mascarado |
| `test_masks_text_sequences` | Sequência de textos | Cada item mascarado |
| `test_leaves_other_types` | Inteiro, booleano, decimal | Sem patch |
| `test_failure_drops_the_batch` | Máscara que levanta | `TraceMaskError` com texto fixo; aviso com o tipo; o texto original não aparece no log |

**`tests/unit/tracing/test_tracer.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_turn_has_input_output_metadata` | Turno roteirizado | Atributos da §6 |
| `test_generations_nest_under_the_turn` | Chamada em outra thread (política do F05) | Pai = `chat-turn`; mesmo trace |
| `test_session_is_the_hash` | Oráculo `hashlib` no teste | `session.id` igual; o ID não aparece em nenhum campo |
| `test_exception_does_not_cross_the_turn` | `reply` levanta | Nível `ERROR`, tipo como mensagem, sem evento; a exceção chega ao chamador |
| `test_model_error_is_sanitized` | Dublê que levanta erro com sentinela e telefone | Status e `status_message` só com o tipo |
| `test_sdk_logs_become_fixed_warning` | Registro no logger `opentelemetry...` com corpo | Só o aviso fixo no log |
| `test_shutdown_is_bounded` (`timing`) | Exportador que trava | `shutdown` volta em até ~5 s |

**`tests/unit/tracing/test_chat_tracing.py`**, uma função por item `CLI-*` do contrato:
- `test_trace_per_turn_with_generations`, `test_trace_with_regeneration`;
- `test_metadata_matches_log_line`, `test_session_hash_across_turns`, `test_new_session_changes_hash`;
- `test_phone_and_email_masked_in_what_is_sent`, `test_mask_failure_drops_batch`;
- `test_sentinel_keys_never_leave`, `test_model_error_text_never_leaves`;
- `test_failing_export_keeps_reply`, `test_stuck_export_does_not_delay_turn` (`timing`);
- `test_exit_without_network_within_ten_seconds` (`timing`), `test_exit_with_stuck_export_within_ten_seconds` (`timing`), `test_end_of_input_sends_pending`;
- `test_embeddings_and_indexes_not_traced`.

**`tests/unit/tracing/test_chat_tracing_subprocess.py`:** `test_no_keys_does_not_import_langfuse` e `test_fake_mode_with_keys_does_not_import_langfuse` (stderr do `-X importtime` sem `langfuse` nem `opentelemetry`).

**`tests/unit/tracing/test_langsmith_off.py`:** `test_langsmith_env_makes_no_connection`. A rede é vigiada no processo, com `LANGSMITH_TRACING=true`, `LANGCHAIN_TRACING_V2=true` e uma `LANGSMITH_API_KEY` sintética, e um turno pela partida real (`start_agent`) no modo `fake` não tenta nenhuma conexão.
