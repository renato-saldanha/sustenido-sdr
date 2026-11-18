# Spec: F11. Histórico e Estado de Sessão

**Complexity:** medium

## 1. Technical Overview

**What:** a camada de sessão do agente, toda em disco dentro do diretório do histórico (`HISTORY_DIR`, padrão `.history/`): a emissão e a validação do ID de sessão (10 caracteres base32 aleatórios, aceito só se emitido pelo servidor); o armazenamento das mensagens de cada sessão em `sessions/<id>.json`, com a janela de contexto das últimas 12 mensagens e o teto de 200 no arquivo; o estado da sessão em arquivo separado (`sessions/<id>.state.json`), com o cliente verificado guardado só pelo `customer_id`; o contador de tentativas erradas por pedido em `order_attempts.json`, compartilhado por todas as sessões; a escrita atômica (temporário e renomeação); a trava por sessão, que serializa turnos simultâneos com espera limitada; a recuperação de arquivo corrompido (`.broken-<timestamp>`); e uma classe de histórico compatível com o `BaseChatMessageHistory` do LangChain.

**Why:** o agente precisa responder com contexto ("e parcela em quantas vezes?" depois de falar do GD20), retomar a conversa depois de reiniciar a API e guardar o estado da verificação de pedido de forma que nenhum dado sensível vá ao disco e que nenhuma falha deixe o cliente "verificado" só em memória. A classe de arquivo padrão do LangChain não faz escrita atômica nem comporta o teto de mensagens (PRD §6 F11), e o ID emitido pelo servidor é o que impede alguém de herdar a sessão de outra pessoa com um ID inventado.

**Zona vermelha.** O F11 toca três zonas de `.claude/rules/zonas-vermelhas.md`: o estado de sessão e o contador por pedido usados pela verificação de pedido (Regra 9); o histórico em disco com dados pessoais (Regras 10, 11 e 14); e a emissão e a validação do ID de sessão (Regra 15). Toda mudança nessas partes segue o rito da zona vermelha: avisar antes, menor mudança possível, teste que prova o comportamento de segurança, entrega marcada "zona vermelha" com o que foi provado e revisão humana; quem implementa não aprova a própria mudança.

**Scope:**

**Included:**
- Pacote `src/sustenido_sdr/session/` com IDs, camada de arquivos JSON, modelos persistidos, armazenamento de sessões, histórico compatível com o LangChain, contador por pedido e travas por sessão.
- Emissão de ID (10 caracteres, alfabeto da §3) e validação em duas etapas: formato do PRD (`^[A-Za-z0-9_-]{6,64}$`) e "emitido pelo servidor", sem criar arquivo nem pasta ao recusar.
- Mensagens por sessão com papel, texto, data-hora do relógio da aplicação e, nas respostas da Morgana, as intenções e as fontes do turno; janela de 12 mensagens; teto de 200 no arquivo; últimas N mensagens para retomada.
- Estado da sessão: cliente verificado (só `customer_id`) e hora da verificação, tentativas erradas da sessão, bloqueio da sessão, `pending_order_id` e hora, até 3 últimos produtos citados e o indicador de apresentação feita.
- Contador de tentativas erradas por pedido, com data-hora da última, compartilhado entre sessões e persistente.
- Escrita atômica com fsync e renomeação; trava interna curta de E/S por arquivo; trava longa por sessão (turno), síncrona e assíncrona, com o indicador de ocupado ao esgotar a espera.
- Máscara do telefone no texto do cliente na gravação (defesa em profundidade da Regra 10), com a função `mask_phone` do F01.
- Recuperação de arquivo ilegível (quarentena `.broken-<timestamp>`) e falha de gravação sem estado só em memória.
- Montagem dos armazenamentos a partir da configuração do F01 (`history_dir`) e do relógio.
- Documentação: decisões, suposições e limitações no `README.md`, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`.

**Excluded (owned by other features):**
- Endpoints `POST /sessions`, `POST /chat`, `GET /sessions/{id}/messages`, o mapeamento dos erros para HTTP 404, 422 e 429 e os textos em português exibidos ao cliente (F12).
- Regras da verificação de pedido: conferência do telefone, bloqueio após 3 tentativas, bloqueio de 30 minutos por pedido, expiração da verificação (30 minutos) e do `pending_order_id` (10 minutos). O F11 guarda os contadores e as datas-horas sem interpretá-los (F07).
- Extração e máscara do telefone antes do modelo (F04); o F11 reaplica a máscara só como defesa na gravação.
- Montagem do turno, decisão do que gravar, entrega da resposta quando a gravação falha e uso das 6 mensagens mais recentes pelo roteador (F05, F04).
- Comandos `/novo` e `--session` da CLI (F13).
- Expiração e anonimização do histórico em disco (PRD §7).
- Trava entre processos: o piloto roda a API em um único processo (ver §3).

**Input contracts (Consumes):**
- F01: configuração (`Settings.history_dir`), relógio da aplicação (`Clock`, `FixedClock` nos testes) e `mask_phone` do logger.

**Output contracts (Provides):**
- Para F05: janela das últimas 12 mensagens (também pela interface do LangChain), estado da sessão (cliente verificado, hora da verificação, tentativas, bloqueio, pedido em consulta, últimos produtos citados, apresentação feita), gravação do turno e do estado, e a trava por sessão.
- Para F07: leitura e gravação do estado da sessão e do contador de tentativas erradas por pedido, com o indicador de contador ilegível.
- Para F12: criação de sessão com ID emitido pelo servidor, validação de ID (malformado ou não encontrado), leitura das últimas mensagens para retomada e o indicador de sessão ocupada.

### PRD Traceability

| PRD block (F11) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §4 (montagem a partir da configuração) |
| Provides | §1 Output contracts, §5 Interfaces |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model |
| Experience | §5 (janela de contexto e retomada após reinício) |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/session/`, consumido por F05, F07 e F12. Depende só do F01 (camada "Sessão" de `.claude/rules/arquitetura.md`).

- `src/sustenido_sdr/session/__init__.py`, `errors.py`, `ids.py`, `files.py`, `models.py`, `store.py`, `chat_history.py`, `attempts.py`, `locks.py`
- `tests/unit/session/` (novos) e `tests/unit/test_repository.py` (modificado)

```mermaid
graph TD
    CFG["config.Settings (history_dir)"] --> STO["session.store.SessionStore"]
    CFG --> ATT["session.attempts.OrderAttemptStore"]
    CLK["clock.Clock"] --> STO
    CLK --> ATT
    STO --> IDS["session.ids (emissão e validação)"]
    STO --> FIL["session.files (escrita atômica e quarentena)"]
    ATT --> FIL
    STO --> MSK["logging.mask_phone (F01)"]
    CHT["session.chat_history.SessionChatHistory"] --> STO
    LCK["session.locks.SessionLocks"]
    FIL --> DISK[".history/sessions/*.json e .history/order_attempts.json"]
    F05["F05 (pipeline)"] -.-> CHT
    F05 -.-> STO
    F05 -.-> LCK
    F07["F07 (pedido)"] -.-> STO
    F07 -.-> ATT
    F12["F12 (API)"] -.-> STO
    F12 -.-> LCK
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Alfabeto do ID | base32 de Crockford em minúsculas (`0123456789abcdefghjkmnpqrstvwxyz`), 10 caracteres (50 bits), sorteados com `secrets` | base32 da RFC 4648 (`A-Z2-7`); `uuid4` | O exemplo do PRD (`k3f9a2x7qm`) tem `9`, fora da RFC 4648, e cabe no alfabeto de Crockford; minúsculas sem `i`, `l`, `o` e `u` evitam confusão ao digitar `--session`. Preço: o alfabeto precisa ser documentado, porque não é o base32 "padrão" |
| "Emitido pelo servidor" | o ID passa no formato do PRD, tem o tamanho e o alfabeto de emissão (comparação exata, sensível a maiúsculas) e o arquivo `sessions/<id>.json` existe | arquivo-índice com os IDs emitidos; ID assinado com HMAC | Sobrevive ao reinício sem estado extra. A checagem de alfabeto antes do disco impede que `K3F9A2X7QM` encontre `k3f9a2x7qm.json` no Windows, que não diferencia maiúsculas no sistema de arquivos. Preço: apagar o arquivo de mensagens "desemite" a sessão |
| Classe de histórico | `SessionChatHistory`, subclasse de `BaseChatMessageHistory` (`langchain_core`), sobre o `SessionStore`; `messages` devolve a janela de 12 | `FileChatMessageHistory` do LangChain | Exigência do PRD (a classe padrão não faz escrita atômica nem tem teto). `messages` devolver a janela, e não as 200 guardadas, é desvio consciente da semântica usual do LangChain: o pipeline só usa a janela, e a lista longa sai por `recent_messages` |
| Escrita atômica | JSON em UTF-8 (`ensure_ascii=False`) num temporário na mesma pasta (`<final>.tmp-<8 hex>`), `flush` e `fsync`, depois `os.replace`; até 3 tentativas da renomeação com 50 ms de espera quando ela falha por `PermissionError` | gravar no lugar; biblioteca `filelock` | Um arquivo parcial nunca ocupa o nome definitivo. A nova tentativa cobre a violação de compartilhamento do Windows (antivírus ou indexador com o arquivo aberto). Sem dependência nova |
| Trava de E/S | trava interna curta por arquivo (por sessão e uma para `order_attempts.json`), segurada só durante a leitura ou a gravação | só a trava de turno | No Windows, `os.replace` falha se outro leitor do mesmo processo estiver com o arquivo aberto; a trava curta resolve sem obrigar uma leitura de retomada a esperar um turno inteiro. O read-modify-write do contador fica protegido entre sessões |
| Trava de turno | `SessionLocks`, um `threading.Lock` por sessão, com `hold` (síncrona) e `ahold` (assíncrona, que espera a trava em `asyncio.to_thread` sem bloquear o laço de eventos); estourada a espera, `SessionBusyError` | só `asyncio.Lock`; trava em arquivo entre processos | Serve ao código síncrono e ao assíncrono com a mesma trava. Preço: vale dentro de um processo, então a API roda com um único worker (limitação documentada; trava em arquivo é o próximo passo). A trava não é reentrante |
| Cache | nenhum: toda leitura vai ao disco | estado em memória com gravação em segundo plano | Uma gravação que falha não deixa o cliente "verificado" em memória, e o reinício não perde nada. Preço: 2 a 3 arquivos pequenos por turno (no máximo 200 mensagens) |
| Máscara na gravação | o texto do cliente passa por `mask_phone` (F01) antes de ir ao disco; o texto da Morgana não | confiar só na máscara do F04 | Defesa em profundidade da Regra 10, e o critério do F11 fica testável sem o F04. A resposta não é mascarada para não estragar o WhatsApp da loja (`(67) 3321-4500`); o telefone de cliente na resposta é barrado pelo F09 (Regra 11). Preço: um cliente que digitar o telefone da loja o terá mascarado no próprio histórico |
| Contador por pedido ilegível | quarentena do arquivo, a leitura daquele momento devolve `unreadable=True` (o F07 nega o nível 2) e o contador recomeça zerado | manter o arquivo ilegível e negar o nível 2 de todos os pedidos até correção manual | Falha fechada no turno em que o problema aparece (Regra 9), sem travar a loja inteira. Preço: os bloqueios em andamento se perdem depois da quarentena, e a chamada seguinte já devolve `unreadable=False` (ver "Contrato com o consumidor" em §5). **Decisão do dono (revisão da PR #18): aceitar e documentar, sem mudar o comportamento.** |
| Regras de verificação | o F11 guarda contadores e datas-horas; o bloqueio (3 tentativas), a janela de 30 minutos e a validade de 10 minutos ficam no F07 | o F11 oferecer leituras que já aplicam a expiração | Um único dono para cada regra da zona vermelha (PRD §6 F07). O F07 lê o relógio e decide |
| Erros | exceções com `code` estável e mensagem em inglês (`InvalidSessionIdError`, `SessionNotFoundError`, `SessionBusyError`, `InvalidMessageError`, `HistoryWriteError`); nenhuma mensagem repete o ID recebido | mensagens em português prontas para o cliente | Os textos ao cliente são do F12. O ID recebido pode carregar qualquer coisa (até os dígitos de um telefone), por isso nunca vai para a mensagem do erro |

### Convenções fixadas para o F11

Constantes nomeadas no topo dos módulos (`.claude/rules/limites-criticos.md`):

| Constante | Valor | Origem |
|---|---|---|
| `SESSION_ID_LENGTH` | `10` | PRD §6 F11 |
| `SESSION_ID_ALPHABET` | `0123456789abcdefghjkmnpqrstvwxyz` | §3 (suposição) |
| `SESSION_ID_PATTERN` | `^[A-Za-z0-9_-]{6,64}$` | PRD §6 F11 |
| `CONTEXT_WINDOW_MESSAGES` | `12` | PRD §6 F11 |
| `HISTORY_MAX_MESSAGES` | `200` | PRD §6 F11 |
| `RECENT_PRODUCTS_MAX` | `3` | PRD §6 F11 |
| `SESSION_LOCK_TIMEOUT_SECONDS` | `45` (padrão; quem chama passa o que resta do prazo total) | limites-criticos (prazo total por mensagem) |
| `REPLACE_RETRY_ATTEMPTS` / `REPLACE_RETRY_DELAY_SECONDS` | `3` / `0.05` | §3 (suposição) |
| `SESSION_ID_CREATION_ATTEMPTS` | `5` (novo sorteio se o ID já existir) | §3 (suposição) |
| `FILE_FORMAT_VERSION` | `1` | §6 |
| Sufixo de quarentena | `.broken-<AAAAMMDDTHHMMSS>` do relógio da aplicação; `-1`, `-2`... se o nome já existir | PRD §6 F11 (formato do carimbo é suposição) |
| Sufixo do temporário | `.tmp-<8 hex>` | §3 |

Nenhuma variável de ambiente nova: o F11 usa o `HISTORY_DIR` do F01. `.history/` já está no `.gitignore`.

### Suposições e decisões (aceite automático do modo batch)

Cada item é uma decisão que o PRD não respondeu, com a linha da política de aceite automático que a produziu, para o dono revisar e corrigir:

- **Escopo completo.** O F11 não tem blocos Core e Full no PRD; a spec cobre a funcionalidade inteira. (política: Scope)
- **Alfabeto do ID:** base32 de Crockford em minúsculas, como na §3. O PRD diz "base32" sem dizer qual, e o próprio exemplo dele não cabe na RFC 4648. (política: Partial PRD specifications)
- **"Emitido pelo servidor"** é verificado pelo tamanho e pelo alfabeto de emissão, mais a existência de `sessions/<id>.json`; um ID bem formado fora desse tamanho ou alfabeto (por exemplo, `aaaaaa` ou um ID emitido escrito em maiúsculas) é "não encontrado", nunca "malformado", para o F12 responder 404 como o PRD pede. (política: Technical decisions with a clear recommendation)
- **Papéis das mensagens:** `customer` e `assistant` (identificadores em inglês, PRD §6 F01). (política: Partial PRD specifications)
- **Metadados do turno:** a mensagem da Morgana guarda, opcionalmente, as listas `intents` e `sources`, para o F05 cumprir "registrar a resposta e a intenção de cada turno"; o F11 não valida essas listas contra as listas fechadas, que são do F04 e do F05. (política: Description too vague)
- **Turno atômico:** a mensagem do cliente e a da Morgana são gravadas numa única escrita (as duas ou nenhuma). (política: Technical decisions with a clear recommendation)
- **Espera da trava:** quem chama passa o tempo que resta do prazo total de 45 s; o padrão é 45 s. O indicador de ocupado é a exceção `SessionBusyError` (código `SESSION_BUSY`), que o F12 traduz para HTTP 429. (política: Partial PRD specifications)
- **Processo único:** as travas valem dentro do processo; vários workers da API não são suportados no piloto. (política: Technical decisions with a clear recommendation)
- **Máscara reaplicada pelo F11** no texto do cliente, não no da Morgana (§3). (política: Technical decisions with a clear recommendation)
- **Corrupção de cada arquivo:** mensagens ilegíveis entram em quarentena, a sessão recomeça com a janela vazia, e o estado perde o cliente verificado e o pedido em consulta, mantendo os contadores e o bloqueio da sessão (se o estado estiver legível). Estado ilegível entra em quarentena e vira o estado padrão (não verificado), e as mensagens ficam como estão. Arquivo com campo desconhecido, versão diferente de 1, data-hora sem fuso ou `session_id` diferente do nome do arquivo conta como ilegível. (política: Partial PRD specifications)
- **Contador por pedido ilegível:** quarentena, `unreadable=True` naquela leitura e recomeço zerado (§3). Decisão do dono na revisão da PR #18: aceitar e documentar (README, "Limitações"). (política: Partial PRD specifications)
- **Falha ao recriar o arquivo depois da quarentena:** se a gravação do arquivo novo falhar, a sessão fica sem o arquivo de mensagens e passa a ser "não encontrada" (o cliente começa outra); falha fechada, registrada em log. (política: Technical decisions with a clear recommendation)
- **Expiração e bloqueio interpretados pelo F07,** não pelo F11 (§3). (política: Technical decisions with a clear recommendation)
- **Produtos citados:** a operação de registrar um produto citado mantém os 3 mais recentes, sem repetir (o repetido vai para o fim). (política: Partial PRD specifications)
- **Últimas N mensagens:** `limit` de 1 a 200 (o teto do arquivo); o máximo de 50 do `GET /sessions/{id}/messages` é validado no F12. (política: Partial PRD specifications)
- **`clear()` da interface do LangChain** esvazia as mensagens, mantém o estado e a sessão emitida. (política: Technical decisions with a clear recommendation)
- **Carimbo da quarentena** vem do relógio da aplicação (com `REFERENCE_DATE` fixa, duas quarentenas no mesmo segundo ganham `-1`, `-2`...). (política: Partial PRD specifications)
- **Sem verificação de partida** para o diretório do histórico: o PRD trata a falha de escrita em execução (a resposta é entregue), e criar uma verificação nova seria iniciativa não pedida (Regra 20). (política: Technical decisions with a clear recommendation)
- **Sem dependência nova:** `langchain-core` já está no `pyproject.toml`; nenhuma variável de ambiente nova. (política: Multiple conflicting patterns / padrões do código existente)
- **Testes** em `tests/unit/session/`, espelhando o pacote, com diretório temporário (o `isolated_env` do `tests/conftest.py`) e sem arquivo de fixture novo: os conteúdos corrompidos e os arquivos com 199 mensagens são escritos pelo teste no formato documentado da §6. (política: padrões do código existente)
- **Superfícies do contrato:** `Service` (consumidores F05, F07 e F12, declarados no PRD §8) e `Repository` (extensão já usada no contrato do F01, para o que o git ignora). Não há HTTP nem CLI no F11. (política: Contract surface set ambiguous)
- **Quality gate** detectado e incluído sem pergunta: `make check`. (política: Quality gates clarification, detected gates)

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/session/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/session/__init__.py` | New | Interface pública do pacote | Reexporta `SessionStore`, `SessionChatHistory`, `SessionLocks`, `OrderAttemptStore`, os modelos e os erros; `build_session_store(settings, clock)` e `build_order_attempt_store(settings, clock)` |
| `src/sustenido_sdr/session/errors.py` | New | Erros tipados | `SessionError` (base, com `code`); `InvalidSessionIdError` (`INVALID_SESSION_ID`), `SessionNotFoundError` (`SESSION_NOT_FOUND`), `SessionBusyError` (`SESSION_BUSY`), `InvalidMessageError` (`INVALID_MESSAGE`), `HistoryWriteError` (`HISTORY_WRITE_FAILED`); mensagens em inglês, fixas, sem o ID recebido nem o texto da mensagem |
| `src/sustenido_sdr/session/ids.py` | New | IDs de sessão | `new_session_id()` com `secrets`; `is_well_formed(value)` pelo padrão do PRD; `has_issued_shape(value)` (tamanho e alfabeto, sensível a maiúsculas); nenhum acesso a disco |
| `src/sustenido_sdr/session/files.py` | New | Camada de arquivos JSON | Protocolo `JsonFileWriter` e `AtomicJsonWriter` (temporário, fsync, `os.replace` com novas tentativas); `read_json(path)` que distingue ausente, legível e ilegível; `quarantine(path, clock)` com o sufixo `.broken-<timestamp>`; travas curtas de E/S por arquivo |
| `src/sustenido_sdr/session/models.py` | New | Modelos persistidos | `MessageRole`, `StoredMessage`, `SessionState` (imutável, `extra="forbid"`, invariantes da §6, `with_recent_product`), `OrderAttempts`; serialização dos arquivos da §6 |
| `src/sustenido_sdr/session/store.py` | New | Armazenamento de sessões | `SessionStore`: criação, validação, janela de contexto, últimas N mensagens, gravação do turno com teto de 200 e máscara do telefone do cliente, estado, recuperação de corrupção e falha de gravação |
| `src/sustenido_sdr/session/chat_history.py` | New | Compatibilidade com o LangChain | `SessionChatHistory(BaseChatMessageHistory)`: `messages` (janela de 12), `add_messages` (humano → `customer`, IA → `assistant`), `clear` |
| `src/sustenido_sdr/session/attempts.py` | New | Contador por pedido | `OrderAttemptStore`: `get`, `record_wrong`, `reset`; read-modify-write sob a trava do arquivo; indicador de ilegível |
| `src/sustenido_sdr/session/locks.py` | New | Trava de turno | `SessionLocks`: `hold(session_id, timeout)` e `ahold(session_id, timeout)`; `SessionBusyError` ao esgotar a espera; registro que descarta a entrada de uma sessão sem dono nem espera |

**Testes e repositório:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/session/__init__.py`, `tests/unit/session/conftest.py` | New | Fixtures | Diretório do histórico temporário, `FixedClock` em 31/10/2026 10:00, armazenamentos, escritor que falha, gravação direta de arquivos no formato da §6, varredura de dígitos em todos os arquivos do histórico |
| `tests/unit/session/test_*.py` | New | Testes do F11 | Ver §7 |
| `tests/unit/test_repository.py` | Modified | Git | Confere que os arquivos de `.history/` são ignorados |
| `README.md`, `DEVLOG.md`, `CHECKLIST.md` | Modified | Documentação | Decisões (histórico em disco, alfabeto do ID, processo único), suposições e limitações (histórico sem expiração com respostas do nível 2, ID como chave de acesso), etapa e item concluído |

## 5. API Contracts

O F11 não expõe HTTP nem comando de linha. Os contratos são as interfaces Python consumidas por F05, F07 e F12.

### Interfaces Python

| Interface | Contrato |
|---|---|
| `build_session_store(settings, clock, writer=None)` | `SessionStore` sobre `settings.history_dir`; nenhuma escrita na construção |
| `build_order_attempt_store(settings, clock, writer=None)` | `OrderAttemptStore` sobre `settings.history_dir`; nenhuma escrita na construção |
| `SessionStore(history_dir, clock, writer=None)` | `writer` é o escritor de arquivos substituível (padrão `AtomicJsonWriter`), injetado pelo construtor |
| `SessionStore.create_session() -> str` | Sorteia um ID novo, grava o estado padrão e o arquivo de mensagens vazio (nesta ordem; a sessão só existe depois do segundo) e devolve o ID. Falha de gravação: `HistoryWriteError`, nenhum ID devolvido |
| `SessionStore.require_session(session_id) -> str` | Formato do PRD, senão `InvalidSessionIdError`; tamanho e alfabeto de emissão e arquivo existente, senão `SessionNotFoundError`. Somente leitura: não cria arquivo nem pasta. Toda outra operação chama esta primeiro |
| `SessionStore.context(session_id) -> list[StoredMessage]` | As até 12 mensagens mais recentes, da mais antiga para a mais nova |
| `SessionStore.recent_messages(session_id, limit) -> list[StoredMessage]` | As `limit` mais recentes; `limit` fora de 1 a 200 levanta `ValueError` |
| `SessionStore.append_turn(session_id, customer_text, assistant_text, *, intents=(), sources=())` | Grava as duas mensagens numa única escrita, com a data-hora do relógio; mascara o telefone do texto do cliente; mantém as 200 mais recentes. Texto vazio em qualquer das duas mensagens: `InvalidMessageError`, nada é gravado. Falha de gravação: `HistoryWriteError`, arquivo anterior intacto |
| `SessionStore.append_messages(session_id, entries)` | Mesma regra, para pares (papel, texto) vindos da interface do LangChain |
| `SessionStore.clear_messages(session_id)` | Esvazia as mensagens; estado e sessão emitida ficam |
| `SessionStore.load_state(session_id) -> SessionState` | Estado gravado; ilegível vira quarentena e estado padrão (não verificado) |
| `SessionStore.save_state(session_id, state) -> SessionState` | Grava o estado inteiro (substitui) e devolve o que foi gravado. Falha: `HistoryWriteError`, e a próxima leitura devolve o estado anterior. Quem lê, altera e grava o estado segura a trava de turno da sessão |
| `SessionStore.chat_history(session_id) -> SessionChatHistory` | Interface do LangChain ligada à sessão |
| `SessionChatHistory.messages` | Janela de 12 como `HumanMessage` (cliente) e `AIMessage` (Morgana) |
| `SessionChatHistory.add_messages(messages)` | Aceita só `HumanMessage` e `AIMessage` com conteúdo em texto; outro tipo levanta `ValueError` sem gravar nada |
| `OrderAttemptStore.get(order_id) -> OrderAttempts` | Tentativas erradas e data-hora da última; `unreadable=True` se o arquivo estava ilegível |
| `OrderAttemptStore.record_wrong(order_id) -> OrderAttempts` | Soma 1 com a data-hora do relógio, de forma atômica entre sessões, e devolve o valor gravado. Falha: `HistoryWriteError`, valor anterior intacto |
| `OrderAttemptStore.reset(order_id)` | Remove o contador daquele pedido |
| `SessionLocks.hold(session_id, timeout=45)` / `SessionLocks.ahold(session_id, timeout=45)` | Gerenciador de contexto síncrono e assíncrono sobre a mesma trava; esgotada a espera, `SessionBusyError`. Uma instância por processo, criada por quem serve a API |

### Error Handling

| Situação | Comportamento do F11 | Uso esperado (outra funcionalidade) |
|---|---|---|
| ID fora de `^[A-Za-z0-9_-]{6,64}$` | `InvalidSessionIdError` (`INVALID_SESSION_ID`); nenhum arquivo ou pasta criados; a mensagem não repete o ID | F12: HTTP 422 em português |
| ID bem formado não emitido (tamanho ou alfabeto de emissão diferente, ou sem arquivo) | `SessionNotFoundError` (`SESSION_NOT_FOUND`); nenhum arquivo criado | F12: HTTP 404 `Não encontrei essa conversa. Comece uma nova.` |
| Arquivo de mensagens ilegível (JSON inválido, fora de UTF-8 ou fora do esquema) | Renomeado para `<id>.json.broken-<timestamp>`; novo arquivo vazio; estado sem cliente verificado e sem pedido em consulta; WARNING no log sem o conteúdo | F05 segue sem contexto |
| Arquivo de estado ilegível | Renomeado para `<id>.state.json.broken-<timestamp>`; estado padrão gravado e devolvido; WARNING no log | F07 trata como não verificado |
| `order_attempts.json` ilegível | Renomeado para `order_attempts.json.broken-<timestamp>`; a leitura devolve `unreadable=True`; WARNING no log | F07 nega o nível 2 naquele turno |
| Disco cheio, sem permissão ou renomeação que falha | `HistoryWriteError` (`HISTORY_WRITE_FAILED`); arquivo anterior intacto; temporário removido; ERROR no log com o tipo do erro e o nome do arquivo, sem o conteúdo | F05 entrega a resposta e não persiste o turno; F07 não considera verificado |
| Texto de mensagem vazio (`append_turn`, `append_messages`) | `InvalidMessageError` (`INVALID_MESSAGE`), com mensagem fixa e sem causa nem contexto (o erro de validação poderia guardar o texto); nada é gravado | F05 trata como falha de persistência do turno: entrega a resposta e não persiste |
| Espera pela trava além do prazo | `SessionBusyError` (`SESSION_BUSY`) | F12: HTTP 429 `Estou terminando sua mensagem anterior, aguarda um instante.` |

### Contrato com o consumidor (F07)

Duas situações de leitura ilegível foram aceitas pelo dono na revisão da PR #18 (Regra 9) e valem como contrato:

- **Contador por pedido (`OrderAttemptStore`):** o indicador `unreadable=True` aparece só na chamada que faz a quarentena. A chamada seguinte devolve 0 tentativas e `unreadable=False`, e os bloqueios de 30 minutos de todos os pedidos somem junto com o arquivo. **Exigência para o F07:** guardar o `unreadable` da **primeira** leitura do turno e nunca chamar `get` duas vezes no mesmo turno, porque a segunda chamada já não sinaliza nada. O F07 ainda não tem spec: ao gerá-la, o dono deve conferir que ela cumpre isto (pendência no DEVLOG, etapa 1.27).
- **Estado da sessão (`<id>.state.json`):** um arquivo ilegível vira o estado padrão e perde `wrong_phone_attempts` e `verification_blocked`. A verificação some (não verificado), mas o bloqueio da sessão também some.

O log do F11 nunca traz texto de mensagem, conteúdo de arquivo nem o ID recebido numa validação recusada; o logger do F01 mascara telefone e e-mail no resto (Regra 14).

## 6. Data Model

Não há banco de dados. Os dados são arquivos JSON em UTF-8 dentro do diretório do histórico:

```text
<HISTORY_DIR>/                     padrão .history/ (no .gitignore)
├── sessions/
│   ├── <id>.json                  mensagens da sessão
│   ├── <id>.state.json            estado da sessão
│   └── <id>.json.broken-<ts>      quarentena (quando houver)
└── order_attempts.json            contador por pedido, compartilhado
```

Datas-horas em ISO 8601 com deslocamento, do relógio da aplicação (por exemplo, `2026-10-31T10:00:00-04:00`). Arquivo sem fuso numa data-hora, com campo desconhecido ou com `version` diferente de `1` é ilegível.

### Mensagens (`sessions/<id>.json`)

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `version` | `int` | Sim | `1` |
| `session_id` | `str` | Sim | Igual ao nome do arquivo |
| `created_at` | data-hora | Sim | Criação da sessão |
| `messages` | lista | Sim | Da mais antiga para a mais nova; no máximo 200 depois de cada gravação |
| `messages[].role` | `customer` \| `assistant` | Sim | Cliente ou Morgana |
| `messages[].text` | `str` não vazio | Sim | Texto; o do cliente já com o telefone mascarado |
| `messages[].at` | data-hora | Sim | Momento da gravação |
| `messages[].intents` | lista de `str` | Não | Só em `assistant` |
| `messages[].sources` | lista de `str` | Não | Só em `assistant` |

```json
{
  "version": 1,
  "session_id": "k3f9a2x7qm",
  "created_at": "2026-10-31T10:00:00-04:00",
  "messages": [
    {"role": "customer", "text": "cadê o pedido 8? meu telefone é (67) *****-7821", "at": "2026-10-31T10:00:05-04:00"},
    {"role": "assistant", "text": "Obrigada, Ana! Pedido 8: 1 Kala KA-C Concert Mogno, total R$ 349,90.", "at": "2026-10-31T10:00:05-04:00", "intents": ["order"], "sources": ["order"]}
  ]
}
```

### Estado (`sessions/<id>.state.json`)

| Campo | Tipo | Padrão | Regra |
|---|---|---|---|
| `version` | `int` | `1` | — |
| `verified_customer_id` | `int \| null` | `null` | ≥ 1; nunca há campo de telefone (Regra 10) |
| `verified_at` | data-hora `\| null` | `null` | Presente se, e só se, há cliente verificado |
| `wrong_phone_attempts` | `int` | `0` | ≥ 0 (tentativas erradas da sessão) |
| `verification_blocked` | `bool` | `false` | Bloqueio da sessão (decidido pelo F07) |
| `pending_order_id` | `int \| null` | `null` | ≥ 1 |
| `pending_order_at` | data-hora `\| null` | `null` | Presente se, e só se, há pedido em consulta |
| `recent_product_ids` | lista de `int` | `[]` | Até 3, sem repetição, o mais recente por último |
| `introduced` | `bool` | `false` | A Morgana já se apresentou |

```json
{
  "version": 1,
  "verified_customer_id": 2,
  "verified_at": "2026-10-31T10:00:05-04:00",
  "wrong_phone_attempts": 0,
  "verification_blocked": false,
  "pending_order_id": null,
  "pending_order_at": null,
  "recent_product_ids": [95],
  "introduced": true
}
```

### Contador por pedido (`order_attempts.json`)

| Campo | Tipo | Descrição |
|---|---|---|
| `version` | `int` | `1` |
| `orders` | objeto | Chave: número do pedido em texto |
| `orders.<n>.wrong_attempts` | `int` ≥ 1 | Tentativas erradas, de todas as sessões |
| `orders.<n>.last_wrong_at` | data-hora | Momento da última tentativa errada |

```json
{
  "version": 1,
  "orders": {
    "7": {"wrong_attempts": 2, "last_wrong_at": "2026-10-31T10:05:00-04:00"}
  }
}
```

`OrderAttempts` devolvido pelo armazenamento: `order_id`, `wrong_attempts` (0 quando não há registro), `last_wrong_at` (`None` quando não há) e `unreadable`.

## 7. Testing Strategy

**Nota (18-11-2026):** as funções de teste desta seção são o plano escrito antes do TDD, e alguns nomes finais diferem ou viraram mais de um teste. Do plano, não existem com esse nome: `test_create_session_writes_both_files` e `test_unissued_session_operations_create_nothing` (os testes de emissão de ID ficaram em `tests/unit/session/test_ids.py`). Os testes em vigor são os de `tests/unit/session/` (`DEVLOG.md` §1.57).

Os testes vêm antes do código (TDD, Regra 21), rodam sem chave e sem rede, num diretório temporário, com o relógio fixo do F01 (`FixedClock`, 31/10/2026 10:00 em America/Campo_Grande) e sem `sleep` (as esperas de trava são limites curtos, liberados por evento). O esperado é calculado sem o código sob teste: os arquivos são lidos com `json` cru e os arquivos-semente (199 mensagens, conteúdo corrompido) são escritos pelo teste no formato da §6. O telefone sintético é o `(67) 99789-0123` (dado fictício, Regra 29).

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/session/conftest.py` | Fixtures | Diretório, relógio, armazenamentos, escritor que falha, semeadura de arquivos | — |
| `tests/unit/session/test_ids.py` | Unit | `ids` e validação do `store` | 100% |
| `tests/unit/session/test_store_history.py` | Unit | Mensagens do `store` | 95% |
| `tests/unit/session/test_chat_history.py` | Unit | `chat_history` | 95% |
| `tests/unit/session/test_state.py` | Unit | `models.SessionState` e estado do `store` | 95% |
| `tests/unit/session/test_files.py` | Unit | `files` | 95% |
| `tests/unit/session/test_recovery.py` | Unit | Quarentena e recomeço | Todos os caminhos de ilegível |
| `tests/unit/session/test_write_failure.py` | Unit | Falha de gravação | Todas as operações que gravam |
| `tests/unit/session/test_attempts.py` | Unit | `attempts` | 95% |
| `tests/unit/session/test_locks.py` | Unit (threads e asyncio) | `locks` | 95% |
| `tests/unit/session/test_restart.py` | Integration (subprocesso) | Retomada em processo novo | Sessão e contador |
| `tests/unit/session/test_location.py` | Integration | Montagem a partir da configuração | `HISTORY_DIR` padrão e definido |
| `tests/unit/test_repository.py` | Integration | `.gitignore` | Arquivos de `.history/` |

**`test_ids.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_new_ids_are_unique_and_well_formed` | 2000 IDs gerados | Distintos; 10 caracteres do alfabeto; casam com o padrão do PRD |
| `test_new_ids_have_no_sequential_pattern` | Pares consecutivos | Fração de pares em ordem crescente entre 40% e 60% |
| `test_every_alphabet_char_appears_at_every_position` | Distribuição | Os 32 caracteres aparecem em cada uma das 10 posições |
| `test_malformed_ids_rejected_without_files` | `abc12`, 65 caracteres, `../etc`, `abc def1`, `k3f9a2x7qm.json`, vazio | `InvalidSessionIdError`; diretório do histórico vazio |
| `test_well_formed_unissued_ids_not_found` | `aaaaaa`, `aaaaaaaaaa`, 64 caracteres | `SessionNotFoundError`; nenhum arquivo novo |
| `test_uppercase_variant_of_issued_id_not_found` | ID emitido em maiúsculas | `SessionNotFoundError` também no Windows |
| `test_error_message_never_echoes_id` | ID com dígitos de telefone | Mensagem e log sem o ID |

**`test_store_history.py`:** `test_create_session_writes_both_files`, `test_context_is_last_12_in_order`, `test_file_keeps_at_most_200_dropping_oldest` (semente de 199 mensagens), `test_turn_records_roles_timestamps_and_metadata`, `test_text_written_as_utf8_without_escapes`, `test_customer_phone_masked_on_disk` (parametrizado com `(67) 99789-0123`, `67 99789-0123`, `+55 (67) 99789-0123` e `5567997890123`; `99789` ausente de todo o diretório), `test_assistant_text_keeps_store_phone` (o `(67) 3321-4500` da resposta fica intacto), `test_recent_messages_returns_last_n`, `test_recent_messages_rejects_out_of_range` (0 e 201), `test_unissued_session_operations_create_nothing`, `test_messages_and_state_in_separate_files`.

**`test_chat_history.py`:** `test_is_langchain_message_history`, `test_add_messages_maps_human_and_ai_roles`, `test_messages_returns_context_window`, `test_human_message_phone_masked`, `test_rejects_system_message_without_writing`, `test_clear_keeps_session_issued_and_state`.

**`test_state.py`:** `test_state_roundtrip_keeps_customer_id_only`, `test_state_model_has_no_phone_field`, `test_state_rejects_unknown_field`, `test_state_invariants` (verificação sem data-hora, data-hora sem fuso, mais de 3 produtos), `test_recent_products_keeps_last_three_without_repeats`, `test_default_state_is_unverified`.

**`test_files.py`:** `test_replace_failure_keeps_previous_file`, `test_no_temp_file_left_after_failure`, `test_leftover_partial_temp_is_ignored`, `test_replace_retries_on_permission_error` (falha 2 vezes e depois funciona), `test_replace_gives_up_after_three_attempts`, `test_quarantine_name_uses_app_clock_and_avoids_collision`.

**`test_recovery.py`:** `test_corrupt_messages_file_quarantined_and_session_restarts`, `test_corrupt_messages_clears_verification_keeps_counters`, `test_corrupt_state_file_defaults_to_unverified`, `test_state_with_unknown_key_is_corrupt`, `test_session_id_mismatch_is_corrupt`, `test_second_corruption_in_same_second_gets_new_name`, `test_quarantine_logs_warning_without_content`.

**`test_write_failure.py`:** `test_failed_state_write_leaves_customer_unverified`, `test_failed_turn_write_keeps_context`, `test_failed_attempt_write_keeps_count`, `test_failed_create_returns_no_id`, `test_write_failure_logged_without_content`.

**`test_attempts.py`:** `test_attempts_shared_across_instances`, `test_concurrent_increments_all_counted` (4 threads × 25), `test_reset_only_that_order`, `test_corrupt_counter_flags_unreadable_and_quarantines`, `test_attempts_file_at_history_root`.

**`test_locks.py`:** `test_same_session_turns_are_serialized` (intervalos sem sobreposição; 4 mensagens; JSON válido), `test_waiting_beyond_timeout_raises_busy`, `test_lock_free_again_after_release`, `test_other_session_not_blocked`, `test_async_hold_shares_lock_and_keeps_loop_responsive`, `test_idle_entries_are_discarded`.

**`test_restart.py`:** `test_session_resumed_in_new_process_keeps_window_and_state` e `test_order_attempts_survive_new_process`, com o primeiro processo encerrado antes do segundo (helper `run_cli` do `tests/conftest.py` com `command=[sys.executable, "-c", ...]` e a rede bloqueada).

**`test_location.py`:** `test_default_history_dir_from_settings` (diretório de trabalho temporário, sem `HISTORY_DIR`), `test_history_dir_env_override`.

**`test_repository.py` (acréscimo):** `test_history_files_are_gitignored` (`git check-ignore` dos arquivos de sessão, de estado, de quarentena e do contador; `git ls-files .history` vazio).
