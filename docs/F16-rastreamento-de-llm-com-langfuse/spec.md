# Spec: F16. Rastreamento de LLM com Langfuse

**Complexity:** medium

## 1. Technical Overview

**What:** uma camada opcional de rastreamento, decidida na ADR-002. Com `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` definidas e `LLM_MODE=gemini`, o comando `chat` manda ao Langfuse Cloud (região UE, `https://cloud.langfuse.com`) um trace por turno. Cada trace tem:
- **entrada:** a mensagem mascarada do cliente;
- **saída:** a resposta final, depois do guardrail;
- **metadados:** os números da linha de log do turno;
- **sessão:** os 16 primeiros caracteres hexadecimais do SHA-256 do ID da sessão;
- **gerações:** uma por chamada ao modelo de chat (roteador, redação e regeneração), com o modelo, a latência, os tokens, o prompt e a resposta.

Tudo o que sai passa pela máscara do logger do F01. Se a máscara falhar, o lote é descartado. O envio é em segundo plano, e a saída do chat espera por ele no máximo 5 s. Sem as duas chaves, nada muda: o SDK `langfuse` nem é importado. Em qualquer execução, o LangChain não envia nada ao LangSmith. O `check` ganha a linha `Rastreamento (Langfuse): ligado` ou `desligado`.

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
  - **propostas para o `.claude/`:** `core.md` e `arquitetura.md`, pelo rascunho e pelo `render` (feito em 04-12-2026, DEVLOG, etapa 1.81).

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

O que o desligado garante é que o `langfuse` não é carregado. O OpenTelemetry fica fora dessa garantia: com o SDK instalado, o `langsmith`, que vem com o `langchain-core`, carrega o `opentelemetry` e o `opentelemetry.sdk` mesmo com o rastreamento desligado (ADR-002, decisão 12; sondagem em §3 Baseline probes).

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
| Máscara do que é enviado | O gancho `mask_otel_spans` do cliente aplica `mask_sensitive` a todo atributo de texto e a todo item de sequência de textos, inclusive aos valores que o SDK codifica em JSON (entrada, saída e metadados). Como o SDK codifica com `ensure_ascii` (`ã` chega como `ã`), o atributo que guarda um texto, uma lista ou um objeto em JSON é decodificado, cada texto é mascarado, chaves inclusive, e o valor é codificado de novo, sem `ensure_ascii`, só quando algo mudou: assim o escape não corta um e-mail acentuado e o valor continua JSON válido (correção da revisão da onda 6, etapa 1.76 do DEVLOG) | O gancho `mask`, aplicado só ao que passa pelas APIs do SDK | O gancho de exportação vê os atributos finais de todos os spans. Se ele levantar exceção, o SDK descarta o lote inteiro, que é a falha fechada do PRD. Ele não alcança o escopo de instrumentação (decisão "Chave pública no envio") |
| Falha da máscara | O gancho pega a própria falha, registra `Trace masking failed (<tipo>); batch dropped` no logger `sustenido_sdr.tracing` e levanta `TraceMaskError` com texto fixo | Deixar a exceção original subir | O SDK registra o texto da exceção (`error='%s'`), e a original poderia carregar o valor que falhou |
| Erro de chamada ao modelo | Subclasse do `CallbackHandler` do SDK que troca o erro de `on_llm_error` por `ModelCallError(<tipo do erro>)` antes de repassar | O handler do SDK puro | O handler do SDK põe `str(erro)` no status do span do OpenTelemetry, e esse campo o gancho de máscara não alcança. O erro do SDK do Gemini pode trazer a requisição (Regra 14) |
| Exceção dentro do turno | Nenhuma exceção atravessa a observação do turno. O rastreador pega a exceção, fecha a observação com nível `ERROR` e o tipo da exceção como mensagem, e a levanta de novo depois do `with` | Deixar a exceção atravessar o `with` | O OpenTelemetry gravaria a mensagem e a pilha como evento do span, fora do alcance da máscara |
| Sessão | `session_hash(id)` = 16 primeiros hexadecimais do SHA-256 do ID em UTF-8, aplicado com `propagate_attributes(session_id=...)` dentro do turno | Mandar o ID | O ID é chave de portador (F11, Regra 15) e nunca sai |
| Chave pública no envio | Aceitar a chave pública no atributo `public_key` do escopo de instrumentação de todo span, onde o SDK 5.x a põe para separar os projetos, sem tratamento próprio (ADR-002, decisão 11; Regra 14) | Um exportador ou processador próprio que reescreva o escopo antes do envio | É a menor mudança. O gancho de máscara não alcança o escopo, e a pública só identifica o projeto. A do Gemini e a secreta continuam fora de tudo o que é enviado (sondagem em Baseline probes) |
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
| 6 | Nome da observação do turno | `chat-turn`. As gerações levam o nome que o handler do SDK dá (a classe do modelo de chat) | Dono (04-12-2026), sobre recomendação sem fonte; identificador em inglês (CLAUDE.md) |
| 7 | Chaves dos metadados | `intents` (lista), `sources` (lista), `status`, `guard`, `model_calls`, `duration_ms`. São os valores da linha de log, que traz as listas unidas por vírgula ou `-` | PRD §6 F16 ("os mesmos valores da linha de log") |
| 8 | Entrada do trace | `AgentReply.customer_text`, posta no fim do turno. A linha digitada nunca é posta no trace | PRD §6 F16 ("telefone já mascarado (F04)"); Regra 10 |
| 9 | Turno que levanta exceção | Observação com nível `ERROR`, mensagem = tipo da exceção, sem entrada nem saída. A exceção segue para o `chat` como hoje | Decisão "Exceção dentro do turno" |
| 10 | Endereço vazio | `LANGFUSE_BASE_URL=` vazio vale o padrão, como `DATA_DIR` e `HISTORY_DIR` | Padrão do F01 |
| 11 | Variáveis do SDK fora do PRD | O cliente recebe as chaves e o endereço explícitos, com `debug=False`. As outras variáveis `LANGFUSE_*` do SDK (amostragem, ambiente) não são tratadas | Mínimo que cumpre a fonte |
| 12 | Superfícies do contrato | `## CLI` (o `check` e o `chat`, no mesmo processo ou em subprocesso, com o que é enviado capturado em memória), `## Repository` (o `.env.example` e o isolamento dos testes) e `## Manual` (o critério com chaves reais). Não há `## Service`, porque o F16 não tem consumidor fora dele | Template do contrato |
| 13 | "Enviado capturado em memória" | O rastreador aceita, como mecanismo de teste do F16, um exportador de spans no lugar do exportador de rede, a função de máscara e o tamanho do lote (`flush_at`, 1 para enviar cada span assim que termina). O exportador recebe o lote depois do gancho de máscara, ou seja, exatamente o que seria enviado | PRD §9 F16 |
| 14 | Como o contrato confere a chave pública | O atributo `public_key` do escopo de instrumentação de cada span capturado é igual à pública sentinela, e a varredura por janelas, com esse único atributo retirado, não a encontra em nenhum outro campo | Dono (04-12-2026), sobre recomendação; PRD §9 F16 revisto |
| 15 | Chaves sentinela sem janela em comum | As três chaves sentinela não têm nenhuma janela em comum, no tamanho da varredura (`SECRET_WINDOW`, 6 caracteres), porque a pública aparece no que é enviado e uma janela compartilhada faria a do Gemini ou a secreta parecer vazada | Dono (04-12-2026), sobre recomendação; valor esperado calculado a partir da decisão 11 |
| 16 | Campos varridos nos spans capturados | Nome, atributos, status, eventos, recurso e escopo de instrumentação (nome, versão e atributos). O escopo entra também nas varreduras da sessão (`CLI-SESSION-01`) e da máscara (`CLI-MASK-01`) | Dono (04-12-2026), sobre recomendação; ADR-002, decisão 11 (o escopo viaja no corpo OTLP) |
| 17 | Versão do SDK nas sondagens | `langfuse==5.3.0`, o piso de `langfuse>=5.3,<6` (Suposição 2), num ambiente descartável do `uv` | Dono (04-12-2026), sobre recomendação |

### Divergências encontradas

- **SDK × PRD (máscara):** o gancho de máscara do SDK não alcança o nome do span, o status do OpenTelemetry, os eventos, o recurso e o escopo de instrumentação. A spec garante que nenhum desses campos carregue dado:
  - os nomes são fixos;
  - o status do erro do modelo vem sanitizado pelo handler;
  - nenhuma exceção atravessa o turno, então não há evento;
  - o recurso só tem os campos do SDK;
  - o escopo só tem os campos do SDK, entre eles a chave pública no atributo `public_key`, aceita pela decisão 11 da ADR-002.

  O teste de chaves sentinela varre também esses campos.
- **PRD × base (OpenTelemetry com o rastreamento desligado), resolvida:** a frase antiga do PRD §6 F16, "nem o SDK nem o OpenTelemetry são carregados", não podia ser cumprida, porque o `langsmith` carrega o OpenTelemetry. A revisão de 03-12-2026 (ADR-002, decisão 12) deixou só o `langfuse` na frase, e o contrato segue a revisão.
- **PRD × SDK (chave pública), resolvida:** a frase antiga das chaves proibia as três no que é enviado, e o SDK põe a pública no escopo de instrumentação. A revisão de 03-12-2026 (ADR-002, decisão 11; Regra 14) aceita a pública só nesse atributo.
- **SDK × PRD (log):** o exportador do OpenTelemetry registra o corpo da resposta numa falha de envio. O handler do F16 troca esses registros por um aviso fixo.
- **`.claude/` e `CLAUDE.md`:** na entrega da implementação, propor ao dono:
  - pelo rascunho e pelo `render`, `core.md` (stack e estrutura com `tracing/`) e `arquitetura.md` (a camada do rastreamento);
  - com a permissão do dono, o `CLAUDE.md` (estado do projeto e stack decidida).

### Changes from the previous version

A versão anterior é a do commit `b53b74d` (etapa 1.68), sobre a qual a implementação existente foi feita. As mudanças abaixo vêm da revisão do commit `1864c4c` (etapa 1.69): PRD §5, §6 F16 e §9 F16, ADR-002 §4, §6 e §7 (decisões 11 e 12) e Regra 14. Ela resolve os dois defeitos de contrato da primeira avaliação (`CLI-ACTIVATION-02` e `CLI-ACTIVATION-04`). O resto da versão anterior segue igual: nomes, constantes, IDs e cenários dos itens, decisões e suposições 1 a 13.

| O que mudou | Antes | Agora | Entrada que mudou |
|---|---|---|---|
| `CLI-ACTIVATION-02` e `CLI-ACTIVATION-04`, bullet do relatório de imports | nenhuma linha é de um módulo `langfuse` ou `opentelemetry` | nenhuma linha é do módulo `langfuse` nem de um submódulo dele | PRD §6 F16 revisto ("o SDK `langfuse` não é carregado e nenhum trace é criado"); ADR-002, decisão 12; defeitos da primeira avaliação |
| `CLI-SECRETS-01` e `CLI-SECRETS-02`, bullets das chaves nos spans | nenhuma das três chaves vaza nos spans capturados | a do Gemini e a secreta não vazam; o atributo `public_key` do escopo é a pública (só no `CLI-SECRETS-01`); fora dele, a pública não vaza | PRD §5, §6 F16 e §9 F16 revistos; ADR-002, decisão 11; Regra 14 |
| Linha do critério das chaves no Coverage Manifest | texto antigo do critério | texto novo, literal, do PRD §9 F16 | PRD §9 F16 revisto |
| Definição de "os spans capturados" no contrato; campos varridos no `CLI-SESSION-01` e no `CLI-MASK-01` | nome, atributos, status, eventos e recurso | os mesmos e o escopo de instrumentação (nome, versão e atributos) | ADR-002, decisão 11: o escopo viaja no que é enviado (Suposição 16) |
| Chaves sentinela do contrato | distintas entre si e da do Gemini, com pelo menos 20 caracteres | também sem nenhuma janela em comum | ADR-002, decisão 11: a pública passa a aparecer no que é enviado (Suposição 15) |
| §2, §3 (decisões "Máscara do que é enviado" e "Chave pública no envio", divergências), §6 ("Escopo de instrumentação" e "O que nunca sai") e §7 (teste em subprocesso) | o desligado não carrega o SDK nem o OpenTelemetry; nenhuma chave sai | o desligado não carrega o `langfuse`; a pública sai só no atributo `public_key` do escopo | ADR-002, decisões 11 e 12 |
| Plano: pré-requisitos (dependência e zona vermelha) e passo 6 | sem a ressalva | com a ressalva do OpenTelemetry e da chave pública | ADR-002, decisões 11 e 12 |

### Baseline probes

Esta tabela é nova nesta geração (a versão anterior não a tinha). As sondagens rodaram em 04-12-2026 nesta branch (`docs/prd-f16-langfuse`, sem o F16), a partir da raiz do repositório. Os scripts estão reproduzidos logo abaixo da tabela; para repetir, salve cada um na raiz com o nome indicado. Nesta geração, os arquivos idênticos ficaram numa pasta temporária fora da árvore e rodaram com o diretório de trabalho na raiz e a raiz no `PYTHONPATH`, que é o que a execução na raiz dá, para não mudar o repositório. Como o F16 acrescenta o `langfuse`, cada sondagem que a dependência pode mudar rodou também num ambiente descartável do `uv` (`--isolated --with langfuse==5.3.0`), sem tocar no `.venv`. A rede fica recusada e registrada pelos scripts ou pelo `tests/fixtures/no_network/`. Os acentos das saídas foram copiados como saem em UTF-8.

| Item | Claim | Command | Observed (copied) | Verdict |
|---|---|---|---|---|
| CLI-ACTIVATION-02, CLI-ACTIVATION-04 | no `chat` em subprocesso, sem as chaves ou com as duas no modo `fake`, nenhuma linha do `-X importtime` é do `langfuse`; a resposta sai; o log não tem linha do `sustenido_sdr.tracing`; as chaves não vazam | `uv run python probe_f16_cli.py chat-importtime` e `uv run python probe_f16_cli.py chat-importtime langfuse`; com a dependência, os mesmos com `uv run --isolated --with langfuse==5.3.0` no lugar de `uv run` | projeto: `PROBE mode=chat-importtime flags=[] exit=0`, `import lines: 1398 \| langfuse: 0 \| opentelemetry: 3`, `stdout has 'Morgana: ': True`, `log lines of sustenido_sdr.tracing: 0`; com `langfuse`, as mesmas linhas e `keys leak in stdout/stderr/log: False False`. Com a dependência, nas duas: `import lines: 1436 \| langfuse: 0 \| opentelemetry: 40`, `stdout has 'Morgana: ': True`, `log lines of sustenido_sdr.tracing: 0`; com `langfuse`, `keys leak in stdout/stderr/log: False False` | holds nas duas. A redação antiga ("nem `opentelemetry`") daria falso com a dependência (40 linhas, carregadas pelo `langsmith`); a revisão do PRD (ADR-002, decisão 12) a tirou |
| CLI-ACTIVATION-01 | pré-condição: no modo `fake`, o `check` imprime `Chave do Gemini: não exigida no modo fake`, seguida de `Dados: ...` | `uv run python probe_f16_cli.py check` | `PROBE mode=check flags=[] exit=0`; `stdout lines: ['Modo dos provedores: fake', 'Chave do Gemini: não exigida no modo fake', 'Dados: 6 arquivos CSV e o PDF de políticas encontrados', ...` | holds. A linha `Rastreamento (Langfuse): desligado` é changed-by-feature: a verificação "Rastreamento" de `startup.py` (§4) |
| CLI-ACTIVATION-03 | com as duas chaves no modo `fake`, o `check` não as mostra | `uv run python probe_f16_cli.py check langfuse` | `PROBE mode=check flags=['langfuse'] exit=0`; `keys leak in stdout/stderr/log: False False` | holds |
| CLI-ACTIVATION-05, CLI-ACTIVATION-06 | pré-condição: um erro de configuração encerra com código 1, sem nada na saída padrão e sem criar arquivo no histórico | `uv run python probe_f16_cli.py check-config-err` e `uv run python probe_f16_cli.py chat-config-err` | nas duas: `exit=1`, `stdout empty: True \| stderr: ['Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example).']`, `history files: no folder` | holds. A mensagem do par é changed-by-feature: o validador da `Settings` em `config.py` (§4) |
| CLI-ACTIVATION-08 | um `.env` com as duas chaves vazias não dá erro | `uv run python probe_f16_cli.py check-blank-env` | `PROBE mode=check-blank-env flags=[] exit=0`; `stderr has the pair message: False` | holds: hoje a `Settings` ignora variáveis desconhecidas (`extra="ignore"`); com o F16, chave vazia conta como ausente |
| CLI-ACTIVATION-07 | no `check` em processo, no modo `gemini`, só com as verificações do F01 e o dublê da verificação da chave, nenhuma conexão é tentada e nenhuma das três chaves vaza com `LOG_LEVEL=DEBUG` | `uv run python probe_f16_check.py` | `registered checks: ['Modo dos provedores', 'Chave definida', 'Dados', 'Chave aceita', 'Relógio']`; `PROBE exit=0 attempts=[]`; `stdout lines: ['Modo dos provedores: gemini', 'Chave do Gemini: definida', 'Dados: 6 arquivos CSV e o PDF de políticas encontrados', 'Chave do Gemini: aceita', ...`; `leaks in stdout/stderr (gemini, public, secret): False False False` | holds. A linha `Rastreamento (Langfuse): ligado` é changed-by-feature (verificação "Rastreamento") |
| CLI-TRACE-01, CLI-TRACE-03, CLI-SECRETS-01, CLI-ISOLATION-01, CLI-EXIT-01 a CLI-EXIT-04 | pré-condição: os dublês roteirizados dão, para `quanto custa o Takamine GD20?`, um turno com uma chamada ao roteador e uma à redação, aprovado na primeira | `uv run python probe_f16_turns.py`, parte (A), duas rodadas | `(A) product: Turn intents=product sources=data status=answered guard=approved model_calls=2 in 1404 ms \| embed_query=0`; na segunda rodada, `(A) product: Turn intents=product sources=data status=answered guard=approved model_calls=2 in 53 ms \| embed_query=0` | holds |
| CLI-TRACE-02 | pré-condição: o rascunho com `R$ 2.099,00` é reprovado e o segundo é aprovado, com 3 chamadas | o mesmo comando, parte (B) | `(B) regeneration: Turn intents=product sources=data status=answered guard=approved_after_regeneration model_calls=3 in 23 ms \| embed_query=0` | holds |
| CLI-TRACE-04 | pré-condição: o roteador sobre o dublê que falha dá a instabilidade, com a linha de log que os metadados repetem | o mesmo comando, parte (C) | `(C) unavailable: Turn intents=- sources=- status=unavailable guard=approved model_calls=0 in 12 ms \| embed_query=0`; `(C) failing calls: 3` | holds. O `model_calls` da linha conta as chamadas respondidas (0); as 3 tentativas que falham viram 3 gerações com erro. O item compara os metadados com a linha, e não com o número de gerações |
| CLI-EMBEDDINGS-01 | pré-condição: a pergunta aberta de produto e a de política sem tópico consultam os embeddings durante o turno | o mesmo comando, parte (D) | `(D) open product: Turn intents=product sources=data status=answered guard=approved model_calls=2 in 19 ms \| embed_query=1`; `(D) policy without topic: Turn intents=policy sources=policy status=answered guard=approved model_calls=1 in 16 ms \| embed_query=1` | holds |
| CLI-EMBEDDINGS-01 | os embeddings não geram span, porque não aceitam callbacks | `uv run python -c "import inspect; from langchain_google_genai import GoogleGenerativeAIEmbeddings as G; from langchain_core.embeddings import DeterministicFakeEmbedding as D, Embeddings; print('callbacks in Embeddings:', 'callbacks' in dir(Embeddings)); print('callbacks param in embed_query:', any('callbacks' in str(inspect.signature(c.embed_query)) for c in (G, D)), '\| in embed_documents:', any('callbacks' in str(inspect.signature(c.embed_documents)) for c in (G, D)))"` | `callbacks in Embeddings: False`; `callbacks param in embed_query: False \| in embed_documents: False` | holds |
| CLI-MASK-01 | valores esperados e pré-condição: a máscara do F01 dá `(67) *****-0123` e `l***@jmail.com`, também dentro de JSON; o e-mail chega sem máscara à entrada do turno e aos dublês de chat | `uv run python -c "import json, sys; sys.stdout.reconfigure(encoding='utf-8'); from sustenido_sdr.logging import mask_sensitive as m; t='meu telefone é (67) 99789-0123 e meu e-mail é lucas.mendes@jmail.com'; print(m(t)); j=m(json.dumps({'input': t})); print(j, '\| valid JSON:', json.loads(j) is not None); print(m('chave PROBESECRETASDFGHJKLMNB'))"`; e `uv run python probe_f16_turns.py`, parte (E) | `meu telefone é (67) *****-0123 e meu e-mail é l***@jmail.com`; `{"input": "meu telefone \u00e9 (67) *****-0123 e meu e-mail \u00e9 l***@jmail.com"} \| valid JSON: True`; parte (E): `(E) customer_text: meu telefone é (67) *****-0123 e meu e-mail é lucas.mendes@jmail.com` e `(E) sent to the chat doubles: has 99789=False \| has (67) *****-0123=True \| has lucas.mendes@jmail.com=True` | changed-by-feature: o e-mail chega cru à entrada do turno e ao prompt, e o gancho de máscara de exportação (`tracing/masking.py`) o mascara no que é enviado. Os valores do item são os que a máscara do F01 produz |
| CLI-SECRETS-01, CLI-SECRETS-02 (logs e terminal) | hoje a máscara do F01 não conhece as chaves do Langfuse | o primeiro comando da linha anterior (terceira linha impressa) | `chave PROBESECRETASDFGHJKLMNB` | changed-by-feature: `load_settings` e `configure_logging` passam a registrá-las (§4: `config.py`, `logging.py`) |
| CLI-TRACE-01, CLI-TRACE-02, CLI-SESSION-01, CLI-SESSION-02 | uma geração feita numa thread com o contexto copiado fica aninhada no turno, no mesmo trace, com a sessão propagada; uma chamada direta ao modelo gera um só span além do turno (o roteador e a redação chamam `invoke` direto, em `router/service.py` e `agent/writer.py`) | `uv run --isolated --no-project --with langfuse==5.3.0 --with langchain-core==1.7.3 --with langchain-google-genai==4.4.2 python probe_f16_sdk.py`, partes (1) e (5) | `(1) generation parent is turn: True`; `(1) same trace: True`; `(1) session on turn / generation: abc123abc123abcd / abc123abc123abcd`; parte (5): `(5) spans: ['ChatGoogleGenerativeAI', 'turn']` | holds (SDK) |
| CLI-SECRETS-01 | no que é enviado, a pública fica só no atributo `public_key` do escopo; a secreta não aparece; a do Gemini, numa chamada rastreada, não aparece | o mesmo comando, partes (2) e (5) | `(2) scope attributes: {'public_key': 'pk-lf-SENTINELPUBLICQWERTYUIOP'}`; `(2) public key in span attributes: False`; `(2) public key occurrences in payload: 1 \| scopes: 1`; `(2) public key in payload without scope attributes: False`; `(2) secret key in payload: False`; `(5) public_key of each span's scope is the public key: True` (o turno e a geração); `(5) gemini key in payload: False \| any 6-char piece: False` | holds (SDK), na redação revista do PRD §9 F16 (decisão 11) |
| CLI-SECRETS-02, CLI-TRACE-04 | a geração que falha tem nível `ERROR` e leva só o tipo do erro | o mesmo comando, parte (5) | `(5) model call failed with: ConnectError`; `(5) generation status: ERROR \| description: network refused (probe)`; `(5) generation level / status_message attributes: ERROR / network refused (probe)`; `(5) status description in payload: True` | nível `ERROR`: holds (SDK). Só o tipo: changed-by-feature, porque o handler do SDK copia o texto do erro no status e no `status_message`; o `SanitizedCallbackHandler` (`tracing/handler.py`) o troca pelo tipo |
| CLI-MASK-02 | a máscara que falha descarta o lote; o aviso do log tem texto fixo, sem o texto da falha | o mesmo comando, parte (3) | `(3) spans exported with a failing mask: 0`; no log do SDK: `Masking error: mask_otel_spans raised an exception. Dropping export batch. span_count=1 error='simulated mask failure'` | descarte: holds (SDK). Texto fixo: changed-by-feature (o `TraceMaskError` de `tracing/masking.py` e o filtro de `tracing/logs.py`) |
| CLI-ISOLATION-01 | o envio que falha não leva o corpo nem a chave ao log | o mesmo comando, parte (6) | `(6) loggers with records: ['opentelemetry.sdk._shared_internal']`; `(6) marker in log: True \| secret key in log: True` | changed-by-feature: `quiet_sdk_logs` (`tracing/logs.py`) troca os registros dos loggers `opentelemetry` e `langfuse` pelo aviso fixo |
| CLI-ISOLATION-02 | o turno termina sem esperar o envio travado, também com lote de 1 span, e em até 2 s | o mesmo comando, partes (4) e (4b); e o tempo do turno roteirizado da parte (A) do `probe_f16_turns.py` | `(4) turn span ended in 0.000s; export started afterwards: True; export done: False`; `(4b) flush_at=1, two turn spans ended in 0.000s; export started by itself: True; export done: False`; turno: `in 1404 ms` (primeira rodada, a frio) e `in 53 ms` | holds. Folga do limite de 2 s: 30% no pior caso medido (1,4 s a frio), acima de 20% |
| CLI-LANGSMITH-02 | o rastreador com exportador em memória não tenta conexão | o mesmo comando, parte (4c) | `(4c) network attempts in parts (1) to (4): 0` | holds (SDK); o LangSmith é a linha seguinte |
| CLI-LANGSMITH-01, CLI-LANGSMITH-02 | com `LANGSMITH_TRACING=true` e `LANGCHAIN_TRACING_V2=true` e a rede recusada, um turno não tenta conectar ao LangSmith | `uv run python probe_f16_app.py chat langsmith` e `uv run python probe_f16_app.py chat langsmith disable-langsmith`; os dois também com `uv run --isolated --with langfuse==5.3.0` no lugar de `uv run` | projeto: `PROBE cmd=chat flags=['langsmith'] exit=0 elapsed=3.59s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=['api.smith.langchain.com']` e `PROBE cmd=chat flags=['disable-langsmith', 'langsmith'] exit=0 elapsed=1.66s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=[]`; com a dependência: `PROBE cmd=chat flags=['langsmith'] exit=0 elapsed=5.64s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=['api.smith.langchain.com']` e `PROBE cmd=chat flags=['disable-langsmith', 'langsmith'] exit=0 elapsed=4.36s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=[]` | changed-by-feature: `langsmith.configure(enabled=False)` em `providers.build_chat_model` (decisão "LangSmith"). A rodada sem o desligamento é o controle negativo |
| CLI-LANGSMITH-01 | `langsmith.utils.tracing_is_enabled()` fica falso depois de `langsmith.configure(enabled=False)`, mesmo com as variáveis ligadas | `uv run python -c "import os; os.environ['LANGSMITH_TRACING']='true'; os.environ['LANGCHAIN_TRACING_V2']='true'; import langsmith; from langsmith import utils; print('before configure:', utils.tracing_is_enabled()); langsmith.configure(enabled=False); print('after configure(enabled=False):', utils.tracing_is_enabled())"` | `before configure: True`; `after configure(enabled=False): False` | holds (`langsmith` 0.14.16). Que o comando deixe o valor falso é changed-by-feature (mesma decisão) |
| CLI-EXIT-01, CLI-EXIT-02 | o `chat` encerra em até 10 s depois do `/sair` | `uv run python probe_f16_exit.py` (duas rodadas); com a dependência, `uv run --isolated --with langfuse==5.3.0 python probe_f16_exit.py`; e `uv run --isolated --no-project --with langfuse==5.3.0 python probe_f16_sdk_exit.py` | projeto: `PROBE exe=.venv exit=0 sair_to_exit=0.17s` e `PROBE exe=.venv exit=0 sair_to_exit=0.12s`; com a dependência: `PROBE exe=.tmpAf3DGy exit=0 sair_to_exit=0.14s`; SDK: `(7) client shutdown with the network refused: finished=True after 2.97s; network attempts: 6` | holds: hoje, 0,17 s. Com a espera de até 5 s da decisão "Espera na saída", que também corta o exportador travado do CLI-EXIT-02, o pior caso fica em cerca de 5,2 s, folga de 48% |
| CLI-EXIT-03, CLI-EXIT-04, CLI-TRACE-04 | pré-condição: o fim da entrada e o Ctrl+C no prompt encerram com a despedida e o código 0; o roteador que falha dá a instabilidade | `uv run pytest tests/unit/test_cli_chat.py::test_end_of_input_says_goodbye tests/unit/test_cli_chat.py::test_ctrl_c_at_the_prompt_says_goodbye tests/unit/agent/test_failures.py::test_router_unavailable_gives_instability_without_recording -q -n 0 -p no:cacheprovider` | `3 passed in 1.23s` | holds |

Nenhuma sondagem deu `out-of-reach` nem folga abaixo de 20%. A frase do PRD §6 F16 "a validação da partida continua em até 10 s" continua sem item próprio, como na versão anterior: os testes `timing` do F01 já afirmam esse limite no `make check`.

**`probe_f16_cli.py`**

```python
"""F16 baseline probe: the real `sustenido-sdr` in a subprocess, as the CLI-ACTIVATION items run it:
fake mode, no GOOGLE_* nor LANGFUSE_* variable, a copy-free run over `data/`, a fresh history
folder and chat log, the network blocked by tests/fixtures/no_network, the working directory in a
temporary folder (so the repository's .env stays out of the run).

Usage, from the repository root: python probe_f16_cli.py <mode> [langfuse]
  check             `sustenido-sdr check`; prints its standard output
  check-blank-env   `check` with a .env in the working directory: LANGFUSE_PUBLIC_KEY= and
                    LANGFUSE_SECRET_KEY= without value
  check-config-err  `check` with LLM_MODE=gemini and no GOOGLE_API_KEY (a config error of today)
  chat-config-err   `chat` with the same config error and `/sair` as the input
  chat-importtime   `python -X importtime -m sustenido_sdr chat`, input "quanto custa o Takamine
                    GD20?" and "/sair"
  langfuse          adds the two synthetic Langfuse keys to the environment
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path.cwd()
mode, flags = sys.argv[1], set(sys.argv[2:])
PUBLIC, SECRET = "PROBEPUBLICQWERTYUIOPZX", "PROBESECRETASDFGHJKLMNB"
work = Path(tempfile.mkdtemp())
history, log = work / "history", work / "chat.log"
prefixes = ("GOOGLE_", "GEMINI_", "LLM_", "LANGFUSE_", "LANGSMITH_", "LANGCHAIN_", "PYTHON")
env = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
env.update(
    LLM_MODE="fake",
    DATA_DIR=str(ROOT / "data"),
    HISTORY_DIR=str(history),
    CHAT_LOG_FILE=str(log),
    PYTHONPATH=str(ROOT / "tests" / "fixtures" / "no_network"),
    PYTHONUTF8="1",
)
if "langfuse" in flags:
    env.update(LANGFUSE_PUBLIC_KEY=PUBLIC, LANGFUSE_SECRET_KEY=SECRET)
if mode.endswith("config-err"):
    env["LLM_MODE"] = "gemini"
if mode == "check-blank-env":
    (work / ".env").write_text("LANGFUSE_PUBLIC_KEY=\nLANGFUSE_SECRET_KEY=\n", encoding="utf-8")

if mode == "chat-importtime":
    argv, stdin = (
        [sys.executable, "-X", "importtime", "-m", "sustenido_sdr", "chat"],
        ("quanto custa o Takamine GD20?\n/sair\n"),
    )
elif mode.startswith("chat"):
    argv, stdin = [sys.executable, "-m", "sustenido_sdr", "chat"], "/sair\n"
else:
    argv, stdin = [sys.executable, "-m", "sustenido_sdr", "check"], ""
done = subprocess.run(
    argv, cwd=work, env=env, input=stdin.encode(), capture_output=True, timeout=120
)
out = done.stdout.decode("utf-8", "replace")
err = done.stderr.decode("utf-8", "replace")
log_text = log.read_text(encoding="utf-8") if log.exists() else ""


def windows(secret: str) -> list[str]:
    return [secret[i : i + 6] for i in range(len(secret) - 5)]


def leaks(secret: str, *texts: str) -> bool:
    return any(w in t for w in windows(secret) for t in texts)


modules = [m.group(1) for m in re.finditer(r"^import time:\s+\d+ \|\s+\d+ \|\s+(\S+)", err, re.M)]
imports = [name.strip() for name in modules]


def count(prefix: str) -> int:
    return sum(1 for m in imports if m == prefix or m.startswith(prefix + "."))


print(f"PROBE mode={mode} flags={sorted(flags)} exit={done.returncode}")
if mode in ("check", "check-blank-env"):
    print("stdout lines:", out.splitlines())
if mode.endswith("config-err"):
    print("stdout empty:", out == "", "| stderr:", err.strip().splitlines()[-1:] or [])
    print(
        "history files:",
        sorted(p.name for p in history.rglob("*")) if history.exists() else "no folder",
    )
if mode == "check-blank-env":
    print("stderr has the pair message:", "juntas no .env" in err)
if mode == "chat-importtime":
    print(
        "import lines:",
        len(imports),
        "| langfuse:",
        count("langfuse"),
        "| opentelemetry:",
        count("opentelemetry"),
    )
    print("stdout has 'Morgana: ':", any(line.startswith("Morgana: ") for line in out.splitlines()))
    print(
        "log lines of sustenido_sdr.tracing:",
        sum("sustenido_sdr.tracing" in l for l in log_text.splitlines()),
    )
if "langfuse" in flags:
    print(
        "keys leak in stdout/stderr/log:",
        leaks(PUBLIC, out, err, log_text),
        leaks(SECRET, out, err, log_text),
    )
```

**`probe_f16_check.py`**

```python
"""F16 baseline probe of CLI-ACTIVATION-07's scenario on today's code: `sustenido-sdr check` in the
process, LLM_MODE=gemini with the sentinel Gemini key and two synthetic Langfuse keys, LOG_LEVEL=DEBUG,
the registry of startup checks with only the F01 ones (the composition root's data, policy and
catalog registrations swapped for no-ops), the Gemini key validation swapped for a double that
accepts the key without the network, and every network attempt refused and recorded.

Usage, from the repository root: uv run python probe_f16_check.py
"""

import contextlib
import io
import os
import socket
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path.cwd()
GEMINI = "TEST-SENTINEL-KEY-0123456789abcdefXYZ"
PUBLIC, SECRET = "PROBEPUBLICQWERTYUIOPZX", "PROBESECRETASDFGHJKLMNB"
for name in list(os.environ):
    if name.startswith(("GOOGLE_", "GEMINI_", "LLM_", "LANGFUSE_", "LANGSMITH_", "LANGCHAIN_")):
        del os.environ[name]
work = Path(tempfile.mkdtemp())
os.environ.update(
    LLM_MODE="gemini",
    GOOGLE_API_KEY=GEMINI,
    LANGFUSE_PUBLIC_KEY=PUBLIC,
    LANGFUSE_SECRET_KEY=SECRET,
    LOG_LEVEL="DEBUG",
    DATA_DIR=str(ROOT / "data"),
    HISTORY_DIR=str(work / "history"),
)
os.chdir(work)  # keep the repository's .env out of the run

attempts: list[str] = []


def refuse(*args, **kwargs):
    attempts.append(repr(args[:2])[:60])
    raise OSError("network refused (probe)")


socket.getaddrinfo = refuse
socket.socket.connect = refuse
socket.socket.connect_ex = refuse

from sustenido_sdr import providers, startup  # noqa: E402
from sustenido_sdr.cli import build_parser  # noqa: E402
from sustenido_sdr.cli import check as check_command  # noqa: E402

providers.validate_gemini_key = lambda settings, timeout: None
check_command.register_data_checks = lambda: None
check_command._register_policy_checks = lambda: None
check_command._register_catalog_checks = lambda: None
print("registered checks:", [c.name for c in startup.registered_checks()])

out, err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    code = check_command.run(build_parser().parse_args(["check"]))


def leaks(secret: str, *texts: str) -> bool:
    return any(secret[i : i + 6] in t for i in range(len(secret) - 5) for t in texts)


print(f"PROBE exit={code} attempts={attempts}")
print("stdout lines:", out.getvalue().splitlines())
print("stderr lines:", len(err.getvalue().splitlines()))
print(
    "leaks in stdout/stderr (gemini, public, secret):",
    leaks(GEMINI, out.getvalue(), err.getvalue()),
    leaks(PUBLIC, out.getvalue(), err.getvalue()),
    leaks(SECRET, out.getvalue(), err.getvalue()),
)
```

**`probe_f16_turns.py`**

```python
"""F16 baseline probe: the preconditions of the scripted turns of the contract, on the real F05 agent
over `data/` with the doubles of the agent tests (scripted chat doubles, embeddings double, no
real wait). For each scenario, print the `Turn ...` log line of the turn and how many times the
embeddings double was asked for a query vector during it.

Usage, from the repository root: uv run python probe_f16_turns.py
"""

import logging
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.embeddings import DeterministicFakeEmbedding

from sustenido_sdr.agent.calls import ModelCallPolicy
from sustenido_sdr.agent.pipeline import Agent, AgentComponents
from sustenido_sdr.agent.writer import MorganaWriter
from sustenido_sdr.catalog.index import build_product_index
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import parse_reference_date
from sustenido_sdr.data.store import load_data_store
from sustenido_sdr.guardrails import Guardrails
from sustenido_sdr.orders import OrderLookup
from sustenido_sdr.policies import build_policy_index, extract_pdf_pages, parse_policy_manual
from sustenido_sdr.providers import FakeChatModel
from sustenido_sdr.router import IntentRouter
from sustenido_sdr.session import OrderAttemptStore, SessionLocks, SessionStore
from sustenido_sdr.store_info import StoreInfo
from tests.unit.agent.doubles import FakeTime, RaisingChatModel

DATA = Path.cwd() / "data"


QUERIES = [0]


class CountingEmbedding(DeterministicFakeEmbedding):
    def embed_query(self, text: str) -> list[float]:
        QUERIES[0] += 1
        return super().embed_query(text)


class Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "sustenido_sdr.agent.pipeline":
            self.lines.append(record.getMessage())


handler = Lines()
logging.getLogger("sustenido_sdr").addHandler(handler)
logging.getLogger("sustenido_sdr").setLevel(logging.INFO)

store = load_data_store(DATA)
embeddings = CountingEmbedding(size=64)
catalog = CatalogService(store, build_product_index(store.products(), embeddings))
manual = parse_policy_manual(extract_pdf_pages(DATA / "políticas_da_loja.pdf"))
policy_index = build_policy_index(manual, embeddings, min_similarity=0.69)
guardrails = Guardrails(store)


def agent(router_model=None):
    history = Path(tempfile.mkdtemp())
    clock = FixedClock(parse_reference_date("2026-11-07T10:00"))
    fake_time = FakeTime()
    router = router_model or FakeChatModel()
    writer = FakeChatModel()
    sessions = SessionStore(history, clock)
    components = AgentComponents(
        router=IntentRouter(router),
        writer=MorganaWriter(writer),
        catalog=catalog,
        store_info=StoreInfo(manual, policy_index, clock),
        orders=OrderLookup(store, sessions, OrderAttemptStore(history, clock), clock),
        guardrails=guardrails,
        sessions=sessions,
        locks=SessionLocks(),
        clock=clock,
        calls=ModelCallPolicy(monotonic=fake_time.monotonic, sleep=fake_time.sleep),
    )
    return Agent(components), router, writer


def turn(label, the_agent, session_id, message, route=None, drafts=(), router=None, writer=None):
    import json

    if route is not None:
        router.responses.append(json.dumps(route))
    writer.responses.extend(drafts)
    before_lines, before_queries = len(handler.lines), QUERIES[0]
    reply = the_agent.reply(session_id, message)
    [line] = handler.lines[before_lines:]
    print(f"{label}: {line} | embed_query={QUERIES[0] - before_queries}")
    return reply


GOOD = "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."
WRONG = "O Takamine GD20 Dreadnought Natural sai por R$ 2.099,00."
GD20_ROUTE = {"intents": ["product"], "confidence": 0.9, "product": "Takamine GD20"}

# (A) one routing and one writing call, approved at the first draft
a, router, writer = agent()
sid = a.open_session().session_id
turn("(A) product", a, sid, "quanto custa o Takamine GD20?", GD20_ROUTE, (GOOD,), router, writer)

# (B) the guard rejects the first draft (a value outside the list) and approves the second
b, router, writer = agent()
sid = b.open_session().session_id
turn(
    "(B) regeneration",
    b,
    sid,
    "quanto custa o Takamine GD20?",
    GD20_ROUTE,
    (WRONG, GOOD),
    router,
    writer,
)

# (C) the router over a double that fails on every call
failing = RaisingChatModel()
c, router, writer = agent(failing)
sid = c.open_session().session_id
reply = turn("(C) unavailable", c, sid, "quanto custa o Takamine GD20?", None, (), router, writer)
print(f"(C) failing calls: {failing.calls}")

# (D) an open product question and a policy question without a topic
d, router, writer = agent()
sid = d.open_session().session_id
turn(
    "(D) open product",
    d,
    sid,
    "tem violão bom pra iniciante?",
    {"intents": ["product"], "confidence": 0.9},
    ("Temos opções, sim!",),
    router,
    writer,
)
turn(
    "(D) policy without topic",
    d,
    sid,
    "como funciona isso de vocês?",
    {"intents": ["policy"], "confidence": 0.9},
    ("Posso te explicar, sim!",),
    router,
    writer,
)

# (E) phone and e-mail of the PRD: what reaches the chat doubles and the reply
e, router, writer = agent()
sid = e.open_session().session_id
reply = turn(
    "(E) phone and e-mail",
    e,
    sid,
    "meu telefone é (67) 99789-0123 e meu e-mail é lucas.mendes@jmail.com",
    {"intents": ["chat"], "confidence": 0.95},
    ("Anotado, obrigada!",),
    router,
    writer,
)
sent = "\n".join(str(m.content) for r in [*router.requests, *writer.requests] for m in r)
print(f"(E) customer_text: {reply.customer_text}")
print(
    f"(E) sent to the chat doubles: has 99789={'99789' in sent} | has (67) *****-0123={'(67) *****-0123' in sent} | has lucas.mendes@jmail.com={'lucas.mendes@jmail.com' in sent}"
)
```

**`probe_f16_app.py`**

```python
"""F16 baseline probe: run one sustenido-sdr subcommand in-process with every network attempt
refused and recorded; print the exit code, the tracing-related modules loaded and the hosts tried.

Usage, from the repository root:
python probe_f16_app.py chat|check [gemini] [langfuse] [langsmith] [disable-langsmith]
"""

import io
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path.cwd()
command, flags = sys.argv[1], set(sys.argv[2:])
for name in list(os.environ):
    if name.startswith(("GOOGLE_", "GEMINI_", "LLM_", "LANGFUSE_", "LANGSMITH_", "LANGCHAIN_")):
        del os.environ[name]
work = Path(tempfile.mkdtemp())
os.environ.update(
    LLM_MODE="gemini" if "gemini" in flags else "fake",
    DATA_DIR=str(ROOT / "data"),
    HISTORY_DIR=str(work / "history"),
    CHAT_LOG_FILE=str(work / "chat.log"),
)
if "gemini" in flags:
    os.environ["GOOGLE_API_KEY"] = "TEST-SENTINEL-KEY-0123456789abcdefXYZ"
if "langfuse" in flags:
    os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-PROBEPUBLICQWERTYUIOP"
    os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-PROBESECRETASDFGHJKL"
if "langsmith" in flags:
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.chdir(work)  # keep the repository's .env out of the run

hosts: list[str] = []


def refuse_name(host, *args, **kwargs):
    hosts.append(str(host))
    raise socket.gaierror("network refused (probe)")


def refuse_connect(self, address, *args, **kwargs):
    hosts.append(str(address[0]))
    raise OSError("network refused (probe)")


socket.getaddrinfo = refuse_name
socket.socket.connect = refuse_connect
socket.socket.connect_ex = refuse_connect

sys.stdin = io.StringIO("quanto custa o Takamine GD20?\n/sair\n" if command == "chat" else "")
if "disable-langsmith" in flags:
    import langsmith

    langsmith.configure(enabled=False)
from sustenido_sdr.cli import main  # noqa: E402

started = time.monotonic()
code = main([command])
elapsed = time.monotonic() - started
from langchain_core.tracers.langchain import wait_for_all_tracers  # noqa: E402

wait_for_all_tracers()
if "langsmith" in flags:
    time.sleep(4)  # let the LangSmith background sender run
modules = sorted(sys.modules)


def count(prefix: str) -> int:
    return sum(1 for m in modules if m == prefix or m.startswith(prefix + "."))


print(
    f"PROBE cmd={command} flags={sorted(flags)} exit={code} elapsed={elapsed:.2f}s"
    f" langfuse={count('langfuse')} opentelemetry={count('opentelemetry')}"
    f" opentelemetry.sdk={count('opentelemetry.sdk')} hosts={sorted(set(hosts))}",
    file=sys.__stderr__,
)
```

**`probe_f16_exit.py`**

```python
"""F16 baseline probe: the real `sustenido-sdr chat` in a subprocess, fake mode, network blocked by
tests/fixtures/no_network; one turn, then /sair. Print the exit code and the seconds from /sair
to the end of the process.

Usage, from the repository root: python probe_f16_exit.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path.cwd()
work = Path(tempfile.mkdtemp())
prefixes = ("GOOGLE_", "GEMINI_", "LLM_", "LANGFUSE_", "LANGSMITH_", "LANGCHAIN_", "PYTHON")
env = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
env.update(
    LLM_MODE="fake",
    DATA_DIR=str(ROOT / "data"),
    HISTORY_DIR=str(work / "history"),
    CHAT_LOG_FILE=str(work / "chat.log"),
    PYTHONPATH=str(ROOT / "tests" / "fixtures" / "no_network"),
)
exe = shutil.which("sustenido-sdr", path=str(Path(sys.executable).parent))
proc = subprocess.Popen(
    [exe, "chat"],
    cwd=work,
    env=env,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
)
proc.stdin.write("quanto custa o Takamine GD20?\n".encode())
proc.stdin.flush()
sent_at = None
for raw in proc.stdout:
    if b"Morgana:" in raw and sent_at is None:
        proc.stdin.write(b"/sair\n")
        proc.stdin.close()
        sent_at = time.monotonic()
code = proc.wait(60)
print(
    f"PROBE exe={Path(exe).parent.parent.name} exit={code} sair_to_exit={time.monotonic() - sent_at:.2f}s"
)
```

**`probe_f16_sdk.py`**

```python
"""F16 baseline probe of the langfuse 5.3.0 SDK, in a throwaway environment with the network refused:
(1) a chat model call on a thread that copies the contextvars nests under the turn span and carries
the propagated session; (2) where the keys go in the OTLP payload; (3) a failing mask hook drops the
batch; (4) a hanging exporter does not hold up the end of the turn span, also with a batch of one
span sent as soon as it ends; (5) whether the Gemini key of a traced chat model call reaches the
payload; (6) what the SDK and OpenTelemetry log when the exporter raises.

Usage, from the repository root:
uv run --isolated --no-project --with langfuse==5.3.0 --with langchain-core==1.7.3
  --with langchain-google-genai==4.4.2 python probe_f16_sdk.py
"""

import contextvars
import logging
import socket
import threading
import time


ATTEMPTS: list[str] = []


def refuse(*args, **kwargs):
    ATTEMPTS.append(repr(args[:2])[:60])
    raise OSError("network refused (probe)")


socket.getaddrinfo = refuse
socket.socket.connect = refuse
socket.create_connection = refuse

from langchain_core.language_models.fake_chat_models import FakeListChatModel  # noqa: E402
from langfuse import Langfuse, propagate_attributes  # noqa: E402
from langfuse.langchain import CallbackHandler  # noqa: E402
from opentelemetry import context as otel_context  # noqa: E402
from opentelemetry import trace as otel_trace  # noqa: E402
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402


def client(public_key, secret_key, exporter, **extra):
    return Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url="http://127.0.0.1:9",
        span_exporter=exporter,
        tracer_provider=TracerProvider(shutdown_on_exit=False),
        **extra,
    )


# (1) nesting across a thread with copied context, and the propagated session
pk1 = "pk-lf-PROBEONEAAAAAAAAAAAA"
memory1 = InMemorySpanExporter()
lf1 = client(pk1, "sk-lf-PROBEONEBBBBBBBBBBBB", memory1)
model = FakeListChatModel(responses=["ola"], callbacks=[CallbackHandler(public_key=pk1)])
with propagate_attributes(session_id="abc123abc123abcd"):
    turn = lf1.start_observation(name="turn", as_type="span")
    token = otel_context.attach(otel_trace.set_span_in_context(turn._otel_span))
    ctx = contextvars.copy_context()
    worker = threading.Thread(target=lambda: ctx.run(model.invoke, "oi"))
    worker.start()
    worker.join()
    otel_context.detach(token)
    turn.end()
lf1.flush()
lf1.shutdown()
spans1 = memory1.get_finished_spans()
root = next(s for s in spans1 if s.name == "turn")
generation = next(s for s in spans1 if s.name != "turn")
print(
    "(1) generation parent is turn:",
    generation.parent is not None and generation.parent.span_id == root.context.span_id,
)
print("(1) same trace:", generation.context.trace_id == root.context.trace_id)
print(
    "(1) session on turn / generation:",
    root.attributes.get("session.id"),
    "/",
    generation.attributes.get("session.id"),
)

# (2) sentinel keys in the OTLP payload
pk2, sk2 = "pk-lf-SENTINELPUBLICQWERTYUIOP", "sk-lf-SENTINELSECRETASDFGHJKL"
memory2 = InMemorySpanExporter()
lf2 = client(pk2, sk2, memory2)
with lf2.start_as_current_observation(name="turn", input="oi") as span:
    span.update(output="ola")
lf2.flush()
spans2 = memory2.get_finished_spans()
request = encode_spans(spans2)
payload = request.SerializeToString()
scopes = [scope for resource in request.resource_spans for scope in resource.scope_spans]
print("(2) scope attributes:", dict(spans2[0].instrumentation_scope.attributes or {}))
print(
    "(2) public key in span attributes:",
    any(pk2 in str(v) for s in spans2 for v in s.attributes.values()),
)
print(
    "(2) public key occurrences in payload:", payload.count(pk2.encode()), "| scopes:", len(scopes)
)
for scope in scopes:
    del scope.scope.attributes[:]
print(
    "(2) public key in payload without scope attributes:",
    pk2.encode() in request.SerializeToString(),
)
print("(2) secret key in payload:", sk2.encode() in payload)


# (3) a mask hook that raises drops the batch
def broken_mask(**kwargs):
    raise RuntimeError("simulated mask failure")


memory3 = InMemorySpanExporter()
lf3 = client(
    "pk-lf-PROBETHREECCCCCCCCCC", "sk-lf-PROBETHREEDDDDDDDDDD", memory3, mask_otel_spans=broken_mask
)
with lf3.start_as_current_observation(name="turn", input="oi") as span:
    span.update(output="ola")
lf3.flush()
print("(3) spans exported with a failing mask:", len(memory3.get_finished_spans()))


# (4) a hanging exporter does not hold up the end of the turn span
class HangingExporter(SpanExporter):
    def __init__(self):
        self.release = threading.Event()
        self.started = threading.Event()

    def export(self, spans):
        self.started.set()
        self.release.wait(30)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        self.release.set()


hanging = HangingExporter()
lf4 = client("pk-lf-PROBEFOUREEEEEEEEEEE", "sk-lf-PROBEFOURFFFFFFFFFFF", hanging)
begin = time.monotonic()
with lf4.start_as_current_observation(name="turn", input="oi") as span:
    span.update(output="ola")
turn_seconds = time.monotonic() - begin
threading.Thread(target=lf4.flush, daemon=True).start()
export_started = hanging.started.wait(10)
print(
    f"(4) turn span ended in {turn_seconds:.3f}s; export started afterwards: {export_started}; export done: {hanging.release.is_set()}"
)
hanging.release.set()

hanging_one = HangingExporter()
lf4b = client("pk-lf-PROBEFOURBIIIIIIIIIII", "sk-lf-PROBEFOURBJJJJJJJJJJJ", hanging_one, flush_at=1)
begin = time.monotonic()
for _ in range(2):
    with lf4b.start_as_current_observation(name="turn", input="oi") as span:
        span.update(output="ola")
turn_seconds = time.monotonic() - begin
export_started = hanging_one.started.wait(10)
print(
    f"(4b) flush_at=1, two turn spans ended in {turn_seconds:.3f}s; export started by itself: {export_started}; export done: {hanging_one.release.is_set()}"
)
hanging_one.release.set()
print("(4c) network attempts in parts (1) to (4):", len(ATTEMPTS))

# (5) the Gemini key of a traced ChatGoogleGenerativeAI call (refused by the network) in the payload
from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402

gemini_key = "TEST-SENTINEL-KEY-0123456789abcdefXYZ"
pk5 = "pk-lf-PROBEFIVEGGGGGGGGGGG"
memory5 = InMemorySpanExporter()
lf5 = client(pk5, "sk-lf-PROBEFIVEHHHHHHHHHHH", memory5)
gemini = ChatGoogleGenerativeAI(
    model="gemini-2.5-flash",
    google_api_key=gemini_key,
    max_retries=0,
    timeout=2,
    callbacks=[CallbackHandler(public_key=pk5)],
)
with lf5.start_as_current_observation(name="turn", input="oi"):
    try:
        gemini.invoke("oi")
    except Exception as error:  # the refused network ends the call
        print("(5) model call failed with:", type(error).__name__)
lf5.flush()
spans5 = memory5.get_finished_spans()
payload5 = encode_spans(spans5).SerializeToString()
print("(5) spans:", sorted(s.name for s in spans5))
print(
    "(5) public_key of each span's scope is the public key:",
    all(dict(s.instrumentation_scope.attributes or {}).get("public_key") == pk5 for s in spans5),
)
failed = next(s for s in spans5 if s.name != "turn")
description = failed.status.description or ""
print("(5) generation status:", failed.status.status_code.name, "| description:", description[:70])
print(
    "(5) generation level / status_message attributes:",
    failed.attributes.get("langfuse.observation.level"),
    "/",
    str(failed.attributes.get("langfuse.observation.status_message"))[:70],
)
print("(5) status description in payload:", bool(description) and description.encode() in payload5)
print(
    "(5) gemini key in payload:",
    gemini_key.encode() in payload5,
    "| any 6-char piece:",
    any(gemini_key[i : i + 6].encode() in payload5 for i in range(len(gemini_key) - 5)),
)


# (6) the exporter raises an error whose text carries a response body marker and the secret key
records: list[logging.LogRecord] = []


class Keep(logging.Handler):
    def emit(self, record):
        records.append(record)


logging.getLogger().addHandler(Keep())
logging.getLogger().setLevel(logging.DEBUG)
sk6 = "sk-lf-PROBESIXKKKKKKKKKKKK"


class FailingExporter(SpanExporter):
    def export(self, spans):
        raise RuntimeError(f"corpo-da-resposta-7781 {sk6}")

    def shutdown(self):
        pass


lf6 = client("pk-lf-PROBESIXLLLLLLLLLLLL", sk6, FailingExporter())
with lf6.start_as_current_observation(name="turn", input="oi") as span:
    span.update(output="ola")
lf6.flush()
formatter = logging.Formatter("%(name)s %(message)s")
texts = [formatter.format(r) for r in records]
print(
    "(6) loggers with records:", sorted({r.name for r in records if r.levelno >= logging.WARNING})
)
print(
    "(6) marker in log:",
    any("corpo-da-resposta-7781" in x for x in texts),
    "| secret key in log:",
    any(sk6 in x for x in texts),
)
```

**`probe_f16_sdk_exit.py`**

```python
"""F16 baseline probe of the langfuse 5.3.0 SDK at exit, in a throwaway environment with the network
refused: how long the client's own shutdown takes with one pending span and the default network
exporter pointed at the default base URL (waited for at most 30 s on a daemon thread).

Usage, from the repository root:
uv run --isolated --no-project --with langfuse==5.3.0 python probe_f16_sdk_exit.py
"""

import socket
import threading
import time

ATTEMPTS: list[str] = []


def refuse(*args, **kwargs):
    ATTEMPTS.append(repr(args[:2])[:60])
    raise OSError("network refused (probe)")


socket.getaddrinfo = refuse
socket.socket.connect = refuse
socket.create_connection = refuse

from langfuse import Langfuse  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402

client = Langfuse(
    public_key="pk-lf-PROBEEXITAAAAAAAAAAAA",
    secret_key="sk-lf-PROBEEXITBBBBBBBBBBBB",
    base_url="https://cloud.langfuse.com",
    tracer_provider=TracerProvider(shutdown_on_exit=False),
)
with client.start_as_current_observation(name="turn", input="oi") as span:
    span.update(output="ola")
begin = time.monotonic()
worker = threading.Thread(target=client.shutdown, daemon=True)
worker.start()
worker.join(30)
print(
    f"(7) client shutdown with the network refused: finished={not worker.is_alive()}"
    f" after {time.monotonic() - begin:.2f}s; network attempts: {len(ATTEMPTS)}"
)
```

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
   - no `finally` do `run`, antes de devolver o log ao `stderr`, `tracer.shutdown()`. O protocolo diz que ele nunca levanta exceção, mas o `chat` não depende disso: uma falha ali vai para o log só com o tipo, e o resto da saída roda (desde 07-12-2026, pela revisão da PR #61, `DEVLOG.md` §1.88);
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
| Fechamento do rastreador levanta exceção (o protocolo diz que não levanta; o `chat` não depende disso) | Os traces pendentes se perdem; o resto da saída roda, e o código é o de sempre | `Tracer shutdown failed (<tipo>); pending traces are lost` |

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

### Escopo de instrumentação (todos os spans)

| Campo | Valor |
|---|---|
| nome e versão | os do SDK |
| atributo `public_key` | a chave pública do Langfuse, posta pelo SDK para separar os projetos (ADR-002, decisão 11). É o único lugar do que é enviado em que ela aparece |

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
- a chave do Gemini e a secreta do Langfuse, nem parcialmente; a pública, fora do atributo `public_key` do escopo de instrumentação;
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
- `test_sentinel_keys_never_leave` (a do Gemini e a secreta em nenhum campo; a pública só no atributo `public_key` do escopo), `test_model_error_text_never_leaves`;
- `test_failing_export_keeps_reply`, `test_stuck_export_does_not_delay_turn` (`timing`);
- `test_exit_without_network_within_ten_seconds` (`timing`), `test_exit_with_stuck_export_within_ten_seconds` (`timing`), `test_end_of_input_sends_pending`;
- `test_embeddings_and_indexes_not_traced`.

**`tests/unit/tracing/test_chat_tracing_subprocess.py`:** `test_no_keys_does_not_import_langfuse` e `test_fake_mode_with_keys_does_not_import_langfuse` (stderr do `-X importtime` sem o módulo `langfuse` nem submódulo dele). O OpenTelemetry não é conferido, porque o `langsmith` o carrega mesmo com o rastreamento desligado (ADR-002, decisão 12).

**`tests/unit/tracing/test_langsmith_off.py`:** `test_langsmith_env_makes_no_connection`. A rede é vigiada no processo, com `LANGSMITH_TRACING=true`, `LANGCHAIN_TRACING_V2=true` e uma `LANGSMITH_API_KEY` sintética, e um turno pela partida real (`start_agent`) no modo `fake` não tenta nenhuma conexão.
