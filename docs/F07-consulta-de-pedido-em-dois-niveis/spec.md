# Spec: F07. Consulta de Pedido em Dois Níveis

**Complexity:** medium

## 1. Technical Overview

**What:** o tratador da intenção `order`: a consulta de um pedido em dois níveis, chamada pelo F05 uma vez por turno com o número do pedido e o telefone que o F04 extraiu da mensagem. O nível 1 (só o número) devolve o status em português e a previsão de entrega, quando existe. O nível 2 (número mais o telefone do cadastro do dono, ou sessão já verificada como o dono) devolve também os itens, o total de `total_brl`, a forma de pagamento, o código de rastreio (só de pedido enviado ou entregue, com o lembrete do manual de onde acompanhá-lo), o motivo do cancelamento e o primeiro nome do cliente. A consulta guarda no estado da sessão do F11 o pedido em consulta (fluxo em dois turnos, válido por 10 minutos) e o resultado da verificação (só o `customer_id`, válido por 30 minutos), conta os telefones errados na sessão e no pedido e bloqueia a verificação na 3ª tentativa errada: a sessão, pelo resto dela; o pedido, por 30 minutos, em qualquer sessão. O resultado é imutável: os fatos no contrato do F01 mais indicadores tipados (desfecho, número do pedido, tentativas restantes, escopo do bloqueio, verificação expirada). O F07 não redige o texto ao cliente.

**Why:** os números de pedido são sequenciais (1 a 20) e fáceis de adivinhar, e liberar itens, valores e rastreio só com o número exporia o pedido de qualquer cliente (PRD §2). O telefone do cadastro é o segundo fator que os dados permitem (não há CPF), e os contadores com bloqueio são o que impede adivinhar o telefone por tentativa e erro. Gravar a verificação no disco antes de liberar o nível 2, ler o contador do pedido uma única vez por turno e tratar estado ou contador ilegível como não verificado mantêm a falha fechada (Regra 9). Devolver fatos e indicadores, e não texto, deixa a redação com a persona (F05) e a conferência de valores com o F09 (Regras 1 e 2).

**Zona vermelha.** A funcionalidade inteira está na zona "Consulta de pedido, verificação por telefone, bloqueio e expiração" de `.claude/rules/zonas-vermelhas.md` (Regras 8 e 9) e toca a zona de dados pessoais (Regras 10 e 11): o telefone completo existe só em memória durante a chamada, e o nível 2 não expõe nenhum dado pessoal além do primeiro nome. Toda mudança segue o rito de lá: avisar antes que é zona vermelha e qual regra está em jogo, fazer a menor mudança possível, ter teste que prova o comportamento de segurança e marcar a entrega como "zona vermelha", dizendo o que foi provado. **A aprovação é humana:** quem implementa (agente ou pessoa) nunca aprova a própria mudança nessa área, e uma suíte verde não substitui a revisão do dono.

**Scope:**

**Included:**
- Pacote `src/sustenido_sdr/orders/` com os tipos do resultado, a montagem dos fatos de cada nível e o serviço de consulta.
- Nível 1 pelo número do pedido: status em português e `estimated_delivery` quando existe; nada além disso.
- Nível 2 com o telefone do cadastro do dono: itens (nome e quantidade), total de `total_brl` sem recálculo, forma de pagamento, código de rastreio de pedido `shipped` ou `delivered` com o lembrete do manual §5.3, previsão de entrega, motivo do cancelamento (`notes`) e primeiro nome do cliente. Nome completo, sobrenome, e-mail, telefone e cidade nunca saem, em nenhum nível.
- Verificação que vale para o cliente dono (e não só para o pedido consultado), guardada no estado da sessão só pelo `customer_id`, com validade de 30 minutos desde a última confirmação do telefone.
- Fluxo em dois turnos: o pedido consultado sem nível 2 vira o `pending_order_id` da sessão (validade de 10 minutos), e um telefone enviado sozinho no turno seguinte é conferido contra o dono desse pedido. Sem número e sem pedido em consulta, o desfecho é "pedir o número".
- Contagem de telefones errados na sessão e no pedido, tentativas restantes, bloqueio da sessão (pelo resto dela) e do pedido (30 minutos, em qualquer sessão) na 3ª tentativa errada.
- Falha fechada: uma única leitura do contador do pedido por turno, valendo o indicador de ilegível dessa leitura (contrato do F11 com o F07); estado ou contador ilegível como não verificado; falha de gravação que nunca libera o nível 2.
- Telefone completo só em memória durante a chamada: nunca no resultado, no estado, no contador, em log ou em mensagem de erro.
- Documentação: decisões, suposições e limitações no `README.md`, a etapa no `DEVLOG.md` e o item no `CHECKLIST.md`.

**Deferred (Full Scope, ADR-001 §3: entra só se sobrar tempo no prazo do piloto):**
- Estimativa de elegibilidade de devolução sobre o pedido verificado: arrependimento (7 dias corridos depois da `estimated_delivery` de um pedido `delivered`, com as condições do manual e a ressalva de compra online), defeito (30 dias corridos da `order_date`) e o tratamento por status (`shipped` ainda não recebido, `cancelled` sem o que devolver, `pending` e `confirmed` com oferta de encaminhar para a equipe).
- Previsão vencida: pedido `shipped` com a `estimated_delivery` anterior à data do relógio devolve a previsão original com o indicador de vencida; relógio anterior à data do pedido não calcula prazo e registra aviso.
- Os critérios marcados "(Full Scope)" no PRD §9 F07 acompanham esses dois itens.

**Excluded (owned by other features):**
- Extração do número do pedido e do telefone (dentro de frase ou isolados, com o sinal `awaiting`) e a máscara do telefone antes do modelo e do disco (F04).
- Guardar entre turnos o que a última resposta pediu (`awaiting`), montar os textos ao cliente a partir dos desfechos, cumprimentar pelo primeiro nome e segurar a trava de turno da sessão (F05).
- Armazenamento do estado da sessão e do contador por pedido, quarentena de arquivo ilegível e escrita atômica (F11).
- Consulta do pedido, do dono e a normalização e conferência do telefone (F02).
- Validador de valores e filtro de privacidade da resposta (F09).
- Verificação por CPF, SMS, login ou múltiplos fatores, busca de pedido por nome, telefone ou e-mail e listagem de clientes ou pedidos (PRD §7).

**Input contracts (Consumes):**
- F01: contrato de fatos (`Fact`, `FactKind`) e relógio da aplicação (`Clock`; nos testes, `FixedClock` com `advance`).
- F02: `DataStore.get_order` (pedido com `status`, `status_label`, `total`, `payment_label`, `tracking_code`, `estimated_delivery`, `notes` e `items`), `DataStore.order_owner` (só `customer_id` e primeiro nome), `DataStore.phone_matches(customer_id, phone)` (só sim ou não) e `record_source` (origem `tabela.csv:<id>`).
- F11: `SessionStore.load_state` e `save_state` (`SessionState`: `verified_customer_id`, `verified_at`, `wrong_phone_attempts`, `verification_blocked`, `pending_order_id`, `pending_order_at`), `OrderAttemptStore.get` e `record_wrong` (`OrderAttempts` com `wrong_attempts`, `last_wrong_at` e `unreadable`) e `HistoryWriteError`.
- Do chamador (F05), a cada turno: o ID de uma sessão já validada, o número do pedido que o F04 extraiu (ou nada) e o texto do telefone informado, que o F05 obtém com `PhoneNumber.reveal_digits()` do F04 (ou nada).

**Output contracts (Provides):**
- Para o F05: `OrderLookupResult`, com o desfecho, o número do pedido do turno, os fatos de nível 1 ou de nível 2 no contrato do F01, as tentativas restantes, o escopo do bloqueio e o indicador de verificação expirada.
- Para o F05, no estado da sessão do F11: o `pending_order_id`, que o F05 usa para derivar o `awaiting=phone` do turno seguinte, e a verificação e os contadores, que só o F07 interpreta.

### PRD Traceability

| PRD block (F07) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §5 Interfaces (construtor) |
| Provides | §1 Output contracts, §5 Desfechos, §6 Resultado e Fatos por nível |
| Core Scope | §1 Scope → Included |
| Full Scope additions | §1 Scope → Deferred |
| Capabilities | §3 Decisions, §5 Fluxo de uma consulta, §6 Data Model |
| Experience | §5 Desfechos (texto do PRD que o F05 usa para cada desfecho) |
| Error Handling | §5 Error Handling |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/orders/`, consumido só pelo F05. Importa só o fecho de dependências do PRD §8: F01 (`facts`, `clock`), F02 (`data.store`, `data.models`) e F11 (`session`), na camada "Tratadores" de `.claude/rules/arquitetura.md`. Não importa `router`: o F04 fica fora do fecho, então o telefone chega como texto e o sinal `awaiting` é responsabilidade do F05. Nenhum módulo existente muda.

- `src/sustenido_sdr/orders/__init__.py`, `models.py`, `levels.py`, `service.py`
- `tests/unit/orders/__init__.py`, `tests/unit/orders/conftest.py` e `tests/unit/orders/test_*.py`
- `README.md`, `DEVLOG.md`, `CHECKLIST.md`

```mermaid
graph TD
    F05["F05 orquestração (consumidor)"] -->|"sessão, número do pedido, telefone (texto)"| LK["orders.service.OrderLookup.lookup"]
    LK -->|"1 leitura e 1 gravação do estado"| SS["session.SessionStore (F11)"]
    LK -->|"1 leitura por turno; registro de tentativa errada"| AT["session.OrderAttemptStore (F11)"]
    LK -->|"pedido, dono, conferência do telefone"| DS["data.store.DataStore (F02)"]
    LK -->|"agora"| CLK["clock.Clock (F01)"]
    LK --> LV["orders.levels (fatos do nível 1 e do nível 2)"]
    LV --> FCT["facts.Fact (contrato do F01)"]
    SS --> ST[".history/sessions/(id).state.json"]
    AT --> OA[".history/order_attempts.json"]
    LK -->|"OrderLookupResult"| F05
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Interface | Um método, `OrderLookup.lookup(session_id, *, order_id=None, phone=None)`, que lê e grava o estado da sessão e o contador do pedido dentro da chamada e devolve um resultado imutável | O F05 passar o estado e gravar o estado devolvido pelo F07 | A regra "gravar a verificação antes de liberar o nível 2" fica dentro da zona vermelha, num único lugar. Preço: o F05 precisa reler o estado depois da chamada antes de gravar os campos dele (§5, "Contrato com o consumidor") |
| Saída | Fatos do contrato do F01 para todo valor citável e indicadores tipados (enum de desfecho, inteiros, booleano) para o resto; o número do pedido e as tentativas restantes, que não têm `FactKind`, saem como campos | Devolver o texto pronto do PRD | O tratador não redige (`arquitetura.md`); os textos fixos do PRD são do F05, e o F09 monta a lista de valores permitidos pela forma canônica dos fatos mais os extras do F05 |
| Tipos dos fatos | Só os `FactKind` existentes (mapeamento na §6): forma de pagamento e item como `name`, motivo do cancelamento como `order_status`, lembrete do rastreio como `policy` | Acrescentar `payment` ou `order_item` ao F01 | Os tipos de texto se comportam igual no contrato de fatos (forma canônica é o texto normalizado), e mudar o F01 é decisão evitada. Preço: o tipo `name` reúne três rótulos diferentes, que o rótulo distingue |
| Pedido em consulta | Todo pedido existente consultado sem o nível 2 liberado vira o `pending_order_id` (com a hora), e não só quando o cliente pede "detalhes" | Gravar o pedido em consulta só quando a mensagem pede itens, valor ou rastreio | O próprio PRD encadeia "cadê o pedido 8?" com o telefone sozinho no turno seguinte; o F07 não recebe o texto da mensagem para saber se ela pediu detalhes. Preço: um telefone mandado em até 10 minutos é sempre conferido contra o último pedido consultado |
| Leitura do contador | Uma única chamada a `OrderAttemptStore.get` por turno, antes de qualquer conferência; o `unreadable` dessa leitura vale para o turno inteiro e nenhuma leitura posterior o substitui; `unreadable` nega o nível 2 no turno, sem conferir nem contar o telefone | Ler o contador de novo antes de decidir | Cumpre a exigência registrada pelo F11 (§5, "Contrato com o consumidor (F07)", e `DEVLOG.md` §1.27): só a chamada que faz a quarentena devolve `unreadable=True`, e uma segunda leitura já devolveria 0 tentativas sem sinal nenhum |
| Contadores | O da sessão é cumulativo e nunca é zerado. O do pedido nunca é zerado pelo F07 (`reset` do F11 não é usado): o pedido fica bloqueado enquanto tiver 3 ou mais tentativas e a última tiver menos de 30 minutos | Zerar os dois na verificação bem-sucedida; zerar o do pedido quando a janela de 30 minutos passa | É a leitura literal do PRD e a mais conservadora: ninguém ganha tentativas novas por acertar o próprio telefone nem por esperar. Preço: passada a primeira janela, cada telefone errado novo bloqueia o pedido de novo por 30 minutos, inclusive o erro de digitação do dono (limitação documentada no README) |
| Alcance dos bloqueios | O bloqueio da sessão remove a verificação existente; o bloqueio do pedido vale também para quem já estava verificado como o dono; durante um bloqueio, o telefone recebido não é conferido nem contado | Manter a verificação anterior ao bloqueio; liberar o nível 2 ao dono já verificado | Falha fechada (Regra 9): "bloqueia a verificação pelo resto da sessão" e "bloqueia o nível 2 daquele pedido" lidos ao pé da letra. Não conferir durante o bloqueio impede que ele vire um oráculo de acerto |
| Validades | Intervalos `[início, início + duração)` medidos pelo relógio da aplicação: a verificação vale de `verified_at` a 30 minutos depois; o pedido em consulta, de `pending_order_at` a 10 minutos depois; o bloqueio do pedido vai até 30 minutos depois de `last_wrong_at`. Relógio que voltou (outra `REFERENCE_DATE`) torna a verificação e o pedido em consulta inválidos e mantém o bloqueio | Comparar com `<=`; ignorar relógio que volta | Cada fronteira tem um lado definido e testável com `FixedClock.advance`. O histórico persiste entre execuções com `REFERENCE_DATE` diferentes (exemplos do F14), e a direção do erro é sempre a fechada |
| "Última confirmação" | `verified_at` muda só quando o telefone confere; consultar o nível 2 com a verificação válida não prolonga a validade | Janela deslizante a cada consulta | Leitura mínima e segura de "30 minutos desde a última confirmação": sem novo telefone, a verificação termina em 30 minutos, por mais que o cliente consulte |
| Falhas do F11 | Falha de leitura do estado ou do contador, contador ilegível, falha ao gravar a verificação e falha ao registrar a tentativa errada viram o desfecho `details_unavailable` (só os fatos de nível 1, quando há pedido); falha ao gravar só o pedido em consulta ou a limpeza do que expirou é registrada em log e o desfecho calculado segue | Propagar a exceção ao F05 | Nada que dependa de uma gravação ou leitura que falhou libera o nível 2 ou informa o resultado da conferência. As gravações que não liberam nada não derrubam o nível 1 |
| Montagem | Sem fábrica própria: o F05 monta `OrderLookup` com `get_data_store(settings)` (F02), `build_session_store` e `build_order_attempt_store` (F11) e o relógio | Uma `build_order_lookup(settings, clock)` | As três peças já têm fábrica a partir da configuração; uma quarta seria código a mais sem regra nova (Regra 20) |
| Telefone na entrada | Texto, conferido por `DataStore.phone_matches`, que normaliza; o F05 passa `PhoneNumber.reveal_digits()` | Receber o `PhoneNumber` do F04 | O F07 não importa o `router` (fora do fecho do PRD §8), e o texto existe só durante a chamada. Preço: quem chama precisa passar `None` quando não houve telefone |

### Convenções fixadas para o F07

Constantes nomeadas no topo dos módulos (`.claude/rules/limites-criticos.md`):

| Constante | Módulo | Valor | Origem |
|---|---|---|---|
| `MAX_WRONG_PHONE_ATTEMPTS` | `orders.service` | `3` (na sessão e no pedido) | PRD §6 F07; Regra 9 |
| `ORDER_BLOCK_DURATION` | `orders.service` | 30 minutos | PRD §6 F07; Regra 9 |
| `VERIFICATION_VALIDITY` | `orders.service` | 30 minutos | PRD §6 F07; Regra 9 |
| `PENDING_ORDER_VALIDITY` | `orders.service` | 10 minutos | PRD §6 F07 |
| `TRACKED_STATUSES` | `orders.levels` | `shipped` e `delivered` | PRD §6 F07 (rastreio) |
| `TRACKING_REMINDER` | `orders.levels` | `O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog.` | manual §5.3 (texto da v2.1) |
| `TRACKING_REMINDER_SOURCE` | `orders.levels` | `manual §5.3` | formato de origem do F01 |
| `ITEM_QUANTITY_SEPARATOR` | `orders.levels` | ` × ` (espaço, sinal de multiplicação, espaço) | PRD §9 F07 ("Kala KA-C × 1") |
| Rótulos dos fatos | `orders.levels` | ver a tabela "Fatos por nível" da §6 | §6 |

| Item | Valor |
|---|---|
| Pacote | `src/sustenido_sdr/orders/` (import `sustenido_sdr.orders`) |
| Ponto de entrada | `OrderLookup(data, sessions, attempts, clock)` e `OrderLookup.lookup(session_id, *, order_id=None, phone=None)` |
| Testes | `tests/unit/orders/`, espelhando o pacote (padrão de `tests/unit/data/` e `tests/unit/session/`) |
| Fixtures | Nenhum arquivo novo em `tests/fixtures/`: os dados vêm de uma cópia de `data/`, e os arquivos ilegíveis são escritos pelo teste no formato documentado do F11 |
| Variáveis de ambiente novas | nenhuma |
| Dependências novas | nenhuma |

### Suposições e decisões (aceite automático do modo batch)

Decisões que o PRD não respondeu, tomadas sem entrevista pela Política de Aceite Automático do `spec-writer`. Cada linha nomeia a linha da política que a produziu; o dono pode revisar e mudar qualquer uma.

| # | Decisão | Escolha | Linha da política |
|---|---|---|---|
| 1 | Escopo | Só o Core Scope do PRD §6 F07; o Full Scope fica em "Deferred" (§1), como manda a ADR-001 §3 | Scope (Core vs Core+Full) → Core only |
| 2 | Quando gravar o pedido em consulta | Em todo desfecho com pedido existente e sem o nível 2 liberado (`level_1`, `wrong_phone`, `blocked` e `details_unavailable`), com a hora do relógio; `level_2` e `not_found` o removem (§3) | Description too vague |
| 3 | Telefone sem pedido no turno (sem número e sem pedido em consulta válido) | Não é conferido, contado nem guardado; o desfecho é `ask_order_id`, e o cliente manda o telefone de novo depois do número. Guardar o telefone para o turno seguinte violaria a Regra 10 | Technical decisions with a clear recommendation |
| 4 | Pedido inexistente com telefone | Não conta tentativa: não há dono com quem conferir, e o desfecho `not_found` não depende do telefone | Partial PRD specifications |
| 5 | "Última confirmação" da verificação | A conferência bem-sucedida do telefone (§3) | Partial PRD specifications |
| 6 | Contador da sessão | Cumulativo; a verificação bem-sucedida não o zera (§3) | Partial PRD specifications |
| 7 | Contador do pedido depois da janela de 30 minutos | Não é zerado; o bloqueio é "3 ou mais tentativas e a última há menos de 30 minutos", então cada erro novo depois da janela bloqueia de novo por 30 minutos (§3). Proposta para o dono rever, se o atrito com o dono do pedido aparecer nos exemplos | Partial PRD specifications |
| 8 | Bloqueio da sessão e verificação existente | O bloqueio remove a verificação (§3) | Technical decisions with a clear recommendation |
| 9 | Bloqueio do pedido e dono já verificado | Vale também para ele: o nível 2 do pedido fica bloqueado para todos por 30 minutos (§3) | Technical decisions with a clear recommendation |
| 10 | Telefone durante um bloqueio | Não é conferido nem contado; o desfecho repete o bloqueio ("novas tentativas de telefone recebem a mesma mensagem") | Technical decisions with a clear recommendation |
| 11 | Tentativas restantes | O menor entre `3 − tentativas da sessão` e `3 − tentativas do pedido`; quando a sessão e o pedido chegam ao limite no mesmo turno, o escopo informado é a sessão, que dura mais | Partial PRD specifications |
| 12 | Sessão bloqueada com contador incoerente | Bloqueada se `verification_blocked` for verdadeiro ou se `wrong_phone_attempts` for 3 ou mais | Technical decisions with a clear recommendation |
| 13 | Fronteiras e relógio que volta | Intervalos `[início, início + duração)`; relógio que voltou invalida a verificação e o pedido em consulta e mantém o bloqueio do pedido (§3) | Partial PRD specifications |
| 14 | Indicador de verificação expirada | Sai no turno em que a verificação vencida é encontrada e removida do estado, qualquer que seja o desfecho; o F05 usa o texto do PRD quando pede o telefone | Partial PRD specifications |
| 15 | Telefone com a sessão já verificada como o dono | Ignorado: o nível 2 sai direto, sem conferência nem contagem, e `verified_at` não muda | Technical decisions with a clear recommendation |
| 16 | Verificação de outro cliente na mesma sessão | Um cliente verificado por vez: o telefone que confere com o dono de outro pedido troca o `verified_customer_id` | Partial PRD specifications |
| 17 | Fatos do nível 2 | Incluem os do nível 1 (status e previsão), na ordem da tabela da §6 | Technical decisions with a clear recommendation |
| 18 | Forma do item | `<nome do produto> × <quantidade>`, um fato por item, na ordem do dado; item sem nome no dado (referência quebrada, que o F02 mantém com aviso) fica fora dos fatos, sem nome inventado | Partial PRD specifications |
| 19 | Rastreio | Só com status `shipped` ou `delivered` e código presente; o lembrete é o texto do manual §5.3, como fato `policy`, junto do fato de rastreio (o F07 não depende do F03, então o texto é constante, como os fatos estruturais do F08) | Partial PRD specifications |
| 20 | Observações (`notes`) | Rótulo `motivo do cancelamento` em pedido cancelado e `observação do pedido` nos demais (nos dados, só os cancelados têm `notes`) | Partial PRD specifications |
| 21 | Forma de pagamento desconhecida | Sem fato de pagamento (o F02 devolve `payment_label` vazio e avisa no relatório de qualidade); sem fato, a Morgana diz que não tem a informação (Regra 1) | Partial PRD specifications |
| 22 | Origem dos fatos | `orders.csv:<n>` e `order_items.csv:<n>` pelo `record_source` do F02; `customers.csv:<customer_id>` só no fato de primeiro nome (nível 2); `manual §5.3` no lembrete. Nenhum fato de nível 1 cita `customers.csv` | Technical decisions with a clear recommendation |
| 23 | Pedido sem dono no dado | Nenhum telefone confere, e o nível 2 nunca sai; cada telefone conta como tentativa errada | Technical decisions with a clear recommendation |
| 24 | Falhas do F11 | Ver a tabela de Error Handling da §5; a falha de leitura do estado devolve os fatos de nível 1 só quando a chamada trouxe o número de um pedido existente | Technical decisions with a clear recommendation |
| 25 | Erros de sessão | `InvalidSessionIdError` e `SessionNotFoundError` do F11 propagam: o F05 valida a sessão no começo do turno | Technical decisions with a clear recommendation |
| 26 | Log | Só WARNING nas falhas do F11 e na negação por contador ilegível, com o tipo do erro, o desfecho e o número do pedido; nunca o telefone, o nome nem o `customer_id` (Regras 10 e 14) | Technical decisions with a clear recommendation |
| 27 | Sinal `awaiting` do turno seguinte | Derivado pelo F05 a partir do desfecho e do `pending_order_id` gravado (§5); o estado do F11 não tem campo para "pedi o número", e guardar isso é do F05 (proposta já registrada na Suposição 12 do F04; responsável: dono, ao especificar o F05) | Technical decisions with a clear recommendation |
| 28 | Testes | Em `tests/unit/orders/`, sem subprocesso e sem espera real (relógio fixo com `advance`), porque a suíte sem LLM já está perto dos 60 s do PRD (`DEVLOG.md` §1.28, pendência b); o oráculo dos dados pessoais é lido dos CSVs com `csv` (`tests/unit/data/helpers.py`) e nunca aparece em mensagem de falha | Multiple conflicting patterns in the codebase (padrão existente) |
| 29 | Superfície do contrato | Só `## Service`: o F07 não tem HTTP, CLI nem tela, e o consumidor externo é o F05 (PRD §6 F07, "Provides") | Contract surface set ambiguous |
| 30 | Quality gate | `make check` (`ruff check .`, `ruff format --check .` e `pytest`, sem LLM, sem chave e sem rede), detectado no `Makefile` e no `CLAUDE.md` | Quality gates clarification (detected gates) |

### Divergências encontradas

Registradas para o dono alinhar a fonte de baixo; nenhuma foi editada nesta spec.

- **PRD × ADR-001:** o PRD §6 F07 ("Provides") e o §6 F05 ("Consumes") listam a "estimativa de devolução" entre os fatos do nível 2, mas ela é Full Scope (ADR-001 §3). Vale a ADR: o resultado do F07 não tem esse fato.
- **DEVLOG × PRD:** a lista "Suposições assumidas" do `DEVLOG.md` ainda diz que "a consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade", e a linha "Identificação do pedido" da tabela de decisões diz que "o cliente informa o número do pedido" com identificação "mais básica". O PRD e a linha "Consulta de pedido" da mesma tabela adotam os dois níveis com o telefone. Proposta: alinhar o DEVLOG na entrega do F07 (responsável: dono).
- **Regras × PRD:** nenhuma divergência nas Regras 8, 9, 10 e 11 nem nas linhas do F07 em `limites-criticos.md` (3 tentativas na sessão e no pedido, bloqueio de 30 minutos, verificação de 30 minutos, `pending_order_id` de 10 minutos), conferidas em 02-11-2026. A exceção da Regra 10 (contato em `handoffs.jsonl`) não se aplica ao F07.
- **F11 × F07 (limitação herdada, não divergência):** o contador por pedido ilegível recomeça zerado depois da quarentena, e um estado ilegível vira o padrão e perde o bloqueio da sessão. São decisões do dono na revisão da PR #18 (spec do F11, §5), já no README; o F07 as herda e as cita na própria documentação.
- **Dados × PRD:** nenhuma. Os pedidos 3, 7, 8, 9, 17 e 20 batem com o PRD, os números vão de 1 a 20 (não há o 21), os telefones citados no PRD conferem com os clientes 2 e 14, e `(67) 99789-0124` não é de nenhum cliente.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/orders/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/orders/__init__.py` | New | Interface pública do pacote | Reexporta `OrderLookup`, `OrderLookupResult`, `OrderOutcome`, `BlockScope` e as constantes de limite; nada é lido na importação |
| `src/sustenido_sdr/orders/models.py` | New | Tipos do resultado | `OrderOutcome` e `BlockScope` (enums em inglês); `OrderLookupResult` imutável, sem campo de telefone, de `customer_id` nem de dono (§6) |
| `src/sustenido_sdr/orders/levels.py` | New | Fatos por nível (zona vermelha, Regras 7 e 8) | `level_1_facts(order)` e `level_2_facts(order, owner)`, puras sobre os registros do F02; o mapeamento, os rótulos e as condições da §6; nenhum fato de nível 1 traz campo de nível 2 nem referência ao cliente |
| `src/sustenido_sdr/orders/service.py` | New | Fluxo da consulta (zona vermelha, Regras 8 a 11) | `OrderLookup`: colaboradores pelo construtor; as validades, a resolução do pedido do turno, os bloqueios, a leitura única do contador, a conferência do telefone, a gravação antes de liberar o nível 2 e os desfechos da §5; constantes de limite no topo |

**Testes:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/orders/__init__.py`, `tests/unit/orders/conftest.py` | New | Fixtures | Armazém de dados carregado uma vez de uma cópia de `data/`; diretório do histórico temporário por teste; `FixedClock` em 31/10/2026 10:00; `SessionStore`, `OrderAttemptStore` e `OrderLookup` sobre eles; escritor que falha com `ENOSPC`; leitura crua do JSON do estado e do contador; telefones do PRD; oráculo dos clientes lido dos CSVs |
| `tests/unit/orders/test_*.py` | New | Testes do F07 | Ver §7 |
| `README.md`, `DEVLOG.md`, `CHECKLIST.md` | Modified | Documentação | Decisões (dois níveis, contadores, alcance dos bloqueios, verificação por cliente), suposições e limitações (telefone não é segredo forte, re-bloqueio depois da janela, limitações herdadas do F11), a etapa e o item concluído |

## 5. API Contracts

O F07 não expõe HTTP nem comando de linha. O contrato é a interface Python consumida pelo F05.

### Interfaces Python

| Interface | Contrato |
|---|---|
| `OrderLookup(data, sessions, attempts, clock)` | Colaboradores pelo construtor (`arquitetura.md`): o `DataStore` do F02, o `SessionStore` e o `OrderAttemptStore` do F11 e o `Clock` do F01. Nada é lido nem gravado na construção |
| `OrderLookup.lookup(session_id, *, order_id=None, phone=None) -> OrderLookupResult` | Um turno de consulta. `session_id` de uma sessão já validada pelo chamador; `order_id` é o número que o F04 extraiu, ou `None`; `phone` é o texto do telefone informado (o F05 passa `PhoneNumber.reveal_digits()`), ou `None`. Lê o estado e o contador, grava o que mudou e devolve o resultado da §6. Erros de sessão do F11 propagam; as falhas de leitura e de gravação viram desfechos (Error Handling abaixo). Nunca guarda, registra ou devolve o telefone |
| `OrderLookupResult`, `OrderOutcome`, `BlockScope` | Tipos da §6 |
| `levels.level_1_facts(order)`, `levels.level_2_facts(order, owner)` | Internos ao pacote (não reexportados): os fatos de cada nível de um `Order` do F02, pelo mapeamento da §6 |

### Fluxo de uma consulta

1. **Estado.** Lê o estado da sessão uma vez. Estado ilegível já chega do F11 como o estado padrão (não verificado). Falha de leitura (`HistoryWriteError`, ou um `OSError` que o F11 deixa propagar) → `details_unavailable`, com os fatos de nível 1 só quando a chamada trouxe o número de um pedido existente, sem gravar nada.
2. **Validades.** Verificação fora de `[verified_at, verified_at + 30 min)` é removida do estado e o turno ganha `verification_expired`. Pedido em consulta fora de `[pending_order_at, pending_order_at + 10 min)` é removido.
3. **Pedido do turno.** O número recebido; sem ele, o pedido em consulta que restou do passo 2. Sem nenhum dos dois: com telefone e sessão bloqueada → `blocked` (escopo `session`), sem fatos; nos demais casos → `ask_order_id`, sem fatos. O telefone, aqui, não é conferido, contado nem guardado.
4. **Pedido inexistente.** O F02 não encontra o pedido → `not_found` com o número, sem fatos; o pedido em consulta é removido; nada é conferido nem contado.
5. **Sessão bloqueada** (`verification_blocked`, ou 3 ou mais tentativas na sessão) → `blocked` (escopo `session`), com os fatos de nível 1; o pedido vira o pedido em consulta; o telefone não é conferido nem contado.
6. **Contador do pedido.** Uma única leitura no turno (`OrderAttemptStore.get`), antes de qualquer conferência; o `unreadable` dessa leitura vale para o turno inteiro. Contador ilegível ou falha de leitura → `details_unavailable` com os fatos de nível 1; o pedido vira o pedido em consulta; o telefone não é conferido nem contado.
7. **Pedido bloqueado** (3 ou mais tentativas e o relógio antes de `last_wrong_at + 30 min`) → `blocked` (escopo `order`), com os fatos de nível 1, também para quem já está verificado como o dono; o pedido vira o pedido em consulta; o telefone não é conferido nem contado.
8. **Sessão verificada como o dono** (verificação válida e `verified_customer_id` igual ao `customer_id` do dono) → `level_2`; o telefone recebido é ignorado; `verified_at` não muda; o pedido em consulta é removido.
9. **Sem telefone** → `level_1`; o pedido vira o pedido em consulta, com a hora do relógio.
10. **Telefone confere com o dono** (`DataStore.phone_matches`) → grava o estado com o dono verificado agora, sem pedido em consulta e com as tentativas da sessão como estavam; só depois de a gravação dar certo devolve `level_2`. Falha de gravação → `details_unavailable` com os fatos de nível 1 (o cliente nunca fica verificado só em memória).
11. **Telefone não confere** → registra a tentativa no contador do pedido (`record_wrong`) e soma 1 às tentativas da sessão; se a sessão chegou a 3, marca a sessão como bloqueada e remove a verificação; o pedido vira o pedido em consulta; grava o estado. Falha em qualquer das duas gravações, ou `record_wrong` que encontre o contador ilegível → `details_unavailable` com os fatos de nível 1. Senão: sessão com 3 → `blocked` (`session`); pedido com 3 ou mais → `blocked` (`order`); nos demais casos → `wrong_phone`, com as tentativas restantes.

Nos passos 2 a 9, o estado é gravado uma única vez no fim do turno, só se mudou; uma falha nessa gravação é registrada em WARNING e o desfecho calculado segue, porque nenhuma dessas gravações libera dado. O F07 nunca chama `OrderAttemptStore.reset`.

### Desfechos

| Desfecho (`OrderOutcome`) | Fatos | Indicadores | Texto do PRD que o F05 usa (sugestão; a redação é do F05) | `awaiting` do turno seguinte (F05) |
|---|---|---|---|---|
| `ask_order_id` | nenhum | — | pede o número do pedido (PRD §6 F07: "Sem número na mensagem: a Morgana pede o número") | `order_id` |
| `not_found` | nenhum | `order_id` | `não encontrei o pedido <número>, confere o número pra mim?` | nenhum |
| `level_1` | nível 1 | `order_id`; `verification_expired` | status e previsão, mais `Se quiser ver os itens, o valor e o código de rastreio, me confirma o telefone do cadastro.`; com `verification_expired`, `Faz um tempinho que a gente conversou, então preciso confirmar o telefone do cadastro de novo.` | `phone` |
| `level_2` | nível 2 | `order_id` | os detalhes, chamando o cliente pelo primeiro nome (exemplo do PRD §6 F07, "Experience") | nenhum |
| `wrong_phone` | nível 1 | `order_id`; `attempts_left` (1 ou 2) | `Esse telefone não bate com o cadastro desse pedido. Confere e me manda de novo?`, com as tentativas restantes | `phone` |
| `blocked` | nível 1 (nenhum quando não há pedido no turno) | `order_id` quando há; `block` (`session` ou `order`) | `Por segurança, não consigo liberar os detalhes por aqui.` seguida da mensagem fixa de encaminhamento do F05 (`A nossa equipe te atende no WhatsApp (67) 3321-4500, com retorno em até 24 horas úteis.`) | `phone` quando há pedido em consulta, para que novas tentativas recebam a mesma mensagem |
| `details_unavailable` | nível 1 (nenhum quando não há pedido no turno) | `order_id` quando há | `Não consegui consultar isso agora. Quer que eu encaminhe para a equipe?` (PRD §6 F05, erro inesperado), depois do status quando houver fatos | `phone` quando há pedido em consulta |

### Error Handling

| Situação | Comportamento do F07 | Uso esperado (outra funcionalidade) |
|---|---|---|
| Sem número e sem pedido em consulta válido | `ask_order_id`; nenhum telefone conferido, contado ou guardado; nenhuma busca por nome, telefone ou e-mail (a interface nem recebe o texto da mensagem) | F05 pede o número e guarda `awaiting=order_id` |
| Número inexistente | `not_found` com o número; pedido em consulta removido; nada conferido nem contado | F05: `não encontrei o pedido <número>...` |
| Telefone não confere | +1 na sessão e no pedido; `wrong_phone` com as restantes e só os fatos de nível 1; nada no resultado diz de quem é o telefone nem quem é o dono | F05: texto do PRD e as restantes |
| 3ª tentativa errada (sessão ou pedido) | `blocked` com o escopo; o bloqueio da sessão remove a verificação; telefones seguintes não são conferidos nem contados e recebem o mesmo desfecho | F05: bloqueio mais a mensagem fixa de encaminhamento |
| Verificação expirada | Removida do estado; `verification_expired`; o nível 2 volta a exigir o telefone | F05: texto do PRD ao pedir o telefone |
| Pedido de outro cliente com a sessão verificada | `level_1`, igual ao de uma sessão não verificada, sem dizer que o pedido é de outra pessoa | — |
| Estado da sessão ilegível | O F11 devolve o estado padrão (não verificado), e o F07 segue como numa sessão nova | — |
| Contador do pedido ilegível na leitura do turno | `details_unavailable` com os fatos de nível 1; nenhuma conferência nem contagem; WARNING no log; a próxima consulta usa o contador que o F11 recomeçou | F05: erro inesperado com a oferta de encaminhar |
| Falha ao ler o estado ou o contador (`HistoryWriteError`, ou `OSError` propagado pelo F11) | `details_unavailable`; WARNING com o tipo do erro | — |
| Falha ao gravar a verificação | `details_unavailable` com os fatos de nível 1; o estado em disco continua sem a verificação | — |
| Falha ao registrar a tentativa errada, ou registro que encontra o contador ilegível | `details_unavailable` com os fatos de nível 1 | — |
| Falha ao gravar só o pedido em consulta ou a limpeza do que expirou | WARNING; o desfecho calculado segue | — |
| Pedido sem dono no dado | Nenhum telefone confere; o nível 2 nunca sai | — |
| `InvalidSessionIdError`, `SessionNotFoundError` | Propagam | F05 valida a sessão no começo do turno |

As linhas de log do F07 trazem o tipo do erro, o desfecho e o número do pedido; nunca o telefone, o nome nem o `customer_id`. O logger do F01 mascara telefone e e-mail no resto (Regra 14).

### Contrato com o consumidor (F05)

- **Uma chamada por turno, sob a trava.** O F05 chama `lookup` no máximo uma vez por turno, dentro da trava de turno da sessão (`SessionLocks.hold` ou `ahold` do F11), quando o roteamento tem a intenção `order` (inclusive o telefone ou o número isolados que o F04 roteia como `order` com `awaiting`). A leitura única do contador vale por chamada.
- **Reler o estado depois da chamada.** O F07 grava `verified_customer_id`, `verified_at`, `wrong_phone_attempts`, `verification_blocked`, `pending_order_id` e `pending_order_at`, e preserva os demais campos. O F05, que grava `introduced` e `recent_product_ids`, relê o estado depois da chamada, sob a mesma trava, antes de gravar, para não sobrescrever o que o F07 gravou.
- **Entrada.** `order_id` vem de `Entities.order_id` do F04; `phone` vem de `Entities.phone.reveal_digits()`, só para esta chamada, e nunca é guardado nem registrado pelo F05; sem telefone extraído, `phone=None`.
- **Valores permitidos para o F09.** As formas canônicas dos fatos, mais `result.order_id` e `result.attempts_left` como valores extras, quando existem.
- **`awaiting` do turno seguinte.** `order_id` depois de `ask_order_id` (o F05 guarda isso; o estado do F11 não tem campo para esse caso); `phone` sempre que o estado relido tiver `pending_order_id` (o F07 confere a validade de 10 minutos na chamada seguinte); nenhum nos demais casos.
- **Textos.** O F05 monta a frase de cada desfecho (tabela "Desfechos"); o F07 nunca devolve texto ao cliente.

## 6. Data Model

Não há banco de dados nem arquivo novo. O F07 lê e grava dois arquivos do F11 (spec do F11, §6) e devolve um resultado em memória.

### Estado da sessão e contador por pedido (arquivos do F11)

| Campo (`SessionState`) | O que significa para o F07 | Escrito pelo F07 quando |
|---|---|---|
| `verified_customer_id` / `verified_at` | Cliente dono verificado e a hora da última confirmação do telefone | Telefone confere (passo 10); removidos quando vencem (passo 2) ou quando a sessão é bloqueada (passo 11) |
| `wrong_phone_attempts` | Telefones errados na sessão, cumulativo | +1 a cada telefone errado (passo 11) |
| `verification_blocked` | Sessão bloqueada pelo resto dela | Na 3ª tentativa errada da sessão (passo 11) |
| `pending_order_id` / `pending_order_at` | Pedido em consulta (fluxo em dois turnos) e a hora em que foi definido | Pedido existente sem o nível 2 liberado (passos 5 a 7, 9 e 11); removidos no nível 2, no `not_found` e quando vencem |
| `recent_product_ids`, `introduced` | Não são do F07 | Nunca; preservados como estavam |

| Contador por pedido (`order_attempts.json`) | Uso do F07 |
|---|---|
| `OrderAttemptStore.get(order_id)` | Uma vez por turno, no passo 6; `wrong_attempts`, `last_wrong_at` e `unreadable` decidem o bloqueio e a negação |
| `OrderAttemptStore.record_wrong(order_id)` | Uma vez por telefone errado conferido (passo 11); o valor devolvido decide o bloqueio do pedido |
| `OrderAttemptStore.reset(order_id)` | Nunca usado (§3) |

### Resultado (`OrderLookupResult`, imutável)

| Campo | Tipo | Quando | Descrição |
|---|---|---|---|
| `outcome` | `OrderOutcome` | Sempre | `ask_order_id`, `not_found`, `level_1`, `level_2`, `wrong_phone`, `blocked` ou `details_unavailable` |
| `order_id` | `int \| None` | Todo desfecho com pedido no turno, inclusive `not_found` | Número do pedido do turno; extra permitido para o F09 |
| `facts` | `tuple[Fact, ...]` | Nível 1 em `level_1`, `wrong_phone` e, quando há pedido, `blocked` e `details_unavailable`; nível 2 em `level_2`; vazio nos demais | Fatos do contrato do F01, na ordem da tabela abaixo |
| `attempts_left` | `int \| None` | Só em `wrong_phone` (1 ou 2) | Tentativas restantes; extra permitido para o F09 |
| `block` | `BlockScope \| None` | Só em `blocked` | `session` (pelo resto da sessão) ou `order` (30 minutos) |
| `verification_expired` | `bool` | No turno em que a verificação vencida foi removida | O F05 avisa que precisa confirmar o telefone de novo |

O resultado nunca traz o telefone recebido, o `customer_id`, nem campo ou indicador que diga quem é o dono do pedido ou de quem é um telefone.

### Fatos por nível

| Campo do pedido (F02) | Tipo (`FactKind`) | Valor | Rótulo | Origem | Nível | Condição |
|---|---|---|---|---|---|---|
| `status_label` | `order_status` | `entregue`, `enviado`, `confirmado`, `pendente` ou `cancelado` | `status do pedido` | `orders.csv:<n>` | 1 e 2 | Sempre |
| `estimated_delivery` | `date` | a data (forma canônica `dd/mm/aaaa`) | `previsão de entrega` | `orders.csv:<n>` | 1 e 2 | Quando existe |
| cada item | `name` | `<nome do produto> × <quantidade>` | `item do pedido` | `order_items.csv:<n>` | 2 | Um por item com nome, na ordem do dado |
| `total` (`total_brl`) | `price` | o `Decimal` (forma canônica `R$ 349,90`) | `total do pedido` | `orders.csv:<n>` | 2 | Sempre, sem recálculo (Regra 7) |
| `payment_label` | `name` | `PIX`, `débito`, `boleto` ou `cartão de crédito em N vezes` | `forma de pagamento` | `orders.csv:<n>` | 2 | Quando o F02 conhece a forma |
| `tracking_code` | `tracking` | o código | `código de rastreio` | `orders.csv:<n>` | 2 | Status `shipped` ou `delivered` e código presente |
| — | `policy` | `O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog.` | `onde acompanhar o rastreio` | `manual §5.3` | 2 | Junto do fato de rastreio |
| `notes` | `order_status` | o texto | `motivo do cancelamento` (cancelado) ou `observação do pedido` (demais) | `orders.csv:<n>` | 2 | Quando existe |
| `OrderOwner.first_name` | `name` | o primeiro nome | `primeiro nome do cliente` | `customers.csv:<customer_id>` | 2 | Quando o pedido tem dono |

O nível 1 tem só as duas primeiras linhas; nenhum fato de nível 1 traz campo de nível 2 nem cita `customers.csv` ou `order_items.csv`. Nenhum fato, em nenhum nível, traz nome completo, sobrenome, e-mail, telefone ou cidade.

### Exemplos

Pedido 8 sem telefone, numa sessão nova (31/10/2026 10:00); o estado passa a ter `"pending_order_id": 8, "pending_order_at": "2026-10-31T10:00:00-04:00"`:

```json
{
  "outcome": "level_1",
  "order_id": 8,
  "facts": [
    {"kind": "order_status", "canonical": "enviado", "label": "status do pedido", "source": "orders.csv:8"},
    {"kind": "date", "canonical": "28/02/2026", "label": "previsão de entrega", "source": "orders.csv:8"}
  ],
  "attempts_left": null,
  "block": null,
  "verification_expired": false
}
```

O telefone `(67) 99654-7821` sozinho, no turno seguinte; o estado passa a ter `"verified_customer_id": 2`, com `verified_at` do relógio, e nenhum pedido em consulta:

```json
{
  "outcome": "level_2",
  "order_id": 8,
  "facts": [
    {"kind": "order_status", "canonical": "enviado", "label": "status do pedido", "source": "orders.csv:8"},
    {"kind": "date", "canonical": "28/02/2026", "label": "previsão de entrega", "source": "orders.csv:8"},
    {"kind": "name", "canonical": "Kala KA-C Concert Mogno × 1", "label": "item do pedido", "source": "order_items.csv:8"},
    {"kind": "price", "canonical": "R$ 349,90", "label": "total do pedido", "source": "orders.csv:8"},
    {"kind": "name", "canonical": "débito", "label": "forma de pagamento", "source": "orders.csv:8"},
    {"kind": "tracking", "canonical": "BRJL5544332BR", "label": "código de rastreio", "source": "orders.csv:8"},
    {"kind": "policy", "canonical": "O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog.", "label": "onde acompanhar o rastreio", "source": "manual §5.3"},
    {"kind": "name", "canonical": "Ana", "label": "primeiro nome do cliente", "source": "customers.csv:2"}
  ],
  "attempts_left": null,
  "block": null,
  "verification_expired": false
}
```

O telefone do cliente 2 para o pedido 7, numa sessão nova: `wrong_phone`, com os fatos de nível 1 do pedido 7 (`entregue`, `17/02/2026`) e `"attempts_left": 2`. Na 3ª tentativa errada da sessão: `{"outcome": "blocked", "order_id": 7, "block": "session", ...}`, com os mesmos fatos de nível 1.

## 7. Testing Strategy

Os testes vêm antes do código (TDD, Regra 21), rodam sem chave e sem rede, num diretório do histórico temporário por teste, com o relógio fixo do F01 (`FixedClock`, 31/10/2026 10:00 em America/Campo_Grande, avançado com `advance`) e sem subprocesso nem `sleep`, porque a suíte sem LLM já está perto dos 60 s do PRD (`DEVLOG.md` §1.28). O armazém de dados é carregado uma vez por sessão de testes a partir de uma cópia de `data/` (somente leitura), como em `tests/unit/data/conftest.py`. O esperado vem dos CSVs e do PRD, nunca do código sob teste: os valores dos pedidos e os dados pessoais dos donos (nome, e-mail, cidade e telefone) são lidos com o módulo `csv` (`raw_rows` de `tests/unit/data/helpers.py`), e o estado e o contador são lidos como JSON cru. Os telefones escritos nos testes são só os que o PRD cita (`(67) 99654-7821`, do cliente 2; `(67) 99789-0123`, do cliente 14; `(67) 99789-0124`, de nenhum cliente); os demais são lidos do CSV na hora, e nenhuma mensagem de falha imprime um valor pessoal (só o número do pedido e o tipo do dado).

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/orders/conftest.py` | Fixtures | Armazém, histórico, relógio, armazenamentos do F11, `OrderLookup`, escritor que falha, oráculo dos CSVs | — |
| `tests/unit/orders/test_levels.py` | Unit | `levels` | 100% |
| `tests/unit/orders/test_identification.py` | Unit | Passos 1 a 4 do fluxo e a interface pública | 100% dos ramos |
| `tests/unit/orders/test_two_turn.py` | Unit | Pedido em consulta e a validade de 10 minutos | 100% dos ramos |
| `tests/unit/orders/test_verification.py` | Unit | Conferência, verificação por cliente e validade de 30 minutos | 100% dos ramos |
| `tests/unit/orders/test_blocking.py` | Unit | Contadores, tentativas restantes e bloqueios | 100% dos ramos |
| `tests/unit/orders/test_fail_closed.py` | Unit | Leitura única do contador, ilegíveis e falhas de leitura e gravação | Todos os caminhos de falha da §5 |
| `tests/unit/orders/test_privacy.py` | Unit | Varreduras dos 20 pedidos e o telefone fora do disco, do log e do resultado | Os 20 pedidos nos dois níveis |

**`test_levels.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_level_1_of_order_8_is_status_and_estimated_delivery` | Pedido 8 | Só `enviado` e `28/02/2026`, com os tipos e rótulos da §6 |
| `test_level_1_of_order_9_is_only_the_status` | Pedido 9 (sem previsão no dado) | Um único fato, `confirmado` |
| `test_level_1_of_order_17_has_no_cancellation_reason` | Pedido 17 | Só `cancelado`; o texto de `notes` não aparece |
| `test_level_2_of_order_8_matches_the_prd_example` | Pedido 8 com dono | Os 8 fatos da §6, na ordem |
| `test_level_2_of_order_20_has_total_and_cancellation_reason` | Pedido 20 | `R$ 1.400,00`, `motivo do cancelamento`, os 2 itens na ordem, sem rastreio |
| `test_level_2_of_order_3_total_is_not_recomputed` | Pedido 3 | `R$ 3.450,00`; `R$ 3.498,00` não aparece |
| `test_tracking_only_for_shipped_and_delivered` | Os 20 pedidos contra o CSV | Rastreio e lembrete só nos `shipped` e `delivered`, com o código do CSV |
| `test_item_fact_is_name_times_quantity` | Pedido 3 | `Kala KA-ABP-CTG Barítono Cedar × 2` |
| `test_level_1_never_cites_customers_or_items` | Os 20 pedidos | Origens só `orders.csv:<n>` |
| `test_notes_label_depends_on_status` | Pedido 20 e um `Order` do F02 montado no próprio teste, com `notes` e status `delivered` | `motivo do cancelamento` e `observação do pedido` |

**`test_identification.py`:** `test_no_order_number_asks_for_it` (sem fatos, estado padrão, sem `order_attempts.json`), `test_phone_without_order_context_asks_for_the_number_and_is_not_counted`, `test_unknown_order_is_not_found_without_counting` (21, com e sem telefone), `test_not_found_clears_the_pending_order`, `test_lookup_interface_has_no_name_email_or_text_parameter` (introspecção da interface pública e do resultado), `test_session_errors_propagate` (ID malformado e não emitido).

**`test_two_turn.py`:** `test_phone_alone_after_order_lookup_unlocks_level_2`, `test_number_then_phone_after_asking_for_the_number` (três chamadas), `test_pending_order_valid_until_just_before_ten_minutes` (10:09:59), `test_pending_order_expires_at_ten_minutes` (10:10:00: `ask_order_id`, nada contado), `test_explicit_number_replaces_the_pending_order`, `test_pending_order_refreshed_on_each_level_1`.

**`test_verification.py`:** `test_owner_phone_verifies_in_formatted_and_digits_forms` (`(67) 99654-7821` e `67996547821`), `test_other_customer_phone_is_a_wrong_attempt`, `test_wrong_phone_result_does_not_reveal_whose_phone_it_is` (igual ao de `(67) 99789-0124` em outro diretório do histórico), `test_verification_covers_the_customer_not_only_the_order` (cliente 7: pedido 2 e depois o 20, sem telefone), `test_verified_customer_gets_level_1_for_another_customers_order` (igual ao de uma sessão nova), `test_phone_ignored_when_session_already_verified_as_owner`, `test_verification_valid_until_just_before_thirty_minutes`, `test_verification_expires_at_thirty_minutes_with_indicator`, `test_level_2_without_phone_does_not_extend_the_verification`, `test_clock_moved_back_invalidates_verification_and_pending_order`, `test_new_verification_replaces_the_previous_customer`.

**`test_blocking.py`:** `test_attempts_left_decrease_with_each_wrong_phone`, `test_third_wrong_phone_in_session_blocks_and_correct_phone_stays_blocked` (pedidos 7, 9 e 17, depois o telefone certo do 7), `test_session_block_covers_other_orders_without_counting`, `test_session_block_clears_existing_verification`, `test_blocked_session_without_order_context_repeats_the_block`, `test_incoherent_counter_counts_as_blocked_session`, `test_three_wrong_phones_across_sessions_block_the_order`, `test_order_block_applies_to_verified_owner`, `test_order_block_ends_at_thirty_minutes_without_resetting_the_counter`, `test_wrong_phone_after_expired_order_block_blocks_again`, `test_block_scope_is_session_when_both_reach_the_limit`, `test_phone_during_block_is_not_compared_nor_counted` (um dublê de armazém que conta as conferências de telefone).

**`test_fail_closed.py`:** `test_unreadable_counter_denies_level_2_in_that_turn` (telefone certo, `details_unavailable`, quarentena, nada contado), `test_next_turn_after_unreadable_counter_uses_the_restarted_counter`, `test_counter_is_read_at_most_once_per_turn` (um invólucro do `OrderAttemptStore` que conta as chamadas de `get` em cada desfecho da §5), `test_unreadable_state_is_not_verified`, `test_failed_verification_write_denies_level_2_and_keeps_disk_unverified`, `test_failed_wrong_attempt_write_ends_in_details_unavailable`, `test_record_wrong_finding_unreadable_counter_ends_in_details_unavailable`, `test_state_read_failure_ends_in_details_unavailable`, `test_counter_read_failure_ends_in_details_unavailable`, `test_pending_write_failure_keeps_level_1_and_logs_warning`, `test_failure_logs_carry_no_phone_name_or_customer_id`.

**`test_privacy.py`:** `test_level_1_sweep_of_the_20_orders_has_no_level_2_field_or_personal_data` (nenhum token do nome do dono, nem o primeiro, nem e-mail, cidade, dígitos do telefone, itens, total, pagamento, rastreio ou `notes`, comparando palavras inteiras sem diferenciar maiúsculas nem acentos), `test_level_2_sweep_of_the_20_orders_has_only_the_first_name` (partículas `da`, `de`, `do`, `das`, `dos` e `e` não contam como sobrenome: `da` aparece no lembrete do rastreio), `test_phone_never_reaches_history_files_logs_or_results` (fluxo com acerto e erro; `99654` e `99789` ausentes de todo arquivo do histórico, do log capturado em DEBUG e do `repr` dos resultados), `test_state_keeps_only_the_customer_id`.
