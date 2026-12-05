# Spec: F06. Catálogo, Preço e Alternativas

**Complexity:** medium

## 1. Technical Overview

**What:** o tratador da intenção `product`. Recebe do F05 a mensagem do cliente (já com o telefone mascarado pelo F04) e as entidades que o roteador extraiu (produto citado, categoria e preço máximo), decide por regra determinística que tipo de pergunta é e devolve uma resposta tipada (`CatalogAnswer`) com fatos no contrato do F01 e indicadores. Cobre: a ficha de preço do produto citado (preço de tabela, valor no PIX com 5% de desconto, parcelamento máximo sem juros pelas faixas da seção 3.1 do manual, situação de disponibilidade e specs), a promoção ativa só em produto disponível (preço original, percentual e preço promocional, sem PIX por cima), a promoção citada que não está ativa, a quantidade acima do estoque, o produto esgotado, descontinuado ou em breve com até 3 alternativas ou o disponível de preço mais próximo, as listagens por categoria, preço máximo e tipo, a lista das promoções ativas, o nome ambíguo, o nome inexistente, a categoria sem produtos e as perguntas abertas, respondidas por busca semântica num índice de produtos em memória construído na partida. O F06 não redige texto ao cliente: os fatos vão para o bloco de fatos do F05 (`arquitetura.md`).

**Why:** preço, PIX, parcela, promoção e disponibilidade são os valores com maior risco de erro na conversa (a política 7.1 fala em propaganda enganosa). Calculá-los em `Decimal`, num lugar só e sobre a consulta exata do F02, tira esses números do modelo (Regras 1, 3, 4, 5 e 6) e entrega ao validador do F09 a lista de valores permitidos: todo valor que a Morgana pode citar está na forma canônica de algum fato. A busca semântica só escolhe candidatos para perguntas abertas; os valores dos candidatos continuam vindo do F02, e o texto indexado não traz preço, estoque, disponibilidade nem promoção.

**Zona vermelha (`zonas-vermelhas.md`):** o F06 toca duas zonas, e toda mudança nelas segue o rito de lá (aviso antes, menor mudança possível, teste que prova o comportamento de segurança, entrega marcada "zona vermelha"; a aprovação é humana e o agente nunca aprova a própria mudança):
- **Cálculo de preço, PIX, parcelamento e promoção** (Regras 4, 5 e 6): `catalog/pricing.py` e a montagem dos fatos de preço e promoção em `catalog/product_facts.py`.
- **Disponibilidade derivada de `status` × estoque** (Regra 3): a situação vem do F02 (`Product.availability`); o F06 nunca dá como disponível um produto que não é `available`, nunca leva a quantidade em estoque a um fato e só usa o estoque para comparar a quantidade pedida (`catalog/product_facts.py`, `catalog/service.py`, `catalog/alternatives.py`).
- Adjacente, com o mesmo rigor: o **bloco de fatos** (Regra 1), porque o texto indexado (`catalog/index.py`) não pode carregar preço, estoque, disponibilidade nem promoção, e os candidatos da busca semântica recebem só os fatos da consulta exata.

**Scope:**

**Included:**
- Tipos do catálogo: a requisição (`CatalogRequest`), a resposta (`CatalogAnswer`), o item com o seu papel e a sua situação (`CatalogItem`), o resultado (`CatalogOutcome`) e os papéis (`ItemRole`).
- Cálculo em `Decimal` com `ROUND_HALF_UP`: preço no PIX, preço promocional e parcelamento escalonado em até 12x (Regras 4 e 5).
- Fatos de produto em dois formatos (resumo e ficha), com rótulos em português, tipos de fato existentes do F01, origem `products.csv:<id>`, `categories.csv:<id>` ou `promotions.csv:<id>`, situação de disponibilidade em frase e specs com rótulos e valores em português; nenhuma quantidade em estoque.
- Leitura determinística da mensagem: quantidade pedida, menção a promoção, pista de recomendação e qualificadores de tipo (nylon, aço, eletroacústico).
- Ordem de decisão do tipo de pergunta e as respostas: produto único, nome ambíguo, nome inexistente, categoria sem produtos, listagem, promoções ativas e pergunta aberta.
- Promoção ativa só para produto `available`, sem PIX por cima e com o parcelamento sobre o preço promocional; promoção citada que não está ativa vira o fato "não está ativa no momento" com o preço atual (Regra 5).
- Quantidade acima do estoque: o fato "quantidade não garantida" e a oferta de encaminhar, sem revelar o estoque.
- Listagem de produtos disponíveis por categoria, preço máximo e tipo, em ordem de preço, com até 5 itens, o total e os restantes.
- Lista das promoções ativas de produtos disponíveis (até 5), sem o calendário de campanhas do manual.
- Índice de produtos em memória (`InMemoryVectorStore`, embeddings do F01) sobre nome, categoria, descrição e specs, que devolve só ids; pergunta aberta com até 3 sugestões filtradas pela consulta exata do F02.
- Verificação de partida "Índice de produtos", com contêiner de resultado (`CatalogResources`), registrada pela raiz de composição do comando `check` depois das do F03.
- Alternativas para produto indisponível: até 3 da mesma categoria, `available`, em ±30% do preço, na ordem do PRD; sem nenhuma, o disponível de preço mais próximo com a oferta de encaminhar. É a última fase de código do plano.
- Registro no `README.md` (decisões, regras de leitura da mensagem, suposições e limitações, saída nova do `check`), no `DEVLOG.md` e no `CHECKLIST.md`.

**Excluded (owned by other features):**
- Redação do texto ao cliente, a mensagem fixa de encaminhamento, a mensagem de instabilidade e a decisão de oferecer "outros violões nessa faixa" (F05). O F06 só sinaliza (`offer_handoff`).
- Validação dos valores da resposta e filtro de privacidade (F09); o F06 garante que todo valor citável está num fato e que nenhum fato traz estoque nem percentual de promoção inativa.
- Resolução de "esse aí", "o primeiro" e de produto citado antes, pelo histórico (F04), e gravação dos produtos citados no estado da sessão (F05 com o `recent_product_ids` do F11).
- Comparação lado a lado de 2 ou 3 produtos (PRD §7).
- Regras de pagamento como política, inclusive a combinação de formas acima de R$ 2.000,00, frete e garantia (F08); campanhas do manual (F08 diz que a loja faz promoções periódicas; o F06 não lê o manual).
- Acessórios e assuntos alheios (F04 roteia como `out_of_scope`; F09 responde).
- Montar a partida da API (`lifespan` do F12) e da CLI (F13) com o `CatalogResources`, e construir o `CatalogService` para o pipeline (F05).

**Input contracts (Consumes):**
- F01: contrato de fatos (`Fact`, `FactKind`, formas canônicas), configuração (`Settings`: modo dos provedores, ID do modelo de embeddings, chave), `providers.build_embeddings`, o registro de verificações de partida (`StartupCheck`, `StartupContext`, `StartupError`, `register_check`, `registered_checks`, `UNEXPECTED_ERROR_MESSAGE`) e o logger com máscara.
- F02: o armazém (`DataStore`: `products`, `get_product`, `search_products`, `resolve_category`, `filter_products`, `active_promotion`, `active_promotions`), `get_data_store(settings)`, `record_source`, a normalização de nomes (`normalize_name`) e os registros `Product`, `Promotion`, `Category` e `Availability`.
- Do chamador (F05), a cada mensagem com a intenção `product`: a mensagem mascarada (`RoutingResult.masked_message`) e as entidades `product`, `category` e `max_price` do F04, montadas numa `CatalogRequest`. O F06 não importa o F04 (fecho de dependências do PRD §8).

**Output contracts (Provides):**
- Fatos de produto (`CatalogAnswer`): nome, categoria, preço de tabela, promoção ativa, preço no PIX, parcelamento máximo, situação de disponibilidade, specs, alternativas e lista de promoções ativas, agrupados por item, mais os indicadores (resultado, total, restantes, oferta de encaminhar) (usado por F05).
- Partida: `CatalogResources` e `register_catalog_checks`, para o comando `check` agora e para a partida do F12 e do F13 depois.

### PRD Traceability

| PRD block (F06) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §5 Interfaces |
| Provides | §1 Output contracts, §5 Interfaces, §6 Data Model (fatos por formato) |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model (preço, parcelamento, promoção, ordem de decisão, listagem, alternativas, índice) |
| Experience | §5 Exemplos de comportamento |
| Error Handling (não há bloco no PRD) | §5 Error Handling, derivado das Capabilities e das regras de integração |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/catalog/`; o F01 recebe uma linha de composição no `cli/check.py` e os testes do `check` passam a esperar a linha nova.

- Novos: `src/sustenido_sdr/catalog/__init__.py`, `models.py`, `pricing.py`, `product_facts.py`, `cues.py`, `service.py`, `index.py`, `checks.py`, `alternatives.py`
- Modificados: `src/sustenido_sdr/cli/check.py`, `tests/unit/test_cli_check.py`, `tests/unit/test_cli_check_policies.py`, `tests/unit/test_cli_check_live.py`, `README.md`, `DEVLOG.md`, `CHECKLIST.md`
- Testes novos: `tests/unit/catalog/`

```mermaid
graph TD
    F05["F05 orquestração (consumidor)"] -->|"CatalogRequest: mensagem mascarada, produto, categoria, preço máximo"| SVC["catalog.service.CatalogService.answer"]
    SVC --> CUE["catalog.cues (quantidade, promoção, recomendação, tipo)"]
    SVC --> STO["data.store.DataStore (F02): busca, filtros, categorias, promoções"]
    SVC --> FAC["catalog.product_facts (resumo e ficha)"]
    FAC --> PRC["catalog.pricing (PIX, promoção, parcelas em Decimal)"]
    FAC --> FCT["facts.Fact (F01)"]
    SVC --> ALT["catalog.alternatives (±30% e disponível mais próximo)"]
    SVC --> IDX["catalog.index.ProductIndex (InMemoryVectorStore)"]
    IDX -->|"só ids, em ordem de similaridade"| SVC
    CLI["cli/check.py (composição)"] --> CHK["catalog.checks (Índice de produtos)"]
    CHK --> REG["startup: registro de verificações (F01)"]
    CHK --> EMB["providers.build_embeddings (F01)"]
    CHK --> GDS["data.store.get_data_store (F02)"]
    CHK -->|"CatalogResources.index"| IDX
    SVC -->|"CatalogAnswer: itens, fatos e indicadores"| F05
```

Direção das dependências (`arquitetura.md`): o pacote `catalog` importa só módulos do F01 (`facts`, `config`, `providers`, `startup`, `logging`) e do F02 (`data.models`, `data.store`, `data.search`) e bibliotecas (`langchain_core`); não importa `router`, `policies`, `session` nem outro tratador. Os testes seguem a mesma regra.

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Pacote | `src/sustenido_sdr/catalog/`, um módulo por assunto; o cálculo de preço (`pricing.py`) e a montagem dos fatos (`product_facts.py`) isolados para a revisão de zona vermelha; `__init__.py` sem imports, como o pacote `data`, para o `check` não pagar o import do pandas nem do vector store | módulo único `catalog.py` | Mais arquivos; em troca, a zona vermelha fica em dois módulos pequenos, e a fase de alternativas (cortável) mexe num módulo só |
| Entrada do tratador | `CatalogRequest(message, product, category, max_price)`, montada pelo F05 a partir do `RoutingResult` do F04; o F06 não importa o F04 | receber o `RoutingResult` inteiro | O fecho de dependências do PRD §8 tem só F01 e F02; o F05 faz o mapeamento em uma linha. Preço: o F05 precisa passar a mensagem mascarada, não a original (Regra 10) |
| Tipo de pergunta | Regra determinística sobre a requisição (§6, Ordem de decisão): produto citado → busca por nome; menção a promoção → promoções; pista de recomendação, ou nada além da mensagem → pergunta aberta; categoria, preço máximo ou tipo → listagem | um campo novo no roteador (F04, já entregue); classificar com o modelo | Sem chamada ao modelo e testável sem LLM; o F04 continua fechado (Regra 20). Preço: as listas de termos são fechadas, e um erro de leitura leva a uma resposta menos útil, nunca a um valor errado (os fatos são sempre da consulta exata) |
| Dinheiro | `Decimal` de ponta a ponta, a partir do `Product.price` do F02 (já construído a partir do texto do CSV, 2 casas); PIX e preço promocional por `preço × (100 − p) / 100`; parcela por `preço ÷ N`; tudo com `quantize(Decimal("0.01"), ROUND_HALF_UP)`; a faixa da parcela é conferida por multiplicação exata (`preço ≥ mínimo × N`), sem dividir nem arredondar antes | comparar a parcela já arredondada | A comparação exata nunca mostra parcela abaixo do mínimo; com os 65 preços e os 25 preços promocionais as duas leituras dão o mesmo N (conferido no CSV). Formatação pelos `format_*` do F01, sem `locale` |
| Formato dos fatos | Dois formatos (resumo e ficha, §6) e os tipos de fato existentes do F01: `name` para nome, categoria e specs; `stock` para situação, quantidade não garantida e categoria sem produtos; `price`, `percent` e `installments` para valores; `promotion` para "não está ativa no momento" | um tipo novo `spec` no `facts.py` | Nenhuma mudança no contrato do F01, que outras três specs da onda usam em paralelo (acordo A3). Preço: `name` é um tipo de texto genérico para as specs; o validador do F09 não confere nomes no piloto (PRD §6 F09) |
| Índice de produtos | Um documento por produto (65) no `InMemoryVectorStore`, com os embeddings de `providers.build_embeddings`; o texto é nome, categoria, descrição e specs em português, sem preço, estoque, disponibilidade nem promoção; a busca devolve todos os ids em ordem de similaridade, e o serviço filtra pela consulta exata do F02 e corta em 3 | filtro por metadados dentro do vector store; um limiar de similaridade como o do F03 | O filtro exato depois da busca garante que disponibilidade e preço nunca vêm do índice (Regra 1); com 65 documentos, ordenar todos é instantâneo. Sem limiar: o roteador já decidiu que é pergunta de produto, e calibrar um limiar exigiria medição com o Gemini real, que o PRD não pede para o F06 |
| Partida | Verificação própria "Índice de produtos" (padrão do F03): orçamento de 2 s (dados 5 s + políticas 23 s + produtos 2 s = os 30 s de dados e índices de `limites-criticos.md`), uma tentativa numa thread daemon com `join` pelo tempo restante da partida, mensagem própria de falha e resultado num `CatalogResources` | construir o índice na primeira pergunta aberta; reaproveitar a verificação do F03 | O PRD manda construir na partida, e a partida da CLI (F13) e da API (F12) mostra uma linha por verificação. A thread daemon é a do F03: a integração LangChain não repassa timeout por chamada aos embeddings, e a thread pendurada não prende o processo. Sem novas tentativas: a verificação do índice de políticas, registrada antes com o mesmo provedor, já confere chave e modelo de embeddings com até 3 tentativas |
| Alternativas | Função pura que recebe o produto de referência e os disponíveis da mesma categoria (consulta exata do F02) e devolve até 3 alternativas ou o disponível mais próximo | consultar o F02 dentro da função | Testável com produtos sintéticos para as bordas, sem recarregar os CSVs (acordo A9) |
| Falha da busca semântica | Qualquer exceção dos embeddings vira `ProductIndexError` (mensagem fixa, sem causa nem contexto), sem nova tentativa no F06 | repetir dentro do F06 | O PRD põe timeout, novas tentativas e a mensagem de instabilidade no F05; o erro do SDK pode carregar o corpo da resposta, então não viaja (Regra 14) |

### Convenções fixadas para o F06

| Item | Valor |
|---|---|
| Pacote | `src/sustenido_sdr/catalog/` (import `sustenido_sdr.catalog.<módulo>`; o `__init__` não reexporta nada) |
| Ponto de entrada | `CatalogService(store, index).answer(CatalogRequest(...))` |
| Partida | `register_catalog_checks(CatalogResources())`, chamado pelo `cli/check.py` depois das verificações do F03 |
| Testes | `tests/unit/catalog/`, com `__init__.py`, `conftest.py` e `helpers.py` (padrão de `tests/unit/data/`) |
| Dublês de embeddings | `KeywordEmbeddings` e `FailingEmbeddings`, em `tests/unit/catalog/helpers.py` (padrão do `KeywordEmbeddings` de `tests/unit/test_policy_index.py`) |
| Dados de teste | o armazém carregado uma vez por sessão de uma cópia de `data/` em diretório temporário; variações derivadas da cópia (convenção do F02), nunca dos arquivos versionados |
| Variáveis de ambiente novas | nenhuma; os limites do catálogo são constantes nomeadas no topo dos módulos (`limites-criticos.md`) |
| Dependências novas | nenhuma (`langchain-core` já traz o `InMemoryVectorStore`, usado pelo F03) |

### Suposições e decisões (aceite automático do modo batch)

Decisões que o PRD não respondeu, tomadas sem entrevista pela Política de Aceite Automático do `spec-writer`. Cada linha nomeia a linha da política que a produziu; o dono pode revisar e mudar qualquer uma.

| # | Decisão | Escolha | Linha da política |
|---|---|---|---|
| 1 | Escopo | O PRD do F06 não tem blocos Core/Full: a spec cobre a funcionalidade inteira, que já é o Core da ADR-001 §3 (a comparação lado a lado foi para o PRD §7) | Scope (Core vs Core+Full) — sem os dois blocos, escopo completo |
| 2 | Superfície do contrato | Só `## Service`: o F06 não tem HTTP, CLI nem tela; o consumidor externo é o F05 (PRD §6 F06 "Provides"), e as verificações de partida servem à partida da aplicação. A linha nova do `check` fica provada pelos testes do `check` atualizados, dentro do quality gate | Contract surface set ambiguous |
| 3 | Quality gate | `make check` (`ruff check .`, `ruff format --check .` e `pytest`, sem LLM, sem chave e sem rede), detectado no `Makefile` e no `CLAUDE.md` | Quality gates clarification (detected gates) |
| 4 | Pacote e imports | `catalog/`, testes em `tests/unit/catalog/`; imports só de F01 e F02, também nos testes (acordos A1 e A2 do orquestrador da onda 3) | Multiple conflicting patterns in the codebase |
| 5 | Quantidade pedida | Lida da mensagem mascarada, por regra: um número de 1 a 3 dígitos seguido de "unidade" ou "unidades" (§6); número por extenso ("três unidades") e "quero 3 do D-28" não contam. Resolve a proposta da Suposição 28 da spec do F04 (quem extrai a quantidade) | Partial PRD specifications |
| 6 | Menção a promoção | Um termo da mensagem que começa com `promo` (promoção, promoções, promo, promocional) ou é `desconto`, `descontos`, `oferta` ou `ofertas` (§6). "Desconto" entra porque o PRD §6 F09 responde a pedido de desconto com "as opções vigentes", e sem produto isso é a lista das promoções ativas | Partial PRD specifications |
| 7 | Pista de recomendação | Lista fechada (`bom`, `boa`, `bons`, `boas`, `melhor`, `melhores`, `indica`, `indicar`, `indique`, `indicação`, `recomenda`, `recomendar`, `recomende`, `recomendação`, `sugere`, `sugerir`, `sugira`, `sugestão`, `ideal`), procurada depois de tirar as saudações `bom dia`, `boa tarde`, `boa noite` e `tudo bom`. O exemplo do PRD ("violão bom pra criança?") traz `bom`; "quais violões até mil?" não traz pista e vira listagem | Description too vague → defaults documentados |
| 8 | Qualificadores de tipo | `nylon` → cordas de nylon; `aço` → cordas de aço; `elétrico`, `elétrica`, `eletroacústico`, `eletroacústica` e plurais → `electronics` = `yes`; lidos da categoria e da mensagem; só filtram produto que tem a spec (guitarra, que não tem `electronics`, passa no filtro de "elétrica"). O PRD manda a listagem sugerir refinar "por tipo (nylon, aço, eletroacústico)", então a resposta seguinte precisa aplicar o refinamento | Partial PRD specifications |
| 9 | Categoria que não resolve | Sem qualificador de tipo, `not_found`; com qualificador ("nylon" como categoria), a listagem segue sem filtro de categoria | Partial PRD specifications |
| 10 | Nome que não encontra produto | Se o texto resolve para uma ou mais categorias e todas estão vazias ("violino", "sopros", "violino Stradivarius"), `empty_category`; senão, `not_found`. Nome que é só uma categoria com produtos ("violão") vira a lista de candidatos da busca do F02 (35 candidatos, os 5 mais baratos): o roteador põe categoria no campo `category` | Partial PRD specifications |
| 11 | Leitura do manual sobre parcelas | As faixas da seção 3.1 (1x a 3x com parcela mínima de R$ 50,00; 4x a 6x com R$ 80,00; 7x a 12x com R$ 100,00), como o PRD §2 e §6 decidiram, e não a "parcela mínima de R$ 100,00" da tabela da seção 3 | Technical decisions with a clear recommendation |
| 12 | Preço abaixo de R$ 50,00 | Nenhum N cumpre a faixa, então não há fato de parcelamento (só os preços à vista e no PIX). Nenhum produto dos dados está nesse caso (o menor preço é R$ 159,90) | Partial PRD specifications |
| 13 | Combinação de formas acima de R$ 2.000,00 | É fato de política do F08 (PRD §6 F08) e depende do valor da compra, que o F06 não conhece; nenhum fato do F06 a cita | Partial PRD specifications |
| 14 | Total das parcelas | Nenhum fato traz N × parcela (o PRD manda mostrar "Nx de R$ valor", sem afirmar o total) | Partial PRD specifications |
| 15 | Descrição do produto | Não vira fato: o "Provides" do PRD não a lista, e 6 descrições contradizem o nome ou as specs (135, 137, 139, 140, 142 e 144 citam outra marca ou outra configuração, por exemplo o 142 "Korg" descrito como "Roland com 88 teclas" e specs de 61 teclas). Ela entra só no texto indexado, para a busca semântica | Technical decisions with a clear recommendation |
| 16 | Specs em português | Rótulos em português para as 14 chaves dos dados e tradução só do vocabulário fechado (`steel` → aço, `yes`/`no` → sim/não, `included` → incluídas, `Synthesizer` → sintetizador); madeiras, cores e medidas ficam como no CSV; chave ou valor desconhecido sai como está (§6) | Partial PRD specifications |
| 17 | Produto indisponível | A ficha traz nome, categoria, situação e specs, sem preço, PIX nem parcelamento, para não parecer à venda; a promoção, mesmo ativa nos dados, não aparece (Regra 5) | Technical decisions with a clear recommendation |
| 18 | Promoção citada que não está ativa | Um fato só, `não está ativa no momento`, sem a descrição nem o percentual da promoção inativa (acordo A4: o percentual inativo nunca entra na lista de permitidos); vale também quando o produto não tem promoção nenhuma nos dados, porque a frase continua verdadeira | Partial PRD specifications |
| 19 | Quantidade dentro do estoque | Nenhum fato: a Morgana não confirma quantidade (Regra 3); a situação "disponível no momento" continua | Partial PRD specifications |
| 20 | Situação do item | Além do fato `disponibilidade` (frase), cada item traz a situação tipada (`Availability` do F02), que é o que o critério de aceite cita (`available`, `out_of_stock`) | Technical decisions with a clear recommendation |
| 21 | Listagem e preço promocional | O filtro de preço máximo compara o preço de tabela, como o F02 (Suposição 8 da spec do F02); um produto cujo preço promocional fica abaixo do teto e o de tabela acima não entra. Nenhum caso com o exemplo do PRD (as promoções ativas dos violões custam R$ 1.967,18 e R$ 5.519,08) | Partial PRD specifications |
| 22 | "Tem promoção?" com categoria | A lista inteira das promoções ativas aplicáveis, sem filtrar por categoria; cada item traz a sua categoria, e a redação escolhe o que citar | Partial PRD specifications |
| 23 | Pergunta aberta | Até 3 sugestões (o mesmo teto das alternativas), só produtos `available`, com os filtros exatos de categoria, preço máximo e tipo, em ordem de similaridade (empate pelo menor id), cada uma com a ficha completa; sem limiar de similaridade | Partial PRD specifications |
| 24 | Verificação de partida | Nome "Índice de produtos", linha `Índice de produtos: 65 produtos, em memória`, orçamento de 2 s, uma tentativa com prazo, falha com `Não consegui montar o índice de produtos agora (sem conexão ou tempo esgotado). Tente de novo.` (no molde da mensagem do F03); registro recusado se repetido (o `cli/check.py` confere antes, como faz com o F03) | Partial PRD specifications |
| 25 | Saída do `check` | Ganha a linha do índice de produtos depois de `Índice de políticas: pronto, em memória`. Os testes `test_cli_check.py`, `test_cli_check_policies.py` e `test_cli_check_live.py` passam a esperá-la, e os itens de contrato que fixam a saída exata do `check` ficam desatualizados de novo (`CLI-CHECK-01` do F01, `CLI-DATA-01` do F02, `CLI-STARTUP-01` do F03; pendência c da etapa 1.28 do `DEVLOG.md`). Proposta (responsável: dono): regenerar esses contratos depois da onda 3, ou registrar que valem para cada funcionalidade sozinha | Technical decisions with a clear recommendation |
| 26 | Oferta de encaminhar | Só nos dois casos do PRD: quantidade não garantida e nenhuma alternativa em ±30%. O texto é a mensagem fixa do F05 (acordo A6) | Partial PRD specifications |
| 27 | Campanhas do manual | Não são promoções (acordo A5): o F06 não lê o manual, e a lista de "Tem promoção?" vem só das promoções ativas do F02 | Technical decisions with a clear recommendation |
| 28 | Contagens | `total` e `remaining` são campos tipados da resposta; o F05 os passa ao validador do F09 como valores extras permitidos (acordo A3) | Technical decisions with a clear recommendation |
| 29 | Um produto por requisição | O F04 entrega um produto citado; "o GD20 e o Martin D-28" na mesma entidade vira a lista de candidatos da busca. A comparação lado a lado está no PRD §7 | Partial PRD specifications |
| 30 | API síncrona e leitura concorrente | `answer` é síncrona, como o `route` do F04; o F05 a chama com `asyncio.to_thread` em código `async`. O serviço e o índice só leem depois de montados | Technical decisions with a clear recommendation |
| 31 | Logs | DEBUG com o resultado, a contagem de itens, os ids e o tempo; nunca o texto da mensagem nem as entidades (podem trazer dado pessoal; Regra 14). A falha dos embeddings sai em WARNING só com o tipo do erro | Technical decisions with a clear recommendation |
| 32 | Testes e tempo da suíte | Armazém uma vez por sessão, índice com o dublê uma vez por módulo, sem subprocesso novo e sem espera real (acordo A9: a suíte já leva 61 a 62 s contra os 60 s do PRD). A leveza do import de `catalog.checks` fica provada pelo limite de 5 s dos testes do `check` que já existem | Technical decisions with a clear recommendation |
| 33 | Fase cortável | As alternativas ficam na última fase de código, antes da documentação (acordo A10). Sem ela, o produto indisponível devolve só a ficha com a situação, sem itens a mais e sem oferta de encaminhar, e o README registra a limitação | Technical decisions with a clear recommendation |

**Limitações conhecidas (vão para o README na fase de documentação):** a leitura da mensagem é por listas fechadas de termos, sem negação ("não quero de nylon" filtra por nylon) e sem número por extenso; a listagem compara o preço de tabela; a pergunta aberta sempre devolve até 3 sugestões, sem limiar; a busca por nome é a do F02 (sem distância de edição).

### Divergências encontradas (para o dono)

- **PRD × dados:** as descrições dos produtos 135, 137, 139, 140, 142 e 144 contradizem o nome ou as specs (marca trocada, 5 cordas com specs de 4, 88 teclas com specs de 61). O F06 não as usa como fato (Suposição 15); o relatório de qualidade do F02 não as cita.
- **PRD × PRD:** o §6 F12 diz que o `lifespan` carrega os dados (F02) e constrói o índice (F03), sem o índice de produtos que o §6 F06 manda construir na partida. Proposta (responsável: dono, ao especificar F12 e F13): a partida do F12 e a do F13 registram também `register_catalog_checks`.
- **PRD × regras:** nenhuma. A Regra 2 já cita só reais, percentuais, prazos, parcelas, datas, horários, telefones, e-mails e números de pedido, como o PRD §6 F09.
- **Spec do F04:** a Suposição 28 pedia ao dono decidir quem extrai a quantidade pedida; esta spec decide pelo F06 (Suposição 5), sem mudar o F04.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/catalog/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/catalog/__init__.py` | New | Pacote | Docstring apenas; nenhum import (o pandas e o vector store ficam preguiçosos) |
| `src/sustenido_sdr/catalog/models.py` | New | Tipos do catálogo | `CatalogOutcome`, `ItemRole`; `CatalogRequest` imutável, com a normalização e a validação da §6; `CatalogItem` e `CatalogAnswer` imutáveis, com os fatos agrupados por item e a tupla completa |
| `src/sustenido_sdr/catalog/pricing.py` | New | Cálculo de preço (zona vermelha) | Constantes do PIX e das faixas; preço no PIX, preço promocional e plano de parcelamento (`InstallmentPlan`) em `Decimal` com `ROUND_HALF_UP`; recusa de `float` |
| `src/sustenido_sdr/catalog/product_facts.py` | New | Fatos de produto (zona vermelha) | Frases de situação; resumo e ficha (§6); promoção aplicada só a `available`; rótulos e valores das specs em português; origens pelo `record_source` do F02; nenhum fato com o estoque |
| `src/sustenido_sdr/catalog/cues.py` | New | Leitura da mensagem | `MessageCues` e `read_cues(message, category)`: quantidade, menção a promoção, pista de recomendação (sem saudações) e qualificadores de tipo, sobre o texto normalizado pelo `normalize_name` do F02 |
| `src/sustenido_sdr/catalog/service.py` | New | Tratador | `CatalogService.answer`: ordem de decisão da §6; produto único, ambíguo, inexistente, categoria sem produtos, listagem, promoções e pergunta aberta; quantidade e promoção citada; oferta de encaminhar; log DEBUG sem a mensagem |
| `src/sustenido_sdr/catalog/index.py` | New | Índice de produtos | Texto indexado (§6); `build_product_index(products, embeddings)` com uma chamada em lote; `ProductIndex.ranked_ids(query)`; `ProductIndexError` sem causa nem contexto; vector store importado só ao construir |
| `src/sustenido_sdr/catalog/checks.py` | New | Partida | `CatalogResources`; `catalog_startup_check(...)` e `register_catalog_checks(...)`; construção numa thread daemon com prazo; mensagens da §5; só imports leves no topo do módulo |
| `src/sustenido_sdr/catalog/alternatives.py` | New | Alternativas (fase cortável) | `select_alternatives(reference, pool)`: faixa de ±30%, ordem do PRD, corte em 3 e disponível mais próximo |
| `src/sustenido_sdr/cli/check.py` | Modified | Raiz de composição do `check` | Registra a verificação do índice de produtos depois das do F03, com a mesma guarda de nome repetido |

**Projeto e documentação:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/test_cli_check.py` | Modified | Oráculo do `check` (F01) | `FAKE_LINES` com `Índice de produtos: 65 produtos, em memória` antes de `Inicialização concluída.` |
| `tests/unit/test_cli_check_policies.py` | Modified | Oráculo do `check` (F03) | `ORDERED_LINES` com a linha nova depois de `Índice de políticas: pronto, em memória` |
| `tests/unit/test_cli_check_live.py` | Modified | `check` com o Gemini real | Linha nova esperada e teto do comando somando o orçamento de 2 s do F06 |
| `README.md` | Modified | Decisões e "como rodar" | Saída nova do `check`; decisões do catálogo (cálculo em `Decimal`, faixas, promoção, leitura da mensagem, índice de produtos sem preço); suposições e limitações da §3 |
| `DEVLOG.md` | Modified | Diário | Entrada da etapa no formato fixo |
| `CHECKLIST.md` | Modified | Entregáveis | Item do catálogo conforme o avanço |

## 5. API Contracts

O F06 não expõe HTTP. Os contratos públicos são as interfaces Python consumidas pelo F05 (fatos de produto) e pela partida da aplicação (verificação do índice), e a linha nova do comando `check`.

### Interfaces Python

| Interface | Módulo | Contrato |
|---|---|---|
| `CatalogRequest(message: str, product: str \| None = None, category: str \| None = None, max_price: Decimal \| None = None)` | `models` | Imutável. `product` e `category` aparados, e em branco viram `None`; `max_price` precisa ser `Decimal` finito maior que 0 (`float` levanta `TypeError`; zero, negativo ou não finito levanta `ValueError`), Regra 4 |
| `CatalogService(store: DataStore, index: ProductIndex)` | `service` | Colaboradores por construtor; nada é lido do disco depois de montado |
| `CatalogService.answer(request: CatalogRequest) -> CatalogAnswer` | `service` | Ordem de decisão da §6. Levanta `ProductIndexError` só no caminho da pergunta aberta, quando os embeddings falham |
| `CatalogAnswer` | `models` | `outcome: CatalogOutcome`; `items: tuple[CatalogItem, ...]`; `facts: tuple[Fact, ...]` (os fatos da resposta, depois os de cada item, na ordem dos itens); `total: int \| None`; `remaining: int \| None`; `offer_handoff: bool` |
| `CatalogItem` | `models` | `product_id: int`; `role: ItemRole`; `availability: Availability` (do F02); `facts: tuple[Fact, ...]` |
| `CatalogOutcome` | `models` | `product`, `ambiguous`, `not_found`, `empty_category`, `listing`, `promotions`, `open_question` |
| `ItemRole` | `models` | `requested`, `alternative`, `nearest`, `candidate`, `listed`, `promoted`, `suggested` |
| `build_product_index(products: Iterable[Product], embeddings: Embeddings) -> ProductIndex` | `index` | Um documento por produto, numa chamada em lote; nada gravado em disco; `ProductIndexError` se o provedor falhar |
| `ProductIndex.ranked_ids(query: str) -> tuple[int, ...]` e `len(index)` | `index` | Todos os ids, por similaridade decrescente e depois id crescente; consulta em branco devolve `()` sem chamar os embeddings; falha do provedor levanta `ProductIndexError` |
| `ProductIndexError` | `index` | Mensagem fixa em inglês, sem texto do provedor, sem causa e sem contexto |
| `CatalogResources` | `checks` | Contêiner mutável com `index: ProductIndex \| None`, preenchido pela verificação |
| `catalog_startup_check(resources, *, embeddings_factory: Callable[[Settings], Embeddings] \| None = None) -> StartupCheck` | `checks` | A verificação ligada ao contêiner; o parâmetro é a costura de teste (padrão: `providers.build_embeddings`) |
| `register_catalog_checks(resources, *, embeddings_factory=None) -> None` | `checks` | Registra a verificação no registro do F01, depois das já registradas; o registro recusa nome repetido (`ValueError`) |
| `pix_price(price) -> Decimal`, `promotional_price(price, percent) -> Decimal`, `installment_plan(price) -> InstallmentPlan \| None` | `pricing` | Regras da §6; recebem e devolvem `Decimal` |

**Lembretes para o consumidor (F05):**
- Montar a requisição com `routing.masked_message` (nunca a mensagem original) e com `entities.product`, `entities.category` e `entities.max_price` do F04.
- `offer_handoff` verdadeiro pede a oferta de encaminhar, com a mensagem fixa do F05.
- `total` e `remaining` entram como valores extras permitidos no validador do F09 ("tenho mais 7 opções").
- `ProductIndexError` é falha do provedor de IA: o F05 aplica a mesma política de timeout, tentativas e mensagem de instabilidade das chamadas ao modelo.
- Os ids dos itens, a começar pelo `requested`, alimentam o `recent_product_ids` do estado de sessão (F11).
- Papel `nearest` quer dizer "não há equivalente próximo em preço": é o disponível de preço mais próximo, oferecido com o encaminhamento.

**Exemplos de comportamento (oráculo dos dados reais e das regras do PRD, conferido no CSV):**

| Requisição | Resultado |
|---|---|
| produto "Takamine GD20" | `product`; item 95 `available`: `preço` R$ 2.199,00, `preço no PIX` R$ 2.089,05, `desconto do PIX` 5%, `12x` de R$ 183,25 |
| produto "Shelby SU-21S" e "Kala KA-C" | 119: `3x` de R$ 53,30; 120: `4x` de R$ 87,48 (87,475) |
| produto "Ohana CK-20" | 121: `preço original` R$ 549,00, 20%, `preço promocional` R$ 439,20, `5x` de R$ 87,84, sem PIX |
| produtos "Kalani KAL-700T", "Crafter HT-100", "Taylor 110e" | 127: 10%, R$ 323,10, `4x` de R$ 80,78 (80,775); 90: 18%, R$ 1.967,18, `12x` de R$ 163,93; 94: 8%, R$ 5.519,08, `12x` de R$ 459,92 |
| mensagem "Tem promoção?" | `promotions`: 127, 121, 90 e 94, total 4 |
| mensagem "e a promoção de Páscoa do Martin D-28?", produto "Martin D-28" | 93: `promoção citada` = `não está ativa no momento`; R$ 11.499,00; PIX R$ 10.924,05 |
| mensagem "quero 3 unidades do Martin D-28", produto "Martin D-28" | 93 (estoque 2): `quantidade pedida` = `quantidade não garantida`; `offer_handoff` |
| produto "Giannini GF-3D" | 96 `out_of_stock`: `temporariamente indisponível`; alternativas 107, 86, 91 |
| produto "Shelby SN-7C" | 113 `discontinued`: alternativas 84, 82, 81 (nylon) |
| produto "Kala KA-ABP-CTG" | 130 `coming_soon`: `ainda não está disponível para venda`; alternativas 126, 129, 125 |
| produto "Ibanez Bass 2X" | 136 `discontinued`: nenhuma alternativa em ±30% (R$ 308,70 a R$ 573,30); `nearest` 138, R$ 7.157,00; `offer_handoff` |
| categoria "violões", preço máximo 1000 | `listing`: 83, 85, 89, 88, 81; total 12; restam 7 |
| categoria "violão de nylon", preço máximo 1000 | `listing`: 83, 85, 81, 84, 82; total 5; restam 0 |
| produto "Yamaha" | `ambiguous`: 81, 87, 82, 92, 114; total 10; restam 5 |
| produto "Steinway Modelo D" | `not_found`, sem itens |
| categoria "violino"; categoria "sopros"; produto "violino" | `empty_category`: `Cordas Orquestrais`; `Instrumentos de Sopro (Madeiras)` e `(Metais)`; `Cordas Orquestrais` |
| mensagem "violão bom pra criança?", categoria "violão" | `open_question`: até 3 violões `available`, com a ficha da consulta exata |

### Comando `sustenido-sdr check`

A verificação `Índice de produtos` (orçamento de 2 s) roda depois das do F03. Saída de sucesso no modo `fake` com `REFERENCE_DATE=2026-10-31` e os dados reais:

```text
Modo dos provedores: fake
Chave do Gemini: não exigida no modo fake
Rastreamento (Langfuse): desligado
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Relógio: 31/10/2026 10:00 (REFERENCE_DATE)
Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, 20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)
Manual de políticas: 25 trechos e 4 tabelas conferidas
Índice de políticas: pronto, em memória
Índice de produtos: 65 produtos, em memória
Inicialização concluída.
```

A linha `Rastreamento (Langfuse)` é registrada pelo F01 e entrou com o F16 (onda 6, ADR-002), logo depois da linha da chave. O stderr continua só com as 6 linhas WARNING do relatório de qualidade do F02: a verificação do F06 só registra em DEBUG quando passa. No modo `fake`, o `check` inteiro continua em até 5 s.

### Error Handling

| Situação | Comportamento | Mensagem ao usuário |
|---|---|---|
| `max_price` `float`, zero, negativo ou não finito | `TypeError` ou `ValueError` ao montar a `CatalogRequest` (Regra 4) | — (erro do chamador) |
| `product` ou `category` em branco | Tratados como ausentes | — |
| Nome sem candidato, categoria desconhecida | `not_found`, sem itens e sem fatos; nunca exceção | — (a Morgana diz que não encontrou) |
| Embeddings falham na pergunta aberta | `ProductIndexError` sem causa nem contexto; log WARNING só com o tipo | — (o F05 responde com a mensagem de instabilidade) |
| Consulta em branco na busca semântica | `open_question` sem itens, sem chamar os embeddings | — |
| Id devolvido pelo índice que o armazém não tem | Ignorado (não acontece com o índice montado do mesmo armazém) | — |
| Construção do índice falha ou estoura o tempo na partida | `StartupError`; o `check` sai com código 1 | `Não consegui montar o índice de produtos agora (sem conexão ou tempo esgotado). Tente de novo.` |
| Erro inesperado na verificação | O registro do F01 converte, com o detalhe só no log mascarado | `Algo deu errado na inicialização. Veja o log.` |

Nenhuma mensagem de erro ou linha de log traz o texto da mensagem do cliente, a entidade citada ou o texto do provedor de embeddings (Regra 14). A falha é calculada dentro do `except` e levantada fora dele, como no F01 e no F03.

## 6. Data Model

Não há banco de dados. Os modelos são os registros da resposta, as regras de cálculo, as regras de leitura da mensagem e o texto indexado.

### Registros e enumerações

| Registro | Campos |
|---|---|
| `CatalogRequest` (dataclass congelada) | `message: str`, `product: str \| None`, `category: str \| None`, `max_price: Decimal \| None` |
| `CatalogItem` (dataclass congelada) | `product_id: int`, `role: ItemRole`, `availability: Availability`, `facts: tuple[Fact, ...]` |
| `CatalogAnswer` (dataclass congelada) | `outcome: CatalogOutcome`, `items: tuple[CatalogItem, ...]`, `facts: tuple[Fact, ...]`, `total: int \| None`, `remaining: int \| None`, `offer_handoff: bool` |
| `InstallmentPlan` (dataclass congelada) | `count: int` (1 a 12), `amount: Decimal` (parcela, 2 casas) |
| `MessageCues` (dataclass congelada) | `quantity: int \| None`, `mentions_promotion: bool`, `asks_recommendation: bool`, `string_types: frozenset[str]` (`nylon`, `steel`), `wants_electronics: bool` |

`total` e `remaining` existem em `ambiguous` (total de candidatos da busca do F02), `listing` e `promotions`; nos demais resultados são `None`. `remaining` = `total` − itens mostrados.

### Fatos

Todo fato é um `Fact` do F01, com a forma canônica do tipo (`R$ 2.199,00`, `20%`, `12x`). Origens pelo `record_source` do F02.

| Rótulo | Tipo | Valor | Origem | Quando |
|---|---|---|---|---|
| `produto` | `name` | nome do produto | `products.csv:<id>` | todo item |
| `categoria` | `name` | nome da categoria | `categories.csv:<category_id>` | todo item (sem categoria carregada, omitido) |
| `disponibilidade` | `stock` | frase da situação (tabela abaixo) | `products.csv:<id>` | todo item |
| `preço` | `price` | preço de tabela | `products.csv:<id>` | item `available` sem promoção aplicada |
| `preço original` | `price` | preço de tabela | `products.csv:<id>` | item `available` com promoção ativa |
| `desconto da promoção` | `percent` | `discount_percent` da promoção vigente | `promotions.csv:<promotion_id>` | idem |
| `preço promocional` | `price` | preço promocional | `promotions.csv:<promotion_id>` | idem |
| `preço no PIX` | `price` | preço no PIX | `products.csv:<id>` | ficha de item `available` sem promoção |
| `desconto do PIX` | `percent` | 5 | `manual §3` | idem |
| `parcelamento máximo sem juros` | `installments` | N | origem do preço-base (produto ou promoção) | ficha de item `available` com plano |
| `valor da parcela` | `price` | parcela | idem | idem |
| `promoção citada` | `promotion` | `não está ativa no momento` | `products.csv:<id>` | item `requested` quando a mensagem cita promoção e nenhuma foi aplicada |
| `quantidade pedida` | `stock` | `quantidade não garantida` | `products.csv:<id>` | item `requested` `available` quando a quantidade lida passa do estoque |
| rótulo da spec (tabela abaixo) | `name` | valor da spec em português | `products.csv:<id>` | ficha, um por chave de `specs`, na ordem do CSV |
| `categoria` e `situação da categoria` | `name` e `stock` | nome da categoria e `categoria sem produtos` | `categories.csv:<id>` | fatos da resposta em `empty_category`, um par por categoria |

**Formatos:**
- **Resumo** (papéis `alternative`, `nearest`, `candidate`, `listed`, `promoted`): `produto`, `categoria`, `disponibilidade` e, se `available`, `preço` ou o trio da promoção.
- **Ficha** (papéis `requested` e `suggested`): o resumo, mais, se `available`, `preço no PIX` e `desconto do PIX` (sem promoção) e o parcelamento (quando há plano), mais as specs. O `requested` recebe ainda `promoção citada` e `quantidade pedida`, quando cabem.

Nenhum fato tem a quantidade em estoque como valor nem é derivado dela, exceto a frase `quantidade não garantida` (Regra 3). Trocar o `stock_quantity` de um produto por outro valor positivo não muda nenhum fato.

| `Availability` (F02) | Frase do fato `disponibilidade` |
|---|---|
| `available` | `disponível no momento` |
| `out_of_stock` | `temporariamente indisponível` |
| `discontinued` | `não faz mais parte do catálogo` |
| `coming_soon` | `ainda não está disponível para venda` |

### Preço, promoção e parcelamento (zona vermelha; Regras 4 e 5)

- **PIX:** `preço × (100 − 5) ÷ 100`, arredondado a 2 casas com `ROUND_HALF_UP`. Só aparece sem promoção aplicada (política 6.2).
- **Promoção aplicada:** a vigente do F02 (`active_promotion`: ativa de maior percentual, sem acumular), só se o produto é `available`. Preço promocional = `preço × (100 − p) ÷ 100`, `ROUND_HALF_UP`. Produto que não é `available` perde a promoção na resposta.
- **Parcelamento:** preço-base = o promocional, se houver promoção aplicada, senão o de tabela. N é o maior valor de 12 a 1 em que `preço-base ≥ mínimo(N) × N`; a parcela é `preço-base ÷ N` com `ROUND_HALF_UP`. Sem N que cumpra (preço-base abaixo de R$ 50,00), não há plano.

| N | Parcela mínima |
|---|---|
| 1x a 3x | R$ 50,00 |
| 4x a 6x | R$ 80,00 |
| 7x a 12x | R$ 100,00 |

Oráculo (CSV e regras do PRD): 95 R$ 2.199,00 → PIX R$ 2.089,05, `12x` de R$ 183,25; 119 R$ 159,90 → `3x` de R$ 53,30; 120 R$ 349,90 → `4x` de R$ 87,48; 93 R$ 11.499,00 → PIX R$ 10.924,05, `12x` de R$ 958,25; 127 R$ 359,00 com 10% → R$ 323,10, `4x` de R$ 80,78; 121 R$ 549,00 com 20% → R$ 439,20, `5x` de R$ 87,84; 90 R$ 2.399,00 com 18% → R$ 1.967,18, `12x` de R$ 163,93; 94 R$ 5.999,00 com 8% → R$ 5.519,08, `12x` de R$ 459,92.

### Ordem de decisão (`CatalogService.answer`)

| # | Condição | Resultado |
|---|---|---|
| 1 | `product` informado e a busca por nome do F02 tem resultado único | `product`: o item `requested` com a ficha, a `promoção citada` e a `quantidade pedida` quando cabem; se o produto não é `available`, as alternativas (§6 Alternativas) |
| 2 | `product` informado, com candidatos e sem resultado único | `ambiguous`: até 5 candidatos em resumo, na ordem do F02, com `total` e `remaining` |
| 3 | `product` informado, sem candidato | o texto do produto é resolvido como categoria: uma ou mais, todas vazias → `empty_category`; senão → `not_found` |
| 4 | sem `product`, com menção a promoção | `promotions` |
| 5 | sem `product`, com `category` | resolvida pelo F02: todas vazias → `empty_category`; nenhuma resolvida e sem qualificador de tipo → `not_found`; nenhuma resolvida com qualificador → segue sem filtro de categoria |
| 6 | pista de recomendação, ou nenhum de `category`, `max_price` e qualificador de tipo | `open_question` |
| 7 | demais casos | `listing` |

A `offer_handoff` é verdadeira só com a `quantidade pedida` (passo 1) ou sem alternativa em ±30% (Alternativas).

### Leitura da mensagem (`catalog.cues`)

O texto é normalizado pelo `normalize_name` do F02 (minúsculas, sem acento, hífen colado, outra pontuação vira espaço) e dividido em termos.

| Leitura | Regra |
|---|---|
| Quantidade | primeira ocorrência de um número de 1 a 3 dígitos, não colado a outro dígito, seguido (com ou sem espaço) de `unidade` ou `unidades`; vale de 1 em diante |
| Menção a promoção | algum termo começa com `promo` ou é `desconto`, `descontos`, `oferta` ou `ofertas` |
| Pista de recomendação | depois de tirar as saudações `bom dia`, `boa tarde`, `boa noite` e `tudo bom`, algum termo é `bom`, `boa`, `bons`, `boas`, `melhor`, `melhores`, `indica`, `indicar`, `indique`, `indicacao`, `recomenda`, `recomendar`, `recomende`, `recomendacao`, `sugere`, `sugerir`, `sugira`, `sugestao` ou `ideal` |
| Qualificadores de tipo | na categoria e na mensagem: `nylon` ou `nailon` → `nylon`; `aco` → `steel`; `eletrico`, `eletrica`, `eletricos`, `eletricas`, `eletroacustico`, `eletroacustica`, `eletroacusticos` ou `eletroacusticas` → `electronics` |

### Listagem e promoções

- **Listagem:** `filter_products` do F02 com a categoria (o texto da requisição, resolvido pelo F02), o preço máximo (preço de tabela, limite inclusivo) e `availability=available`, na ordem do F02 (preço crescente, depois id); depois, os qualificadores de tipo: um produto com a spec `strings` precisa ter um dos tipos pedidos, e um produto com a spec `electronics` precisa ter `yes` quando o qualificador elétrico foi pedido; produto sem a spec passa. Até 5 itens (`listed`), com `total` e `remaining`.
- **Promoções:** `active_promotions` do F02 (uma por produto, por `promotion_id`), só de produto `available`; até 5 itens (`promoted`), com `total` e `remaining`.
- **Pergunta aberta:** `ranked_ids(message)` do índice; ficam os produtos `available` que passam na categoria, no preço máximo e nos qualificadores de tipo, na ordem do índice; até 3 itens (`suggested`), com a ficha.

### Alternativas (fase cortável; Regra 3)

- **Conjunto:** os produtos `available` da mesma categoria do produto de referência (`filter_products` do F02), sem ele.
- **Faixa:** preço de tabela entre `0,70 × p` e `1,30 × p`, limites inclusivos, em `Decimal` exato (`p` = preço de tabela da referência).
- **Ordem:** primeiro os que têm o mesmo valor cru de `strings` da referência (`steel` ou `nylon`; referência sem `strings` não tem preferência), depois a menor diferença de preço, depois o menor preço, depois o menor id. Até 3 itens `alternative`, em resumo.
- **Sem nenhuma na faixa:** o disponível de preço mais próximo do conjunto (menor diferença, depois menor preço, depois menor id) como item `nearest`, e `offer_handoff`; conjunto vazio, nenhum item e `offer_handoff`.

| Referência | Faixa | Resultado |
|---|---|---|
| 96, aço, R$ 799,90 | R$ 559,93 a R$ 1.039,87 | 107 (R$ 799,00), 86 (R$ 749,00), 91 (R$ 899,00) |
| 113, nylon, R$ 749,00 | R$ 524,30 a R$ 973,70 | 84 (R$ 689,00), 82 (R$ 849,00), 81 (R$ 599,90) |
| 130, nylon, R$ 1.749,00 | R$ 1.224,30 a R$ 2.273,70 | 126 (R$ 1.599,00), 129 (R$ 1.899,00), 125 (R$ 1.299,00) |
| 136, `strings` 4, R$ 441,00 | R$ 308,70 a R$ 573,30 | nenhuma; `nearest` 138 (R$ 7.157,00) |

### Índice de produtos (`catalog.index`; Regra 1)

- **Documentos:** um por produto, com id `product-<id>` e o `product_id` nos metadados.
- **Texto indexado:** `<nome>. Categoria: <categoria>. <descrição> Especificações: <rótulo>: <valor>; ...`, com as specs em português (tabela abaixo). Nunca preço, estoque, situação de disponibilidade nem promoção. Com os dados reais, nenhum texto contém `R$`, o texto de `price_brl` do produto, a palavra "estoque" nem uma frase de situação (conferido no CSV).
- **Construção:** uma chamada em lote (`add_documents`), em memória; nenhum `dump` em disco.
- **Busca:** consulta em branco devolve `()`; senão, a similaridade de todos os documentos, em ordem decrescente, com empate pelo menor id.

### Specs em português

| Chave | Rótulo |
|---|---|
| `top` | tampo |
| `back_sides` | fundo e laterais |
| `neck` | braço |
| `strings` | cordas |
| `scale` | escala |
| `electronics` | eletroacústico |
| `color` | cor |
| `body` | corpo |
| `shells` | cascos |
| `pieces` | peças |
| `hardware` | ferragens |
| `keys` | teclas |
| `type` | tipo |
| `polyphony` | polifonia |

| Valor no CSV | Valor no fato |
|---|---|
| `steel` | aço |
| `nylon` | nylon |
| `yes` | sim |
| `no` | não |
| `included` | incluídas |
| `Synthesizer` | sintetizador |
| demais (madeiras, cores, medidas, contagens) | como no CSV |

Chave fora da primeira tabela sai com o próprio nome como rótulo. Exemplo: o produto 95 tem `tampo` Cedro Sólido, `fundo e laterais` Sapele, `braço` Mogno, `cordas` aço, `escala` 650mm, `eletroacústico` não e `cor` Natural.

### Constantes nomeadas

| Constante | Valor | Módulo |
|---|---|---|
| `PIX_DISCOUNT_PERCENT` | 5 | `pricing` |
| `MAX_INSTALLMENTS` | 12 | `pricing` |
| `INSTALLMENT_TIERS` | 1 a 3: R$ 50,00; 4 a 6: R$ 80,00; 7 a 12: R$ 100,00 | `pricing` |
| `LISTING_MAX_ITEMS` | 5 | `service` |
| `PROMOTIONS_MAX_ITEMS` | 5 | `service` |
| `OPEN_QUESTION_MAX_ITEMS` | 3 | `service` |
| `ALTERNATIVES_MAX_ITEMS` | 3 | `alternatives` |
| `ALTERNATIVE_PRICE_RANGE` | 0,30 | `alternatives` |
| `QUANTITY_MAX_DIGITS` | 3 | `cues` |
| `PRODUCT_INDEX_BUDGET_SECONDS` | 2,0 | `checks` |

## 7. Testing Strategy

Os testes vêm antes do código (TDD, Regra 21), não usam rede nem chave e calculam o esperado a partir do CSV bruto ou dos números do PRD, nunca pelo código sob teste. O armazém é carregado uma vez por sessão de uma cópia de `data/`; o índice com o dublê, uma vez por módulo; nenhum teste novo abre subprocesso nem espera tempo real (acordo A9). Os dublês de embeddings ficam em `tests/unit/catalog/helpers.py`: `KeywordEmbeddings` (vetor pela presença de palavras de um vocabulário fixo, com uma dimensão constante para nunca dar vetor nulo, e registro dos textos e das consultas recebidos) e `FailingEmbeddings` (falha em toda chamada com uma exceção cujo texto traz a chave sentinela do `tests/conftest.py`; uma variante bloqueia até um evento, para o teste de prazo).

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/catalog/__init__.py` | — | Pacote de testes | — |
| `tests/unit/catalog/conftest.py` | Fixtures | Armazém da cópia (sessão), índice com o dublê e serviço (módulo), registro de verificações isolado (padrão de `test_policy_checks.py`) | — |
| `tests/unit/catalog/helpers.py` | Dublês e oráculo | `KeywordEmbeddings`, `FailingEmbeddings`, busca de fato por rótulo, leitura do CSV bruto (via `tests/unit/data/helpers.py`) | — |
| `tests/unit/catalog/test_pricing.py` | Unit | `pricing` | 100% |
| `tests/unit/catalog/test_product_facts.py` | Unit | `product_facts` | 100% |
| `tests/unit/catalog/test_cues.py` | Unit | `cues` | 100% |
| `tests/unit/catalog/test_service_product.py` | Unit | `service`, produto citado | 95% |
| `tests/unit/catalog/test_service_lists.py` | Unit | `service`, nome, categoria, listagem e promoções | 95% |
| `tests/unit/catalog/test_index.py` | Unit | `index` | 95% |
| `tests/unit/catalog/test_service_open.py` | Unit | `service`, pergunta aberta | 95% |
| `tests/unit/catalog/test_checks.py` | Unit | `checks` | 95% |
| `tests/unit/catalog/test_alternatives.py` | Unit | `alternatives` e o serviço com produto indisponível | 100% |
| `tests/unit/test_cli_check.py`, `test_cli_check_policies.py`, `test_cli_check_live.py` | Integration (subprocesso já existente) | `sustenido-sdr check` com a linha nova | Linhas e teto de tempo |

**`test_pricing.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_pix_is_five_percent_off_half_up` | Os 65 produtos, com o esperado calculado no teste a partir do texto de `price_brl` | Preço no PIX igual ao oráculo; 95 → `2089.05`, 93 → `10924.05`, 120 → `332.41` (332,405) |
| `test_installments_pick_the_largest_n_of_the_tiers` | 95, 119, 120, 93 | `12x` 183,25; `3x` 53,30; `4x` 87,48; `12x` 958,25 |
| `test_tier_boundaries` | Preços sintéticos | 50,00 → `1x`; 99,99 → `1x`; 100,00 → `2x`; 150,00 → `3x`; 320,00 → `4x`; 480,00 → `6x`; 700,00 → `7x`; 1.200,00 → `12x` |
| `test_price_below_fifty_has_no_plan` | 49,99 | Sem plano |
| `test_promotional_prices` | As 4 promoções ativas | R$ 323,10; R$ 439,20; R$ 1.967,18; R$ 5.519,08; parcelas `4x` 80,78, `5x` 87,84, `12x` 163,93, `12x` 459,92 |
| `test_exact_and_rounded_tier_checks_agree_on_the_data` | 65 preços de tabela e 25 promocionais | O N pela multiplicação exata é o mesmo da parcela arredondada |
| `test_float_is_refused` | `float` em qualquer função | `TypeError` |

**`test_product_facts.py`:** `test_summary_of_available_product_without_promotion` (rótulos, tipos e origens da §6), `test_summary_with_active_promotion_has_the_trio_and_no_pix`, `test_detail_adds_pix_installments_and_specs`, `test_unavailable_product_has_no_price_facts` (96, 113, 130, 136), `test_promotion_is_dropped_when_not_available` (127 com `stock_quantity=0` em memória), `test_stock_quantity_never_changes_facts` (cada produto com o estoque trocado por outro valor positivo dá os mesmos fatos), `test_specs_are_shown_in_portuguese` (95, 139, 142, 136), `test_every_fact_follows_the_fact_contract`.

**`test_cues.py`:** `test_quantity_is_digits_followed_by_unit` ("quero 3 unidades do Martin D-28" → 3; "1 unidade" → 1; "3unidades" → 3), `test_quantity_needs_the_unit_word` ("quero 3 do D-28", "Martin D-28", "0 unidades" → nenhuma), `test_promotion_mention_terms` ("Tem promoção?", "promo", "tem desconto?", "alguma oferta?" → sim; "quanto custa?" → não), `test_recommendation_cue_ignores_greetings` ("violão bom pra criança?" → sim; "bom dia, quais violões até mil?" → não; "qual o melhor?" → sim), `test_type_qualifiers_from_category_and_message` ("violão de nylon", "de aço", "elétrico", "nylon ou aço").

**`test_service_product.py`:** `test_gd20_price_pix_and_installments`, `test_installments_in_the_lower_tiers` (119, 120), `test_active_promotions_replace_the_pix` (121, 127, 90, 94), `test_promotion_dropped_when_product_is_unavailable` (cópia com o 127 em estoque 0), `test_inactive_promotion_mentioned` (93), `test_no_promotion_fact_without_mention` (95), `test_quantity_above_stock_is_not_guaranteed` (93 com 3), `test_quantity_within_stock_has_no_fact` (93 com 2), `test_unavailable_products_are_never_available` (96, 113, 136, 130), `test_request_rejects_float_and_non_positive_price`.

**`test_service_lists.py`:** `test_ambiguous_name_lists_five_of_ten` (Yamaha), `test_unknown_product_is_not_found`, `test_empty_categories_by_category_and_by_product` (violino, sopros), `test_unknown_category_is_not_found` (acordeão), `test_listing_violoes_up_to_1000`, `test_listing_refined_by_type` (nylon: 5; aço: 7 com 5 mostrados; elétrico até R$ 1.000: só o 107), `test_type_qualifier_without_category` (categoria "nylon"), `test_active_promotions_list`, `test_promotions_list_has_no_campaign_percent`.

**`test_index.py`:** `test_index_holds_all_products_in_memory` (65 documentos, uma chamada em lote, `dump` recusado, nenhum arquivo novo), `test_indexed_text_has_no_price_stock_or_availability`, `test_ranked_ids_by_similarity_then_id`, `test_blank_query_skips_embeddings`, `test_search_failure_is_typed_without_cause` (chave sentinela fora da mensagem e do log), `test_build_failure_is_typed_without_cause`, `test_fake_mode_embeddings_build_the_index`.

**`test_service_open.py`:** `test_open_question_returns_three_available_suggestions`, `test_open_question_facts_come_from_the_store` (índice montado com descrições trocadas por texto com "R$ 1,00" e "99 unidades"), `test_recommendation_cue_chooses_open_question_over_listing` ("violão bom pra criança?" × "quais violões até R$ 1.000?"), `test_open_question_applies_exact_filters` (preço máximo, categoria e tipo), `test_search_error_propagates_typed`.

**`test_checks.py`:** `test_check_line_after_the_data_check` (registro isolado com F01, F02 e F06; modo `fake`; linhas em ordem; contêiner com 65 produtos), `test_embeddings_failure_stops_startup_without_leak`, `test_build_out_of_time_fails_closed` (o `run` da verificação chamado com um contexto de prazo de 0,05 s e o dublê que bloqueia; o evento é liberado no fim), `test_register_twice_is_refused`.

**`test_alternatives.py`:** `test_out_of_stock_alternatives` (96 → 107, 86, 91), `test_discontinued_nylon_alternatives` (113 → 84, 82, 81), `test_coming_soon_tie_broken_by_lower_price` (130 → 126, 129, 125), `test_no_alternative_within_range_offers_the_nearest` (136 → 138 e oferta de encaminhar), `test_range_limits_are_inclusive` (produtos sintéticos em exatamente 70% e 130%), `test_reference_without_strings_has_no_preference` (sintético), `test_empty_pool_offers_handoff_only` (sintético).

**Testes do `check` (modificados):** `FAKE_LINES` de `test_cli_check.py` e `ORDERED_LINES` de `test_cli_check_policies.py` com `Índice de produtos: 65 produtos, em memória` antes de `Inicialização concluída.`; `test_cli_check_live.py` espera a linha e soma 2 s ao teto do comando.
