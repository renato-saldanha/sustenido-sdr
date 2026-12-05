# Spec: F03. Índice Vetorial de Políticas

**Complexity:** medium

## 1. Technical Overview

**What:** a camada que transforma o manual de políticas (`data/políticas_da_loja.pdf`, 8 páginas, versão 2.1) em trechos recuperáveis. Ela extrai o texto do PDF em UTF-8 com o `pypdf`, confere a qualidade do texto (acentos e cedilha intactos), remove capa, cabeçalho e rodapé, divide o manual nos 25 trechos previstos (seção, título e página), reconstrói as quatro tabelas que saem desalinhadas na extração (dados da empresa, horário, pagamento e frete) e as confere, por comparação normalizada, contra os valores esperados da versão 2.1. Com os trechos, monta um índice vetorial em memória (`InMemoryVectorStore` do LangChain) com os embeddings do provedor configurado no F01 (`GoogleGenerativeAIEmbeddings` no modo `gemini`, dublê determinístico no modo `fake`) e oferece a busca de até 4 trechos ordenados por similaridade, com limiar mínimo configurável. Tudo isso entra na partida por duas verificações registradas no registro do F01, mostradas pelo `sustenido-sdr check`.

**Why:** o F08 responde sobre políticas a partir destes trechos, e o F09 aceita como valores permitidos os valores dos trechos recuperados (Regra 2). Um trecho com acento quebrado, com uma tabela desalinhada (por exemplo, "Sábado 09:00 às 18:00", como sai na extração simples) ou com o telefone errado no lugar do WhatsApp viraria resposta errada com aval do validador. Por isso a extração e as tabelas falham fechado na partida, e a busca nunca devolve o trecho "menos ruim": sem trecho acima do limiar, a lista é vazia e o F08 diz que não tem a informação.

**Scope:**

**Included:**
- Extração do texto do PDF por página com o `pypdf`, normalização (NFC, espaços, caracteres invisíveis) e conferência da qualidade do texto.
- Limpeza: capa fora dos trechos (usada só na conferência), cabeçalho corrido e rodapé `Página N` removidos, colofão final removido do trecho 10.
- Divisão em exatamente 25 trechos por uma lista fechada e ordenada dos títulos da versão 2.1, com seção, título, título da seção-pai e página.
- Reconstrução das tabelas 1.2 (dados da empresa, com a suposição de contatos do PRD), 2 (horário), 3 (formas de pagamento) e 5.2 (frete para outras cidades) em texto estruturado e em linhas tipadas, conferidas contra os valores esperados; divergência impede a partida.
- Índice vetorial em RAM com `InMemoryVectorStore` e os embeddings injetados; nada é gravado em disco.
- Busca de até 4 trechos (texto, seção, título, página e similaridade), ordenados por similaridade, com limiar mínimo configurável (`POLICY_MIN_SIMILARITY`) e lista vazia quando nenhum trecho passa dele.
- Calibração ao vivo do limiar padrão e registro do valor.
- Duas verificações de partida ("Manual de políticas" e "Índice de políticas"), registradas de forma explícita e chamadas pelo `sustenido-sdr check`; o resultado (manual e índice) fica num contêiner passado por parâmetro, para o `lifespan` do F12 reaproveitar.
- Ajustes no que o F01 fixou para o `check` (lista de linhas esperadas e medição do limite da validação no teste live: 5 s na época, 10 s desde 10-11-2026, `DEVLOG.md` §1.54), consequência direta das linhas novas.
- Atualização do `README.md` (decisões: leitor de PDF, índice em RAM e a recomendação de banco vetorial com FAISS para volumes maiores, limiar e calibração, variável nova).

**Excluded (owned by other features):**
- Respostas sobre políticas, fatos estruturais de contato e horário e a situação da loja (aberta ou fechada): F08. O F03 só expõe os trechos e as tabelas conferidas.
- Índice semântico de produtos: F06.
- Timeout de 15 s, novas tentativas e prazo de 45 s nas chamadas feitas durante a conversa: F05 (a busca deste módulo levanta erro tipado; quem chama aplica a política).
- Construção do índice no `lifespan` da API e o campo `index_ready` do `GET /health`: F12.
- Medição da qualidade de recuperação na camada golden: F15.
- Interpretação das regras do manual (parcelamento escalonado, campanhas, lojas parceiras): F06, F08 e F09. Os trechos reproduzem o manual como ele está.

**Input contracts (Consumes):**
- F01: `Settings` (`google_api_key`, `embedding_model`, `llm_mode`, `policies_pdf_path`, e o campo novo `policy_min_similarity`), `providers.build_embeddings(settings)`, o registro de verificações de `startup` (`StartupCheck`, `register_check`, `StartupError`, `StartupContext.remaining_seconds()`), as mensagens já fixadas no F01 (`DATA_FILE_MESSAGE`, `KEY_REJECTED_MESSAGE`, `INVALID_VARIABLE_MESSAGE`) e o logger com máscara.

**Output contracts (Provides):**
- Recuperação de políticas para o F08: `PolicyIndex.search(query)` devolve até 4 `PolicyPassage` (texto, seção, título, página, similaridade), ordenados por similaridade.
- Preparação para o F08 (não é dependência): o `PolicyManual` com os 25 trechos e as tabelas conferidas (horário, dados da empresa, pagamento, frete), para o F08 confrontar os seus fatos estruturais com o PDF.
- Preparação para o F12: `register_policy_checks(resources)` e o contêiner `PolicyResources`, que o `lifespan` usa para ter o manual e o índice depois da partida.

### PRD Traceability

| PRD block (F03) | Where it lands |
|---|---|
| Consumes | §1 Input contracts, §5 Interfaces |
| Provides | §1 Output contracts, §5 Interfaces |
| Capabilities | §3 Decisions, §5 Interfaces, §6 Data Model |
| Experience | §3 (calibração do limiar), §5 (busca) |
| Error Handling | O PRD não traz o bloco para o F03; os casos de falha ficam em §5 Error Handling, como decisões |

### Zonas vermelhas

- **Configuração, chave do Gemini e `.env` (F01): se aplica.** O F03 acrescenta a variável `POLICY_MIN_SIMILARITY` e faz chamadas autenticadas ao Gemini (embeddings) na partida e na busca. Regras em jogo: 14 e 28. A exceção da integração LangChain interpola o texto do erro do SDK (`GoogleGenerativeAIError`), então nenhuma exceção de terceiro sai do módulo, nem como causa nem como contexto, e o log leva só o tipo e o status. A entrega vai marcada "zona vermelha", com testes de chave sentinela que varrem mensagem e log nos caminhos de falha do Gemini.
- Nenhuma outra zona é tocada: o manual não tem dado de cliente, o F03 não tem prompt e não mexe no validador. Ponto de atenção sem ser zona: o texto dos trechos vira valor permitido no F09 (Regra 2), por isso a conferência das tabelas falha fechado.

## 2. Architecture Impact

Componentes novos no pacote `src/sustenido_sdr/policies/` e ajustes pontuais em módulos do F01:

- Novos: `policies/__init__.py`, `policies/extraction.py`, `policies/manual.py`, `policies/tables.py`, `policies/index.py`, `policies/checks.py`
- Modificados: `config.py` (campo `policy_min_similarity`), `cli/check.py` (registro das verificações do F03), `pyproject.toml` e `uv.lock` (`pypdf`), `.env.example`, `README.md`
- Testes novos e ajustados: ver §7

```mermaid
graph TD
    PDF["data/políticas_da_loja.pdf"] --> EXT["policies.extraction (pypdf, NFC)"]
    EXT --> MAN["policies.manual (limpeza, 25 trechos)"]
    MAN --> TAB["policies.tables (1.2, 2, 3, 5.2 conferidas)"]
    TAB --> MAN
    MAN --> PM["PolicyManual"]
    CFG["config.Settings"] --> PRV["providers.build_embeddings"]
    PRV --> IDX["policies.index (InMemoryVectorStore)"]
    PM --> IDX
    IDX --> GEM["Gemini embeddings API"]
    CHK["policies.checks (Manual e Índice)"] --> MAN
    CHK --> IDX
    CHK --> REG["startup (registro do F01)"]
    CLI["sustenido-sdr check"] --> CHK
    PM --> F08["F08 (fatos estruturais)"]
    IDX --> F08b["F08 (recuperação)"]
    CHK --> F12["F12 lifespan"]
```

Direção das dependências: `policies` importa só módulos do F01 (`config`, `providers`, `startup` e `logging`; o contrato de fatos não é usado, porque o F03 não produz fatos); nenhum módulo do F01 importa `policies` além do `cli/check.py`, que é raiz de composição.

## 3. Technical Decisions

| Decision | Chosen Approach | Alternative Considered | Trade-off |
|----------|----------------|----------------------|-----------|
| Leitor de PDF | `pypdf` (BSD, Python puro), modo de extração padrão, página a página; piso de versão igual ao major.minor que o `uv.lock` resolver (convenção do F01) | `pdfplumber`/`pdfminer.six`; PyMuPDF; `pdftotext` (Poppler) | Conferido no manual v2.1: o `pypdf` 6.x devolve os acentos já compostos, sem U+FFFD, e as tabelas em ordem de linha ("Sábado 09:00 às 13:00"), em cerca de 0,6 s para as 8 páginas (import em 0,25 s). O `pdftotext` exige binário externo, ausente no Windows; o PyMuPDF é AGPL e binário; o `pdfplumber` é mais pesado e mais lento para o mesmo resultado aqui. Preço: o `pypdf` junta as palavras com quebras de linha soltas, então o texto é recomposto com espaços colapsados |
| Divisão em seções | Lista fechada e ordenada dos títulos da v2.1 (número e título exatos), procurada em sequência no texto normalizado; as seções 5, 6 e 8 entram só como título-pai | Regex genérica `^\d+(\.\d+)? ` | A página 7 começa com "3. Consulta:" (passo do fluxo 7.2), que uma regex genérica tomaria pela seção 3. A lista fechada torna qualquer mudança de estrutura uma divergência explícita |
| Reconstrução das tabelas | Para cada tabela, o código declara o cabeçalho, os rótulos das linhas, as células esperadas da v2.1 e a frase que encerra a tabela; o texto da tabela é segmentado pelos rótulos e cada linha é comparada, normalizada, com as células esperadas; conferida, a tabela é renderizada em texto estruturado a partir das células | Reconstruir por coordenadas das palavras; aceitar o que vier da extração sem conferir | Fica atrelada à v2.1 (o que o PRD já pressupõe ao fixar os valores esperados); em troca, uma tabela desalinhada ou alterada nunca vira trecho, e a partida falha dizendo qual tabela e qual linha |
| Índice | `InMemoryVectorStore` do `langchain-core`, similaridade de cosseno; documentos embutidos com `RETRIEVAL_DOCUMENT` e consulta com `RETRIEVAL_QUERY` (padrões da integração na versão fixada) | FAISS; banco vetorial externo | Fora do piloto (PRD §7); com 25 trechos, a busca exaustiva é instantânea. O README justifica que, com mais dados, o indicado é um banco vetorial com os dados indexados e o FAISS no lugar do índice em RAM |
| Texto embutido | Título da seção-pai (quando houver) + número e título da seção + corpo; o trecho devolvido traz só o corpo, mais os metadados | Embutir só o corpo | O título carrega o assunto ("Direito de Arrependimento (Compras Online)") que o corpo nem sempre repete; o corpo devolvido fica limpo para o F08 e para a lista de valores permitidos do F09 |
| Ordem e quantidade | Calcula a similaridade de todos os trechos, filtra por `score >= limiar`, ordena por similaridade decrescente e, no empate, pela ordem do manual; corta em `k` (padrão 4, aceito de 1 a 4) | `similarity_search_with_score(k=4)` direto | Desempate determinístico; `k` limitado a 4 segue o limite de recuperação e impede que uma chamada devolva o manual inteiro (Regra 13) |
| Limiar | Variável `POLICY_MIN_SIMILARITY` (0 a 1), padrão fixado pela calibração ao vivo abaixo e registrado em `config.py`, `.env.example` e `README.md` | Limiar fixo no código; sem limiar | O PRD pede limiar configurável com padrão fixado na implementação; o valor depende do modelo de embeddings e só pode ser medido com o Gemini real |
| Partida | Duas verificações, registradas depois das do F01: "Manual de políticas" (local, orçamento de 3 s) e "Índice de políticas" (orçamento de 20 s, nunca acima dos 30 s do PRD) | Uma verificação só; registrar no import do módulo | Separar mostra qual etapa falhou. O registro é explícito (`register_policy_checks`), chamado pelo `check` e, depois, pelo `lifespan` do F12: registrar no import mudaria a saída do `check` e o registro global conforme a ordem dos imports nos testes |
| Imports pesados | `pypdf`, `langchain_core.vectorstores` e `providers` só são importados dentro das verificações e das funções que os usam | Import no topo do módulo | O `check` importa o pacote para registrar as verificações; o pior caso medido do F01 já fica em 4,6 a 4,8 s dos 5 s, e um import a mais no início estouraria o limite quando a validação da chave falha (medição da época; o limite passou a 10 s em 10-11-2026, `DEVLOG.md` §1.54) |
| Prazo duro do índice | Cada tentativa de construção roda numa thread daemon com `join(timeout = mín(15 s, tempo restante da partida))`; falha transitória (sem rede, tempo esgotado, HTTP 429 ou 5xx) tem até 2 novas tentativas, com espera de 1 s e 2 s, se houver tempo; chave recusada e modelo inválido não têm nova tentativa | `ThreadPoolExecutor`; confiar no timeout do SDK | O `ThreadPoolExecutor` junta as threads na saída do interpretador e prenderia o processo; a integração LangChain 4.x não repassa timeout por chamada aos embeddings. A thread pendurada não impede a saída com código 1 |
| Erros da busca | `search` converte a falha do provedor em erro tipado (`EmbeddingUnavailableError`, `EmbeddingKeyRejectedError`, `EmbeddingModelError`), classificado pelo status HTTP e pelo código de motivo, nunca pelo texto, e levantado fora do `except` | Repassar a exceção da integração | A mensagem da integração interpola o corpo da resposta (Regra 14). Timeout e novas tentativas durante a conversa ficam com o chamador (F05), que já aplica a regra das chamadas ao modelo |
| Log do `pypdf` | Logger `pypdf` em ERROR durante a extração | Deixar os avisos | O `pypdf` avisa em WARNING sobre PDF malformado ("EOF marker not found"); a mensagem que importa é a do F03 |

### Calibração do limiar padrão

Feita uma vez na implementação, com o Gemini real e os modelos padrão do F01, pelo teste `live` de calibração (§7):

1. Construir o índice dos 25 trechos.
2. Consultas de política, com a seção esperada: "prazo para devolver compra online" (4.1), "aceitam pix?" (3), "qual o horário de sábado?" (2), "qual o endereço da loja?" (1.2), "o frete é grátis em Campo Grande?" (5.1), "quanto tempo de garantia?" (8.1), "o produto veio com defeito, posso trocar?" (4.2), "como acompanho o código de rastreio?" (5.3), "a promoção acumula com o desconto do pix?" (6.2) e "posso parcelar em quantas vezes?" (3.1).
3. Consultas alheias: "previsão do tempo amanhã", "receita de bolo", "resultado do jogo", "qual a capital da França?", "me ensina a programar em Python" e "qual o melhor filme do ano?".
4. `S_alheia` = a maior similaridade de primeiro lugar entre as consultas alheias; `S_política` = a menor similaridade de primeiro lugar entre as consultas de política.
5. Se `S_alheia < S_política`, o padrão é o ponto médio, arredondado a 2 casas. Se não houver separação, a implementação para e reporta ao dono, com as medidas, antes de escolher outro caminho.
6. O valor entra em `DEFAULT_POLICY_MIN_SIMILARITY` (`config.py`), no `.env.example` e no `README.md`, junto com as medidas e a data.

Teto de custo (Regra 26): o módulo `live` conta as entradas enviadas ao modelo de embeddings por um invólucro e falha acima de 60 por execução (25 trechos mais 16 consultas distintas dão 41). As consultas alheias são o controle negativo do limiar: um limiar baixo demais reprova.

### Suposições e decisões (modo batch, política de aceite automático)

Cada item diz a linha da política que o produziu.

- **Escopo completo.** O PRD não divide o F03 em Core e Full (linha "Scope").
- **Leitor de PDF `pypdf`** (linhas "Feature requires new technology" e "Partial PRD specifications"); o CLAUDE.md e o `core.md` deixavam o leitor "a definir".
- **Lista fechada de títulos e página inicial** (linha "Technical decisions with a clear recommendation"): a página de um trecho é a página física onde o título começa, contando a capa como 1 (coincide com o rodapé "Página N"); 5.2, 7.2 e 9 atravessam a página e ficam com a inicial. O texto entre um título-pai (5, 6, 8) e a primeira subseção precisa ser vazio.
- **Limpeza** (linha "Partial PRD specifications"): capa fora dos trechos; cabeçalho corrido "Empório da Música Manual de Políticas e Procedimentos" e rodapé `Página N` removidos quando presentes (a ausência não é erro); colofão "Empório da Música — Sua música começa aqui." e "Última atualização: Junho de 2025 — Versão 2.1" removidos do trecho 10; NFC; caracteres invisíveis (U+200B, U+200C, U+200D, U+FEFF, U+00AD) removidos e U+00A0 vira espaço; espaços colapsados; cada item de lista começa uma linha nova com "•".
- **Conferência de qualidade do texto** (linha "Partial PRD specifications"): o texto não pode ter U+FFFD nem sequências típicas de mojibake (`Ã` ou `Â` seguidos de um caractere de U+0080 a U+00BF, e `â€`), e precisa conter "Empório", "políticas" e "Código de Defesa do Consumidor".
- **Conferência além da lista do PRD** (linha "Technical decisions with a clear recommendation"): o PRD lista horário, logradouro com CEP, CNPJ e as 4 formas de pagamento; o F03 confere também as demais linhas da 1.2, as 3 linhas da tabela de frete, os contatos da suposição (WhatsApp na introdução da seção 7, e-mail sem acento e telefone na capa), as 8 páginas e a versão 2.1 na capa. As regras de reconstrução valem para a v2.1, e falhar fechado é mais seguro do que reconstruir um manual diferente.
- **Normalização para comparação** (linha "Partial PRD specifications"): NFC, `casefold`, travessões e hífens (U+2010 a U+2015, U+2212 e `-`) viram `-`, a palavra "cep" (token inteiro) sai, os espaços em volta de `-` saem e os demais espaços são colapsados. Acentos não são removidos.
- **Endereço** (linha "Partial PRD specifications"): o valor da linha "Endereço" da 1.2, normalizado, precisa conter, nesta ordem, "rua 14 de maio, 3200", "centro", "campo grande", "ms" e "79202-333"; o trecho renderiza a forma "Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333", a mesma que o F08 devolve.
- **E-mail** (linha "Technical decisions with a clear recommendation"): a linha "E-mail" da tabela pode trazer a versão com acento (como está no PDF) ou sem; o trecho sempre traz `contato@emporiodamusica.com.br`, a versão da capa, que precisa estar na capa (suposição de contatos do PRD).
- **Telefones** (linha "Technical decisions with a clear recommendation"): a linha "Telefone / WhatsApp" da tabela precisa ser `(67) 3341-4444`; o trecho a rotula como telefone para ligações e acrescenta o WhatsApp `(67) 3321-4500`, que precisa estar na introdução da seção 7. O rótulo "Telefone / WhatsApp" não aparece no trecho.
- **Ambiguidades do manual mantidas** (linha "Technical decisions with a clear recommendation"): o trecho 3 reproduz "Parcela mínima de R$ 100,00" da tabela, o 7.1 reproduz "Sugerir lojas parceiras quando possível" e o 6.1 reproduz os percentuais das campanhas. A regra escalonada é do F06 (Regra 4), e lojas parceiras e campanhas são barradas pelo F09 (Regras 6 e 12); quem recebe os trechos os trata como dado.
- **Ordem das conferências e mensagens** (linha "Partial PRD specifications"): ver §5 Error Handling.
- **Limiar** (linha "Partial PRD specifications"): `score >= limiar`; variável `POLICY_MIN_SIMILARITY` entre 0 e 1; padrão pela calibração acima.
- **Consulta vazia ou só com espaços** devolve lista vazia sem chamar os embeddings (linha "Partial PRD specifications").
- **`k` de 1 a 4** (linha "Technical decisions with a clear recommendation"), padrão 4; fora disso, `ValueError`.
- **Orçamentos da partida** (linha "Partial PRD specifications"): manual 3 s (medido: cerca de 0,9 s com o import), índice 20 s, deixando folga para o F02 dentro dos 30 s que o F12 promete para dados e índices. No modo `fake`, o `check` inteiro continua em até 5 s.
- **Linhas do `check`** (linha "Partial PRD specifications"): `Manual de políticas: 25 trechos e 4 tabelas conferidas` e `Índice de políticas: pronto, em memória`.
- **Impacto no F01** (linha "Technical decisions with a clear recommendation"): o limite de 5 s do F01 (10 s desde 10-11-2026, etapa 1.54 do DEVLOG) vale para a validação (as verificações do F01); as do F03 têm orçamento próprio. Consequências: a lista de linhas esperadas do `check` no modo `fake` passa a ter as duas linhas do F03 antes da conclusão; o teste live do F01 passa a medir os 5 s até a linha do relógio (última verificação do F01), lendo a saída em tempo real, e o comando inteiro em até 5 s mais os orçamentos do F03. O texto do contrato do F01 fica desatualizado em dois pontos (CLI-CHECK-02 diz que a execução termina em até 5 s; REPO-ENVIRONMENT-02 conta 11 variáveis com padrão, e passam a ser 12). **Proposta (responsável: dono):** regenerar o contrato do F01 com essa leitura, ou registrar que ele vale para as verificações do F01.
- **Tabelas expostas ao F08** (linha "Technical decisions with a clear recommendation"): preparação, sem criar dependência.
- **Convenções de teste** (linha "Multiple conflicting patterns" e convenção do F01): dublê de embeddings por palavras-chave escrito à mão no módulo de teste do índice; servidor local no lugar do endpoint do Gemini, como nos testes do provedor do F01; variações do manual derivadas em memória da extração real; PDFs alterados (truncado; em branco de 1 página, gerado com o `pypdf`) derivados de `data/` num diretório temporário; registro de verificações isolado por teste.
- **Superfícies do contrato** (linha "Contract surface set ambiguous"): Service (consumidores F08 e F12), CLI (`check`) e Repository (como no F01). Sem HTTP nem UI.
- **Quality gate** (linha "Quality gates clarification — detected gates"): `make check`.

## 4. Component Overview

**Backend (pacote `src/sustenido_sdr/policies/`):**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `src/sustenido_sdr/policies/__init__.py` | New | API pública | Reexporta os tipos e funções da §5; não importa `pypdf` nem o vector store; importar não registra nada |
| `src/sustenido_sdr/policies/extraction.py` | New | Extração | `extract_pdf_pages(path)` com `pypdf` (import tardio), logger `pypdf` em ERROR, PDF ilegível vira `PolicyManualError` com a mensagem de arquivo do F01; normalização do texto (NFC, invisíveis, espaços) |
| `src/sustenido_sdr/policies/manual.py` | New | Manual e trechos | `parse_policy_manual(pages)` e `load_policy_manual(path)`; conferências de páginas, versão e qualidade; limpeza; lista fechada de títulos; 25 `PolicyChunk` com página; montagem do `PolicyManual` |
| `src/sustenido_sdr/policies/tables.py` | New | Tabelas | Estrutura esperada das tabelas 1.2, 2, 3 e 5.2; normalização para comparação; segmentação por rótulos; conferência; renderização do texto estruturado; linhas tipadas e `CompanyData` |
| `src/sustenido_sdr/policies/index.py` | New | Índice e busca | `build_policy_index(manual, embeddings, min_similarity)`; `PolicyIndex.search`; classificação dos erros do provedor por status e motivo; erros tipados sem texto de terceiro |
| `src/sustenido_sdr/policies/checks.py` | New | Partida | `PolicyResources`; `policy_startup_checks(...)` e `register_policy_checks(...)`; prazo duro e novas tentativas da construção do índice; tradução dos erros para as mensagens da §5 |
| `src/sustenido_sdr/config.py` | Modified | Configuração | Campo `policy_min_similarity` (`POLICY_MIN_SIMILARITY`, 0 a 1) e a constante `DEFAULT_POLICY_MIN_SIMILARITY` |
| `src/sustenido_sdr/cli/check.py` | Modified | Comando `check` | Cria um `PolicyResources` e chama `register_policy_checks` antes de `run_startup_checks` |

**Projeto e repositório:**

| File Path | New/Modified | Purpose | Key Responsibilities |
|-----------|--------------|---------|---------------------|
| `pyproject.toml`, `uv.lock` | Modified | Dependência | `pypdf` nas dependências de execução, com piso de versão |
| `.env.example` | Modified | Variável nova | `# POLICY_MIN_SIMILARITY=<padrão>` comentada com o valor padrão |
| `README.md` | Modified | Documentação | Leitor de PDF; índice em RAM e a recomendação de banco vetorial com FAISS para volumes maiores; limiar, calibração e medidas; variável nova na configuração |

**Testes:**

| File Path | New/Modified | Purpose |
|-----------|--------------|---------|
| `tests/conftest.py` | Modified | `POLICY_MIN_SIMILARITY` em `APP_ENV_VARS`; fixture de sessão com as páginas extraídas do manual (somente leitura) |
| `tests/unit/test_repository.py` | Modified | `POLICY_MIN_SIMILARITY` em `EXPECTED_DEFAULTS` com o padrão calibrado; `pypdf` coberto pela conferência de dependências |
| `tests/unit/test_config.py` | Modified | Padrão e validação de `POLICY_MIN_SIMILARITY` |
| `tests/unit/test_cli_check.py` | Modified | A lista `FAKE_LINES` passa a ter as duas linhas do F03 antes de `Inicialização concluída.` (mudança de comportamento do `check`, não ajuste para passar) |
| `tests/unit/test_cli_check_live.py` | Modified | Mede o limite do F01 até a linha do relógio, lendo a saída em tempo real (10 s desde 10-11-2026; eram 5 s); o comando inteiro em até esse limite mais os orçamentos do F03 |
| `tests/unit/test_policy_extraction.py` | New | Extração e qualidade do texto |
| `tests/unit/test_policy_manual.py` | New | Limpeza, 25 trechos, páginas, tabelas e variações |
| `tests/unit/test_policy_index.py` | New | Construção, busca, limiar, `k`, erros do provedor |
| `tests/unit/test_policy_checks.py` | New | Registro, ordem, linhas, falhas da partida, imports tardios |
| `tests/unit/test_cli_check_policies.py` | New | `check` com o F03: linhas, PDF truncado, PDF em branco, nada gravado |
| `tests/unit/test_policy_live.py` | New (`live`) | Construção com o Gemini real, consultas do PRD e calibração |

## 5. API Contracts

O F03 não expõe HTTP. Os contratos públicos são as interfaces Python do pacote `sustenido_sdr.policies` e as linhas do `sustenido-sdr check`.

### Interfaces Python

| Interface | Contrato |
|---|---|
| `load_policy_manual(path: Path) -> PolicyManual` | Extrai as páginas e chama `parse_policy_manual`; levanta `PolicyManualError` |
| `parse_policy_manual(pages: Sequence[str], *, source_name: str = POLICIES_PDF_NAME) -> PolicyManual` | Função pura sobre o texto das páginas (página 1 é a capa); faz as conferências na ordem abaixo; `source_name` entra nas mensagens |
| `extract_pdf_pages(path: Path) -> tuple[str, ...]` | Texto de cada página, na ordem; qualquer erro do `pypdf` ao abrir ou ler vira `PolicyManualError` com a mensagem de arquivo ilegível |
| `build_policy_index(manual, embeddings: Embeddings, *, min_similarity: float) -> PolicyIndex` | Embute os 25 trechos numa chamada em lote e monta o `InMemoryVectorStore`; levanta os erros de embeddings abaixo; não grava nada em disco |
| `PolicyIndex.search(query: str, *, k: int = 4, min_similarity: float \| None = None) -> list[PolicyPassage]` | Até `k` trechos com `score >= limiar` (o do índice quando `None`), em ordem decrescente de similaridade e, no empate, na ordem do manual; consulta vazia devolve `[]` sem chamar os embeddings; `k` fora de 1 a 4 levanta `ValueError`; falha do provedor levanta erro de embeddings |
| `len(PolicyIndex)` | Quantidade de trechos indexados (25) |
| `PolicyResources` | Contêiner mutável com `manual: PolicyManual \| None` e `index: PolicyIndex \| None`, preenchido pelas verificações |
| `policy_startup_checks(resources, *, extract_pages=extract_pdf_pages, embeddings_factory=build_embeddings, sleep=time.sleep) -> tuple[StartupCheck, StartupCheck]` | As duas verificações, ligadas ao contêiner; os parâmetros são as costuras de teste, com os valores de produção como padrão |
| `register_policy_checks(resources, **same_options) -> None` | Registra as duas verificações no registro do F01 (chamar uma vez por processo; o registro recusa nome repetido) |
| `PolicyManualError(message)` | `message` em português, pronta para o terminal |
| `EmbeddingError` e subclasses `EmbeddingUnavailableError`, `EmbeddingKeyRejectedError`, `EmbeddingModelError` | Mensagem fixa em inglês, sem texto de terceiro; sem `__cause__` nem `__context__` |

Exemplo de `PolicyPassage` devolvido por `search("aceitam pix?")` (ilustrativo; a similaridade depende do modelo):

```json
{
  "section": "3",
  "title": "Formas de Pagamento",
  "page": 3,
  "score": 0.71,
  "text": "Aceitamos as seguintes formas de pagamento para compras presenciais e online:\nPIX: Pagamento à vista; 5% de desconto sobre o preço de tabela.\nCartão de Débito: Pagamento à vista; Todas as bandeiras aceitas.\nCartão de Crédito: Até 12x sem juros; Parcela mínima de R$ 100,00.\nBoleto Bancário: Pagamento à vista; Compensação em até 3 dias úteis."
}
```

Exemplo do trecho 1.2 reconstruído:

```json
{
  "section": "1.2",
  "title": "Dados da Empresa",
  "parent_title": "Sobre a Empório da Música",
  "page": 2,
  "text": "Razão social: Empório da Música Instrumentos Musicais Ltda.\nNome fantasia: Empório da Música\nCNPJ: 12.345.678/0001-90\nEndereço: Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333\nWhatsApp (atendimento por mensagem): (67) 3321-4500\nTelefone para ligações: (67) 3341-4444\nE-mail: contato@emporiodamusica.com.br\nFundação: 2008"
}
```

### Comando `sustenido-sdr check`

As verificações do F03 rodam depois das do F01. Saída de sucesso no modo `fake` (stdout, código 0):

```text
Modo dos provedores: fake
Chave do Gemini: não exigida no modo fake
Rastreamento (Langfuse): desligado
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Relógio: 31/10/2026 10:00 (REFERENCE_DATE)
Manual de políticas: 25 trechos e 4 tabelas conferidas
Índice de políticas: pronto, em memória
Inicialização concluída.
```

A linha `Rastreamento (Langfuse)` é registrada pelo F01 e entrou com o F16 (onda 6, ADR-002), logo depois da linha da chave. Verificações registradas por outras funcionalidades da mesma onda (F02) entram na ordem em que a raiz de composição as registra; as linhas do F03 ficam sempre depois da linha do relógio e antes da conclusão.

### Ordem das conferências do manual

1. Abrir e ler o PDF (falha: mensagem M1).
2. 8 páginas (M3, detalhe `páginas encontradas: N; esperadas: 8`).
3. Qualidade do texto: sem U+FFFD e sem mojibake (M2).
4. "Versão 2.1" na capa (M3, `versão 2.1 não encontrada na capa`).
5. Títulos da lista fechada, em ordem (M3, `seção X não encontrada`); texto entre título-pai e primeira subseção (M3, `texto inesperado antes da seção X`).
6. Tabelas 1.2, 2, 3 e 5.2 e contatos (M4, com a tabela e a linha).
7. Palavras obrigatórias "Empório", "políticas" e "Código de Defesa do Consumidor" no texto dos trechos (M2).
8. 25 trechos (M3, `trechos encontrados: N; esperados: 25`).

### Error Handling

| Situação | Mensagem (stderr do `check`; `message` do erro) | Código de saída |
|---|---|---|
| M1. PDF que o `pypdf` não consegue abrir ou ler (por exemplo, truncado) | `Arquivo de dados não encontrado ou ilegível: políticas_da_loja.pdf. Confira se o arquivo está na pasta de dados.` (mensagem do F01) | 1 |
| M2. Texto com caracteres quebrados ou sem as palavras obrigatórias | `O texto extraído de políticas_da_loja.pdf tem caracteres quebrados. Confira o arquivo.` | 1 |
| M3. Estrutura diferente da v2.1 (páginas, versão, título ausente, texto inesperado, quantidade de trechos) | `O manual de políticas não está no formato esperado (versão 2.1): <detalhe>. Confira o arquivo políticas_da_loja.pdf.` | 1 |
| M4. Tabela ou contato divergente | `O manual de políticas diverge do esperado em <tabela>: <linha>. Confira o arquivo políticas_da_loja.pdf.` | 1 |
| M5. Embeddings sem rede, com tempo esgotado, HTTP 429 ou 5xx depois das tentativas | `Não consegui montar o índice de políticas agora (sem conexão ou tempo esgotado). Tente de novo.` | 1 |
| M6. Embeddings com HTTP 401, 403 ou 400 com motivo `API_KEY*` | `A chave do Gemini foi recusada. Confira o valor no .env.` (mensagem do F01) | 1 |
| M7. Embeddings com HTTP 404 ou 400 sem motivo de chave | `Configuração inválida em GEMINI_EMBEDDING_MODEL. Veja .env.example.` (mensagem do F01) | 1 |
| `POLICY_MIN_SIMILARITY` fora de 0 a 1 ou não numérica | `Configuração inválida em POLICY_MIN_SIMILARITY. Veja .env.example.` (validação do F01) | 1 |
| Orçamento da partida esgotado | `Algo deu errado na inicialização. Veja o log.` (comportamento do F01) | 1 |

Nomes usados em M4: tabelas `dados da empresa`, `horário de funcionamento`, `formas de pagamento`, `frete para outras cidades` e `contatos`; linhas pelos rótulos do manual (`Sábado`, `CNPJ`, `PIX`, `SEDEX (Correios)`), mais `cabeçalho`, `logradouro`, `CEP`, `WhatsApp` e `e-mail`. O nome do arquivo vem de `Settings.policies_pdf_path.name`.

Nenhuma mensagem, linha de log ou exceção leva o valor da chave nem o texto de uma resposta do Gemini; o log de falha do provedor leva só o tipo do erro e o status HTTP. O texto da consulta do cliente não é registrado em log (o F03 registra só contagens, similaridades e tempos, em DEBUG).

## 6. Data Model

Não há banco de dados. Os modelos são imutáveis (dataclasses `frozen` ou modelos pydantic `frozen`) e guardam texto, não `Decimal`: o F03 não calcula valores.

### `PolicyChunk`

| Campo | Tipo | Descrição |
|---|---|---|
| `section` | `str` | "1", "1.1", ..., "10"; "4" e "7" são as introduções |
| `title` | `str` | Título da seção, como no manual |
| `parent_title` | `str \| None` | Título da seção-pai nas subseções ("Política de Trocas e Devoluções" na 4.1); `None` nas seções de primeiro nível |
| `page` | `int` | Página física onde o título começa (1 a 8; a capa é 1) |
| `text` | `str` | Corpo limpo; tabelas em texto estruturado; NFC |

Propriedades: `heading` ("4.1 Direito de Arrependimento (Compras Online)" ou "4. Política de Trocas e Devoluções") e `embedding_text` (título-pai, `heading` e corpo).

Os 25 trechos, na ordem:

| Seção | Título | Página |
|---|---|---|
| 1 | Sobre a Empório da Música | 2 |
| 1.1 | Missão | 2 |
| 1.2 | Dados da Empresa | 2 |
| 2 | Horário de Funcionamento | 2 |
| 3 | Formas de Pagamento | 3 |
| 3.1 | Regras de Parcelamento | 3 |
| 4 | Política de Trocas e Devoluções | 4 |
| 4.1 | Direito de Arrependimento (Compras Online) | 4 |
| 4.2 | Trocas por Defeito | 4 |
| 4.3 | Trocas por Preferência | 4 |
| 4.4 | Itens Não Elegíveis para Troca | 4 |
| 5.1 | Entregas na Região Metropolitana de Campo Grande | 4 |
| 5.2 | Entregas para Outras Cidades | 4 |
| 5.3 | Código de Rastreamento | 5 |
| 6.1 | Tipos de Promoção | 6 |
| 6.2 | Regras de Promoções | 6 |
| 7 | Atendimento via WhatsApp | 6 |
| 7.1 | Diretrizes de Atendimento | 6 |
| 7.2 | Fluxo de Atendimento Padrão | 6 |
| 7.3 | Situações Especiais | 7 |
| 8.1 | Garantia Legal | 7 |
| 8.2 | Garantia do Fabricante | 7 |
| 8.3 | O que Não Cobre a Garantia | 7 |
| 9 | Privacidade e Proteção de Dados | 7 |
| 10 | Disposições Finais | 8 |

Títulos-pai sem trecho próprio: "5. Política de Frete e Entregas", "6. Promoções e Descontos" e "8. Garantia".

### `PolicyManual`

| Campo | Tipo | Descrição |
|---|---|---|
| `version` | `str` | "2.1" |
| `page_count` | `int` | 8 |
| `chunks` | `tuple[PolicyChunk, ...]` | Os 25 trechos, na ordem do manual |
| `business_hours` | `tuple[BusinessHoursRow, ...]` | 3 linhas |
| `company` | `CompanyData` | Dados da 1.2 com a suposição de contatos |
| `payment_methods` | `tuple[PaymentMethodRow, ...]` | 4 linhas |
| `shipping_options` | `tuple[ShippingOptionRow, ...]` | 3 linhas |

Método: `chunk(section) -> PolicyChunk`.

### Tabelas esperadas da v2.1

| Tabela (seção) | Cabeçalho | Linhas: rótulo → células | Fim da tabela |
|---|---|---|---|
| Dados da empresa (1.2) | `Campo Informação` (opcional) | Razão Social → "Empório da Música Instrumentos Musicais Ltda."; Nome Fantasia → "Empório da Música"; CNPJ → "12.345.678/0001-90"; Endereço → contém logradouro, bairro, cidade, UF e CEP (§3); Telefone / WhatsApp → "(67) 3341-4444"; E-mail → com ou sem acento; Fundação → "2008" | Fim da seção |
| Horário (2) | `Dia Horário` | Segunda a Sexta-feira → "09:00 às 18:00"; Sábado → "09:00 às 13:00"; Domingo e Feriados → "Fechado" | "Em datas especiais" |
| Formas de pagamento (3) | `Forma Condições Observações` | PIX → "Pagamento à vista" / "5% de desconto sobre o preço de tabela"; Cartão de Débito → "Pagamento à vista" / "Todas as bandeiras aceitas"; Cartão de Crédito → "Até 12x sem juros" / "Parcela mínima de R$ 100,00"; Boleto Bancário → "Pagamento à vista" / "Compensação em até 3 dias úteis" | Fim da seção |
| Frete para outras cidades (5.2) | `Modalidade Prazo Estimado Rastreamento Seguro` | PAC (Correios) → "5 a 12 dias úteis" / "Sim" / "Incluído"; SEDEX (Correios) → "2 a 5 dias úteis" / "Sim" / "Incluído"; Jadlog (.package) → "3 a 8 dias úteis" / "Sim" / "Incluído" | "O valor do frete é calculado" |

Contatos conferidos fora das tabelas: `(67) 3321-4500` na introdução da seção 7; `contato@emporiodamusica.com.br` e `(67) 3341-4444` na capa.

Renderização no trecho: horário `Sábado: 09:00 às 13:00`; pagamento `PIX: Pagamento à vista; 5% de desconto sobre o preço de tabela.`; frete `PAC (Correios): prazo estimado de 5 a 12 dias úteis; rastreamento: Sim; seguro: Incluído.`; 1.2 como no exemplo da §5. O texto em prosa antes e depois de cada tabela continua no trecho.

### Linhas tipadas

| Tipo | Campos (todos `str`) |
|---|---|
| `BusinessHoursRow` | `days`, `hours` |
| `PaymentMethodRow` | `method`, `conditions`, `notes` |
| `ShippingOptionRow` | `carrier`, `estimated_time`, `tracking`, `insurance` |
| `CompanyData` | `legal_name`, `trade_name`, `cnpj`, `street`, `district`, `city`, `state`, `postal_code`, `whatsapp`, `phone`, `email`, `founded` |

### `PolicyPassage`

| Campo | Tipo | Descrição |
|---|---|---|
| `section`, `title`, `page`, `text` | como em `PolicyChunk` | `text` é o corpo do trecho, sem o título |
| `score` | `float` | Similaridade de cosseno com a consulta |

### Índice

Um `Document` por trecho, com `id` `policy-<seção>`, `page_content` igual a `embedding_text` e metadados `section`, `title` e `page`. Os vetores ficam só na memória do processo; o F03 nunca chama `dump` nem grava arquivo.

### Configuração

| Variável de ambiente | Campo | Tipo | Padrão | Validação |
|---|---|---|---|---|
| `POLICY_MIN_SIMILARITY` | `policy_min_similarity` | `float` | `DEFAULT_POLICY_MIN_SIMILARITY`, fixado pela calibração (§3) | 0,0 a 1,0 |

Constantes de domínio no topo dos módulos: `POLICY_TOP_K = 4`, `EXPECTED_CHUNK_COUNT = 25`, `EXPECTED_PAGE_COUNT = 8`, `EXPECTED_VERSION = "2.1"`, `POLICY_MANUAL_BUDGET_SECONDS = 3.0`, `POLICY_INDEX_BUDGET_SECONDS = 20.0`, `POLICY_INDEX_MAX_SECONDS = 30.0`, `EMBEDDING_CALL_TIMEOUT_SECONDS = 15.0`, `EMBEDDING_RETRY_WAITS_SECONDS = (1.0, 2.0)`.

A variável nova entra nos quatro lugares da regra de arquitetura: `Settings`, `.env.example`, `APP_ENV_VARS` de `tests/conftest.py` e `EXPECTED_DEFAULTS` de `tests/unit/test_repository.py`.

## 7. Testing Strategy

**Nota (18-11-2026):** as funções de teste desta seção são o plano escrito antes do TDD, e alguns nomes finais diferem ou viraram mais de um teste. Do plano, não existem com esse nome: `test_comparison_normalization`, `test_index_builds_within_thirty_seconds` e `test_default_threshold_comes_from_index`. Os testes em vigor são os de `tests/unit/test_policy_*.py` (`DEVLOG.md` §1.57).

Os testes vêm antes do código (TDD, Regra 21), não leem o `.env` real e não usam rede, salvo o módulo `live`. O PDF é lido de `data/` sem nunca ser alterado; variações de texto são derivadas em memória e PDFs alterados vão para um diretório temporário. Testes que registram as verificações do F03 isolam o registro global do F01 (cópia de `startup._REGISTRY` por teste), para não mudar o resultado dos testes do F01 conforme a ordem.

**Test File Structure:**

| Test File | Test Type | Target | Coverage Goal |
|-----------|-----------|--------|---------------|
| `tests/unit/test_policy_extraction.py` | Unit | `policies.extraction` | 95% |
| `tests/unit/test_policy_manual.py` | Unit | `policies.manual`, `policies.tables` | 95% |
| `tests/unit/test_policy_index.py` | Unit | `policies.index` | 95% |
| `tests/unit/test_policy_checks.py` | Unit e subprocesso | `policies.checks` | 90% |
| `tests/unit/test_cli_check_policies.py` | Integration (subprocesso) | `sustenido-sdr check` com o F03 | Caminhos de sucesso e de falha do F03 |
| `tests/unit/test_policy_live.py` | Live (`live`) | Índice e busca com o Gemini real | Consultas do PRD e calibração |
| `tests/unit/test_config.py` | Unit (ajuste) | `POLICY_MIN_SIMILARITY` | Padrão e validação |
| `tests/unit/test_cli_check.py`, `tests/unit/test_cli_check_live.py` | Ajuste | Saída e tempo do `check` | Linhas novas; limite da validação (5 s na época, 10 s desde 10-11-2026) |

**`test_policy_extraction.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_extracts_eight_pages_in_order` | PDF real | 8 páginas; a 1 é a capa (traz "Versão 2.1") |
| `test_text_is_nfc_without_replacement_character` | PDF real | Sem U+FFFD; texto igual ao seu NFC |
| `test_truncated_pdf_is_unreadable` | PDF cortado nos primeiros 1024 bytes, em diretório temporário | `PolicyManualError` com a mensagem M1; sem causa nem contexto |
| `test_pypdf_warnings_do_not_reach_stderr` | PDF cortado | Nenhum aviso do `pypdf` no log capturado em WARNING |
| `test_normalization_removes_invisible_characters` | Texto sintético com U+200B, U+00AD e U+00A0 | Removidos ou trocados por espaço |

**`test_policy_manual.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_twenty_five_chunks_with_section_title_and_page` | Manual real | A tabela da §6, nesta ordem, escrita à mão como oráculo |
| `test_intro_chunks_for_sections_four_and_seven` | Manual real | Trecho 4 começa com "A Empório da Música segue as diretrizes do Código de Defesa do Consumidor"; trecho 7 traz `(67) 3321-4500` |
| `test_required_words_survive` | Manual real | "Empório", "políticas" e "Código de Defesa do Consumidor" nos trechos |
| `test_cover_header_footer_and_colophon_removed` | Manual real | Nenhum trecho com `Página <n>`, "Manual de Políticas e Procedimentos", "Uso restrito" ou "Última atualização" |
| `test_step_three_of_flow_stays_in_section_seven_two` | Manual real | "3. Consulta" dentro do trecho 7.2, com os 5 passos |
| `test_company_chunk_has_whatsapp_calls_phone_and_plain_email` | Manual real | Linhas do 1.2 da §5; sem "empóriodamusica" nem "Telefone / WhatsApp" |
| `test_business_hours_rows` | Manual real | 3 linhas da §6; trecho 2 com `Sábado: 09:00 às 13:00` |
| `test_payment_rows` | Manual real | 4 linhas da §6 |
| `test_shipping_rows` | Manual real | 3 linhas da §6 |
| `test_address_variants_are_accepted` | Travessão trocado por `-` e por `–`; "CEP" acrescentado e retirado | Carga com sucesso; mesmos dados da empresa |
| `test_divergent_hours_fail` | "Sábado" com "09:00 às 12:00"; linhas trocadas | M4 com `horário de funcionamento: Sábado` |
| `test_divergent_address_fails` | CEP "79202-334"; "Rua 15 de Maio" | M4 com `CEP` e `logradouro` |
| `test_missing_payment_row_fails` | Linha do boleto removida | M4 com `formas de pagamento: Boleto Bancário` |
| `test_missing_whatsapp_fails` | `(67) 3321-4500` retirado da seção 7 | M4 com `contatos: WhatsApp` |
| `test_missing_heading_fails` | Título 4.3 removido | M3 com `seção 4.3 não encontrada` |
| `test_text_under_parent_heading_fails` | Frase inserida entre "5. Política de Frete e Entregas" e 5.1 | M3 com `texto inesperado antes da seção 5.1` |
| `test_mojibake_and_replacement_character_fail` | "EmpÃ³rio"; U+FFFD inserido | M2 |
| `test_wrong_page_count_and_version_fail` | 7 páginas; capa com "Versão 2.2" | M3 com os detalhes da §5 |
| `test_comparison_normalization` | Pares sintéticos | Travessões, "CEP", caixa e espaços em volta de `-` não importam; acentos importam |

**`test_policy_index.py`** (dublê de embeddings por palavras-chave, escrito à mão neste módulo, com uma dimensão constante para nunca gerar vetor nulo; dublê que registra as chamadas; servidor HTTP local no lugar do endpoint de embeddings):

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_index_holds_all_chunks_in_memory` | Construção com os embeddings do modo `fake` | 25 trechos; uma chamada em lote com 25 textos; nenhum arquivo criado nem alterado no diretório de trabalho, em `data/` e no diretório do histórico |
| `test_index_builds_within_thirty_seconds` | Modo `fake` | Menos de 30 s |
| `test_search_orders_by_score_and_caps_at_four` | Consulta que casa vários trechos, limiar 0 | No máximo 4; similaridades não crescentes; texto igual ao corpo do trecho |
| `test_ties_follow_manual_order` | Dublê que dá a mesma similaridade a dois trechos | Ordem do manual |
| `test_nothing_above_threshold_returns_empty_list` | Limiar acima de qualquer similaridade | `[]` |
| `test_blank_query_skips_embeddings` | `""` e `"   "` | `[]`; o dublê não recebeu consulta |
| `test_k_outside_one_to_four_is_refused` | `k=0` e `k=5` | `ValueError` |
| `test_default_threshold_comes_from_index` | Índice com limiar 0,5 | Busca sem limiar igual à busca com 0,5 |
| `test_provider_errors_are_typed_without_cause` | Servidor local com 401, 404, 503; rede bloqueada | Erro tipado certo; sem `__cause__` nem `__context__`; chave sentinela ausente da mensagem |

**`test_policy_checks.py`:**

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_importing_package_registers_nothing_and_stays_light` | Subprocesso que importa `sustenido_sdr.policies` | Registro só com as verificações do F01; `pypdf` e `langchain_core.vectorstores` fora de `sys.modules` |
| `test_policy_checks_run_after_f01_checks` | Modo `fake`, cópia de `data/` | Linhas do F01, depois as duas do F03, depois a conclusão |
| `test_resources_hold_manual_and_index` | Idem | Contêiner com 25 trechos e um índice que responde |
| `test_divergent_hours_stop_startup` | `extract_pages` que devolve o manual com "Sábado" alterado | `StartupError` M4; nenhuma linha do índice |
| `test_address_variants_do_not_stop_startup` | `extract_pages` com travessão e "CEP" alterados | Conclusão |
| `test_index_retries_then_fails_when_gemini_unreachable` | Modo `gemini`, chave sentinela, rede bloqueada, `sleep` que registra | M5; 3 tentativas; esperas `[1.0, 2.0]`; chave fora da mensagem e do log; sem causa nem contexto |
| `test_index_rejected_key_and_bad_model_do_not_retry` | `embeddings_factory` apontada para o servidor local com 401 e com 404 | M6 e M7; 1 tentativa cada |
| `test_index_hard_deadline` | Servidor local que aceita e não responde; pouco tempo restante | M5 dentro do tempo restante mais uma folga; o processo não fica preso |
| `test_registering_twice_is_refused` | Duas chamadas de `register_policy_checks` | `ValueError` na segunda |

**`test_cli_check_policies.py`:** `test_check_shows_policy_lines_in_fake_mode` (código 0; linhas do relógio, do manual, do índice e da conclusão, nesta ordem; stderr vazio; até 5 s; nenhum arquivo novo no diretório de trabalho além da cópia de `data/`), `test_check_with_truncated_pdf_exits_1` (M1; sem a linha do manual), `test_check_with_blank_pdf_exits_1` (PDF válido de 1 página em branco gerado com o `pypdf`; M3 com `páginas encontradas: 1; esperadas: 8`). Integrado com a onda 2, o `check` mostra também as linhas das outras funcionalidades (`Dados carregados`, do F02, entre o relógio e o manual), e o stderr traz as 6 linhas WARNING do relatório de qualidade do F02, que o teste aceita no lugar do stderr vazio. Com a onda 3, o `check` mostra também `Índice de produtos: 65 produtos, em memória` (F06) depois do índice de políticas, e o `ORDERED_LINES` do teste a espera.

**`test_policy_live.py`** (marcador `live`; ignorado sem `GOOGLE_API_KEY`; índice construído uma vez por módulo; invólucro que conta as entradas de embeddings e falha acima de 60):

| Test Function | Description | Assertions |
|---------------|-------------|------------|
| `test_index_builds_with_gemini_within_thirty_seconds` | Construção com o Gemini real | 25 trechos; até 30 s; nada gravado em disco |
| `test_return_deadline_query_finds_section_4_1` | "prazo para devolver compra online" | 4.1 entre os 2 primeiros |
| `test_pix_query_finds_section_3` | "aceitam pix?" | 3 entre os 2 primeiros; o texto traz "5% de desconto sobre o preço de tabela" |
| `test_unrelated_queries_return_empty_list` | "previsão do tempo amanhã", "receita de bolo", "resultado do jogo" | `[]` com o limiar padrão |
| `test_threshold_separates_policy_and_unrelated_queries` | Conjunto de calibração da §3 | `S_alheia < padrão <= S_política`; imprime a tabela de similaridades para o registro |
| `test_embedding_budget_respected` | Ao fim do módulo | Entradas enviadas até 60 |

**Ajustes nos testes do F01:**

- `tests/unit/test_cli_check.py`: `FAKE_LINES` ganha `Manual de políticas: 25 trechos e 4 tabelas conferidas` e `Índice de políticas: pronto, em memória` antes de `Inicialização concluída.`; o limite de 5 s do modo `fake` continua.
- `tests/unit/test_cli_check_live.py`: `test_check_with_valid_key_succeeds` lê a saída em tempo real, exige a linha do relógio em até 10 s do início do processo (5 s até 10-11-2026) e o comando inteiro em até esse limite mais os orçamentos do F03.
- `tests/unit/test_config.py`: `test_policy_min_similarity_default_and_validation` (sem a variável, o padrão calibrado; "0.7" vira 0,7; "abc" e "1.5" dão `Configuração inválida em POLICY_MIN_SIMILARITY. Veja .env.example.`).

A suíte sem LLM continua abaixo de 60 s: a extração real é feita uma vez por sessão (fixture), as esperas entre tentativas são injetadas e há só três execuções novas do `check` em subprocesso.

### Documentos a conferir na entrega (Regra 24)

`README.md` (atualizado pela §4), `DEVLOG.md` e `CHECKLIST.md` (etapa do F03), `docs/PRD.md` (sem mudança), `docs/prd_progress.json` (mantido pelas skills), `docs/F01-base-do-projeto-e-configuracao/contract.md` (texto desatualizado em CLI-CHECK-02 e REPO-ENVIRONMENT-02: proposta ao dono na §3), `CLAUDE.md` e `.claude/rules/core.md` (dizem "leitor de PDF a definir" e listam os módulos do pacote sem `policies/`: proposta ao dono; o `CLAUDE.md` só muda com permissão e as regras só pelo rascunho e o `render`).
