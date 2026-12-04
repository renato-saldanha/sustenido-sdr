# Spec: F16. Rastreamento de LLM com Langfuse

**Complexity:** medium

## 1. Technical Overview

**What:** uma camada opcional de rastreamento que manda ao Langfuse Cloud um trace por turno do `chat`. O trace leva a mensagem do cliente já mascarada, a resposta final e os metadados da linha de log do turno. Dentro dele vai uma geração por chamada ao modelo de chat (roteador, redação e regeneração), com o modelo, a latência, os tokens, o prompt e a resposta. O rastreamento liga só com `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` definidas e `LLM_MODE=gemini`. Desligado, o pacote `langfuse` nem é importado. O `check` mostra `Rastreamento (Langfuse): ligado` ou `desligado`, e uma chave sem a outra encerra a partida com código 1. Todo campo enviado passa pela máscara do logger do F01, e o ID da sessão vai como os 16 primeiros caracteres hexadecimais do seu SHA-256. O envio é feito em segundo plano, e a saída do chat espera o envio pendente por até 5 s. O rastreamento do LangSmith fica desligado em qualquer execução, mesmo com as variáveis de ambiente dele ligadas.

**Why:** a ADR-002 acrescenta o rastreamento ao piloto para investigar a latência do roteador (p95 de 10,32 s contra a meta de 3 s, limitação 1 do README), que hoje só tem uma linha de log por turno, sem o tempo e os tokens de cada chamada. Nenhuma fonte do desafio pede observabilidade: o F16 é um acréscimo decidido pelo dono (ADR-002 §1.1). O desligamento do LangSmith fecha um risco que já existe: com `LANGSMITH_TRACING=true`, o LangChain manda os prompts sem máscara a um terceiro (ADR-002 §1.2; sondagem na §3).

**Zona vermelha.** O F16 toca três zonas de `zonas-vermelhas.md`: configuração e chaves (Regras 14 e 28); rastreamento com Langfuse, com a máscara na saída, o hash do ID de sessão, o envio só com as duas chaves e o LangSmith desligado (Regras 10, 11, 14 e 15); e o bloco de fatos e os dados de nível 2, que passam a ir também ao trace (Regras 8 e 11, aceito pelo dono na ADR-002 §4 porque os dados são fictícios, Regra 29). A implementação segue o rito da zona vermelha: avisar antes, mudança mínima, teste que prova o comportamento de segurança e entrega marcada, sem autoaprovação.

**Scope:**

**Included:**
- configuração: `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` como segredos (`SecretStr`, registrados na máscara do logger) e `LANGFUSE_BASE_URL` opcional, com o padrão `https://cloud.langfuse.com`; valor em branco conta como não definido;
- regra do par: uma chave sem a outra encerra a partida com código 1, também no modo `fake` (decisão do dono, `DEVLOG.md` §1.68);
- liga e desliga: ligado só com as duas chaves e `LLM_MODE=gemini`; desligado, o rastreador é um objeto sem efeito e o `langfuse` não é importado;
- linha do `check`: uma verificação leve na sequência do F01, logo depois da chave do Gemini, sem rede e sem valor de chave;
- trace por turno do `chat` (F13): o span raiz do turno, aberto pelo `chat` em volta da resposta do agente, com entrada, saída e metadados vindos da resposta do agente;
- gerações por chamada ao modelo de chat, pelo handler do LangChain do SDK, que chega às chamadas por um parâmetro `callbacks` em `build_chat_model`, `build_router` e `start_agent` (decisão do dono, `DEVLOG.md` §1.68), aninhadas no turno mesmo nas threads da política de chamadas do F05;
- números do turno na resposta do agente: resultado do guardrail, chamadas ao modelo e duração, os mesmos da linha de log (decisão do dono, `DEVLOG.md` §1.68);
- sessão em hash, propagada a todos os spans do turno;
- máscara na saída pelo gancho `mask_otel_spans`, com falha fechada (o lote é descartado), mais as proteções dos canais que o gancho não alcança (texto do erro do modelo, eventos de exceção e registros de log de terceiros);
- isolamento de falha: envio em segundo plano, falha do envio vira um aviso no log só com o tipo do erro;
- encerramento: espera de até 5 s pelo envio pendente na saída do chat, sem os ganchos `atexit` que estenderiam a espera;
- LangSmith desligado em `build_chat_model`;
- `langfuse>=5.3` como dependência obrigatória, com import tardio (decisão do dono, `DEVLOG.md` §1.68), e `.env.example`, isolamento dos testes e documentação.

**Excluded (owned by other features):**
- a máscara do telefone na mensagem antes do modelo (F04, Regra 10): o F16 só recebe a mensagem já mascarada;
- a política de tempo das chamadas ao modelo (F05), a composição e o guardrail da resposta (F05, F09) e a linha de log do turno (F05): o F16 lê os números do turno, sem mudar o comportamento do turno;
- o laço de conversa, os comandos e a transcrição do `chat` (F13): o F16 só envolve a chamada do agente e acrescenta a espera de saída.

**Out of scope (PRD §7 e ADR-002 §3):** traces dos embeddings, da construção dos índices, do `check` e da avaliação `live`; painéis, alertas e métricas agregadas; o LangSmith como destino; Langfuse em instalação própria; gerenciamento de prompts, datasets e avaliações do Langfuse.

**Input contracts (Consumes):**
- F01: `Settings` e `load_settings` (modo dos provedores, segredos), `mask_sensitive` e `register_secret` do logger, `build_chat_model` e o registro de verificações de partida.
- F05: `Agent.reply` e `AgentReply` (sessão, mensagem mascarada, intenções, fontes, status, resposta final) e, com o F16, o resultado do guardrail, as chamadas ao modelo e a duração do turno; `start_agent` como ponto de composição.
- F13: o subcomando `chat` (`run`, a fábrica do agente e o bloco `finally` do encerramento).

**Output contracts (Provides):** o PRD não lista consumidor do F16. O que ele entrega fica fora do processo (os traces no Langfuse) e na tela do `check` (a linha do rastreamento).

### PRD Traceability

| Bloco do PRD (§6 F16) | Onde está nesta spec |
|---|---|
| Consumes | §1 Input contracts, §2 |
| Capabilities: configuração, desligado por padrão, SDK e abrangência | §3 (decisões 1 a 4), §5 Configuração e Linha do `check` |
| Capabilities: trace por turno, gerações e sessão | §3 (decisões 5 a 8), §6 |
| Capabilities: máscara, dados de nível 2 e chaves | §3 (decisões 9 a 11), §5 Error Handling |
| Capabilities: isolamento de falha e encerramento | §3 (decisões 12 e 13), §5 Error Handling |
| Capabilities: LangSmith, embeddings fora e linha do `check` | §3 (decisões 14 e 15), §5 |
| Experience | §5 Fluxo |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

Componentes afetados:

- `src/sustenido_sdr/tracing/` (novo): rastreador, gancho de máscara, handler do LangChain e filtro dos logs de terceiros.
- `src/sustenido_sdr/config.py`: as três variáveis, a regra do par e `tracing_enabled`.
- `src/sustenido_sdr/logging.py` e `src/sustenido_sdr/startup.py`: registro das chaves novas na máscara; a verificação leve do rastreamento.
- `src/sustenido_sdr/providers.py`, `src/sustenido_sdr/router/service.py` e `src/sustenido_sdr/agent/assembly.py`: o parâmetro `callbacks` e o desligamento do LangSmith.
- `src/sustenido_sdr/agent/models.py` e `src/sustenido_sdr/agent/pipeline.py`: os números do turno na resposta.
- `src/sustenido_sdr/cli/chat.py`: o trace de cada turno e a espera da saída.
- `pyproject.toml`, `uv.lock`, `.env.example`, `tests/conftest.py`, `tests/unit/test_repository.py`.

```mermaid
graph TD
    U[Mantenedor no terminal] --> CHAT["cli/chat.py (F13)"]
    CHAT -->|"build_tracer(settings)"| TR["tracing: rastreador"]
    CHAT -->|"start_agent(settings, callbacks)"| AG["agent: pipeline do turno (F05)"]
    CHAT -->|"turn(session_id) em volta de agent.reply"| TR
    AG --> POL["ModelCallPolicy: thread com contexto copiado"]
    POL --> RT["roteador (F04): modelo de chat"]
    POL --> WR["redação e regeneração (F05): modelo de chat"]
    RT -->|callbacks| CB["handler do LangChain (SDK langfuse)"]
    WR -->|callbacks| CB
    CB -->|"geração filha do span do turno"| SDK["SDK langfuse e OpenTelemetry"]
    TR -->|"span raiz com sessão em hash"| SDK
    SDK --> MASK["gancho mask_otel_spans: mask_sensitive (F01)"]
    MASK -->|"lote em segundo plano"| LF["Langfuse Cloud (UE)"]
    CFG["config.py (F01)"] -->|"tracing_enabled"| TR
    CFG -->|"linha do check"| CHK["startup.py: verificação leve"]
    PROV["providers.build_chat_model (F01)"] -->|"langsmith.configure(enabled=False)"| LS["LangSmith desligado"]
```

## 3. Technical Decisions

| # | Decision | Chosen Approach | Alternative Considered | Trade-off |
|---|---|---|---|---|
| 1 | Dependência | `langfuse>=5.3` obrigatória no `pyproject.toml`, importada só dentro de `tracing/langfuse_tracer.py`, que `build_tracer` importa quando o rastreamento liga (dono, `DEVLOG.md` §1.68) | extra opcional `[tracing]` | o `uv.lock` cresce com o SDK e o OpenTelemetry, e o `langsmith` passa a carregar o `opentelemetry.sdk` mesmo com o rastreamento desligado (ADR-002 §7, decisão 12; sondagem abaixo); em troca, `uv sync` basta para ligar |
| 2 | Regra do par | validador do `Settings`, depois do da chave do Gemini, com a mensagem do PRD; vale nos dois modos (dono, `DEVLOG.md` §1.68) | só no modo `gemini` | um `.env` com chave pela metade falha cedo mesmo em testes no modo `fake` |
| 3 | Liga e desliga | propriedade `Settings.tracing_enabled` (as duas chaves e `LLM_MODE=gemini`); desligado, `build_tracer` devolve `NoopTracer`, sem importar o SDK | ligar também no modo `fake` | o modo `fake` nunca manda nada a terceiros, como o PRD pede |
| 4 | Linha do `check` | verificação leve (`LIGHT_CHECK_BUDGET_SECONDS`) registrada em `startup.py`, logo depois de "Chave definida", lendo só `tracing_enabled` | verificação registrada pelo `cli/check.py` depois das de índice | a linha sai antes da verificação de rede do F01 e aparece mesmo quando ela falha; o total dos orçamentos do F01 passa de 8,4 s para 8,5 s, e o `F01_CHECK_COUNT` dos testes passa de 5 para 6 |
| 5 | Onde nasce o trace | o `chat` abre o span raiz em volta de `agent.reply` e grava entrada, saída e metadados a partir da `AgentReply` (dono, `DEVLOG.md` §1.68) | span aberto dentro de `Agent.reply` | o F05 não depende do F16; o turno ganha só três campos na resposta |
| 6 | Como o handler chega às chamadas | parâmetro `callbacks` (sequência, padrão vazio) em `build_chat_model`, `build_router` e `start_agent`, repassado ao modelo nos dois modos (dono, `DEVLOG.md` §1.68) | gancho de contexto global do LangChain (`register_configure_hook`) | dependência explícita, como pede `arquitetura.md`; os testes montam os dublês com os callbacks do rastreador do item |
| 7 | Aninhamento nas threads | nenhuma mudança na política de chamadas: o contexto do OpenTelemetry vive em `contextvars`, que a `ModelCallPolicy` já copia para a thread de cada chamada; o handler sem execução-pai do LangChain abre a geração sob o span corrente | passar o contexto à mão para cada chamada | depende do SDK; coberto pela sondagem abaixo e pelo teste do turno |
| 8 | Sessão | `propagate_attributes(session_id=<hash>)` do SDK aberto antes do span raiz, para que o raiz e as gerações levem `session.id`; hash = `sha256(id em UTF-8).hexdigest()[:16]` | atributo só no span raiz | o painel agrupa os turnos por sessão e o ID original nunca sai do processo (Regra 15) |
| 9 | Máscara na saída | gancho `mask_otel_spans` que aplica `mask_sensitive` a todo atributo de texto (e a cada texto de uma sequência) de todo span do lote, inclusive os codificados em JSON pelo SDK; qualquer erro registra um aviso com o tipo e levanta um erro de texto fixo, e o SDK descarta o lote inteiro (dono, ADR-002 §7 item 5) | parâmetro `mask` do SDK, por observação | um só ponto cobre entrada, saída, prompts, respostas e metadados; a falha fechada é a do próprio SDK (`types.py`: "drops the whole export batch") |
| 10 | Canais fora do alcance do gancho | (a) subclasse do handler troca o texto do erro do modelo pelo tipo do erro na descrição do status do span; (b) o span raiz é aberto, ativado, desativado e encerrado à mão, num `try/finally`, para que nenhuma exceção atravesse um gerenciador de contexto do OpenTelemetry que a grave como evento; (c) um handler nos loggers `langfuse` e `opentelemetry` troca cada registro por um aviso fixo só com o tipo do erro | confiar no gancho | o gancho só altera atributos; a descrição do status, os eventos e o escopo de instrumentação passam por fora dele (`types.py`, `OtelSpanData`) |
| 11 | Chave pública no escopo | aceita, como diz o PRD §6 F16 (ADR-002 §7, decisão 11): o SDK põe a chave pública no atributo `public_key` do escopo de instrumentação de cada span e a usa para separar os projetos; o gancho não alcança o escopo, e nenhum código do F16 mexe nele | exportador próprio que remove o atributo | remover exigiria montar no nosso código o cabeçalho de autenticação com a chave secreta, contra a prática do F01, e o aceite do Langfuse Cloud sem o atributo não pode ser conferido sem rede |
| 12 | Isolamento de falha | o envio é o do SDK: `BatchSpanProcessor` em thread própria, com o timeout padrão do SDK (5 s); o rastreador captura toda exceção das próprias etapas e registra só o tipo | fila própria | nenhum trabalho de rede no caminho do turno |
| 13 | Encerramento | `TracerProvider(shutdown_on_exit=False)` próprio passado ao SDK, o `atexit` do gerenciador de recursos do SDK removido depois da construção (API privada da 5.x, protegida pelo teste de saída sem rede), e `shutdown()` que roda `flush()` numa thread daemon com espera de até 5 s, depois silencia os loggers de terceiros | `Langfuse.shutdown()` | o `shutdown()` do SDK chama `force_flush` com 30 s de espera, e o `atexit` dele faria o mesmo na saída do interpretador |
| 14 | LangSmith | `langsmith.configure(enabled=False)` em `build_chat_model`, nos dois modos, antes de construir o modelo | documentar que não se deve ligar | é a API pública e passa na frente das variáveis de ambiente (sondagem abaixo); todo modelo de chat da aplicação passa por ali |
| 15 | Embeddings | nada a fazer: os embeddings não aceitam callbacks (sondagem abaixo) e a construção dos índices roda antes de qualquer turno | span manual | fora da versão mínima (ADR-002 §5) |

### Convenções fixadas para o F16

| Nome | Valor | Onde |
|---|---|---|
| `DEFAULT_LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` | `config.py` |
| `LANGFUSE_KEYS_PAIR_MESSAGE` | `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).` | `config.py` |
| `TRACING_ON_LINE` / `TRACING_OFF_LINE` | `Rastreamento (Langfuse): ligado` / `Rastreamento (Langfuse): desligado` | `startup.py` |
| `SESSION_HASH_LENGTH` | 16 | `tracing/base.py` (`limites-criticos.md`) |
| `SHUTDOWN_WAIT_SECONDS` | 5.0 | `tracing/base.py` (`limites-criticos.md`) |
| `TURN_SPAN_NAME` | `turn` | `tracing/langfuse_tracer.py` |
| Chaves de metadados do turno | `intents`, `sources`, `status`, `guard`, `model_calls`, `duration_ms` | `tracing/base.py` |
| Aviso de lote descartado | `Trace batch dropped: masking failed (<TipoDoErro>)` | `tracing/masking.py` |
| Aviso de envio | `Langfuse export problem (<TipoDoErro>)`; sem exceção no registro, o tipo é `ExportFailure` | `tracing/log_filter.py` |
| Aviso de etapa do rastreador | `Tracing step failed (<TipoDoErro>)` | `tracing/langfuse_tracer.py` |

Os metadados usam a mesma representação da linha de log do turno do F05: intenções e fontes separadas por vírgula, `-` quando vazias, o status e o resultado do guardrail como texto, as chamadas ao modelo e a duração em milissegundos como inteiros. A duração é calculada uma vez no turno, registrada na linha de log com `%d ms` e copiada para a resposta. Hoje a linha usa `%.0f`, que dá o mesmo texto.

### Baseline probes

As sondagens rodaram em 03-12-2026 nesta branch, sem o F16, a partir da raiz do repositório. Os scripts estão reproduzidos logo abaixo da tabela; para repetir, salve cada um na raiz com o nome indicado. Como o F16 acrescenta o `langfuse`, cada sondagem que a dependência pode mudar rodou duas vezes: no ambiente do projeto e num ambiente descartável do `uv` (`--isolated`), com `langfuse==5.3.0` instalado, sem tocar no `.venv`. A rede fica recusada e registrada pelos próprios scripts ou pelo `tests/fixtures/no_network/`.

| Item | Claim | Command | Observed (copied) | Verdict |
|---|---|---|---|---|
| CLI-SWITCH-02 | no `chat` sem as chaves, o `langfuse` não é carregado | `uv run python probe_f16_app.py chat`; com a dependência, `uv run --isolated --with langfuse==5.3.0 python probe_f16_app.py chat` | projeto: `PROBE cmd=chat flags=[] exit=0 elapsed=3.81s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=[]`; com a dependência: `PROBE cmd=chat flags=[] exit=0 elapsed=18.11s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=[]` | holds nas duas; o import tardio da decisão 1 mantém o `langfuse` fora. Os 40 módulos `opentelemetry` vêm do `langsmith` (Suposição 15) |
| CLI-SWITCH-05 | no `chat` com as chaves no modo `fake`, o `langfuse` não é carregado e nenhuma conexão é tentada | `uv run python probe_f16_app.py chat langfuse`; com a dependência, `uv run --isolated --with langfuse==5.3.0 python probe_f16_app.py chat langfuse` | projeto: `PROBE cmd=chat flags=['langfuse'] exit=0 elapsed=2.69s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=[]`; com a dependência: `PROBE cmd=chat flags=['langfuse'] exit=0 elapsed=6.92s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=[]` | holds nas duas (decisão 3) |
| CLI-SWITCH-07 | o `check` com as chaves no modo `gemini` não conecta ao Langfuse nem carrega o `langfuse` | `uv run python probe_f16_app.py check gemini langfuse`; com a dependência, `uv run --isolated --with langfuse==5.3.0 python probe_f16_app.py check gemini langfuse` | projeto: `PROBE cmd=check flags=['gemini', 'langfuse'] exit=1 elapsed=1.64s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=['generativelanguage.googleapis.com']`; com a dependência: `PROBE cmd=check flags=['gemini', 'langfuse'] exit=1 elapsed=6.52s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=['generativelanguage.googleapis.com']` | holds nas duas. A única tentativa é a validação da chave do Gemini do F01 (`_check_key_accepted`), que falha sem rede e dá o código 1; a verificação da decisão 4 só lê a configuração (Suposição 4) |
| CLI-LANGSMITH-01 | com `LANGSMITH_TRACING=true` e `LANGCHAIN_TRACING_V2=true` e a rede recusada, um turno não tenta conectar ao LangSmith | `uv run python probe_f16_app.py chat langsmith` e `uv run python probe_f16_app.py chat langsmith disable-langsmith`; os dois também com `uv run --isolated --with langfuse==5.3.0` no lugar de `uv run` | projeto: `PROBE cmd=chat flags=['langsmith'] exit=0 elapsed=2.69s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=['api.smith.langchain.com']` e `PROBE cmd=chat flags=['disable-langsmith', 'langsmith'] exit=0 elapsed=3.34s langfuse=0 opentelemetry=1 opentelemetry.sdk=0 hosts=[]`; com a dependência: `PROBE cmd=chat flags=['langsmith'] exit=0 elapsed=6.36s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=['api.smith.langchain.com']` e `PROBE cmd=chat flags=['disable-langsmith', 'langsmith'] exit=0 elapsed=5.70s langfuse=0 opentelemetry=40 opentelemetry.sdk=12 hosts=[]` | changed-by-feature: decisão 14 (`langsmith.configure(enabled=False)` em `providers.build_chat_model`). A rodada sem o desligamento é o controle negativo |
| CLI-EXIT-01 | sem rede, o `chat` encerra em até 10 s depois do `/sair` | `uv run python probe_f16_exit.py` (duas rodadas); com a dependência, `uv run --isolated --with langfuse==5.3.0 python probe_f16_exit.py` | projeto: `PROBE exe=.venv exit=0 sair_to_exit=0.27s` e `PROBE exe=.venv exit=0 sair_to_exit=0.36s`; com a dependência: `PROBE exe=.tmpCzZMda exit=0 sair_to_exit=0.30s` | holds: folga de 96% hoje. Somada a espera de até 5 s da decisão 13, sobram cerca de 4,6 s (46%), acima de 20%. O CLI-ISOLATION-02 afirma o mesmo limite sobre o mesmo encerramento |
| CLI-EMBEDDINGS-01, CLI-EMBEDDINGS-02 | os embeddings não geram trace, porque não aceitam callbacks | `uv run python -c "import inspect; from langchain_google_genai import GoogleGenerativeAIEmbeddings as E; from langchain_core.embeddings import Embeddings; print('embed_documents', inspect.signature(E.embed_documents)); print('embed_query', inspect.signature(E.embed_query)); print('callbacks in Embeddings:', 'callbacks' in dir(Embeddings))"` | `embed_documents (self, texts: list[str], *, batch_size: int = 100, task_type: str \| None = None, titles: list[str] \| None = None, output_dimensionality: int \| None = None) -> list[list[float]]`; `embed_query (self, text: str, *, task_type: str \| None = None, title: str \| None = None, output_dimensionality: int \| None = None) -> list[float]`; `callbacks in Embeddings: False` | holds (decisão 15) |
| CLI-TRACE-01, CLI-TRACE-02, CLI-SESSION-01 | uma geração feita numa thread com o contexto copiado fica aninhada no turno, no mesmo trace, com a sessão propagada | `uv run --isolated --no-project --with langfuse==5.3.0 --with langchain-core==1.7.3 --with langchain-google-genai==4.4.2 python probe_f16_sdk.py`, parte (1) | `(1) generation parent is turn: True`; `(1) same trace: True`; `(1) session on turn / generation: abc123abc123abcd / abc123abc123abcd` | holds (comportamento do SDK; decisões 7 e 8) |
| CLI-KEYS-01 | a chave do Gemini e a secreta do Langfuse não aparecem no que é enviado; a pública aparece só no atributo `public_key` do escopo | o mesmo comando da linha anterior, partes (2) e (5) | `(2) scope attributes: {'public_key': 'pk-lf-SENTINELPUBLICQWERTYUIOP'}`; `(2) public key in span attributes: False`; `(2) public key occurrences in payload: 1 \| scopes: 1`; `(2) public key in payload without scope attributes: False`; `(2) secret key in payload: False`; `(5) gemini key in payload: False \| any 6-char piece: False` | holds (comportamento do SDK, com a redação do PRD §9 revista na etapa 1.69). O gancho da decisão 9 também mascara as chaves registradas, se alguma chegar a um atributo |
| CLI-TRACE-04 | com o erro do modelo levando a chave secreta no texto, ela não aparece no que é enviado | o mesmo comando, parte (5) | `(5) model call failed with: ConnectError`; `(5) generation status: ERROR \| description: network refused (probe)`; `(5) status description in payload: True` | changed-by-feature: o handler do SDK copia o texto do erro na descrição do status, que vai no corpo OTLP e fica fora do gancho; a subclasse da decisão 10 (a) troca o texto pelo tipo do erro |
| CLI-MASK-02 | uma máscara que falha descarta o lote, e o texto da falha não aparece no log | o mesmo comando, parte (3) | `(3) spans exported with a failing mask: 0`; no log do SDK: `Masking error: mask_otel_spans raised an exception. Dropping export batch. span_count=1 error='simulated mask failure'` | descarte: holds (SDK). Texto fora do log: changed-by-feature (o erro de texto fixo da decisão 9 e o filtro dos logs de terceiros da decisão 10 (c)) |
| CLI-ISOLATION-02 | com o envio travado, o span do turno termina sem esperar a exportação | o mesmo comando, parte (4) | `(4) turn span ended in 0.000s; export started afterwards: True; export done: False` | holds (o SDK exporta em outra thread; decisão 12) |
| CLI-KEYS-01, CLI-SWITCH-04, CLI-SWITCH-05, CLI-ISOLATION-01 | as chaves do Langfuse não aparecem nos logs nem no terminal | `uv run python -c "from sustenido_sdr.logging import mask_sensitive; print(mask_sensitive('chave sk-lf-PROBESECRETASDFGHJKL'))"` | `chave sk-lf-PROBESECRETASDFGHJKL` | changed-by-feature: hoje a máscara não conhece as chaves do Langfuse; `load_settings`, `configure_logging` e `run_startup_checks` passam a registrá-las (§4: `config.py`, `logging.py` e `startup.py`) |

A frase do PRD §6 F16 "a validação da partida continua em até 10 s" não vira item deste contrato, porque os testes `timing` do F01 já afirmam esse limite no `make check`. Para separar o efeito do SDK do efeito do ambiente novo, a sondagem do `check` rodou mais duas vezes em cada ambiente. Com `uv run python probe_f16_app.py check gemini langfuse`, deu `elapsed=1.44s` e `elapsed=1.41s`. Com `uv run --isolated python probe_f16_app.py check gemini langfuse`, sem o `langfuse`, deu `elapsed=4.67s` nas duas. Com `uv run --isolated --with langfuse==5.3.0 python probe_f16_app.py check gemini langfuse`, deu `elapsed=3.72s` e `elapsed=4.03s`. A diferença vem do ambiente descartável, não do SDK.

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
batch; (4) a hanging exporter does not hold up the end of the turn span; (5) whether the Gemini key
of a traced chat model call reaches the payload.

Usage, from the repository root:
uv run --isolated --no-project --with langfuse==5.3.0 --with langchain-core==1.7.3
  --with langchain-google-genai==4.4.2 python probe_f16_sdk.py
"""

import contextvars
import socket
import threading
import time


def refuse(*args, **kwargs):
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
failed = next(s for s in spans5 if s.name != "turn")
description = failed.status.description or ""
print("(5) generation status:", failed.status.status_code.name, "| description:", description[:70])
print("(5) status description in payload:", bool(description) and description.encode() in payload5)
print(
    "(5) gemini key in payload:",
    gemini_key.encode() in payload5,
    "| any 6-char piece:",
    any(gemini_key[i : i + 6].encode() in payload5 for i in range(len(gemini_key) - 5)),
)
```

### Suposições e decisões

**Respostas do dono.** Dadas na entrevista de 03-12-2026 (`DEVLOG.md` §1.68) e reaproveitadas, porque a revisão da etapa 1.69 não as alterou:

1. Quality gate: só `make check`.
2. `langfuse` é dependência obrigatória, com import tardio. O `chat` abre o trace de cada turno, e a `AgentReply` ganha `guard`, `model_calls` e `duration_ms`. O handler chega às chamadas por um parâmetro `callbacks` explícito. Uma chave sem a outra encerra com código 1 também no modo `fake`.

**Do PRD revisto (etapa 1.69):**

3. **Chaves no que é enviado.** A chave do Gemini e a secreta do Langfuse não aparecem, nem parcialmente, no que é enviado. A pública aparece só no atributo `public_key` do escopo de instrumentação, e nenhuma das três aparece nos logs ou no terminal (PRD §6 e §9 F16; ADR-002 §7, decisão 11). "O que é enviado" é o corpo OTLP dos spans. Os cabeçalhos de autenticação levam as duas chaves por definição do Langfuse e ficam fora do critério.

**Recomendações sem fonte que decida, ainda não revistas pelo dono** (proposta, com o dono como responsável):

4. **"Sem chamada de rede" no `check`** quer dizer nenhuma conexão ao endereço de `LANGFUSE_BASE_URL`. No modo `gemini`, o `check` valida a chave do Gemini pela rede (PRD §6 F01), então o comando inteiro nunca fica sem rede.
5. **Valores em branco.** Chave em branco (`LANGFUSE_PUBLIC_KEY=`, como no `.env.example`) conta como não definida, pelo mesmo validador da chave do Gemini. `LANGFUSE_BASE_URL` em branco usa o padrão. O endereço não é validado como URL, porque nenhuma fonte pede isso: um endereço errado só faz o envio falhar com um aviso no log.
6. **Pacote novo** `src/sustenido_sdr/tracing/`, com a linha do `check` registrada em `startup.py` (decisão 4).
7. **Isolamento dos testes.** Os testes removem todas as variáveis que começam com `LANGFUSE_`, inclusive as que só o SDK lê (`LANGFUSE_DEBUG`, `LANGFUSE_TRACING_ENABLED`, `LANGFUSE_FLUSH_INTERVAL` e outras), no processo e no ambiente do subprocesso. As três da aplicação também entram em `APP_ENV_VARS`, como manda `arquitetura.md`.
8. **Ponto de teste.** `build_tracer` aceita um exportador substituto (`span_exporter`). Os testes capturam em memória o que seria enviado, depois do gancho de máscara, porque o SDK embrulha o exportador recebido no seu exportador de transformação.
9. **Proteções dos canais fora do gancho:** decisões 10 e 13.

**Escolhas da spec, com base nas fontes:**

10. **Falha ao construir o rastreador.** É um erro inesperado do `chat`: código 1 com a mensagem genérica e o detalhe no log, pelo caminho que o F13 já tem. A construção não faz rede, e tratar esse caso de outro jeito seria acréscimo.
11. **O SDK guarda um cliente por chave pública no processo.** Os testes usam um par de chaves sentinela novo em cada item, com sufixo aleatório de letras maiúsculas, sem trecho de 6 caracteres em comum entre si nem com a chave sentinela do Gemini.
12. **Escape de JSON.** A máscara age sobre o texto como o SDK o codifica. Se o SDK escapar um caractere não ASCII de um telefone digitado com travessão Unicode (por exemplo, `‑`), a máscara não reconhece o número. O risco é pequeno, porque o F04 mascara o telefone antes de qualquer chamada ao modelo (Regra 10). Fica registrado como limitação no README.
13. **Dados de nível 2 e bloco de fatos** vão sem máscara no prompt e na resposta da redação (PRD §6 F16; ADR-002 §4). O README registra a terceira cópia no Langfuse, com a retenção do plano. Registra também que o hash vem de um ID de cerca de 50 bits, que dá para descobrir por força bruta fora da máquina, mas o ID só vale na máquina que tem o `.history/` (ADR-002 §8).
14. **Nomes das gerações.** O nome de cada geração é o nome da classe do modelo que o handler do SDK usa (por exemplo, `ChatGoogleGenerativeAI`). Roteador, redação e regeneração se distinguem pela ordem e pelo prompt. Nomear cada chamada exigiria mudar o roteador e a redação, sem fonte que peça.
15. **OpenTelemetry com o rastreamento desligado.** Com a dependência instalada, o `langsmith`, que vem com o `langchain-core`, carrega 40 módulos `opentelemetry`, 12 deles do `opentelemetry.sdk`, mesmo sem as chaves (sondagens do CLI-SWITCH-02 e do CLI-SWITCH-05). O PRD §6 F16 promete só que o SDK `langfuse` não é carregado (ADR-002 §7, decisão 12), e o contrato não afirma nada sobre o OpenTelemetry.

### Divergências encontradas

As três divergências da versão anterior desta spec (a frase do OpenTelemetry no PRD §6, o critério das chaves no PRD §9 junto com a Regra 14 e a nota na ADR-002 §4) foram resolvidas na etapa 1.69 do `DEVLOG.md`. Resta uma:

1. **`.claude/rules/arquitetura.md` e `core.md`.** A tabela de camadas e o fluxo por mensagem não citam o F16, e a lista de onde entra uma variável de ambiente nova não fala do prefixo `LANGFUSE_*`. Fica como proposta, pelo rascunho e pelo `render`, na entrega da implementação, com o dono como responsável.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/tracing/`, novo):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|---|---|---|---|
| `src/sustenido_sdr/tracing/__init__.py` | New | API pública | reexporta `Tracer`, `TurnTrace`, `NoopTracer`, `build_tracer` e `session_hash`; não importa o SDK |
| `src/sustenido_sdr/tracing/base.py` | New | contrato do rastreador | protocolos `Tracer` (`callbacks`, `turn(session_id)`, `shutdown()`) e `TurnTrace` (`record(reply)`); `NoopTracer`; `session_hash`; `turn_metadata(reply)` na representação da linha de log; `build_tracer(settings, *, span_exporter=None)`, que importa `langfuse_tracer` só quando `settings.tracing_enabled` |
| `src/sustenido_sdr/tracing/langfuse_tracer.py` | New | rastreador ligado | constrói o `TracerProvider` próprio e o cliente `Langfuse` (chaves, endereço, gancho, exportador substituto), remove o `atexit` do SDK, instala o handler de logs de terceiros, expõe o handler do LangChain em `callbacks`, abre e fecha o span raiz à mão com a sessão em hash, grava entrada, saída e metadados, e faz o `shutdown` com espera limitada; nenhuma etapa deixa exceção sair |
| `src/sustenido_sdr/tracing/masking.py` | New | gancho `mask_otel_spans` | aplica `mask_sensitive` aos atributos de texto e devolve os patches; em erro, aviso com o tipo e erro de texto fixo (falha fechada) |
| `src/sustenido_sdr/tracing/log_filter.py` | New | logs de terceiros | handler nos loggers `langfuse` e `opentelemetry` (sem propagação) que troca cada registro de nível WARNING ou acima por `Langfuse export problem (<Tipo>)` no logger da aplicação, sem mensagem, argumentos, exceção ou pilha do registro original; os de nível menor são descartados; `silence()` para o fim do `shutdown` |

**Backend (módulos existentes):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|---|---|---|---|
| `src/sustenido_sdr/config.py` | Modified | configuração | campos `langfuse_public_key` e `langfuse_secret_key` (`SecretStr \| None`, branco vira `None`) e `langfuse_base_url` (branco vira o padrão); validador do par depois do da chave do Gemini; `tracing_enabled`; `_user_message` com a mensagem do par; `load_settings` registra as duas chaves na máscara |
| `src/sustenido_sdr/logging.py` | Modified | máscara | `configure_logging` registra as chaves do Langfuse junto com a do Gemini |
| `src/sustenido_sdr/startup.py` | Modified | partida | verificação leve "Rastreamento" depois de "Chave definida"; `run_startup_checks` registra as chaves do Langfuse junto com a do Gemini |
| `src/sustenido_sdr/providers.py` | Modified | modelo de chat | `build_chat_model(settings, temperature, *, callbacks=())` repassa os callbacks nos dois modos e desliga o LangSmith antes de construir |
| `src/sustenido_sdr/router/service.py` | Modified | roteador | `build_router(settings, *, callbacks=())` |
| `src/sustenido_sdr/agent/assembly.py` | Modified | composição | `start_agent(settings, *, on_result=None, callbacks=())` repassa ao roteador e à redação |
| `src/sustenido_sdr/agent/models.py` | Modified | resposta do turno | `AgentReply` ganha `guard: GuardStatus`, `model_calls: int` e `duration_ms: int` |
| `src/sustenido_sdr/agent/pipeline.py` | Modified | turno | a duração é calculada uma vez, registrada na linha de log e copiada, com o guardrail e as chamadas, para as respostas `answered` e `unavailable` |
| `src/sustenido_sdr/cli/chat.py` | Modified | chat | `run(args, *, agent_factory=None, tracer_factory=None)`; constrói o rastreador depois de mandar o log ao arquivo; a fábrica padrão do agente passa `tracer.callbacks`; cada `agent.reply` roda dentro de `tracer.turn(session_id)`, seguido de `record(reply)`; no `finally`, `tracer.shutdown()` antes de devolver o log ao terminal |

**Configuração, dependências e testes de apoio:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|---|---|---|---|
| `pyproject.toml`, `uv.lock` | Modified | dependências | `langfuse>=5.3`, `langsmith>=0.14` e `opentelemetry-sdk>=1.45`, importados diretamente pelo código (o teste de dependências declaradas exige); piso pela versão resolvida |
| `.env.example` | Modified | configuração | bloco do Langfuse: as duas chaves sem valor e `# LANGFUSE_BASE_URL=https://cloud.langfuse.com` |
| `tests/conftest.py` | Modified | isolamento | `APP_ENV_VARS` com as três variáveis; `isolated_env` e o ambiente do subprocesso removem toda variável com o prefixo `LANGFUSE_` |
| `tests/unit/test_repository.py` | Modified | repositório | `EXPECTED_DEFAULTS` com `LANGFUSE_BASE_URL`; a lista de linhas sem comentário do `.env.example` com as duas chaves; `IMPORT_TO_DISTRIBUTION` com `opentelemetry` → `opentelemetry-sdk` |
| `tests/unit/agent/conftest.py`, `tests/unit/agent/test_agent_live.py`, `tests/unit/catalog/conftest.py`, `tests/unit/test_policy_checks.py` | Modified | partida isolada | `F01_CHECK_COUNT` passa de 5 para 6 |
| `tests/unit/test_cli_check.py` | Modified | `check` | a sequência de linhas esperada ganha a linha do rastreamento |
| `tests/unit/eval/test_runner.py` | Modified | F15 | o construtor de `AgentReply` do teste ganha os três campos |

## 5. API Contracts

Não há endpoint HTTP. As interfaces do F16 são a configuração, a linha do `check`, o subcomando `chat` e as assinaturas Python abaixo.

### Configuração

| Variável | Tipo | Obrigatória | Padrão | Regra |
|---|---|---|---|---|
| `LANGFUSE_PUBLIC_KEY` | segredo (`SecretStr`) | não | ausente | branco = ausente; registrada na máscara do logger |
| `LANGFUSE_SECRET_KEY` | segredo (`SecretStr`) | não | ausente | branco = ausente; registrada na máscara do logger |
| `LANGFUSE_BASE_URL` | texto | não | `https://cloud.langfuse.com` | branco = padrão; sem validação de formato |

`tracing_enabled` = as duas chaves presentes e `LLM_MODE=gemini`. Só uma das duas presente, em qualquer modo, faz `load_settings` levantar `ConfigError(LANGFUSE_KEYS_PAIR_MESSAGE)`. Com a chave do Gemini também ausente no modo `gemini`, vale a mensagem dela, que vem antes.

`.env.example`, ao fim do arquivo:

```
# Rastreamento opcional com o Langfuse (F16): liga só com as duas chaves e LLM_MODE=gemini
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
# LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

### Linha do `check`

| Situação | Linha, depois de `Chave do Gemini: ...` |
|---|---|
| sem as chaves, em qualquer modo | `Rastreamento (Langfuse): desligado` |
| com as duas chaves, `LLM_MODE=fake` | `Rastreamento (Langfuse): desligado` |
| com as duas chaves, `LLM_MODE=gemini` | `Rastreamento (Langfuse): ligado` |
| com só uma das chaves | nenhuma linha de verificação; saída de erro `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).` e código 1 |

A verificação lê só `Settings.tracing_enabled`. Não importa o SDK, não abre conexão e não mostra valor de chave.

### Interfaces Python

| Interface | Assinatura | Comportamento |
|---|---|---|
| `build_tracer` | `build_tracer(settings, *, span_exporter=None) -> Tracer` | desligado: `NoopTracer`, sem importar o SDK; ligado: o rastreador do Langfuse; `span_exporter` substitui o exportador OTLP do SDK (testes) |
| `Tracer.callbacks` | `tuple[BaseCallbackHandler, ...]` | vazio no `NoopTracer`; o handler do LangChain no ligado |
| `Tracer.turn` | `turn(session_id: str) -> AbstractContextManager[TurnTrace]` | abre o span raiz `turn` com a sessão em hash; nunca levanta; uma exceção do corpo (inclusive `KeyboardInterrupt`) passa sem virar evento e o span é encerrado sem saída |
| `TurnTrace.record` | `record(reply: AgentReply) -> None` | entrada = `reply.customer_text`, saída = `reply.text`, metadados = `turn_metadata(reply)`; nunca levanta |
| `Tracer.shutdown` | `shutdown() -> None` | envio pendente com espera de até `SHUTDOWN_WAIT_SECONDS`; idempotente; nunca levanta |
| `session_hash` | `session_hash(session_id: str) -> str` | os 16 primeiros caracteres hexadecimais do SHA-256 do ID em UTF-8 |
| `build_chat_model` | `build_chat_model(settings, temperature, *, callbacks=())` | desliga o LangSmith; repassa os callbacks ao modelo nos dois modos |
| `build_router` | `build_router(settings, *, callbacks=())` | repassa a `build_chat_model` |
| `start_agent` | `start_agent(settings, *, on_result=None, callbacks=())` | repassa ao roteador e à redação |
| `chat.run` | `run(args, *, agent_factory=None, tracer_factory=None) -> int` | `tracer_factory` padrão `build_tracer`; a fábrica padrão do agente usa `tracer.callbacks` |
| `AgentReply` | campos novos `guard: GuardStatus`, `model_calls: int`, `duration_ms: int` | os mesmos valores da linha de log do turno |

### Fluxo

1. O mantenedor cria um projeto no Langfuse Cloud, copia as duas chaves para o `.env` e roda `uv run sustenido-sdr check`. A sequência do F01 mostra `Rastreamento (Langfuse): ligado` logo depois de `Chave do Gemini: definida`.
2. `uv run sustenido-sdr chat`: depois de mandar o log ao arquivo, o `chat` constrói o rastreador e monta o agente com `tracer.callbacks`.
3. A cada mensagem, o `chat` abre `tracer.turn(session_id)`, chama `agent.reply` sob o indicador de digitação e grava `record(reply)`. As chamadas ao modelo, nas threads da política de chamadas, viram gerações filhas do span do turno. Ao fechar o turno, o span vai à fila do SDK, e a tela não muda.
4. Em segundo plano, o SDK monta o lote, aplica o gancho de máscara e envia.
5. Na saída (`/sair`, Ctrl+C ou Ctrl+D), o `chat` mostra a despedida, e o `finally` chama `tracer.shutdown()`: espera de até 5 s, silêncio dos loggers de terceiros, log de volta ao terminal e o código de saída de sempre.
6. Sem as chaves, ou no modo `fake`, o `NoopTracer` não faz nada, e o comportamento é o de antes do F16.

### Error Handling

| Situação | Comportamento | Log |
|---|---|---|
| só uma das chaves definida | partida encerra com código 1 e `Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example).`, no `check` e no `chat`, antes de qualquer verificação; nenhuma sessão é criada | nenhum |
| Langfuse fora do ar, lento ou com a chave recusada | a resposta e o tempo do turno não mudam; os traces daquele período se perdem | `Langfuse export problem (<Tipo>)`, sem corpo de resposta nem chave |
| falha da máscara | o lote é descartado e nada sai sem máscara; a resposta do turno é entregue | `Trace batch dropped: masking failed (<Tipo>)` |
| erro numa etapa do rastreador (abrir, gravar, fechar) | o turno segue; o trace daquele turno pode faltar | `Tracing step failed (<Tipo>)` |
| erro do modelo numa geração | a geração fica com nível de erro e a descrição do status é só o tipo do erro | o do F05, como hoje |
| saída sem rede | espera de até 5 s pelo envio pendente; o chat encerra em até 10 s depois do comando de saída, com o código normal; nada aparece no terminal depois da despedida | os avisos ficam no arquivo de log até o silêncio do fim do `shutdown` |
| falha ao construir o rastreador | erro inesperado do `chat`: código 1 com `Algo deu errado na inicialização. Veja o log.` (Suposição 10) | o erro, mascarado, no arquivo de log |
| `LANGSMITH_TRACING=true` ou `LANGCHAIN_TRACING_V2=true` | ignoradas: nada vai ao LangSmith | nenhum |

## 6. Data Model

Não há banco nem arquivo novo. O dado do F16 é o trace enviado, em spans do OpenTelemetry com os atributos do Langfuse.

**Span raiz do turno** (um por turno):

| Atributo | Conteúdo |
|---|---|
| nome | `turn` |
| `langfuse.observation.type` | `span` |
| `session.id` | `session_hash(session_id)` |
| `langfuse.observation.input` | `reply.customer_text` (telefone já mascarado pelo F04, e-mail mascarado pelo gancho) |
| `langfuse.observation.output` | `reply.text`, a resposta final depois do guardrail |
| `langfuse.observation.metadata.intents` | intenções separadas por vírgula, ou `-` |
| `langfuse.observation.metadata.sources` | fontes separadas por vírgula, ou `-` |
| `langfuse.observation.metadata.status` | `answered` ou `unavailable` |
| `langfuse.observation.metadata.guard` | valor de `GuardStatus` (`approved`, `approved_after_regeneration`, `safe_text`, `privacy_text`, `fail_closed`) |
| `langfuse.observation.metadata.model_calls` | inteiro |
| `langfuse.observation.metadata.duration_ms` | inteiro |

**Geração** (uma por chamada ao modelo de chat, filha do span raiz, no mesmo trace):

| Atributo | Conteúdo |
|---|---|
| `langfuse.observation.type` | `generation` |
| `session.id` | o mesmo do raiz |
| `langfuse.observation.model.name` | o ID do modelo, quando o SDK o reconhece (o modelo do Gemini; os dublês ficam sem) |
| `langfuse.observation.input` | as mensagens do prompt, em JSON |
| `langfuse.observation.output` | a resposta do modelo, em JSON |
| `langfuse.observation.usage_details` | tokens de entrada, de saída e de raciocínio, quando o Gemini os informa |
| status | `ERROR` com a descrição igual ao tipo do erro, quando a chamada falha |

O escopo de instrumentação de todo span leva `public_key` (decisão 11). A latência de cada geração é a diferença entre o início e o fim do span.

## 7. Testing Strategy

As funções abaixo são o plano antes do TDD (Regra 21). O teste vermelho vem antes e falha pelo motivo certo. Os testes de zona vermelha provam o comportamento de segurança. Sem rede e sem chave real: o envio é capturado em memória pelo `span_exporter` substituto, e o "que é enviado" é a codificação OTLP dos spans capturados (o mesmo corpo que o exportador HTTP mandaria).

| Test File | Test Type | Target | Coverage Goal |
|---|---|---|---|
| `tests/unit/test_config.py` | Unit | as três variáveis, o par e `tracing_enabled` | todos os ramos do validador |
| `tests/unit/tracing/conftest.py` | Apoio | chaves sentinela por item, exportador em memória, exportador que falha, exportador travado, agente de teste rastreado, codificação OTLP | — |
| `tests/unit/tracing/test_masking.py` | Unit | gancho de máscara | todo tipo de atributo e a falha fechada |
| `tests/unit/tracing/test_tracer.py` | Unit | `build_tracer`, `session_hash`, span raiz, handler, filtro de logs e `shutdown` | caminhos de erro de cada etapa |
| `tests/unit/tracing/test_chat_tracing.py` | Integração no processo | o `chat` com o rastreador ligado | turno, sessão, máscara, chaves, isolamento, saída e embeddings |
| `tests/unit/tracing/test_tracing_subprocess.py` | Subprocesso | import tardio, linha do `check`, LangSmith e saída sem rede | o que só aparece num processo novo |
| `tests/unit/test_cli_check.py` | Subprocesso | linhas do `check` e regra do par | os quatro casos da tabela da §5 |
| `tests/unit/test_providers.py` | Unit | `build_chat_model` | callbacks e LangSmith |
| `tests/unit/agent/test_turn.py` | Unit | `AgentReply` | os números do turno iguais aos da linha de log |
| `tests/unit/test_repository.py` | Unit | `.env.example`, dependências e isolamento | linhas do bloco do Langfuse |

**`tests/unit/test_config.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_langfuse_keys_are_secrets_and_registered` | as duas chaves | `SecretStr`; `repr` sem o valor; `mask_sensitive` troca cada uma por `***` depois de `load_settings` |
| `test_blank_langfuse_keys_are_missing` | `LANGFUSE_PUBLIC_KEY=` e `LANGFUSE_SECRET_KEY=` | as duas `None`; `tracing_enabled` falso; sem erro |
| `test_single_langfuse_key_fails_in_both_modes` | só uma chave, em `fake` e em `gemini` | `ConfigError` com `LANGFUSE_KEYS_PAIR_MESSAGE`; a mensagem não traz o valor |
| `test_missing_gemini_key_message_wins` | `gemini` sem a chave do Gemini e com uma chave do Langfuse | a mensagem da chave do Gemini |
| `test_tracing_enabled_matrix` | modo × chaves | só `gemini` com as duas dá verdadeiro |
| `test_langfuse_base_url_default_and_blank` | sem a variável e em branco | `https://cloud.langfuse.com` |

**`tests/unit/tracing/test_masking.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_masks_plain_and_json_attributes` | atributo de texto e atributo com JSON contendo `(67) 99789-0123` e `lucas.mendes@jmail.com` | patch com `(67) *****-0123` e `l***@jmail.com`; JSON ainda válido |
| `test_masks_registered_secrets_and_sequences` | segredo registrado num texto e numa sequência de textos | `***`; números e booleanos intocados |
| `test_unchanged_spans_have_no_patch` | span sem dado sensível | sem patch para ele |
| `test_mask_error_raises_fixed_error_and_logs_type` | função de máscara que levanta `RuntimeError("leak <sentinela>")` | erro de texto fixo; log `Trace batch dropped: masking failed (RuntimeError)`; o texto original fora do log |

**`tests/unit/tracing/test_tracer.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_build_tracer_off_returns_noop_without_sdk` | desligado | `NoopTracer`; `callbacks` vazio; `turn` e `shutdown` sem efeito; num subprocesso, `langfuse` fora de `sys.modules` |
| `test_session_hash_is_sha256_prefix` | oráculo `hashlib` no teste | igual aos 16 primeiros caracteres; só hexadecimais |
| `test_body_exception_is_not_recorded_on_turn_span` | `ValueError` e `KeyboardInterrupt` no corpo do `turn` | a exceção chega ao chamador; o span raiz exportado sem eventos e sem descrição de status com o texto |
| `test_generation_error_status_is_error_type` | dublê que levanta erro com a chave secreta sentinela no texto | a geração tem nível de erro e descrição igual ao nome do tipo; a sentinela fora do payload |
| `test_tracer_steps_never_raise` | o cliente do SDK quebrado em cada etapa (abrir, gravar, fechar) | nenhuma exceção sai; log `Tracing step failed (<Tipo>)` |
| `test_third_party_log_records_become_fixed_warning` | registro de erro com exceção e corpo de resposta nos loggers `opentelemetry.sdk...` e `langfuse` | uma linha `Langfuse export problem (<Tipo>)` no log; sem corpo, chave, mensagem ou pilha originais |
| `test_shutdown_waits_at_most_five_seconds` | exportador travado | `shutdown` volta em até 5 s mais a folga do relógio; idempotente; o `atexit` do SDK não fica registrado |

**`tests/unit/tracing/test_chat_tracing.py`** (itens `CLI-TRACE-*`, `CLI-SESSION-01`, `CLI-MASK-*`, `CLI-KEYS-01`, `CLI-ISOLATION-*`, `CLI-EXIT-02`, `CLI-SWITCH-03`, `CLI-EMBEDDINGS-*` do contrato):

| Test Function | Description | Assertions |
|---|---|---|
| `test_turn_has_root_and_one_generation_per_call` | turno sem e com regeneração | 1 raiz; gerações = chamadas ao modelo = requisições dos dublês; todas filhas do raiz no mesmo trace |
| `test_turn_metadata_matches_log_line` | o mesmo turno | os seis metadados iguais aos campos da linha `Turn ...` do arquivo de log |
| `test_unavailable_turn_is_traced` | roteador que sempre falha | status `unavailable`; saída = mensagem de instabilidade; gerações de erro só com o tipo |
| `test_session_hash_on_every_span_and_id_absent` | dois turnos | `session.id` igual ao oráculo em todos os spans; o ID original fora do payload |
| `test_phone_and_email_masked_in_payload` | mensagem e rascunho com os dois dados | marcadores `99789` e `lucas.mendes` fora do payload; as formas mascaradas presentes |
| `test_mask_failure_drops_batch_and_reply_is_delivered` | falha simulada da máscara | nada exportado; aviso com `RuntimeError`; resposta exibida |
| `test_sentinel_keys_absent_except_public_in_scope` | as três chaves sentinela | a do Gemini e a secreta fora do payload; a pública só no atributo `public_key` do escopo; nenhuma das três no terminal ou no log (Suposição 3) |
| `test_failing_and_hanging_export_do_not_change_reply` | exportador que falha e exportador travado | resposta igual à do rastreamento desligado; resposta exibida antes do fim do envio travado; aviso só com o tipo (marcador `timing` no travado) |
| `test_pending_trace_is_flushed_on_exit` | um turno e o fim da entrada | o span raiz no exportador assim que o comando volta; despedida como última linha; código 0 |
| `test_tracing_off_creates_no_trace` | sem as chaves | nada exportado |
| `test_embeddings_and_index_build_are_not_traced` | partida real sobre os provedores `fake` e turno de política | nada exportado só com `/sair`; no turno, só raiz e gerações |

**`tests/unit/tracing/test_tracing_subprocess.py`** (itens `CLI-SWITCH-02`, `CLI-SWITCH-05`, `CLI-SWITCH-07`, `CLI-LANGSMITH-01` e `CLI-EXIT-01`):

| Test Function | Description | Assertions |
|---|---|---|
| `test_chat_off_does_not_import_langfuse` | sem as chaves, e com as duas no modo `fake` | `langfuse` fora de `sys.modules` no fim; código 0 |
| `test_check_on_has_no_langfuse_connection` | `gemini` com as chaves sentinela, conexões registradas | a linha `ligado`; nenhum host do Langfuse; `langfuse` fora de `sys.modules`; nenhuma chave na saída |
| `test_langsmith_env_vars_do_not_reach_langsmith` | `LANGSMITH_TRACING=true` e `LANGCHAIN_TRACING_V2=true` | nenhuma tentativa de conexão; controle negativo com um modelo construído fora da aplicação registra `api.smith.langchain.com` |
| `test_exit_without_network_within_ten_seconds` | rastreamento ligado e sem rede (marcador `timing`) | código 0; fim do processo em até 10 s depois do `/sair` |

**`tests/unit/test_cli_check.py`, `tests/unit/test_providers.py`, `tests/unit/agent/test_turn.py`, `tests/unit/test_repository.py`:**

| Test Function | Description | Assertions |
|---|---|---|
| `test_check_tracing_line_off_and_fake_with_keys` | sem chaves; chaves em `fake`; chaves em branco | `desligado` logo depois da linha da chave do Gemini; código 0 |
| `test_single_langfuse_key_exits_1` | `check` e `chat` | código 1; a mensagem do par; nenhuma linha de verificação; nenhum arquivo de sessão |
| `test_build_chat_model_passes_callbacks_and_disables_langsmith` | os dois modos | o modelo tem os callbacks; o rastreamento do LangSmith desligado depois da chamada |
| `test_reply_carries_turn_numbers` | turnos `answered` e `unavailable` | `guard`, `model_calls` e `duration_ms` iguais aos da linha de log |
| `test_env_example_has_langfuse_block` | `.env.example` | as duas chaves sem valor; `LANGFUSE_BASE_URL` comentada com o padrão |
| `test_langfuse_variables_are_removed_from_tests` | variáveis `LANGFUSE_*` no shell | ausentes no teste e no ambiente do subprocesso |
