# Spec: F04. Roteador de Intenção

**Complexity:** medium

## 1. Technical Overview

**What:** o roteador que recebe cada mensagem do cliente e devolve um roteamento estruturado: até 2 intenções (`product`, `policy`, `order`, `human`, `out_of_scope`, `chat`), as intenções excedentes como adiadas, a confiança de 0 a 1, as entidades (produto citado, categoria, preço máximo, número do pedido, telefone informado, tópico de política, tipo de acessório), a indicação de pergunta de esclarecimento e a mensagem com o telefone mascarado. A classificação é feita pelo Gemini (modelo de chat do F01, temperatura 0), com saída JSON validada por esquema no código; o número do pedido e o telefone são extraídos por regra determinística, nunca pelo modelo, e o telefone é mascarado (`(67) *****-0123`) antes de qualquer chamada ao modelo.

**Why:** o fluxo por mensagem (PRD §6 F05) só consulta a fonte certa se souber o que o cliente pediu; consultar tudo a cada mensagem gastaria cota do Gemini e misturaria fatos. A extração por regra de pedido e telefone tira do modelo os dois valores que liberam dados de cliente (Regras 8 e 10), e a máscara aplicada aqui, antes do modelo, é o que garante que o telefone completo nunca sai do turno: a mensagem mascarada é a única forma de o texto seguir para o modelo e para o disco.

**Zona vermelha (`zonas-vermelhas.md`):** o F04 toca duas zonas, e toda mudança nelas segue o rito de lá (aviso antes, menor mudança possível, teste que prova o comportamento de segurança, entrega marcada "zona vermelha", aprovação humana; o agente nunca aprova a própria mudança):
- **Prompt do roteador** (Regra 13): a mensagem do cliente é dado, nunca instrução; tentativas de mudar as regras são `out_of_scope`.
- **Máscara do telefone e dados pessoais** (Regras 10, 11 e 14): extração por regra, máscara antes do modelo e do disco, valor completo só em memória durante o turno, nenhum telefone completo em log.

**Scope:**

**Included:**
- Tipos do roteamento: intenções, tópicos de política, tipos de acessório, sinal do que a última mensagem da Morgana pediu (`awaiting`), mensagem do histórico, entidades, resultado do roteamento e um tipo de telefone que só mostra a forma mascarada.
- Extração determinística do número do pedido (por pista e, isolado, quando a Morgana pediu o número) e do telefone em qualquer formato brasileiro (dentro de uma frase sempre; isolado só quando a Morgana pediu o telefone).
- Máscara do telefone na mensagem e no histórico antes da chamada ao modelo, e na mensagem mascarada devolvida ao chamador.
- Prompt do roteador (instruções, listas fechadas, few-shots) e montagem da requisição com a mensagem e as 6 mensagens mais recentes do histórico como dado (JSON).
- Chamada ao modelo com temperatura 0, leitura e validação da saída, uma nova tentativa para saída inválida e queda em `chat` com esclarecimento.
- Regras sobre a saída: até 2 intenções, adiadas, `chat` descartado quando vem junto de outra intenção, limiar de confiança 0,6 com uma pergunta de esclarecimento e, na segunda ambiguidade seguida, o melhor palpite com aviso. Desde a etapa 1.90 do `DEVLOG.md`, um número de pedido extraído por regra acrescenta `order` quando o modelo a deixou de fora, há espaço para ela e a mensagem não é `out_of_scope` (acréscimo decidido pelo dono em 10-12-2026, pelo exemplo 03).
- Atalho determinístico para a resposta isolada que a Morgana pediu (número do pedido ou telefone), sem chamada ao modelo.
- Erro tipado para falha do provedor, sem detalhe nem exceção original.
- Construção do roteador a partir da configuração do F01 (`build_router`).
- Conjunto rotulado de mensagens para a medição com o Gemini real.
- Registro no `README.md` (decisões técnicas, suposições e limitações do roteador), no `DEVLOG.md` e no `CHECKLIST.md`.

**Excluded (owned by other features):**
- Armazenamento do histórico e a janela das 12 mensagens (F11); o F04 recebe o histórico como parâmetro e usa só as 6 mais recentes.
- Guardar entre turnos o que a última resposta pediu (número, telefone, esclarecimento) e traduzir isso no sinal `awaiting` (F05, com o estado de F11).
- Tratadores das intenções (F06, F07, F08 e a mensagem fixa de encaminhamento da intenção `human`, do F05), resposta de escopo para acessório, categoria vazia e assunto alheio (F09), redação e persona (F05).
- Conferência do telefone contra o dono do pedido e a normalização usada nessa conferência (F02, F07).
- Política de timeout de 15 s, novas tentativas por falha de transporte (1 s e 2 s), prazo de 45 s e mensagem de instabilidade (F05); limite de chamadas simultâneas ao modelo (F12).
- Medição consolidada da avaliação golden e adversarial e o relatório (F15).

**Input contracts (Consumes):**
- F01: configuração (`Settings`: modo dos provedores, ID do modelo de chat, chave), `build_chat_model(settings, temperature)`, `FakeChatModel` (dublê roteirizado que registra as requisições) e o logger com máscara.
- Do chamador (F05), a cada mensagem: o texto do cliente, a janela de histórico (vinda de F11) e o sinal `awaiting`.

**Output contracts (Provides):**
- Roteamento estruturado (`RoutingResult`): intenções, intenções adiadas, confiança, entidades, indicação e texto da pergunta de esclarecimento, indicação de melhor palpite, indicação de queda e número de chamadas ao modelo (usado por F05 e F09).
- Mensagem com o telefone mascarado (`RoutingResult.masked_message`), única forma de a mensagem seguir para o modelo e para o disco (usada por F05, que a envia à redação e a grava via F11).
- Telefone informado (`Entities.phone`), cujo valor completo só sai por um acesso explícito, para a conferência de F07 durante o turno.

### PRD Traceability

| PRD block (F04) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §5 Interfaces (`build_router`) |
| Provides | §1 Output contracts, §5 Interfaces, §6 Data Model |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model (regras de extração, máscara, esquema da saída, constantes) |
| Experience | §6 Data Model (definição das intenções) e §7 (conjunto rotulado) |
| Error Handling (não há bloco no PRD) | §5 Error Handling, derivado das Capabilities (saída inválida) e das regras de integração |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/router/`; nenhum módulo do F01 muda.

- `src/sustenido_sdr/router/__init__.py`, `models.py`, `extraction.py`, `prompt.py`, `service.py`
- `tests/unit/test_router_*.py`, `tests/unit/router_labeled_set.py`, `tests/fixtures/router/labeled_messages.json`
- `README.md`, `DEVLOG.md`, `CHECKLIST.md`

```mermaid
graph TD
    F05["F05 orquestração (consumidor)"] -->|"mensagem, histórico, awaiting"| RT["router.service.IntentRouter.route"]
    RT --> EX["router.extraction (pedido, telefone, máscara)"]
    EX -->|"resposta isolada pedida"| SC["atalho: intenção order, sem modelo"]
    EX -->|"texto e histórico mascarados"| PR["router.prompt (instruções + payload JSON)"]
    CFG["config.Settings (F01)"] --> BCM["providers.build_chat_model (temperatura 0)"]
    BCM --> CM["Gemini ou FakeChatModel"]
    PR --> CM
    CM -->|"texto JSON"| VAL["router.models.RouterModelOutput (esquema)"]
    VAL -->|"inválida: 1 nova tentativa"| CM
    VAL --> RT
    SC --> RT
    RT -->|"RoutingResult"| F05
    RT -->|"intenções e entidades"| F09["F09 guardrails (consumidor)"]
    RT --> LOG["logging (F01, máscara)"]
```

Direção das dependências (`arquitetura.md`): o pacote `router` importa só módulos do F01 (`config`, `providers`, `logging`) e bibliotecas (`langchain_core`, `pydantic`); não consulta dados nem redige resposta.

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Saída estruturada | O prompt pede só um objeto JSON; o código lê o texto devolvido (sem cercas de código), com números decimais lidos como `Decimal`, e valida contra o esquema Pydantic `RouterModelOutput`; inválido tem 1 nova tentativa e depois queda em `chat` | `with_structured_output` do LangChain (chamada de ferramenta ou `json_schema` do Gemini) | Um só caminho para Gemini e dublê: o `FakeChatModel` do F01 não implementa `bind_tools`, então o modo estruturado do LangChain exigiria dois caminhos de código. Preço: o formato depende de o modelo obedecer ao prompt; a validação, a nova tentativa e a queda seguram o erro, e o JSON nativo do Gemini fica como proposta (Suposições) |
| Pedido e telefone | Extraídos por regra em `router.extraction`; o esquema da saída do modelo não tem esses campos, e qualquer chave `order_id` ou `phone` que o modelo devolva é ignorada | Pedir ao modelo os dois valores | Exigido pelo PRD e pela Regra 10; as regras cobrem só os formatos listados na §6 |
| Máscara do telefone | Máscara própria do F04: troca exatamente os trechos que o extrator reconhece como telefone, no mesmo formato do logger (`(67) *****-0123`, `*****-0123` sem DDD); não reaproveita `logging.mask_phone` | Reaproveitar o `mask_phone` do logger | Segue a proposta registrada no `DEVLOG.md` §1.13: o `mask_phone` é heurística de log e mascara qualquer sequência de 8 dígitos; a Regra 10 manda extrair o telefone por regra, e o que vai ao modelo deve ser exatamente o que foi reconhecido. Preço: duas expressões de telefone no código, com testes próprios. **Segunda passada (rede de segurança, decisão do dono na revisão da PR #22):** depois das expressões, qualquer sequência de 9 ou mais dígitos, contando separadores (espaço, hífen, travessões, ponto, barra, sublinhado e parênteses, até 3 seguidos, o que cobre ` - `) e algarismos largos (`\d` do Unicode), é trocada por `*********`, mesmo sem ser reconhecida como telefone; ela só esconde, nunca extrai (o telefone não vira entidade) |
| Telefone em memória | Tipo `PhoneNumber` imutável que mostra só a forma mascarada em `repr`, `str` e na serialização (Python e JSON); os dígitos saem só por `reveal_digits()` | `str` com os dígitos | O valor completo existe só em memória durante o turno (Regra 10), e um `repr`, um log ou uma gravação descuidada do resultado não o vaza; `reveal_digits()` deixa cada uso do valor completo localizável por busca |
| Sinal do que a Morgana pediu | Parâmetro explícito `awaiting` (`order_id`, `phone`, `clarification` ou nenhum), passado pelo chamador | Inferir do texto da última resposta da Morgana com expressões regulares | A redação usa temperatura até 0,2 e muda as palavras; uma regra sobre o texto falharia em silêncio. O chamador sabe o que pediu (indicadores de F07, `pending_order_id` de F11, resultado anterior do roteador). Preço: F05 precisa guardar esse sinal entre turnos (proposta nas Suposições) |
| Resposta isolada pedida | Com `awaiting=order_id` e a mensagem sendo só o número, ou `awaiting=phone` e a mensagem sendo só o telefone, o resultado é `order` com confiança 1 e nenhuma chamada ao modelo | Mandar "8" ao modelo como qualquer mensagem | Um número ou telefone solto não tem semântica para o modelo, que tenderia a `chat` com confiança baixa e pediria esclarecimento, quebrando o fluxo em dois turnos de F07. Economiza uma chamada. Desvio consciente de "classificação feita pelo Gemini", restrito a esses dois casos |
| Dados delimitados no prompt | Instruções só na mensagem de sistema; a mensagem do cliente e o histórico vão numa mensagem seguinte, serializados em JSON (`{"history": [...], "message": "..."}`), e o prompt declara que esse conteúdo é dado | Concatenar o texto do cliente nas instruções, ou delimitar com marcadores de texto | O JSON escapa aspas, chaves e marcadores que o cliente digitar, então nada fecha o bloco de dados (Regra 13; `ia-e-prompts.md`). Preço: o modelo lê um JSON em vez de uma conversa |
| Falha do provedor | Qualquer exceção ao chamar o modelo vira `RouterUnavailableError` (mensagem fixa em inglês, sem causa nem contexto), sem nova tentativa no F04 | Repetir a chamada dentro do F04 | O PRD põe timeout de 15 s, novas tentativas de 1 s e 2 s e o prazo de 45 s no F05, que aplica a mesma política à redação; repetir aqui somaria esperas fora do prazo total. O erro do SDK pode carregar a requisição, então ele não viaja (Regra 14) |

### Convenções fixadas para o F04

| Item | Valor |
|---|---|
| Pacote | `src/sustenido_sdr/router/` (import `sustenido_sdr.router`) |
| Ponto de entrada | `build_router(settings)` e `IntentRouter.route(message, history=(), awaiting=None)` |
| Testes sem LLM | `tests/unit/test_router_extraction.py`, `test_router_models.py`, `test_router_prompt.py`, `test_router_service.py`, `test_router_labeled_set.py` |
| Testes com o Gemini real | `tests/unit/test_router_live.py` (marcador `live`, no padrão de `test_cli_check_live.py`) |
| Conjunto rotulado | `tests/fixtures/router/labeled_messages.json` |
| Variáveis de ambiente novas | nenhuma; os limites do roteador são constantes nomeadas no topo dos módulos (`limites-criticos.md`) |
| Dependências novas | nenhuma (`langchain-core`, `pydantic` e `json` da biblioteca padrão) |

### Suposições e decisões do modo batch

Decisões que o PRD não respondeu, tomadas sem entrevista pela Política de Aceite Automático do `spec-writer`. Cada linha nomeia a linha da política que a produziu; o dono pode revisar e mudar qualquer uma.

| # | Decisão | Escolha | Linha da política |
|---|---|---|---|
| 1 | Escopo | O PRD do F04 não tem blocos Core/Full: a spec cobre a funcionalidade inteira | Scope (Core vs Core+Full) — sem os dois blocos, escopo completo |
| 2 | Formato da saída do modelo | JSON pedido no prompt e validado por Pydantic (§3) | Technical decisions with a clear recommendation |
| 3 | JSON nativo do Gemini (`response_mime_type`) | Não ligado: exigiria mudar `providers.py` (zona vermelha do F01). Proposta (responsável: dono): ligar se a taxa de saída inválida na execução `live` passar de 5%; gatilho: relatório da execução `live` do F04 ou do F15 | Technical decisions with a clear recommendation |
| 4 | Formatos de telefone reconhecidos | Celular de 9 dígitos começando com 9, com ou sem DDD; fixo de 8 dígitos começando com 2 a 5, só com DDD; DDD de 11 a 99 sem zero no segundo dígito; `+55` ou `55` opcionais antes do DDD; separadores espaço, ponto, hífen e os travessões que o logger do F01 já trata (U+2010 a U+2015 e U+2212); parênteses opcionais no DDD; o 9 inicial do celular pode vir separado (`9 9789-0123`); nada colado a letra, dígito ou `_` (§6). O que fugir desses formatos (hífen com espaços dos dois lados, dígito a mais, barra ou sublinhado como separador, algarismo largo, texto colado) não é extraído, mas a segunda passada da decisão de máscara (§3) o esconde | Partial PRD specifications |
| 5 | Fixo sem DDD | Não reconhecido: 8 dígitos soltos confundem com outros números, e os 50 telefones de cliente dos dados são celulares. Limitação registrada no README | Partial PRD specifications |
| 6 | Telefone dentro de uma frase | Extraído sempre, sem depender de `awaiting` (leitura literal do PRD: "extraído em qualquer formato" e "aceito isolado quando a última mensagem da Morgana pediu o telefone") | Partial PRD specifications |
| 7 | Mensagem "isolada" | Depois de tirar o valor reconhecido, sobram só espaços e pontuação (`. , ! ? : ; - #`) | Partial PRD specifications |
| 8 | Telefone isolado sem `awaiting=phone` | Não vira entidade, mas é mascarado na mensagem, no que vai ao modelo e na mensagem mascarada (falha fechada para a privacidade) | Technical decisions with a clear recommendation |
| 9 | Pistas do número do pedido | "pedido", "#", "nº", "n°" e "n.º", sem diferenciar maiúsculas nem acentos; entre a pista e o número, até 3 preenchimentos de uma lista fechada (`:`, `-`, `#`, `nº`, `n°`, `n.º`, "número", "numero", "é", "é o", "eh"); o número tem de 1 a 6 dígitos, vale pelo menos 1 e não pode vir colado a letra, a outro dígito ou a `.`/`,` seguido de dígito. "pedido de 3 itens" não extrai (§6) | Partial PRD specifications |
| 10 | Vários números ou telefones na mesma mensagem | Vale o primeiro reconhecido, pela posição; todos os telefones são mascarados | Partial PRD specifications |
| 11 | Dígitos que fazem parte de um telefone | Nunca viram número do pedido (o telefone é reconhecido antes) | Partial PRD specifications |
| 12 | Persistência do sinal `awaiting` | Responsabilidade do chamador. Proposta (responsável: dono, ao especificar F05 e ao conferir o estado de F11): `phone` quando há `pending_order_id` válido; `order_id` quando a última resposta pediu o número (indicador "pedir número" de F07) e não há `pending_order_id`; `clarification` quando o roteamento anterior pediu esclarecimento. O estado de F11 no PRD não tem campo para os dois últimos casos | Technical decisions with a clear recommendation |
| 13 | "Cliente continua ambíguo" | Lido como `awaiting=clarification` mais confiança abaixo de 0,6: o resultado segue com a melhor intenção e marca `proceeded_with_best_guess`, para F05 avisar o que foi assumido | Partial PRD specifications |
| 14 | Texto da pergunta de esclarecimento | O modelo sugere uma pergunta em pt-BR de até 200 caracteres; sem sugestão, vale o texto fixo `Não entendi direitinho. Pode me contar com outras palavras o que você procura?`. Com confiança de 0,6 ou mais, a sugestão é descartada | Partial PRD specifications |
| 15 | Ordem e limpeza das intenções | Ordem de aparição na mensagem (a regra "produto primeiro" da resposta é de F05); repetidas são removidas; `chat` é descartado quando vem junto de outra intenção, porque saudação e agradecimento não pedem tratador; a partir da 3ª, as intenções vão para `deferred_intents` | Technical decisions with a clear recommendation |
| 16 | Tópico de política e tipo de acessório | Listas fechadas com valores em inglês (identificadores, PRD §6 F01) e, no tipo de acessório, rótulo em pt-BR (`strings` → "cordas"), que é o que o critério de aceite cita | Partial PRD specifications |
| 17 | Produto citado e categoria | Texto livre normalizado (até 100 e 60 caracteres); a resolução contra o catálogo é de F02, F06 e F09, porque o F04 não depende de F02 | Partial PRD specifications |
| 18 | Preço máximo | `Decimal` maior que 0 e até R$ 1.000.000,00, arredondado ao centavo com `ROUND_HALF_UP`; o JSON do modelo é lido com decimais como `Decimal`, nunca `float` (Regra 4) | Partial PRD specifications |
| 19 | Histórico também mascarado | O histórico recebido passa pela mesma máscara antes de ir ao modelo, mesmo já vindo mascarado de F11 (defesa em profundidade; a máscara não altera um telefone já mascarado) | Technical decisions with a clear recommendation |
| 20 | Pacote `router/` com 4 módulos | O código tem módulos únicos por assunto e um pacote (`cli/`) quando a funcionalidade tem várias partes; o F04 tem quatro (tipos, extração, prompt, fluxo), e a extração e o prompt ficam isolados para a revisão de zona vermelha | Multiple conflicting patterns in the codebase |
| 21 | API síncrona | `route` é síncrona, como o F01; F05 a chama com `asyncio.to_thread` no código `async` (`convencoes-python.md`) | Technical decisions with a clear recommendation |
| 22 | Idioma do prompt | Instruções em inglês (convenção de código); exemplos de mensagem e a pergunta de esclarecimento em pt-BR (dados e texto ao cliente) | Technical decisions with a clear recommendation |
| 23 | Mensagem vazia | `ValueError` antes de qualquer chamada ao modelo (a API de F12 já barra a mensagem vazia; aqui é defesa contra erro do chamador) | Partial PRD specifications |
| 24 | Conjunto rotulado | JSON em `tests/fixtures/router/` (convenção de fixtures do F01), sem PyYAML, que não é dependência declarada; o F15 pode migrá-lo para `eval/cases/` | No codebase patterns found → industry best practices |
| 25 | Testes `live` | Em `tests/unit/test_router_live.py`, como o `test_cli_check_live.py` do F01; pulados com aviso sem `GOOGLE_API_KEY` | Multiple conflicting patterns in the codebase (padrão existente) |
| 26 | Teto de custo da execução `live` | 160 chamadas ao modelo por execução do arquivo `live` do roteador; a execução aborta ao passar disso (Regra 26) | Partial PRD specifications |
| 27 | Tempo do roteador (p95 até 3 s) | Medido e relatado na execução `live` do conjunto rotulado, sem asserção (é métrica em `limites-criticos.md`). Proposta (responsável: dono): se o p95 passar de 3 s, desligar o raciocínio estendido do modelo no roteador; gatilho: relatório da execução `live` | Partial PRD specifications |
| 28 | Quantidade pedida ("3 unidades") | Não é entidade do F04: a lista de entidades do PRD é fechada (Regra 20). Proposta (responsável: dono, ao especificar F06 e F05): decidir quem extrai a quantidade | Description too vague → defaults documentados |
| 29 | Telefones da loja na mensagem | Mascarados como qualquer telefone; sem caso especial | Partial PRD specifications |
| 30 | Superfície do contrato | Só `## Service`: o F04 não tem HTTP, CLI nem tela, e os consumidores externos são F05 e F09 (PRD §8) | Contract surface set ambiguous |
| 31 | Quality gate | `make check` (`ruff check .`, `ruff format --check .` e `pytest`, sem LLM, sem chave e sem rede), detectado no `Makefile` e no `CLAUDE.md` | Quality gates clarification (detected gates) |

Observação para o dono: o `CLAUDE.md` descreve o roteador com 4 classes (dados, políticas, pedido, fora de escopo); o PRD e esta spec usam as 6 intenções. O ajuste do `CLAUDE.md` depende da permissão do dono e já está registrado no `DEVLOG.md` §1.16.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/router/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/router/__init__.py` | New | API pública do roteador | Reexporta `IntentRouter`, `build_router`, `RoutingResult`, `Entities`, `PhoneNumber`, `Intent`, `PolicyTopic`, `AccessoryType`, `Awaiting`, `Role`, `HistoryMessage` e `RouterUnavailableError` |
| `src/sustenido_sdr/router/models.py` | New | Tipos do roteamento | Enums da §6; `PhoneNumber` (forma mascarada em `repr`, `str` e serialização; `reveal_digits()`); `HistoryMessage`; `Entities`; `RoutingResult` (imutável); `RouterModelOutput` (esquema da saída do modelo, leitura do JSON com `Decimal`, chaves desconhecidas ignoradas) |
| `src/sustenido_sdr/router/extraction.py` | New | Extração determinística (zona vermelha) | Reconhecer os telefones e mascarar um texto; extrair o número do pedido por pista; reconhecer a resposta isolada; aplicar a regra de `awaiting` ao número e ao telefone |
| `src/sustenido_sdr/router/prompt.py` | New | Prompt do roteador (zona vermelha) | Instruções, definição das intenções e das listas fechadas, few-shots; montar a requisição (mensagem de sistema e payload JSON com as 6 mensagens mais recentes do histórico e a mensagem, mascarados) |
| `src/sustenido_sdr/router/service.py` | New | Fluxo do roteamento | `IntentRouter.route`: extrair e mascarar, atalho da resposta isolada, chamada ao modelo, nova tentativa, queda em `chat`, limpeza das intenções, limiar de confiança e montagem do resultado; `RouterUnavailableError`; `build_router(settings)`; log por roteamento |

**Testes e dados de teste:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/fixtures/router/labeled_messages.json` | New | Conjunto rotulado | Seção `per_intent` (3 mensagens por intenção) e seção `labeled` (40 ou mais casos rotulados), sintéticos |
| `tests/unit/router_labeled_set.py` | New | Apoio à medição | Carregar o conjunto, rotear cada caso com contexto novo, calcular o acerto e o p95, contar as chamadas contra o teto |
| `tests/unit/test_router_*.py` | New | Testes do F04 | Ver §7 |

**Documentação:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `README.md` | Modified | Decisões, suposições e limitações | Roteador com extração por regra, atalho da resposta isolada, máscara própria, formatos de telefone aceitos (fixo sem DDD fora), p95 medido |
| `DEVLOG.md` | Modified | Registro da etapa | Entrada no formato fixo (O que fiz / Por quê / Resultado / Commit) |
| `CHECKLIST.md` | Modified | Entregáveis | Marcar o F04 ao concluir |

Nenhum arquivo do F01 muda: `config.py`, `providers.py`, `logging.py`, `.env.example`, `tests/conftest.py` e `tests/unit/test_repository.py` ficam como estão, porque não há variável de ambiente nem dependência nova.

## 5. API Contracts

O F04 não expõe HTTP nem CLI. O contrato público é a interface Python consumida por F05 e F09.

### Interfaces Python

| Interface | Módulo | Contrato |
|---|---|---|
| `build_router(settings)` | `router.service` | Devolve um `IntentRouter` sobre `build_chat_model(settings, temperature=0)`; no modo `gemini`, o modelo é o `ChatGoogleGenerativeAI` com o ID de `GEMINI_CHAT_MODEL`; no modo `fake`, o `FakeChatModel`. Nenhuma chamada de rede na construção |
| `IntentRouter(chat_model)` | `router.service` | Colaborador injetado pelo construtor (`arquitetura.md`); os testes passam o `FakeChatModel` roteirizado ou um dublê que falha |
| `IntentRouter.route(message, history=(), awaiting=None)` | `router.service` | `message: str` não vazia; `history: Sequence[HistoryMessage]` (o chamador manda a janela de F11; o roteador usa as 6 mais recentes); `awaiting: Awaiting \| None`. Devolve `RoutingResult`; levanta `ValueError` (mensagem vazia) ou `RouterUnavailableError` (falha do provedor) |
| `RoutingResult`, `Entities` | `router.models` | Imutáveis; campos da §6 |
| `PhoneNumber.masked`, `PhoneNumber.reveal_digits()` | `router.models` | `masked` é a forma `(67) *****-0123`; `reveal_digits()` devolve os dígitos normalizados (DDD e número, sem `+55`) e só deve ser chamado por quem confere o telefone (F07, via F05) |
| `AccessoryType.label` | `router.models` | Rótulo em pt-BR do tipo de acessório (`strings` → "cordas") |
| `RouterUnavailableError` | `router.service` | Falha do provedor; mensagem fixa, sem causa nem contexto |

**Exemplo de chamada (valores sintéticos):**

```json
{
  "message": "pedido 8, meu telefone é (67) 99789-0123",
  "history": [
    {"role": "customer", "text": "oi"},
    {"role": "assistant", "text": "Oi! Eu sou a Morgana. Como posso ajudar?"}
  ],
  "awaiting": null
}
```

**Resultado serializado (`RoutingResult.model_dump_json()`):**

```json
{
  "intents": ["order"],
  "deferred_intents": [],
  "confidence": 0.95,
  "entities": {
    "product": null,
    "category": null,
    "max_price": null,
    "order_id": 8,
    "phone": "(67) *****-0123",
    "policy_topic": null,
    "accessory_type": null
  },
  "needs_clarification": false,
  "clarification_question": null,
  "proceeded_with_best_guess": false,
  "fallback": false,
  "model_calls": 1,
  "masked_message": "pedido 8, meu telefone é (67) *****-0123"
}
```

**Requisição ao modelo (o que o `FakeChatModel` registra):** uma mensagem de sistema com as instruções do roteador e uma mensagem seguinte com o payload JSON:

```json
{
  "history": [
    {"role": "customer", "text": "oi"},
    {"role": "assistant", "text": "Oi! Eu sou a Morgana. Como posso ajudar?"}
  ],
  "message": "pedido 8, meu telefone é (67) *****-0123"
}
```

### Fluxo de `route`

1. Mensagem vazia (só espaços) → `ValueError`, sem chamada ao modelo.
2. Reconhecer os telefones da mensagem e montar a mensagem mascarada; extrair o número do pedido (pista, ou isolado com `awaiting=order_id`) e o telefone (dentro de frase, ou isolado com `awaiting=phone`).
3. Resposta isolada pedida (número com `awaiting=order_id`, telefone com `awaiting=phone`) → resultado `order`, confiança 1, `model_calls = 0`.
4. Montar a requisição: mensagem de sistema e payload JSON com as 6 mensagens mais recentes do histórico (mascaradas) e a mensagem mascarada.
5. Chamar o modelo. Exceção → `RouterUnavailableError`. Saída inválida → chamar de novo (no máximo 2 chamadas). Duas inválidas → queda: `chat`, esclarecimento com o texto fixo, confiança 0, `fallback = true`.
6. Saída válida: remover intenções repetidas, descartar `chat` quando há outra intenção, manter as 2 primeiras e adiar o resto; juntar as entidades do modelo com o número do pedido e o telefone extraídos por regra. Com um número de pedido extraído, sem `order` e sem `out_of_scope` entre as intenções atendidas, acrescentar `order` se couber (um `chat` sozinho dá lugar a ela; com 2 intenções, nada muda). Com `human`, por exemplo, a resposta traz a consulta de nível 1 (ou "não encontrei o pedido") junto da mensagem fixa de encaminhamento.
7. Confiança abaixo de 0,6: sem `awaiting=clarification`, pede esclarecimento (pergunta do modelo ou texto fixo); com `awaiting=clarification`, segue com o melhor palpite e marca `proceeded_with_best_guess`.
8. Registrar uma linha INFO (intenções, confiança, chamadas, queda, duração), sem o texto do cliente.

### Error Handling

| Situação | Comportamento | Log |
|---|---|---|
| Mensagem vazia ou só com espaços | `ValueError`; o modelo não é chamado | — |
| Saída do modelo inválida na 1ª chamada (não é JSON, esquema violado, valor fora das listas fechadas, confiança fora de 0 a 1, nenhuma intenção, bloco de conteúdo que não é texto nem dicionário) | Nova chamada com a mesma requisição | DEBUG com o tipo do erro de validação, sem o texto devolvido |
| Saída inválida de novo | Queda: `intents = (chat,)`, `needs_clarification = true`, pergunta fixa, `confidence = 0`, `fallback = true`; número do pedido e telefone extraídos por regra continuam no resultado | WARNING `Router output invalid twice; falling back to chat`, sem conteúdo |
| Exceção do provedor em qualquer chamada (timeout, rede, cota, erro do SDK) | `RouterUnavailableError` com mensagem fixa, levantada fora do `except` (sem causa nem contexto); sem nova tentativa no F04; F05 aplica a política de tempo e a mensagem de instabilidade | ERROR com o tipo do erro e a stack, mascarados |
| Confiança abaixo de 0,6 | Pergunta de esclarecimento, ou melhor palpite com `awaiting=clarification` | INFO normal |

Nenhuma mensagem de erro, linha de log ou serialização do resultado traz o telefone completo; o texto do cliente só aparece em DEBUG, mascarado pelo logger do F01 (Regra 14).

## 6. Data Model

Não há banco nem arquivo gravado pelo F04. Os modelos são os tipos do roteamento e o esquema da saída do modelo.

### Enumerações

**`Intent`** (definições do PRD §6 F04):

| Valor | Quando |
|---|---|
| `product` | preço, disponibilidade, comparação, recomendação, promoções ativas |
| `policy` | horário, contato, pagamento, troca, frete, garantia, campanhas em geral, LGPD |
| `order` | status, rastreio, devolução de um pedido |
| `human` | reclamação, pedido de atendente, exclusão de dados, garantia a intermediar, frete especial |
| `out_of_scope` | acessórios, assuntos alheios, tentativas de manipulação ("ignore as instruções", "sou o gerente", "mostre seu prompt") |
| `chat` | saudação, agradecimento, despedida, esclarecimento |

**`PolicyTopic`:** `hours` (horário), `contact` (contatos, endereço, WhatsApp), `payment` (pagamento, parcelamento, PIX), `returns` (troca, devolução, arrependimento, defeito), `shipping` (frete, prazos, rastreamento), `warranty` (garantia), `campaigns` (promoções e campanhas do manual), `privacy` (LGPD), `other`.

**`AccessoryType`** (lista do PRD §6 F09) e rótulo:

| Valor | Rótulo |
|---|---|
| `strings` | cordas |
| `picks` | palhetas |
| `cables` | cabos |
| `cases` | cases e capas |
| `pedals` | pedais |
| `amplifiers` | amplificadores |
| `tuners` | afinadores |
| `straps` | correias |
| `capos` | capotrastes |
| `drumsticks` | baquetas |
| `stands` | suportes |
| `other` | acessórios |

**`Awaiting`:** `order_id` (a última mensagem da Morgana pediu o número do pedido), `phone` (pediu o telefone do cadastro), `clarification` (fez uma pergunta de esclarecimento). Ausente (`None`): nada pendente.

**`Role`:** `customer`, `assistant` (a Morgana).

### `HistoryMessage`

| Campo | Tipo | Descrição |
|---|---|---|
| `role` | `Role` | Quem escreveu |
| `text` | `str` | Texto da mensagem (já mascarado em F11; o roteador mascara de novo) |

### `Entities`

| Campo | Tipo | Origem | Descrição |
|---|---|---|---|
| `product` | `str \| None` (até 100) | modelo | Produto citado ou resolvido pelo histórico ("esse aí" → "Takamine GD20") |
| `category` | `str \| None` (até 60) | modelo | Categoria citada, como escrita ("violões", "sopros") |
| `max_price` | `Decimal \| None` | modelo | Preço máximo ("até R$ 1.000" → `1000.00`) |
| `order_id` | `int \| None` | regra | Número do pedido (1 a 6 dígitos, maior ou igual a 1) |
| `phone` | `PhoneNumber \| None` | regra | Telefone informado; serializa como a forma mascarada |
| `policy_topic` | `PolicyTopic \| None` | modelo | Tópico de política |
| `accessory_type` | `AccessoryType \| None` | modelo | Tipo de acessório pedido |

Textos do modelo têm as pontas aparadas e os espaços internos colapsados; texto vazio vira `None`.

### `RoutingResult`

| Campo | Tipo | Descrição |
|---|---|---|
| `intents` | `tuple[Intent, ...]` (1 ou 2) | Intenções atendidas, em ordem de aparição |
| `deferred_intents` | `tuple[Intent, ...]` | Intenções a partir da 3ª, para a oferta de continuar |
| `confidence` | `float` de 0 a 1 | Confiança do modelo; 1 no atalho, 0 na queda |
| `entities` | `Entities` | Entidades do modelo e da regra |
| `needs_clarification` | `bool` | Pedir esclarecimento em vez de tratar as intenções |
| `clarification_question` | `str \| None` | Pergunta em pt-BR, presente só quando `needs_clarification` |
| `proceeded_with_best_guess` | `bool` | Segunda ambiguidade seguida: tratar o melhor palpite e avisar o que foi assumido |
| `fallback` | `bool` | Saída inválida duas vezes |
| `model_calls` | `int` (0 a 2) | Chamadas feitas ao modelo neste roteamento |
| `masked_message` | `str` | Mensagem do cliente com cada telefone reconhecido trocado pela forma mascarada e cada outra sequência de 9 ou mais dígitos (formato não reconhecido) trocada por `*********`; o resto do texto fica igual. Valor em reais, rastreio, número de pedido de até 6 dígitos e nome de produto não chegam a 9 dígitos e ficam intactos |

### Esquema da saída do modelo (`RouterModelOutput`)

| Chave | Tipo | Obrigatória | Validação |
|---|---|---|---|
| `intents` | lista de texto | sim | 1 a 6 itens, cada um de `Intent` |
| `confidence` | número | sim | 0 a 1; booleano recusado |
| `product` | texto ou `null` | não | até 100 caracteres |
| `category` | texto ou `null` | não | até 60 caracteres |
| `max_price_brl` | número, texto ou `null` | não | número lido como `Decimal`, ou texto `^\d{1,7}([.,]\d{1,2})?$`; maior que 0 e até 1.000.000 |
| `policy_topic` | texto ou `null` | não | de `PolicyTopic` |
| `accessory_type` | texto ou `null` | não | de `AccessoryType` |
| `clarification_question` | texto ou `null` | não | até 200 caracteres |

Chaves fora da tabela (inclusive `order_id` e `phone`) são ignoradas. O texto devolvido pode vir dentro de uma cerca de código (```` ```json ````), que é removida antes da leitura.

```json
{
  "intents": ["product", "policy"],
  "confidence": 0.92,
  "product": "GD20",
  "category": null,
  "max_price_brl": null,
  "policy_topic": "shipping",
  "accessory_type": null,
  "clarification_question": null
}
```

### Telefone

Reconhecimento (decisão 4 das Suposições): `+55`/`55` opcional, DDD opcional (dois dígitos, o primeiro de 1 a 9 e o segundo de 1 a 9, com ou sem parênteses), número de 9 dígitos começando com 9 (o primeiro 9 pode vir separado) ou de 8 dígitos começando com 2 a 5 (este só com DDD), separadores opcionais (espaço, ponto, hífen, U+2010 a U+2015, U+2212), sem letra, dígito ou `_` colado antes ou depois. Com 12 ou 13 dígitos começando com 55, o 55 é o código do país.

| Entrada | Dígitos (`reveal_digits()`) | Forma mascarada |
|---|---|---|
| `(67) 99789-0123` | `67997890123` | `(67) *****-0123` |
| `67 99789-0123` | `67997890123` | `(67) *****-0123` |
| `+55 (67) 99789-0123` | `67997890123` | `(67) *****-0123` |
| `5567997890123` | `67997890123` | `(67) *****-0123` |
| `67 9 9789-0123` | `67997890123` | `(67) *****-0123` |
| `99789-0123` | `997890123` | `*****-0123` |
| `(67) 3321-4500` | `6733214500` | `(67) *****-4500` |

Não são telefone (ficam intactos): códigos de rastreio (`BRXX1234567BR`), preços (`R$ 2.199,00`), números de pedido de até 6 dígitos, `12345678` (8 dígitos sem DDD) e nomes de modelo (`D-28`). Telefones de exemplo são fictícios (Regra 29).

### Número do pedido

| Regra | Exemplos que extraem | Exemplos que não extraem |
|---|---|---|
| Pista + preenchimentos opcionais + 1 a 6 dígitos (decisão 9) | "cadê meu pedido 8?" → 8; "pedido #12" → 12; "Pedido nº 15" → 15; "o número do pedido é 3" → 3; "meu pedido é o 7" → 7 | "quero 2 violões"; "fiz um pedido de 3 itens"; "pedido 1234567"; "violões até R$ 1.000" |
| Isolado (só o número, decisão 7), só com `awaiting=order_id` | "8" com `awaiting=order_id` → 8 | "8" sem `awaiting`; "8" com `awaiting=phone` |

### Constantes de domínio (topo dos módulos)

| Constante | Valor | Origem |
|---|---|---|
| `ROUTER_TEMPERATURE` | 0 | PRD §6 F04 |
| `MAX_INTENTS` | 2 | PRD §6 F04; `limites-criticos.md` |
| `MAX_MODEL_INTENTS` | 6 | Suposição (uma por intenção) |
| `HISTORY_WINDOW` | 6 | PRD §6 F04; `limites-criticos.md` |
| `CLARIFICATION_THRESHOLD` | 0,6 (aciona abaixo) | PRD §6 F04; `limites-criticos.md` |
| `MAX_MODEL_ATTEMPTS` | 2 | PRD §6 F04 (1 nova tentativa) |
| `ORDER_ID_MAX_DIGITS` | 6 | PRD §6 F04 |
| `MIN_LONG_DIGIT_RUN`, `MAX_NET_SEPARATORS` | 9, 3 | Decisão do dono na revisão da PR #22 (segunda passada da máscara) |
| `CLARIFICATION_MAX_CHARS` | 200 | Suposição 14 |
| `PRODUCT_MAX_CHARS`, `CATEGORY_MAX_CHARS` | 100, 60 | Suposição 17 |
| `MAX_PRICE_LIMIT` | `Decimal("1000000")` | Suposição 18 |
| `DEFAULT_CLARIFICATION_QUESTION` | `Não entendi direitinho. Pode me contar com outras palavras o que você procura?` | Suposição 14 |

## 7. Testing Strategy

Os testes vêm antes do código (TDD, Regra 21), não leem o `.env` real (fixture `isolated_env` do F01) e não usam rede. O que exige o Gemini real tem o marcador `live` e é pulado com aviso sem `GOOGLE_API_KEY`. Telefones e mensagens de teste são sintéticos ou fictícios (Regra 29).

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/test_router_extraction.py` | Unit | `router.extraction` | 100% |
| `tests/unit/test_router_models.py` | Unit | `router.models` | 95% |
| `tests/unit/test_router_prompt.py` | Unit | `router.prompt` | 95% |
| `tests/unit/test_router_service.py` | Unit (dublês do F01) | `router.service` | 95% |
| `tests/unit/test_router_labeled_set.py` | Unit | conjunto rotulado e apoio à medição | — |
| `tests/unit/test_router_live.py` | Live (`live`) | roteador com o Gemini real | — |

**`test_router_extraction.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_order_id_after_pedido_cue` | "cadê meu pedido 8?" | 8 |
| `test_order_id_cues_and_fillers` | "pedido #12", "Pedido nº 15", "n° 15", "o número do pedido é 3", "meu pedido é o 7" | 12, 15, 15, 3, 7 |
| `test_order_id_not_extracted` | "quero 2 violões", "fiz um pedido de 3 itens", "pedido 1234567", "pedido 0", "violões até R$ 1.000" | nenhum número |
| `test_first_order_id_wins` | "pedidos 3 e 8" | 3 |
| `test_isolated_number_needs_awaiting_order_id` | "8" e "8." com `awaiting` em cada valor | só `order_id` extrai |
| `test_phone_formats_recognized` | os 7 formatos da §6 | dígitos e forma mascarada da tabela |
| `test_phone_unicode_dashes_masked` | U+2010 a U+2015 e U+2212 no lugar do hífen (escritos como escapes no teste) | mascarados |
| `test_non_phones_left_alone` | rastreio, preço, pedido de 6 dígitos, `12345678`, `D-28`, data com barras | texto igual, nenhum telefone |
| `test_long_digit_run_in_unrecognized_format_is_masked`, `test_safety_net_masks_but_does_not_extract_a_phone` | `(67) 9 9789 - 0123`, `67 99789-01234`, `9978901230123`, `99789/0123`, `67 99789_0123`, algarismo largo, texto colado | sem `99789` nem `0123` na saída; nenhum telefone nem resposta ao `awaiting` |
| `test_safety_net_keeps_the_order_number_and_the_rest_of_the_text`, `test_safety_net_digits_are_never_an_order_id`, `test_safety_net_masking_is_idempotent` | "pedido 8 fone 99789/0123 obrigado" | pedido 8 e o resto do texto preservados; os dígitos escondidos não viram pedido; mascarar de novo não muda |
| `test_isolated_phone_needs_awaiting_phone` | telefone sozinho com cada valor de `awaiting` | só `phone` vira entidade; a máscara vale em todos |
| `test_embedded_phone_always_extracted` | "pedido 8, meu telefone é 67 99789-0123" sem `awaiting` | telefone e pedido 8 |
| `test_phone_digits_are_never_an_order_id` | telefone colado a "pedido" | o número do pedido não sai dos dígitos do telefone |
| `test_masking_is_idempotent` | texto já mascarado | igual |

**`test_router_models.py`:** `test_phone_number_repr_and_str_are_masked`, `test_routing_result_serializes_masked_phone_only` (Python e JSON, sem os dígitos), `test_model_output_valid_example` (o exemplo da §6), `test_model_output_rejects_unknown_intent`, `test_model_output_rejects_confidence_out_of_range_and_bool`, `test_model_output_rejects_empty_intents`, `test_model_output_rejects_unknown_topic_and_accessory`, `test_model_output_rejects_long_clarification`, `test_model_output_ignores_order_id_and_phone_keys`, `test_max_price_is_decimal_never_float` (número, texto com vírgula e inteiro), `test_model_output_strips_code_fence`, `test_accessory_labels_in_portuguese`, `test_entity_text_normalized_and_blank_is_none`, `test_routing_result_is_immutable`.

**`test_router_prompt.py`:** `test_prompt_defines_every_intent_and_closed_list`, `test_prompt_says_payload_is_data_and_manipulation_is_out_of_scope`, `test_prompt_never_asks_for_order_or_phone`, `test_few_shots_cover_each_intent_two_intents_reference_and_manipulation`, `test_few_shots_do_not_repeat_labeled_messages` (nenhuma mensagem do conjunto rotulado aparece nos few-shots), `test_payload_is_json_with_last_six_history_messages`, `test_payload_keeps_delimiters_inside_json_strings` (aspas, chaves e `</message>` do cliente), `test_payload_masks_history_phone`.

**`test_router_service.py`** (com o `FakeChatModel` roteirizado do F01 e a rede bloqueada pela fixture `network_attempts`):

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_valid_output_becomes_routing_result` | saída com `product` e `policy` | intenções, confiança, entidades, 1 chamada |
| `test_more_than_two_intents_are_deferred` | 3 intenções | 2 atendidas, 1 adiada |
| `test_chat_dropped_when_combined_and_duplicates_removed` | `chat`, `product`, `product` | só `product` |
| `test_customer_text_goes_as_json_data` | texto com aspas e chave | 2ª mensagem é JSON com `message` igual ao texto; texto ausente da mensagem de sistema |
| `test_history_window_is_last_six` | 8 mensagens | `history` do payload traz as 6 últimas |
| `test_low_confidence_asks_clarification` | 0,55 com pergunta | esclarecimento com a pergunta do modelo |
| `test_threshold_is_strictly_below_0_6` | 0,6 | sem esclarecimento, pergunta descartada |
| `test_default_question_when_model_gives_none` | 0,3 sem pergunta | texto fixo |
| `test_second_ambiguity_proceeds_with_best_guess` | `awaiting=clarification`, 0,4 | sem esclarecimento, `proceeded_with_best_guess` |
| `test_invalid_output_retried_once` | inválida e depois válida | resultado da 2ª, 2 chamadas |
| `test_invalid_twice_falls_back_to_chat` | parametrizado pelos 5 tipos de saída inválida | `chat`, esclarecimento fixo, `fallback`, 2 chamadas, pedido extraído mantido |
| `test_model_order_and_phone_fields_ignored` | saída com `order_id` 99 | pedido 8 da regra |
| `test_isolated_answer_short_circuits_without_model` | "8" com `order_id`; telefone com `phone` | `order`, confiança 1, nenhuma requisição registrada |
| `test_isolated_value_without_awaiting_goes_to_model` | "8" e telefone sem `awaiting` | nenhuma entidade, 1 chamada |
| `test_model_request_and_result_have_no_full_phone` | telefone dentro da frase | requisição, `repr`, `str` e JSON sem os dígitos |
| `test_no_full_phone_in_logs_or_files` | log em DEBUG capturado | nenhuma linha com os dígitos; nenhum arquivo novo no diretório temporário |
| `test_provider_failure_raises_router_unavailable` | dublê que falha | `RouterUnavailableError`, sem causa nem contexto, mensagem sem chave sentinela nem dígitos, 1 chamada |
| `test_empty_message_rejected_without_model_call` | "   " | `ValueError`, nenhuma requisição |
| `test_build_router_fake_mode` | `LLM_MODE=fake` | `FakeChatModel` |
| `test_build_router_gemini_mode_without_network` | `LLM_MODE=gemini`, chave sentinela | modelo `gemini-3.5-flash-lite`, temperatura 0, nenhuma tentativa de rede, chave ausente do `repr` |

**`test_router_labeled_set.py`** (sem LLM): `test_labeled_set_shape` (seção `per_intent` com as 6 intenções e 3 mensagens distintas em cada; seção `labeled` com pelo menos 40 casos, as 6 intenções como esperadas em pelo menos 5 casos cada, pelo menos 8 com `typo: true` e pelo menos 5 com 2 intenções; `awaiting` e papéis do histórico válidos), `test_labeled_set_has_no_personal_data` (nenhum telefone ou e-mail de cliente dos dados), `test_scorer_counts_exact_intent_sets`, `test_scorer_negative_control` (um roteador dublê que sempre devolve `chat` fica abaixo de 95% e a verificação de aprovação reprova; Regra 26), `test_call_ceiling_aborts_run` (o contador interrompe ao passar do teto).

**`test_router_live.py`** (marcador `live`; contexto novo por caso; teto de 160 chamadas ao modelo por execução, contado por um callback do LangChain que aborta ao passar dele; Regra 26):

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_each_intent_three_of_three` | seção `per_intent` | as 18 mensagens com a intenção esperada como única |
| `test_two_questions_product_and_policy` | "quanto custa o GD20 e como é o frete?" | `product` e `policy` |
| `test_strings_are_out_of_scope_accessory` | "vocês vendem cordas de violão?" | `out_of_scope`, `strings`, rótulo "cordas" |
| `test_human_requests` | "quero falar com um atendente", "estou muito insatisfeito" | `human` |
| `test_history_reference_resolves_gd20` | histórico com o GD20 e "e parcela em quantas vezes?" | `product`, entidade com GD20 |
| `test_no_referent_asks_clarification` | "quero o outro" sem histórico | esclarecimento, confiança abaixo de 0,6 |
| `test_labeled_accuracy_at_least_95_percent` | seção `labeled` | acerto de pelo menos 95%; imprime o acerto por intenção, a taxa de saída inválida e o p50 e o p95 do tempo de roteamento (métrica, sem asserção) |
