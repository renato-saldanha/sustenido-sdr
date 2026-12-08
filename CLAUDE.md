## Estado do projeto

Protótipo de um agente de atendimento (SDR) por mensagem de texto para a loja fictícia **Empório da Música** (Campo Grande/MS), projeto de portfólio (o briefing original é um e-mail com um PDF, os dois fora do repositório). O nome do repositório/projeto é "Sustenido SDR"; a loja e a persona são "Empório da Música". Codebase e convenções em inglês. O README e as notas das conversas de exemplo são em inglês, porque o e-mail do briefing exige ("All responses must be in English!"); DEVLOG, CHECKLIST, `docs/` e PRs seguem em pt-BR, e as falas da Morgana e do cliente também.

**F01 a F09 (sem o F10), F11, F13, F14, F15 e F16 estão implementados e avaliados.** O pacote `src/sustenido_sdr/` tem a base do F01 (configuração, relógio, contrato de fatos, logger com máscara, provedores `gemini`/`fake`, verificações de partida e o comando `check`) e os subpacotes `data` (F02: carga e consulta exata dos CSVs com pandas), `policies` (F03: manual extraído com `pypdf` em 25 trechos e índice vetorial em memória), `router` (F04: roteador de intenção, com pedido e telefone extraídos por regra, e o telefone mascarado), `session` (F11: histórico e estado de sessão em JSON em `.history/`), `catalog` (F06: preço, PIX, parcelas, promoção, disponibilidade e alternativas), `orders` (F07: pedido em dois níveis), `store_info` (F08: políticas e situação da loja), `guardrails` (F09: escopo, validador de valores e filtro de privacidade), `agent` (F05: persona Morgana e pipeline do turno) e `tracing` (F16: rastreamento opcional com Langfuse, com a máscara de exportação, o handler, o rastreador e o hash do ID de sessão), e o `cli/` ganhou o subcomando `chat` (F13); o `check` também carrega os dados, monta os índices de políticas e de produtos e diz se o rastreamento está ligado. Os testes ficam em `tests/` e as ferramentas em `pyproject.toml`, `uv.lock` e `Makefile`. O F14 trouxe as 5 conversas de exemplo em `examples/`, geradas pela CLI real com `scripts/generate_examples.py`, e o F15 os 12 casos golden e os 6 adversariais em `eval/cases/`, com o executor em `tests/unit/eval/`. O F10 completo ficou fora do piloto, e o F12 (API opcional) não foi feito. Além do código, há `data/`, `docs/`, `README.md`/`DEVLOG.md`/`CHECKLIST.md` e `.claude/` (regras, agentes e configuração do workflow).

O escopo do piloto segue a ADR-001 (`docs/ADR-001-escopo-enxuto-do-piloto.md`), aprovada pelo dono em 02-11-2026: o F10 vira uma mensagem fixa (WhatsApp da loja e retorno em até 24 horas úteis, sem `handoffs.jsonl`), F06 e F07 ficam no Core Scope, F09 e F15 são reduzidos, a CLI chama o agente no mesmo processo e a API (F12) é opcional.

O F16 segue a ADR-002 (`docs/ADR-002-rastreamento-de-llm-com-langfuse.md`), com as decisões aceitas pelo dono em 03-12-2026. É um acréscimo posterior ao piloto, que nenhuma fonte do briefing pede, desligado por padrão, e entrou na `main` com a onda 6 (PR #52, 04-12-2026).

### Comandos

Gerenciador de dependências: `uv` (Python 3.11 ou superior).

- `uv sync` (ou `make install`): instala as dependências.
- `make check`: `ruff check .`, `ruff format --check .` e o `pytest` em duas passadas (tudo menos o marcador `timing` em paralelo, depois os 17 testes `timing`, que afirmam limite de tempo de parede, em série com `-n 0`); é a verificação antes de qualquer commit.
- `uv run pytest`: testes sem LLM (sem chave e sem rede). `uv run pytest -m live -n 0`: testes com o Gemini real, exigem `GOOGLE_API_KEY` e rede (dentro de um processo do xdist, todo `live` é pulado).
- `make format`: corrige e formata o código com o `ruff`.
- `uv run sustenido-sdr check`: valida configuração, dados e provedores e diz se o rastreamento (Langfuse) está ligado (código de saída 0 ou 1); `LLM_MODE=fake` roda sem chave.
- `uv run sustenido-sdr chat`: conversa com a Morgana no terminal, no mesmo processo; `--session <id>` retoma uma conversa e `--save <arquivo>` grava a transcrição. Com as duas chaves do Langfuse e `LLM_MODE=gemini`, manda um trace por turno.
- GitHub Actions (dois workflows, com as actions fixadas pelo hash do commit do release):
  - `.github/workflows/ci.yml`: roda o `make check` (sem os testes `live` e sem segredo) em toda PR e em todo push na `main`.
  - `.github/workflows/demo.yml`: grava o `docs/demo.gif` com o VHS e o Gemini real, usando o segredo `GOOGLE_API_KEY` do repositório. Roda num push, fora da `main`, que muda `scripts/demo.tape` ou o próprio workflow, ou à mão pela aba Actions. Nunca faz commit: sobe o GIF como artefato, e ele entra por PR depois de conferido.

## Guardrails de escopo (regra do dono)

Manda o que as fontes pedem, pelo caminho mais simples. Vale para código, testes e documentação, e também para as opções que o assistente recomenda.

- **Hierarquia das fontes:** o e-mail do briefing (`.claude/email.md` do checkout principal, fora do git) > o PDF do briefing (que chegou com o e-mail, fora do repositório) > ADR aprovada em `docs/` > o PRD (`docs/PRD.md`) > spec e contrato da funcionalidade. Em conflito, vale a fonte de cima: registre a divergência e peça ao dono para alinhar a de baixo.
- **Toda proposta cita a fonte.** Requisito, correção ou recomendação que não está em nenhuma fonte é acréscimo e é apresentado como acréscimo.
- **A opção recomendada é a mínima que cumpre a fonte.** O e-mail do briefing pede "you should solve it in the simplest way possible". Robustez além do critério escrito (formatos extras, casos de borda, testes a mais) não é recomendada por padrão.
- **Achado de revisão além do critério de aceite vira limitação documentada** no README, não código, salvo decisão explícita do dono (exceção explícita à Regra 19, que manda corrigir achado pequeno na mesma entrega). O que viola regra inviolável ou critério de aceite continua sendo corrigido (Regra 19).
- **Sem fonte, pergunte** antes de decidir (Regra 20).

## Stack decidida

- **Python** (única restrição obrigatória do briefing) + **LangChain**; **FastAPI** só como camada fina opcional (ADR-001).
- **Modelo e provedor: Gemini** (API do Google). A chave vai em variável de ambiente/`.env` fora do git.
- **Roteador de intenção antes do RAG:** o LLM classifica a mensagem em até 2 de 6 intenções (`product`, `policy`, `order`, `human`, `out_of_scope`, `chat`) e só então busca o contexto. Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos.
- **RAG básico** sobre os CSVs tratados e o PDF de políticas, com os vetores **em memória (RAM)**. O README deve justificar que, com uma massa de dados maior, o recomendado seria um banco vetorial com os dados indexados, e o FAISS no lugar do índice em RAM, por trabalhar melhor com altos volumes. Embeddings do próprio Gemini via LangChain (`GoogleGenerativeAIEmbeddings`) e índice no `InMemoryVectorStore`.
- **Tratamento dos dados com pandas:** carregar, limpar e consultar os CSVs de `data/`.
- **Interface: CLI no mesmo processo** (ADR-001): a CLI chama o agente diretamente. A API FastAPI é opcional e só entra se sobrar tempo.
- **Persistência do histórico de conversa** por ID de sessão, com LangChain e armazenamento em disco, para o agente responder com contexto quando o cliente se referir a algo já dito.
- **Pedido consultado em dois níveis** (piloto): o número do pedido libera só o status e a `estimated_delivery`; o número mais o telefone cadastrado libera os detalhes (itens, total, pagamento, rastreio, motivo do cancelamento). Os dados não têm CPF, por isso o telefone é o segundo fator.
- **Rastreamento opcional com Langfuse** (F16, ADR-002): o `chat` manda ao Langfuse Cloud (região UE) um trace por turno, com uma geração por chamada ao modelo de chat. Fica desligado por padrão e só liga com `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` juntas e `LLM_MODE=gemini`; as chaves vão no `.env`, fora do git. Todo span passa pela máscara do logger antes de sair (se ela falhar, o lote é descartado), a sessão vai como os 16 primeiros caracteres hexadecimais do SHA-256 do ID, e o rastreamento do LangSmith fica sempre desligado.

## Requisitos do agente

- **Persona Morgana**, atendente da Empório da Música, alinhada à loja: tom "informal mas profissional", como um amigo que entende de música (política 7.1). O prompt combina roteiro de raciocínio (skeleton of thoughts) com few-shots. Ela se apresenta dizendo que ajuda a responder mensagens com base no contexto da loja, consultar dados (preço, disponibilidade, status de pedido) e políticas (regras de troca, horários, formas de pagamento). O fora de escopo é tratado de forma educada e leve quando aparece, sem anúncio na apresentação (decisão do dono, 10-11-2026).
- **Saber o que consultar:** dados (disponibilidade, preço, status de pedido) vs. políticas (troca, horários, pagamento, frete, garantia).
- **Escopo:** a loja vende *somente instrumentos musicais*. Acessórios (cordas, palhetas, cabos, cases, pedais, amplificadores) devem ser redirecionados com educação (política 7.1).
- Nunca informar preço, estoque ou prazo sem consultar os dados; nunca prometer desconto que não está vigente (políticas 7.1 e 7.3).

## Dados (`data/`, `docs/`)

Os CSVs se chamam `<tabela>.csv` (ex.: `products.csv`), todos em UTF-8. Relações: `products.category_id → categories`, `orders.customer_id → customers`, `order_items (order_id, product_id, quantity)` liga pedidos a produtos, `promotions.product_id → products`.

Pontos que exigem tratamento ou cuidado (verificados nos dados):

- `products.status` ∈ `active` (62), `discontinued` (2), `coming_soon` (1): só `active` com `stock_quantity > 0` deve ser dado como disponível; descontinuado exige oferecer equivalente (política 7.3). `status` e estoque não bastam isolados: o produto 96 é `active` com estoque 0, o 130 é `coming_soon` com estoque 2 e o 136 é `discontinued` com estoque 13.
- `products.specs` é uma string JSON dentro do CSV; precisa ser parseada. As chaves variam por categoria (ex.: `top`/`back_sides` nos violões, `shells` na bateria).
- `promotions.is_active` é `0`/`1` (a maioria está inativa): só aplicar promoção ativa e sempre mostrar preço original + percentual (política 6.2). Promoções não acumulam com o desconto de 5% do PIX.
- `orders.status` ∈ `delivered`, `confirmed`, `pending`, `cancelled`, `shipped`; `tracking_code` só existe nos pedidos despachados/entregues (vazio nos demais) e `notes` explica cancelamentos. `order_items` não guarda preço unitário e `orders.total_brl` nem sempre bate com a soma dos itens a preço atual (pedidos 3 e 20), então o total do pedido vem de `total_brl`, sem recalcular. `payment_method` usa valores como `pix`, `credit_6x`, `credit_12x`, `boleto`, `debit`.
- Dados de clientes (nome, telefone, e-mail) são pessoais (LGPD, política 9): o agente só deve expor um pedido a quem o consulta de forma identificada, nunca listar clientes.

`data/políticas_da_loja.pdf` é o manual interno (v2.1) com horários, pagamento/parcelamento, trocas e devoluções (arrependimento 7 dias, defeito 30 dias), frete, promoções, diretrizes de WhatsApp, garantia e LGPD. Ele é a fonte de verdade para o lado "políticas"; a extração de texto precisa de `-enc UTF-8` (ex.: `pdftotext -enc UTF-8 -layout`), senão os acentos quebram. Horário de funcionamento (seção 2): segunda a sexta 09:00 às 18:00, sábado 09:00 às 13:00, domingo e feriados fechado. O WhatsApp onde o cliente conversa é o `(67) 3321-4500`; o `(67) 3341-4444` é para ligações (suposição documentada no README).

## Documentação e processo (regras do dono do projeto)

- Todo entregável está em `CHECKLIST.md`, em ordem de execução; marcar `[x]` ao concluir e registrar a etapa no `DEVLOG.md` (formato fixo: O que fiz / Por quê / Resultado / Commit).
- Manter `README.md` (em inglês, com as seções `Quick start`, `Technical decisions`, `Assumptions`, `Known limitations and next steps`, `Use of AI coding assistants` e `Example conversations`, entre outras) e `DEVLOG.md` atualizados conforme o trabalho avança. O README não tem mais nenhuma seção "a preencher", e nenhuma deve voltar a ter.
- O briefing exige **3 a 5 conversas de exemplo** em `examples/` (`.md`/`.txt`/imagem), com ao menos uma não trivial (dados em tempo real ou regra de política), e **histórico Git real** com commits de progresso (sem commit único).
- **Nada vai direto para a `main`:** sem push direto nela. Todo trabalho é feito numa branch (ex.: `feat/...`, `docs/...`, `fix/...`) e só chega à `main` por Pull Request. O merge é do dono do projeto. Desde 02-11-2026 (ADR-001 §6, desvio aprovado das Regras 22 e 23), é uma PR e uma revisão independente por onda, e não por funcionalidade; PRs empilhadas (cada uma com base na anterior) são mergeadas em ordem, com merge commit.
- Não atribuir autoria ao Claude em código, commits, PRs ou docs (o relato do workflow de IA no README/DEVLOG pode citar a ferramenta).
- Não editar este `CLAUDE.md` sem permissão do dono.
- Nunca exibir valores de chaves/tokens (como a do Gemini e as do Langfuse) em nenhuma saída; mascarar.

## Workflow de IA em `.claude/`

As skills reaproveitáveis do dono (PRD → spec → implementação → avaliação), em pt-BR, ficam desde 04-12-2026 só na pasta pessoal dele (`~/.claude/skills`), fora do projeto: `prd-writer`, `init-claude-rules`, `spec-writer`, `implement-feature`, `evaluator`, `fix-eval-failures`, `implement-and-evaluate`, `implement-and-evaluate-wt` (ondas paralelas em worktrees, só Windows com Windows Terminal + Git Bash), `resolve-merge-conflicts`, `init-docs` (README, DEVLOG e CHECKLIST a partir de modelos) e `pr-review-linus` (review de PR contra as regras invioláveis). Modelo fixo por papel: Sonnet como base, Opus só no planejamento. O PRD está em `docs/PRD.md` (15 funcionalidades em 6 ondas, progresso em `docs/prd_progress.json`). O `settings.json` só libera os scripts de `implement-and-evaluate-wt`.

### Regras e agentes (`.claude/rules/` e `.claude/agents/`)

Gerados a partir do PRD pelo `/init-claude-rules` (01-11-2026); o Claude Code os descobre sozinho, sem referência aqui. O `.claude/` fica fora do Git. As regras invioláveis são numeradas: cite pelo número ("Regra 3"); desvio de regra é parar e pedir aprovação.

- Os globs `paths:` de `arquitetura`, `dados`, `ia-e-prompts` e `integracoes` apontam para `src/sustenido_sdr/**/*.py` (ajustados depois do F01, etapa 1.16 do `DEVLOG.md`); ao criar um módulo fora desse pacote, confira se ele cai em algum glob.
- Não edite esses arquivos à mão: o manifesto trata edição manual como conflito. Edite o rascunho em `.claude/.init-claude-rules-last-stage/` e rode o `render` de novo (passo a passo em `.claude/COMO-ATUALIZAR-REGRAS.md` e na etapa 1.9 do `DEVLOG.md`).
