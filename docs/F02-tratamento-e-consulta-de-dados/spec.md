# Spec: F02. Tratamento e Consulta de Dados

**Complexity:** medium

## 1. Technical Overview

**What:** a camada de dados do agente. Carrega os 6 CSVs de `data/` uma única vez na partida com pandas, confere contagens e codificação, converte cada coluna para o tipo certo (preço e total em `Decimal` a partir do texto, datas em `date`, estoque em `int`), interpreta o JSON de `specs`, deriva a situação de disponibilidade de cada produto, gera o relatório de qualidade dos dados no log (WARNING) e expõe um armazém imutável (`DataStore`) com as consultas exatas que F06, F07 e F09 usam: ficha de produto, busca por nome tolerante a acento, caixa, espaço e hífen, busca por filtros (categoria por nome ou sinônimo, faixa de preço, disponibilidade), promoções ativas e inativas, pedido com itens e rótulos em português, dono do pedido (id e primeiro nome), conferência de telefone normalizado, vocabulário do catálogo e o conjunto de identificadores pessoais para detecção de vazamento. Registra também a própria verificação de partida, que acrescenta a linha `Dados carregados: ...` ao comando `sustenido-sdr check`.

**Why:** preço, estoque, promoção e pedido nunca podem vir de busca por similaridade (Regra 1). Os dados têm armadilhas verificadas (status e estoque que se contradizem nos produtos 96, 130 e 136; totais dos pedidos 3 e 20 diferentes da soma dos itens; só 4 promoções ativas em 25; e-mail repetido entre os clientes 11 e 43), e cada uma precisa de uma regra única, testável e aplicada num só lugar, antes de qualquer tratador montar um fato. A camada também é a fronteira de privacidade dos clientes: nenhuma consulta lista clientes nem busca pedido por nome, telefone ou e-mail (Regra 11).

**Scope:**

**Included:**
- Carga dos 6 CSVs (`products`, `categories`, `promotions`, `customers`, `orders`, `order_items`) a partir de `Settings.csv_paths`, em UTF-8, uma vez por processo; dados somente leitura durante a execução.
- Conferência das contagens esperadas (65, 9, 25, 50, 20, 22) como aviso; U+FFFD em qualquer texto e coluna obrigatória ausente como erro que impede a partida.
- Conversão explícita de tipos e tratamento declarado de valor fora do domínio, id duplicado e referência quebrada (§6).
- Interpretação de `specs` em dicionário por produto, com JSON inválido virando specs vazias e aviso.
- Situação de disponibilidade (`available`, `out_of_stock`, `discontinued`, `coming_soon`) a partir de `status` e `stock_quantity` (Regra 3).
- Promoções por produto (ativas e inativas), promoção ativa vigente (maior percentual, sem acumular) e lista das promoções ativas.
- Busca de produto por nome (aderência por termo, até 5 candidatos com o total) e busca por filtros (categoria por nome ou sinônimo, faixa de preço, disponibilidade), em ordem de preço crescente.
- Resolução de categoria por nome ou sinônimo, inclusive das categorias sem produtos (6, 7 e 8).
- Pedido com itens, total de `total_brl` sem recálculo (Regra 7), status e forma de pagamento traduzidos para o português.
- Dono do pedido (id e primeiro nome) e conferência de telefone normalizado contra um cliente dado.
- Vocabulário do catálogo e conjunto de identificadores pessoais (nomes completos, e-mails, telefones normalizados), sem ligação entre si nem com os ids.
- Relatório de qualidade na partida, no log em WARNING, sem dado pessoal.
- Verificação de partida `Dados carregados`, registrada pela raiz de composição (`cli/check.py`), com carga única reaproveitável pelo `lifespan` do F12.

**Excluded (owned by other features):**
- PIX, parcelamento, preço promocional calculado, regra de exibir promoção só para produto `available`, alternativas e índice semântico de produtos (F06).
- Níveis 1 e 2 do pedido, fluxo em dois turnos, bloqueio e expiração da verificação (F07).
- Extração e máscara do telefone na mensagem do cliente (F04).
- Validador de valores e filtro de privacidade da resposta (F09).
- Carga no `lifespan` da API e o `GET /health` (F12).

**Input contracts (Consumes):**
- F01: `Settings` (`data_dir` e os caminhos dos 6 CSVs em `csv_paths`), o registro de verificações de partida (`StartupCheck`, `register_check`, `registered_checks`, `StartupError`, a mensagem `DATA_FILE_MESSAGE`) e o logger com máscara.

**Output contracts (Provides):**
- Ficha de produto e busca por nome, categoria e faixa de preço (usadas por F06).
- Promoções de um produto, ativas e inativas, e lista das promoções ativas (usadas por F06).
- Pedido com itens (usado por F07).
- Dono do pedido (id e primeiro nome) e conferência de telefone normalizado (usados por F07).
- Vocabulário do catálogo, com as categorias sem produtos (usado por F09 e por F06).
- Conjunto de identificadores pessoais dos clientes e o normalizador de telefone (usados por F09).
- Verificação de partida `Dados carregados` e o armazém carregado uma vez por processo (usados pelo `check` e, depois, pelo `lifespan` do F12).

**Zonas vermelhas (revisão humana obrigatória, `.claude/rules/zonas-vermelhas.md`):**
- *Dados pessoais dos clientes: carga* (Regras 10, 11, 14): a carga de `customers`, o conjunto de identificadores pessoais, a ausência de consulta que liste clientes e o relatório de qualidade sem dado pessoal.
- *Disponibilidade derivada de `status` × estoque* (Regra 3): a classificação dos 65 produtos.
- Adjacentes, tratadas com o mesmo rigor: *consulta de pedido e verificação por telefone* (Regra 8), porque `phone_matches` e `order_owner` são a base da verificação do F07; e *preço e promoção* (Regras 4, 5, 7), porque a conversão de `price_brl`, `discount_percent` e `total_brl` alimenta o F06 e o F07.

Mexer nessas partes segue a regra das zonas vermelhas: avisar antes, menor mudança, teste que prova o comportamento de segurança, entrega marcada "zona vermelha" e nenhuma autoaprovação.

### PRD Traceability

| PRD block (F02) | Where it lands |
|---|---|
| Consumes | §1 Input contracts |
| Provides | §1 Output contracts, §5 Interfaces |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model |
| Experience | §5 (exemplos de busca e de filtro) |
| Error Handling | o PRD não traz bloco para o F02; o tratamento de erro está em §5 Error Handling e as escolhas em §3 Suposições |

## 2. Architecture Impact

Pacote novo `src/sustenido_sdr/data/`; o F01 recebe uma linha de composição no `cli/check.py`.

- Novos: `src/sustenido_sdr/data/__init__.py`, `models.py`, `loader.py`, `quality.py`, `search.py`, `phones.py`, `store.py`, `checks.py`
- Modificados: `src/sustenido_sdr/cli/check.py`, `tests/unit/test_cli_check.py`, `README.md`, `DEVLOG.md`, `CHECKLIST.md`
- Testes novos: `tests/unit/data/`

```mermaid
graph TD
    CSV["data/ (6 CSVs)"] --> LDR["data/loader.py (pandas)"]
    CFG["config.Settings (F01)"] --> GET["store.get_data_store"]
    CLI["sustenido-sdr check (cli/check.py)"] --> REG["checks.register_data_checks"]
    REG --> STU["startup: registro de verificações (F01)"]
    STU --> CHK["verificação Dados carregados"]
    CHK --> GET
    GET --> LDR
    LDR --> QLT["data/quality.py"]
    QLT --> LOG["logger com máscara (F01), WARNING"]
    LDR --> STO["store.DataStore (imutável)"]
    SRC["data/search.py"] --> STO
    PHN["data/phones.py"] --> STO
    STO --> F06["F06: catálogo, preço e alternativas"]
    STO --> F07["F07: pedido em dois níveis"]
    STO --> F09["F09: guardrails"]
    GET --> F12["F12: lifespan"]
```

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Pacote | `src/sustenido_sdr/data/`, um módulo por responsabilidade; `data/__init__.py` sem imports, para o pandas não carregar quando a CLI só registra a verificação | módulo único `data.py` | Mais arquivos; em troca, a regra de busca, a de telefone e a de qualidade ficam testáveis isoladas e o import do pacote é barato |
| Leitura dos CSVs | `pandas.read_csv(..., dtype=str, keep_default_na=False, encoding="utf-8")` e conversão explícita por coluna: `Decimal` a partir do texto, `int`, `date.fromisoformat`, texto vazio vira `None` onde a coluna é opcional | deixar o pandas inferir os tipos | A inferência transforma preço em `float64` e vazio em `NaN` (`.claude/rules/convencoes-python.md` §Dinheiro); a conversão manual custa algumas linhas e deixa cada decisão de domínio visível |
| Modelo exposto | registros imutáveis (dataclasses congeladas; `specs` em mapeamento somente leitura) devolvidos por um `DataStore`; os DataFrames ficam internos e servem para carga, limpeza, filtros e o relatório de qualidade | devolver DataFrames aos consumidores | Os consumidores não dependem do pandas nem conseguem alterar dados; a conversão de cerca de 190 linhas é desprezível |
| Busca por nome | normalização (minúsculas, sem acento, hífen e apóstrofo colados, outra pontuação vira espaço), comparação por token inteiro com junção de até 4 termos adjacentes dos dois lados (`gd 20` = `gd20`, `takaminegd20` = `takamine gd20`), termo de categoria que casa com os produtos da categoria e palavras vazias descartadas; sem prefixo e sem distância de edição | similaridade aproximada (distância de edição, `difflib`) | Prefixo ou distância de edição fariam `d28` casar `d28e` e quebrariam a regra de token inteiro do PRD (`Martin D-28` × `D-28E`), além de arriscar preço de produto errado (Regra 1). Erro de digitação que muda letras (`takamnie`) não casa: vira "não encontrado" ou lista de candidatos, e o consumidor pergunta |
| Linha com valor fora do domínio | descartar a linha e registrar aviso `discarded_row` com tabela, id e coluna, nunca o valor | derrubar a partida; corrigir em silêncio | Um produto ou pedido descartado vira "não encontrado", mas nenhum valor não confiável chega a um fato (Regras 1 e 3) e o relatório mostra o problema na partida; os dados atuais não têm nenhum caso |
| Registro da verificação | `register_data_checks()` idempotente, chamada pela raiz de composição (`cli/check.py` agora; o `lifespan` do F12 depois) | registrar no import do módulo | O registro no import mudaria a lista global de verificações conforme a ordem de coleta dos testes, e a camada base (F01) não pode importar o F02 (`.claude/rules/arquitetura.md`); a chamada explícita custa uma linha na composição |
| Carga única | `get_data_store(settings)` com cache por processo, pela chave do caminho resolvido de `data_dir`; a verificação de partida usa essa função, e o F12 recebe a mesma instância; `load_data_store(data_dir)` sem cache para testes | carregar de novo no `lifespan` | Cumpre "carregar uma única vez na partida" sem estado global mutável além do cache; os testes limpam o cache quando trocam de pasta |
| Import do pandas | dentro da verificação de partida e de `load_data_store`, nunca no import da CLI | import no topo de `cli/check.py` | O custo do import (cerca de 0,5 s a 1,5 s em máquina fria) sai do orçamento da verificação de dados, e não da janela anterior ao relógio de partida do F01 |
| Orçamento da carga | `DATA_LOAD_BUDGET_SECONDS = 5.0`, somado ao orçamento do F01 pelo próprio registro, dentro do limite de 30 s para dados e índices (`.claude/rules/limites-criticos.md`); a carga medida nos dados reais deve ficar abaixo de 2 s com o import do pandas | sem orçamento próprio | Estourar o orçamento encerra a partida com a mensagem de erro inesperado do F01 (falha fechada) |
| Relatório de qualidade | uma linha WARNING por anomalia, no logger `sustenido_sdr.data.quality`, em inglês como todo log (`.claude/rules/convencoes-python.md`), com código estável, tabela e ids; nunca e-mail, telefone ou nome | relatório em pt-BR no stdout | O log é do operador e segue a convenção; a linha `Dados carregados` no stdout traz a contagem de avisos em português |
| Dono do pedido separado | `get_order` não traz dado de cliente; `order_owner` devolve só id e primeiro nome; `phone_matches` devolve só booleano | `Order` com o cliente embutido | O caminho do nível 1 (F07) nunca toca dado pessoal, e nenhuma consulta revela de quem é um telefone (Regras 8 e 11) |
| Cidade do cliente | a coluna `city` não é carregada | carregar todas as colunas | Minimização (LGPD, política 9): nenhuma funcionalidade usa a cidade, e ela nunca pode sair (Regra 8) |
| Origem para o contrato de fatos | `record_source(table, key)` devolve `<tabela>.csv:<id>` (por exemplo, `products.csv:95`), a forma do exemplo da spec do F01 | número físico da linha no arquivo | O id é estável se o CSV for reordenado; a tabela `order_items`, sem chave própria, usa o `order_id` |

### Convenções fixadas para o projeto

| Item | Valor |
|---|---|
| Pacote da camada de dados | `src/sustenido_sdr/data/` (import `sustenido_sdr.data.<módulo>`; o `__init__` não reexporta nada) |
| Testes | `tests/unit/data/`, espelhando o pacote, com `__init__.py` |
| Dados de teste | cópia de `data/` em diretório temporário (convenção do F01); as variações (linha removida, coluna removida, JSON inválido, U+FFFD) são derivadas dessa cópia e nunca alteram os arquivos versionados |
| Logger do relatório | `sustenido_sdr.data.quality` |
| Consumidores obtêm o armazém por | `get_data_store(settings)` em produção; `load_data_store(path)` em teste |

### Suposições

Escolhas que o PRD não responde, tomadas pela Política de Aceite Automático do modo batch (a linha da política está entre parênteses). O dono pode revisar qualquer uma.

1. O escopo é o PRD inteiro do F02, que não tem blocos Core e Full Scope. *(Edge case "PRD has no Core Scope / Full Scope blocks")*
2. O contrato tem as superfícies `Service` (consumidores F06, F07 e F09, dependentes declarados no PRD §8) e `CLI` (a linha nova e o relatório no comando `check`, que é a partida até o F12 existir). *(Contract surface set ambiguous)*
3. Quality gate: `make check` (= `ruff check .`, `ruff format --check .` e `pytest`, sem LLM, sem chave e sem rede), detectado no `Makefile` e no `CLAUDE.md`. *(Quality gates clarification, detected gates)*
4. "Erros de digitação" cobre acento, caixa, pontuação, espaços e hífens (os exemplos do PRD: "violao", "takamine gd 20"). Não há tolerância por prefixo ("strato") nem por distância de edição ("takamnie"), pela regra de token inteiro do PRD; ver §3. *(Partial PRD specifications)*
5. Palavras vazias descartadas da consulta, em lista fechada: `o`, `a`, `os`, `as`, `um`, `uma`, `uns`, `umas`, `de`, `do`, `da`, `dos`, `das`, `no`, `na`, `nos`, `nas`, `em`, `com`, `pra`, `para`, `por`. A conjunção `e` fica de fora, porque aparece colada em modelos (`110e`). *(Partial PRD specifications)*
6. Um termo da consulta que é sinônimo de categoria (§6) casa com os produtos dessa categoria. Assim "violão takamine gd20" devolve o produto 95 como único, e "violão yamaha" põe os violões Yamaha à frente dos outros Yamaha. Os critérios do PRD não mudam. *(Technical decisions with a clear recommendation)*
7. Os sinônimos de categoria vão além da lista do PRD (violão, guitarra, baixo, bateria, teclado, ukulele) com plurais e com os instrumentos citados na descrição de cada categoria em `categories.csv`, para F06 poder responder "categoria sem produtos" a "sopros" e "violinos". `sopro` resolve para 6 e 7; `contrabaixo` resolve para 2 e 8, porque no Brasil o termo designa tanto o baixo elétrico quanto o acústico orquestral. `cordas` não é sinônimo de nada: é acessório e aparece em nomes ("7 Cordas"). *(Partial PRD specifications)*
8. A busca por filtros compara o preço de tabela (`price_brl`), com limites inclusivos; mínimo maior que o máximo devolve lista vazia, sem erro. O preço promocional é cálculo do F06. *(Partial PRD specifications)*
9. Política para dado de entrada fora do domínio (§6): valor que alimenta um fato descarta a linha; id duplicado descarta todas as linhas do id; referência quebrada mantém a linha e devolve `None` no campo derivado, exceto promoção de produto inexistente e item de pedido inexistente, que são descartados; cada caso gera aviso. *(Description too vague)*
10. Coluna obrigatória ausente e CSV estruturalmente malformado impedem a partida, com mensagem que cita o arquivo (falhar fechado, `.claude/rules/integracoes.md`). Coluna a mais é ignorada. *(Partial PRD specifications)*
11. Telefone normalizado aceita 11 dígitos (DDD e celular) ou 9 dígitos (celular sem DDD); remove `55` na frente de 13 dígitos e um `0` de tronco na frente de 12. Outro tamanho não confere com ninguém. Os 50 telefones dos dados têm 11 dígitos, DDD 67, e os 9 finais também são únicos. *(Partial PRD specifications)*
12. Empate de percentual entre promoções ativas do mesmo produto: vale a de menor `promotion_id`. A lista das promoções ativas segue a ordem de `promotion_id` (127, 121, 90, 94). `promotions_for` devolve as ativas primeiro, depois por percentual decrescente e por id. *(Partial PRD specifications)*
13. O F02 não esconde promoção ativa de produto indisponível: a regra "promoção só em produto `available`" é do F06 (Regra 5), que recebe a disponibilidade junto. O mesmo vale para `stock_quantity`, que o F02 devolve também de produto que não é `available` e que o F06 e o F09 nunca revelam (Regra 3); ver §5 Lembretes para os consumidores. *(Technical decisions with a clear recommendation)*
14. O primeiro nome é o primeiro token do campo `name`, como está no CSV ("Ana Carolina Ferreira" → "Ana"). E-mails são comparados sem diferenciar maiúsculas. *(Partial PRD specifications)*
15. A linha nova do `check` fica depois de `Relógio` e antes de `Inicialização concluída.`, porque o registro é feito depois das verificações do F01. As contagens da linha são as de registros aproveitados (depois dos descartes). *(Technical decisions with a clear recommendation)*
16. O relatório de qualidade sai no log (stderr) em toda partida com os dados reais, então o comando `check` deixa de ter stderr vazio. O item `CLI-CHECK-01` do contrato do F01 ("stderr está vazio") fica desatualizado, e o teste `test_check_succeeds_in_fake_mode` do F01 passa a esperar a linha nova e a aceitar só as linhas WARNING do relatório. Proposta (responsável: dono): regenerar o contrato do F01 com o spec-writer depois do merge do F02, ou registrar a divergência no DEVLOG. *(Technical decisions with a clear recommendation; divergência documentada)*
17. A coluna `created_at` de `products` não é carregada: nenhuma funcionalidade a usa. *(Partial PRD specifications)*
18. Itens de pedido seguem a ordem do CSV (pedido 20: produto 107 e depois 84). *(Partial PRD specifications)*
19. Consultas por id recebem `int`; id inexistente, zero ou negativo devolve `None`. *(Partial PRD specifications)*
20. Nenhuma variável de ambiente nova: o F02 usa só `DATA_DIR` do F01. *(Existing project convention)*

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/data/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/data/__init__.py` | New | Pacote | Docstring apenas; nenhum import (o pandas fica preguiçoso) |
| `src/sustenido_sdr/data/models.py` | New | Registros e enumerações | `Availability`, `ProductStatus`, `OrderStatus`; dataclasses congeladas `Category`, `Product`, `Promotion`, `ProductCandidate`, `ProductSearchResult`, `ProductFilterResult`, `OrderItem`, `Order`, `OrderOwner`, `CatalogVocabulary`, `PersonalIdentifiers` (repr só com contagens), `QualityIssue`, `QualityReport`; `DataLoadError` com mensagem pronta |
| `src/sustenido_sdr/data/loader.py` | New | Carga e tratamento | Leitura dos 6 CSVs como texto; colunas obrigatórias; U+FFFD; conversão de tipos; specs; disponibilidade; descarte de linhas, ids duplicados e referências quebradas; contagens esperadas |
| `src/sustenido_sdr/data/quality.py` | New | Relatório de qualidade | Detecção das anomalias de domínio (§6), montagem do `QualityReport` e emissão de uma linha WARNING por item, sem dado pessoal |
| `src/sustenido_sdr/data/search.py` | New | Normalização e busca | `normalize_name`, tokenização, palavras vazias, sinônimos de categoria, aderência por termo, ordenação e corte em 5 candidatos |
| `src/sustenido_sdr/data/phones.py` | New | Telefone | `normalize_phone` e a comparação com e sem DDD; nunca registra o valor |
| `src/sustenido_sdr/data/store.py` | New | Armazém e consultas | `DataStore` com as consultas da §5; `load_data_store(path)`; `get_data_store(settings)` com cache por processo; `record_source`; rótulos de status e pagamento |
| `src/sustenido_sdr/data/checks.py` | New | Verificação de partida | Verificação `Dados carregados` (import preguiçoso do armazém, `DataLoadError` vira `StartupError`, linha com contagens e avisos) e `register_data_checks()` idempotente |
| `src/sustenido_sdr/cli/check.py` | Modified | Raiz de composição do `check` | Chama `register_data_checks()` antes de `run_startup_checks` |

**Projeto e documentação:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `tests/unit/test_cli_check.py` | Modified | Oráculo do `check` (F01) | Linhas esperadas com `Dados carregados: ...`; stderr do caso de sucesso só com as linhas WARNING do relatório |
| `README.md` | Modified | "Como rodar" e decisões | Saída nova do `check`; decisão de consulta exata com pandas e da busca por nome; suposições de dados (§3) |
| `DEVLOG.md` | Modified | Diário | Entrada da etapa no formato fixo |
| `CHECKLIST.md` | Modified | Entregáveis | Item 2 ("Tratamento dos dados") atualizado conforme o avanço |

## 5. API Contracts

O F02 não expõe HTTP. Os contratos públicos são as interfaces Python consumidas por F06, F07, F09 e F12, e a linha nova do comando `check`.

### Interfaces Python

| Interface | Módulo | Contrato |
|---|---|---|
| `load_data_store(data_dir: Path) -> DataStore` | `store` | Lê e trata os 6 CSVs, emite o relatório de qualidade e devolve o armazém; levanta `DataLoadError(message)` (§ Error Handling) |
| `get_data_store(settings: Settings) -> DataStore` | `store` | Mesmo armazém para o mesmo `data_dir` resolvido durante o processo; carrega na primeira chamada; `get_data_store.cache_clear()` em teste |
| `DataStore.counts -> Mapping[str, int]` | `store` | Registros aproveitados por tabela (`products`, `categories`, `promotions`, `customers`, `orders`, `order_items`) |
| `DataStore.quality_report -> QualityReport` | `store` | Avisos da carga e anomalias de domínio, em ordem determinística (§6) |
| `DataStore.products() -> tuple[Product, ...]` | `store` | Os produtos aproveitados, por id crescente |
| `DataStore.get_product(product_id: int) -> Product \| None` | `store` | Ficha do produto |
| `DataStore.search_products(query: str) -> ProductSearchResult` | `store` | Busca por nome (§6); `match` quando um único candidato tem aderência 100%; até 5 `candidates` e o `total` |
| `DataStore.filter_products(*, category: int \| str \| None = None, min_price: Decimal \| None = None, max_price: Decimal \| None = None, availability: Availability \| None = None) -> ProductFilterResult` | `store` | Todos os produtos que passam nos filtros, por preço crescente e depois id; `categories` resolvidas e `unknown_category` |
| `DataStore.categories() -> tuple[Category, ...]` | `store` | As 9 categorias, com `product_count` |
| `DataStore.resolve_category(text: str) -> tuple[Category, ...]` | `store` | Categorias pelo nome ou sinônimo (§6), por id; vazio quando o texto não corresponde a nenhuma |
| `DataStore.promotions_for(product_id: int) -> tuple[Promotion, ...]` | `store` | Ativas e inativas do produto |
| `DataStore.active_promotion(product_id: int) -> Promotion \| None` | `store` | A promoção ativa de maior percentual, sem acumular |
| `DataStore.active_promotions() -> tuple[Promotion, ...]` | `store` | Uma por produto (a vigente), por `promotion_id` |
| `DataStore.get_order(order_id: int) -> Order \| None` | `store` | Pedido com itens, sem dado de cliente |
| `DataStore.order_owner(order_id: int) -> OrderOwner \| None` | `store` | Só `customer_id` e `first_name` do dono |
| `DataStore.phone_matches(customer_id: int, phone: str) -> bool` | `store` | Telefone informado confere com o do cliente dado; nunca revela de quem é um telefone |
| `DataStore.catalog_vocabulary() -> CatalogVocabulary` | `store` | Nomes de produtos e de categorias, categorias sem produtos e sinônimos |
| `DataStore.personal_identifiers() -> PersonalIdentifiers` | `store` | Três conjuntos sem ligação entre si: nomes completos, e-mails (minúsculas), telefones normalizados |
| `normalize_phone(raw: str) -> str \| None` | `phones` | Regra da §6 |
| `normalize_name(text: str) -> str` | `search` | Forma normalizada usada na busca, para o F09 reconhecer nomes de produto |
| `record_source(table: str, key: int) -> str` | `store` | `products.csv:95` |
| `register_data_checks() -> None` | `checks` | Acrescenta a verificação `Dados carregados` uma única vez |

Não existe, em nenhum módulo do pacote, operação pública que devolva uma coleção de clientes ou que receba nome, telefone ou e-mail para encontrar cliente ou pedido.

**Exemplos de comportamento (oráculo dos dados reais):**
- `search_products("Takamine GD20")`, `("takamine gd 20")` e `("gd20")`: `match` é o produto 95.
- `search_products("Martin D-28")`: `match` é o 93; o 108 (`D-28E`) aparece só entre os candidatos, com aderência 1/2.
- `search_products("Yamaha")`: `match` vazio; candidatos 81, 87, 82, 92 e 114, nesta ordem; `total` 10.
- `filter_products(category="violões", availability=Availability.AVAILABLE, max_price=Decimal("1000"))`: 12 produtos, 83, 85, 89, 88, 81, 84, 87, 86, 107, 82, 91 e 112.

### Comando `sustenido-sdr check`

A verificação `Dados carregados` (orçamento de 5 s) roda depois das verificações do F01. Saída de sucesso no modo `fake` com `REFERENCE_DATE=2026-10-31` e os dados reais:

```text
Modo dos provedores: fake
Chave do Gemini: não exigida no modo fake
Rastreamento (Langfuse): desligado
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Relógio: 31/10/2026 10:00 (REFERENCE_DATE)
Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, 20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)
Inicialização concluída.
```

A linha `Rastreamento (Langfuse)` é registrada pelo F01 e entrou com o F16 (onda 6, ADR-002), logo depois da linha da chave. O final da linha `Dados carregados` varia com a contagem: `(1 aviso de qualidade no log)` e `(sem avisos de qualidade)`. No stderr saem as 6 linhas WARNING do relatório (§6), no formato de log do F01, e nada mais: em `INFO` e acima, a carga não registra nenhuma outra linha (detalhes de tempo e de etapa vão para `DEBUG`). A sequência inteira continua dentro dos 5 s do item `CLI-CHECK-01` do F01.

Integrado com a onda 2, o `check` mostra também as linhas das outras funcionalidades (`Manual de políticas` e `Índice de políticas`, do F03, entre `Dados carregados` e `Inicialização concluída.`), e o stderr traz as mesmas 6 linhas WARNING do relatório de qualidade do F02. Com a onda 3, entra também `Índice de produtos` (F06), depois de `Índice de políticas`.

### Error Handling

| Situação | Comportamento | Mensagem ao usuário |
|---|---|---|
| CSV ausente, ilegível, fora de UTF-8, estruturalmente malformado ou com U+FFFD em qualquer texto | `DataLoadError`; na partida, `StartupError` e código 1 | `Arquivo de dados não encontrado ou ilegível: <arquivo>. Confira se o arquivo está na pasta de dados.` (a mesma do F01) |
| Coluna obrigatória ausente | `DataLoadError`; na partida, código 1 | `Arquivo de dados com formato inesperado: <arquivo>. Confira o cabeçalho do arquivo.` |
| Contagem diferente da esperada | aviso `row_count_mismatch`; a carga segue | — |
| `specs` inválido ou que não é objeto JSON de valores escalares | specs vazias e aviso `invalid_specs_json` | — |
| Valor fora do domínio em coluna que alimenta fato | linha descartada e aviso `discarded_row` | — |
| Id duplicado | todas as linhas do id descartadas e aviso `duplicate_id` | — |
| Referência quebrada | conforme §6 e aviso `broken_reference` | — |
| Telefone de cliente impossível de normalizar | telefone `None` (nunca confere) e aviso `invalid_phone` | — |
| Forma de pagamento fora do padrão | rótulo `None` e aviso `unknown_payment_method` | — |
| Erro inesperado durante a carga | o registro do F01 converte em `Algo deu errado na inicialização. Veja o log.`, com o detalhe só no log mascarado | idem |
| Consulta por id inexistente, busca sem termos, categoria desconhecida, telefone inválido na conferência | `None`, resultado vazio, `unknown_category=True` e `False`, respectivamente; nunca exceção | — |

Nenhuma mensagem de erro, aviso ou linha de log traz o valor de uma célula: só arquivo, tabela, id e coluna, porque a célula pode ser dado pessoal (Regras 11 e 14). Falhas cuja exceção original carrega o conteúdo do arquivo (`UnicodeDecodeError`) são calculadas dentro do `except` e levantadas fora dele, como no F01.

## 6. Data Model

Não há banco de dados. Os modelos são os registros devolvidos pelo armazém, as regras de conversão por coluna e as regras de normalização.

### Registros (dataclasses congeladas)

| Registro | Campos |
|---|---|
| `Category` | `category_id: int`, `name: str`, `description: str`, `product_count: int`; `is_empty` (propriedade) |
| `Product` | `product_id: int`, `name: str`, `category_id: int`, `category_name: str \| None`, `description: str`, `specs: Mapping[str, str]` (somente leitura), `price: Decimal` (2 casas), `status: ProductStatus`, `stock_quantity: int`, `availability: Availability` |
| `Promotion` | `promotion_id: int`, `product_id: int`, `discount_percent: Decimal`, `description: str`, `is_active: bool` |
| `ProductCandidate` | `product: Product`, `adherence: Fraction` (termos casados / termos da consulta) |
| `ProductSearchResult` | `match: Product \| None`, `candidates: tuple[ProductCandidate, ...]` (até 5, o `match` em primeiro quando existe), `total: int` |
| `ProductFilterResult` | `products: tuple[Product, ...]`, `categories: tuple[Category, ...]`, `unknown_category: bool` |
| `OrderItem` | `product_id: int`, `product_name: str \| None`, `quantity: int` |
| `Order` | `order_id: int`, `order_date: date`, `status: OrderStatus`, `status_label: str`, `total: Decimal`, `payment_method: str`, `payment_label: str \| None`, `tracking_code: str \| None`, `estimated_delivery: date \| None`, `notes: str \| None`, `items: tuple[OrderItem, ...]` |
| `OrderOwner` | `customer_id: int`, `first_name: str` |
| `CatalogVocabulary` | `product_names: tuple[str, ...]`, `category_names: tuple[str, ...]`, `empty_category_names: tuple[str, ...]`, `category_synonyms: Mapping[str, tuple[int, ...]]` |
| `PersonalIdentifiers` | `full_names: frozenset[str]`, `emails: frozenset[str]`, `phones: frozenset[str]`; `repr` e `str` mostram só as contagens |
| `QualityIssue` | `code: str`, `table: str`, `ids: tuple[int, ...]`, `message: str` (inglês) |
| `QualityReport` | `issues: tuple[QualityIssue, ...]`; `warning_count` |

Enumerações (valores em inglês): `Availability` = `available`, `out_of_stock`, `discontinued`, `coming_soon`; `ProductStatus` = `active`, `discontinued`, `coming_soon`; `OrderStatus` = `delivered`, `shipped`, `confirmed`, `pending`, `cancelled`.

### Conversão e domínio por coluna

Todas as colunas são lidas como texto, com as pontas aparadas. Regra geral: violação em coluna marcada "descarta" remove a linha com aviso `discarded_row` (tabela, id, coluna).

| Tabela | Coluna | Tipo depois da conversão | Domínio | Violação |
|---|---|---|---|---|
| todas | chave (`*_id` da própria tabela) | `int` | > 0, única | não inteiro: descarta; duplicada: descarta todas (`duplicate_id`) |
| `products` | `price_brl` | `Decimal`, 2 casas, `ROUND_HALF_UP` | ≥ 0 | descarta |
| `products` | `name` | `str` | não vazio | descarta |
| `products` | `category_id` | `int` | categoria existente | inexistente: mantém, `category_name=None` (`broken_reference`) |
| `products` | `stock_quantity` | `int` | ≥ 0 | descarta |
| `products` | `status` | `ProductStatus` | `active`, `discontinued`, `coming_soon` | descarta |
| `products` | `specs` | `Mapping[str, str]` | objeto JSON com valores texto, número ou booleano (convertidos para texto) | specs vazias (`invalid_specs_json`) |
| `products` | `description` | `str` | qualquer | — |
| `categories` | `name`, `description` | `str` | `name` não vazio | descarta |
| `promotions` | `product_id` | `int` | produto existente | descarta (`broken_reference`) |
| `promotions` | `discount_percent` | `Decimal` | 0 < p < 100 | descarta |
| `promotions` | `is_active` | `bool` | `0` ou `1` | descarta (nunca adivinha "ativa") |
| `customers` | `name` | `str` | não vazio | descarta |
| `customers` | `phone` | `str` normalizado (11 dígitos) | `normalize_phone` com 11 dígitos | mantém com `None` (`invalid_phone`) |
| `customers` | `email` | `str` em minúsculas | qualquer; vazio vira `None` | — |
| `orders` | `customer_id` | `int` | cliente existente | inexistente: mantém, sem dono (`broken_reference`) |
| `orders` | `order_date` | `date` | ISO `AAAA-MM-DD` | descarta |
| `orders` | `status` | `OrderStatus` | os 5 valores | descarta |
| `orders` | `total_brl` | `Decimal`, 2 casas | ≥ 0 | descarta |
| `orders` | `payment_method` | `str` | `pix`, `debit`, `boleto`, `credit_<N>x` com N de 1 a 12 | mantém, `payment_label=None` (`unknown_payment_method`) |
| `orders` | `tracking_code`, `notes` | `str \| None` | vazio vira `None` | — |
| `orders` | `estimated_delivery` | `date \| None` | vazio vira `None`; senão ISO | data inválida: descarta |
| `order_items` | `order_id` | `int` | pedido existente | descarta (`broken_reference`) |
| `order_items` | `product_id` | `int` | produto existente | inexistente: mantém, `product_name=None` (`broken_reference`) |
| `order_items` | `quantity` | `int` | ≥ 1 | descarta |

Colunas obrigatórias: `products` (`product_id`, `price_brl`, `name`, `category_id`, `description`, `stock_quantity`, `status`, `specs`), `categories` (`category_id`, `name`, `description`), `promotions` (`promotion_id`, `product_id`, `discount_percent`, `description`, `is_active`), `customers` (`customer_id`, `name`, `phone`, `email`), `orders` (`order_id`, `customer_id`, `order_date`, `status`, `total_brl`, `payment_method`, `tracking_code`, `estimated_delivery`, `notes`), `order_items` (`order_id`, `quantity`, `product_id`). Ignoradas: `products.created_at` e `customers.city`.

### Lembretes para os consumidores (F06 e F09)

A camada de dados devolve o que está nos CSVs e não esconde nada por conta da disponibilidade. Quem redige a resposta precisa fazer isso:

- **Estoque (Regra 3):** `Product.stock_quantity` vem preenchido também para produto que não é `available` (o 136 é `discontinued` com estoque 13, o 130 é `coming_soon` com estoque 2). O F06 e o F09 nunca levam a quantidade ao bloco de fatos nem à resposta; só a `availability` vai adiante.
- **Promoção (Regra 5):** `active_promotion` e `active_promotions` devolvem a promoção ativa mesmo de produto que não é `available`. Com os dados atuais as 4 ativas (127, 121, 90 e 94) são de produtos `available`, mas isso é coincidência dos dados, não garantia. O F06 só aplica promoção a produto `available` e, quando aplica, mostra preço original, percentual e preço promocional, sem somar o PIX.
- **Identificadores pessoais:** `personal_identifiers()` é exclusivo do filtro de saída do F09 (ver a docstring).

Contagens esperadas (`EXPECTED_ROW_COUNTS`, linhas lidas antes dos descartes): `products` 65, `categories` 9, `promotions` 25, `customers` 50, `orders` 20, `order_items` 22.

### Disponibilidade (Regra 3)

| `status` | `stock_quantity` | `availability` | Nos dados |
|---|---|---|---|
| `active` | > 0 | `available` | 61 produtos |
| `active` | 0 | `out_of_stock` | 96 |
| `discontinued` | qualquer | `discontinued` | 113 e 136 |
| `coming_soon` | qualquer | `coming_soon` | 130 |

### Promoções

- Ativa = `is_active` verdadeiro. Vigente no produto = a ativa de maior `discount_percent`; empate, a de menor `promotion_id`; nunca soma percentuais.
- Nos dados: ativas 12 (produto 127, 10%), 14 (121, 20%), 19 (90, 18%) e 24 (94, 8%); o produto 93 tem duas inativas "Promoção de Páscoa" (6, 15%, e 23, 10%).

### Busca por nome

1. **Normalização** (`normalize_name`): forma NFKD sem marcas combinantes (`ç` → `c`, `é` → `e`); `casefold`; hífens (`-`, U+2010 a U+2015, U+2212) e apóstrofos (`'`, U+2019) removidos sem espaço (`D-28` → `d28`, `'50s` → `50s`); todo outro caractere fora de `[0-9a-z]` vira espaço; espaços colapsados. Tokens = partes separadas por espaço.
2. **Consulta**: normalizada, tokenizada e sem as palavras vazias da §3 (Suposição 5). Sem termos, o resultado é vazio (`total` 0).
3. **Casamento de termo**: um termo da consulta casa com um produto quando pertence a uma sequência de 1 a 4 termos adjacentes (`MAX_JOINED_TERMS`) cuja concatenação é igual à concatenação de uma sequência de 1 a 4 tokens adjacentes do nome; ou quando o termo é sinônimo de categoria e o produto é dessa categoria. Nunca por prefixo ou substring.
4. **Aderência**: termos casados ÷ termos da consulta, em fração exata. Candidatos são os produtos com aderência maior que zero, de qualquer disponibilidade.
5. **Ordem**: aderência decrescente, preço crescente, id crescente. `candidates` = os 5 primeiros (`SEARCH_MAX_CANDIDATES`); `total` = todos os candidatos.
6. **Único**: `match` é o candidato com aderência 1 quando ele é o único com aderência 1; senão `None`.

### Sinônimos de categoria (formas normalizadas)

| Termos | Categorias |
|---|---|
| `guitarra`, `guitarras` | 1 |
| `baixo`, `baixos` | 2 |
| `contrabaixo`, `contrabaixos` | 2 e 8 |
| `bateria`, `baterias`, `percussao` | 3 |
| `teclado`, `teclados`, `piano`, `pianos`, `sintetizador`, `sintetizadores` | 4 |
| `violao`, `violoes` | 5 |
| `sopro`, `sopros` | 6 e 7 |
| `flauta`, `flautas`, `clarinete`, `clarinetes`, `saxofone`, `saxofones`, `sax`, `oboe`, `oboes`, `madeiras` | 6 |
| `trompete`, `trompetes`, `trombone`, `trombones`, `tuba`, `tubas`, `trompa`, `trompas`, `metais` | 7 |
| `violino`, `violinos`, `viola`, `violas`, `violoncelo`, `violoncelos`, `cello`, `cellos` | 8 |
| `ukulele`, `ukuleles` | 9 |

`resolve_category` também aceita o nome normalizado completo de cada categoria (por exemplo, `cordas orquestrais`). Com texto de vários termos, devolve a união das categorias dos termos reconhecidos.

### Telefone

- `normalize_phone`: só dígitos; 13 dígitos começando com `55` perdem o `55`; 12 dígitos começando com `0` perdem o `0`; o resultado vale se tiver 11 dígitos (DDD e celular) ou 9 (celular sem DDD), senão `None`.
- `phone_matches(customer_id, phone)`: falso se o cliente não existe, se o telefone dele é `None` ou se o informado normaliza para `None`; com 11 dígitos compara tudo; com 9 compara os 9 finais do cadastro.
- Exemplo do PRD: `(67) 99789-0123`, `67 99789-0123`, `+55 (67) 99789-0123`, `5567997890123` e `99789-0123` conferem com o cliente 14; `(67) 99789-0124` não.

### Rótulos em português

| `status` | `status_label` |
|---|---|
| `delivered` | entregue |
| `shipped` | enviado |
| `confirmed` | confirmado |
| `pending` | pendente |
| `cancelled` | cancelado |

| `payment_method` | `payment_label` |
|---|---|
| `pix` | PIX |
| `debit` | débito |
| `boleto` | boleto |
| `credit_<N>x` | cartão de crédito em N vezes |

### Relatório de qualidade

Uma linha WARNING por item, no formato `Data quality [<code>]: <message>`. Primeiro os avisos da carga, depois as anomalias de domínio, cada grupo na ordem da tabela.

| Código | Quando | Ids citados |
|---|---|---|
| `row_count_mismatch` | linhas lidas ≠ contagem esperada | — (tabela, lidas e esperadas) |
| `duplicate_id` | chave repetida | ids repetidos |
| `discarded_row` | valor fora do domínio | id da linha e a coluna |
| `broken_reference` | referência inexistente | ids das linhas |
| `invalid_specs_json` | `specs` inválido | ids dos produtos |
| `invalid_phone` | telefone de cliente impossível de normalizar | ids dos clientes |
| `unknown_payment_method` | forma de pagamento fora do padrão | ids dos pedidos |
| `order_total_mismatch` | `total_brl` ≠ soma de quantidade × preço de tabela atual dos itens | pedidos 3 e 20 |
| `status_stock_conflict` | `active` com estoque 0, ou `coming_soon`/`discontinued` com estoque > 0 | produtos 96, 130 e 136 |
| `order_with_coming_soon_product` | pedido com item de produto `coming_soon` | pedidos 3 e 14 (produto 130) |
| `empty_category` | categoria sem produtos | categorias 6, 7 e 8 |
| `active_promotions` | sempre (informativo): ativas em total | produtos 127, 121, 90 e 94 (4 de 25) |
| `duplicate_email` | e-mail repetido, sem diferenciar maiúsculas | clientes 11 e 43 |

Com os dados reais saem exatamente as 6 anomalias de domínio. Nenhuma linha cita e-mail, telefone ou nome de cliente.

## 7. Testing Strategy

**Nota (18-11-2026):** as funções de teste desta seção são o plano escrito antes do TDD, e alguns nomes finais diferem ou viraram mais de um teste. Do plano, não existem com esse nome: `test_customer_city_is_not_loaded`. Os testes em vigor são os de `tests/unit/data/` (`DEVLOG.md` §1.57).

Os testes vêm antes do código (TDD, Regra 21), não usam rede nem chave e calculam o esperado a partir do CSV bruto ou dos números do PRD, nunca pelo código sob teste. Os dados vêm de uma cópia de `data/` em diretório temporário; as variações são derivadas dessa cópia.

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/data/__init__.py` | — | Pacote de testes | — |
| `tests/unit/data/conftest.py` | Fixtures | Armazém carregado de uma cópia de `data/` (uma vez por sessão); auxiliar que reescreve um CSV da cópia (remover linha ou coluna, trocar célula); log capturado; registro de verificações isolado | — |
| `tests/unit/data/test_loader.py` | Unit | `loader` | 95% |
| `tests/unit/data/test_specs_and_availability.py` | Unit | specs e disponibilidade | 100% |
| `tests/unit/data/test_promotions.py` | Unit | promoções | 100% |
| `tests/unit/data/test_search.py` | Unit | `search` | 95% |
| `tests/unit/data/test_filters.py` | Unit | filtros e categorias | 95% |
| `tests/unit/data/test_orders.py` | Unit | pedidos | 100% |
| `tests/unit/data/test_customers.py` | Unit | `phones`, dono do pedido, identificadores, fronteira de privacidade | 100% |
| `tests/unit/data/test_quality.py` | Unit | `quality` | 100% |
| `tests/unit/data/test_checks.py` | Unit | `checks` e `get_data_store` | 95% |
| `tests/unit/test_cli_check.py` | Integration (subprocesso) | `sustenido-sdr check` com a linha nova | Todos os caminhos de saída do F02 |

**`test_loader.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_loads_expected_row_counts` | Dados reais | Contagens 65, 9, 25, 50, 20, 22; nenhum `row_count_mismatch` |
| `test_loaded_text_has_no_replacement_character` | Dados reais | Nenhum campo de texto dos registros contém U+FFFD |
| `test_replacement_character_fails_naming_file` | U+FFFD na descrição do produto 81 | `DataLoadError` com a mensagem de arquivo ilegível citando `products.csv` |
| `test_missing_column_fails_naming_file` | `orders.csv` sem `total_brl` | `DataLoadError` com a mensagem de formato inesperado |
| `test_row_count_difference_is_a_warning` | `products.csv` sem o produto 136 | Carga sem erro, 64 produtos, aviso `row_count_mismatch` |
| `test_prices_are_decimals_built_from_text` | Produto 81 e pedido 4 | `Decimal("599.90")` e `Decimal("799.90")`; tipo `Decimal`, nunca `float` |
| `test_out_of_domain_row_is_discarded` | `price_brl` = `abc` no produto 81 | Produto 81 ausente; aviso `discarded_row` com tabela, id e coluna, sem o valor |
| `test_duplicate_id_discards_all_rows` | Linha do produto 81 repetida | Produto 81 ausente; aviso `duplicate_id` |
| `test_records_are_read_only` | Alterar campo do produto e item de `specs` | Ambas as alterações falham; nova leitura devolve o original |
| `test_customer_city_is_not_loaded` | Introspecção dos registros e do armazém | Nenhum campo de cidade em registro devolvido |

**`test_specs_and_availability.py`:** `test_all_specs_are_dicts`, `test_specs_keys_vary_by_category` (95: `top`, `back_sides`, `strings`, `scale`; 139: `shells`, `pieces`, `hardware`; 131: `body`), `test_invalid_specs_json_warns_and_empties` (produto 95 com `{"top": `), `test_availability_counts` (61, 1, 2, 1), `test_status_and_stock_conflicts` (96, 130 com estoque 2, 136 com estoque 13, 113).

**`test_promotions.py`:** `test_active_promotions_are_exactly_four` (127, 121, 90, 94 com 10, 20, 18, 8), `test_inactive_promotions_of_93_are_queryable`, `test_best_active_promotion_without_stacking` (promoções 6 e 23 ativas na cópia → 15%), `test_product_without_promotions` (81).

**`test_search.py`:** `test_gd20_variants_return_product_95`, `test_martin_d28_main_and_secondary`, `test_yamaha_returns_five_of_ten_in_order`, `test_accents_case_hyphen_and_joined_terms` (`VIOLÃO takamine GD-20`, `takaminegd20`), `test_category_term_counts_for_its_products`, `test_stopwords_are_ignored`, `test_no_prefix_or_substring_match` (`strato`, `d28` não casa o 108), `test_unknown_product_returns_empty`.

**`test_filters.py`:** `test_violoes_available_up_to_1000`, `test_category_synonyms_resolve` (guitarra, baixo, bateria, teclado, violão, ukulele), `test_empty_categories_resolve_with_zero_products` (`violino`, `sopros`), `test_unknown_category_is_flagged` (`acordeão`), `test_price_bounds_are_inclusive_on_table_price`, `test_min_above_max_returns_empty`.

**`test_orders.py`:** `test_totals_come_from_total_brl` (3 e 20), `test_order_8_fields`, `test_order_20_items_and_notes`, `test_order_without_tracking_and_delivery` (9), `test_status_and_payment_labels` (1, 3, 4, 13), `test_unknown_order_returns_none` (21, 0, −1), `test_order_has_no_customer_fields`.

**`test_customers.py`:** `test_order_owner_has_only_id_and_first_name` (8 → 2, "Ana"), `test_phone_formats_match_customer_14`, `test_wrong_or_foreign_phone_does_not_match`, `test_normalize_phone_rules`, `test_personal_identifiers_are_unlinked_sets`, `test_personal_identifiers_repr_hides_values`, `test_public_interface_has_no_customer_listing_or_reverse_lookup` (introspecção dos nomes, parâmetros e retornos públicos do pacote).

**`test_quality.py`:** `test_report_lists_the_six_known_anomalies`, `test_report_is_logged_as_warnings`, `test_report_has_no_personal_data` (varre as linhas contra `personal_identifiers()`).

**`test_checks.py`:** `test_data_check_line_after_f01_checks` (registro isolado, modo `fake`, cópia de `data/`), `test_register_is_idempotent`, `test_store_is_loaded_once_per_process`, `test_load_error_becomes_startup_error`, `test_quality_count_wording` (0, 1 e 6 avisos).

**`test_cli_check.py` (modificado):** `test_check_succeeds_in_fake_mode` passa a esperar a linha `Dados carregados: ...` e a aceitar no stderr só as linhas WARNING do relatório; novos `test_check_reports_data_quality_on_stderr`, `test_check_with_invalid_specs_still_succeeds`, `test_check_with_missing_column_exits_1`.
