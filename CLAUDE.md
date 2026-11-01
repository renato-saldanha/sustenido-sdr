# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Estado do projeto

Protótipo de um agente de atendimento (SDR) por mensagem de texto para a loja fictícia **Empório da Música** (Campo Grande/MS), feito como desafio técnico de AI Engineer (`docs/desafio_tecnico_ai_eng_artefact.pdf`). O nome do repositório/projeto é "Sustenido SDR"; a loja e a persona são "Empório da Música". Codebase e convenções em inglês; documentação, PRs e respostas do agente em pt-BR.

**Só o F01 (base do projeto) está implementado.** O pacote `src/sustenido_sdr/` tem configuração, relógio, contrato de fatos, logger com máscara, provedores (`gemini`/`fake`), verificações de partida e o comando `check`; os testes ficam em `tests/` e as ferramentas em `pyproject.toml`, `uv.lock` e `Makefile`. As demais funcionalidades (F02 a F15) ainda não existem. Além do código, há `data/`, `docs/`, `README.md`/`DEVLOG.md`/`CHECKLIST.md` e `.claude/` (skills de workflow).

### Comandos

Gerenciador de dependências: `uv` (Python 3.11 ou superior).

- `uv sync` (ou `make install`): instala as dependências.
- `make check`: `ruff check .`, `ruff format --check .` e `pytest`; é a verificação antes de qualquer commit.
- `uv run pytest`: testes sem LLM (sem chave e sem rede). `uv run pytest -m live`: testes com o Gemini real, exigem `GOOGLE_API_KEY` e rede.
- `make format`: corrige e formata o código com o `ruff`.
- `uv run sustenido-sdr check`: valida configuração, dados e provedores (código de saída 0 ou 1); `LLM_MODE=fake` roda sem chave.

## Stack decidida (a implementar)

- **Python** (única restrição obrigatória do desafio) + **FastAPI** + **LangChain**.
- **Modelo e provedor: Gemini** (API do Google). A chave vai em variável de ambiente/`.env` fora do git.
- **Roteador de intenção antes do RAG:** o LLM classifica a mensagem (dados, políticas, pedido, fora de escopo) e só então busca o contexto. Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos.
- **RAG básico** sobre os CSVs tratados e o PDF de políticas, com os vetores **em memória (RAM)**. O README deve justificar que, com uma massa de dados maior, o recomendado seria um banco vetorial com os dados indexados, e o FAISS no lugar do índice em RAM, por trabalhar melhor com altos volumes. Embeddings do próprio Gemini via LangChain (`GoogleGenerativeAIEmbeddings`) e índice no `InMemoryVectorStore`.
- **Tratamento dos dados com pandas:** carregar, limpar e consultar os CSVs de `data/`.
- **Interface: CLI.** O FastAPI expõe o agente; o CLI é o cliente de interação.
- **Persistência do histórico de conversa** por ID de sessão, com LangChain e armazenamento em disco, para o agente responder com contexto quando o cliente se referir a algo já dito.
- **Pedido consultado em dois níveis** (piloto): o número do pedido libera só o status e a `estimated_delivery`; o número mais o telefone cadastrado libera os detalhes (itens, total, pagamento, rastreio, motivo do cancelamento). Os dados não têm CPF, por isso o telefone é o segundo fator.

## Requisitos do agente

- **Persona Morgana**, atendente da Empório da Música, alinhada à loja: tom "informal mas profissional", como um amigo que entende de música (política 7.1). O prompt combina roteiro de raciocínio (skeleton of thoughts) com few-shots. Ela se apresenta dizendo que ajuda a responder mensagens com base no contexto da loja, consultar dados (preço, disponibilidade, status de pedido) e políticas (regras de troca, horários, formas de pagamento), e que trata perguntas fora de escopo de forma educada e leve.
- **Saber o que consultar:** dados (disponibilidade, preço, status de pedido) vs. políticas (troca, horários, pagamento, frete, garantia).
- **Escopo:** a loja vende *somente instrumentos musicais*. Acessórios (cordas, palhetas, cabos, cases, pedais, amplificadores) devem ser redirecionados com educação (política 7.1).
- Nunca informar preço, estoque ou prazo sem consultar os dados; nunca prometer desconto que não está vigente (políticas 7.1 e 7.3).

## Dados (`data/`, `docs/`)

Os CSVs têm o prefixo `desafio_tecnico_ai_eng - ` no nome (ex.: `desafio_tecnico_ai_eng - products.csv`), todos em UTF-8. Relações: `products.category_id → categories`, `orders.customer_id → customers`, `order_items (order_id, product_id, quantity)` liga pedidos a produtos, `promotions.product_id → products`.

Pontos que exigem tratamento ou cuidado (verificados nos dados):

- `products.status` ∈ `active` (62), `discontinued` (2), `coming_soon` (1): só `active` com `stock_quantity > 0` deve ser dado como disponível; descontinuado exige oferecer equivalente (política 7.3). `status` e estoque não bastam isolados: o produto 96 é `active` com estoque 0, o 130 é `coming_soon` com estoque 2 e o 136 é `discontinued` com estoque 13.
- `products.specs` é uma string JSON dentro do CSV; precisa ser parseada. As chaves variam por categoria (ex.: `top`/`back_sides` nos violões, `shells` na bateria).
- `promotions.is_active` é `0`/`1` (a maioria está inativa): só aplicar promoção ativa e sempre mostrar preço original + percentual (política 6.2). Promoções não acumulam com o desconto de 5% do PIX.
- `orders.status` ∈ `delivered`, `confirmed`, `pending`, `cancelled`, `shipped`; `tracking_code` só existe nos pedidos despachados/entregues (vazio nos demais) e `notes` explica cancelamentos. `order_items` não guarda preço unitário e `orders.total_brl` nem sempre bate com a soma dos itens a preço atual (pedidos 3 e 20), então o total do pedido vem de `total_brl`, sem recalcular. `payment_method` usa valores como `pix`, `credit_6x`, `credit_12x`, `boleto`, `debit`.
- Dados de clientes (nome, telefone, e-mail) são pessoais (LGPD, política 9): o agente só deve expor um pedido a quem o consulta de forma identificada, nunca listar clientes.

`data/políticas_da_loja.pdf` é o manual interno (v2.1) com horários, pagamento/parcelamento, trocas e devoluções (arrependimento 7 dias, defeito 30 dias), frete, promoções, diretrizes de WhatsApp, garantia e LGPD. Ele é a fonte de verdade para o lado "políticas"; a extração de texto precisa de `-enc UTF-8` (ex.: `pdftotext -enc UTF-8 -layout`), senão os acentos quebram. Horário de funcionamento (seção 2): segunda a sexta 09:00 às 18:00, sábado 09:00 às 13:00, domingo e feriados fechado. O WhatsApp onde o cliente conversa é o `(67) 3321-4500`; o `(67) 3341-4444` é para ligações (suposição documentada no README).

## Documentação e processo (regras do dono do projeto)

- Todo entregável está em `CHECKLIST.md`, em ordem de execução; marcar `[x]` ao concluir e registrar a etapa no `DEVLOG.md` (formato fixo: O que fiz / Por quê / Resultado / Commit).
- Manter `README.md` (como rodar, decisões técnicas, suposições, limitações, uso de assistentes de código, exemplos) e `DEVLOG.md` atualizados conforme o trabalho avança. As seções ainda marcadas "a preencher" são entregáveis do desafio; não deixar nenhuma ao final.
- O desafio exige **3 a 5 conversas de exemplo** em `examples/` (`.md`/`.txt`/imagem), com ao menos uma não trivial (dados em tempo real ou regra de política), e **histórico Git real** com commits de progresso (sem commit único).
- **Nada vai direto para a `main`:** sem push direto nela. Todo trabalho é feito numa branch (ex.: `feat/...`, `docs/...`, `fix/...`) e só chega à `main` por Pull Request. O merge é do dono do projeto.
- Não atribuir autoria ao Claude em código, commits, PRs ou docs (o relato do workflow de IA no README/DEVLOG pode citar a ferramenta).
- Não editar este `CLAUDE.md` sem permissão do dono.
- Nunca exibir valores de chaves/tokens (como a do Gemini) em nenhuma saída; mascarar.

## Workflow de IA em `.claude/`

O diretório `.claude/skills/` traz skills reaproveitáveis do dono (PRD → spec → implementação → avaliação), em pt-BR: `prd-writer`, `init-claude-rules`, `spec-writer`, `implement-feature`, `evaluator`, `fix-eval-failures`, `implement-and-evaluate`, `implement-and-evaluate-wt` (ondas paralelas em worktrees, só Windows com Windows Terminal + Git Bash) e `resolve-merge-conflicts`. Modelo fixo por papel: Sonnet como base, Opus só no planejamento. O PRD está em `docs/PRD.md` (15 funcionalidades em 7 ondas, progresso em `docs/prd_progress.json`). O `settings.json` só libera os scripts de `implement-and-evaluate-wt`.

### Regras e agentes (`.claude/rules/` e `.claude/agents/`)

Gerados a partir do PRD pelo `/init-claude-rules` (01-11-2026); o Claude Code os descobre sozinho, sem referência aqui. O `.claude/` fica fora do Git. As regras invioláveis são numeradas: cite pelo número ("Regra 3"); desvio de regra é parar e pedir aprovação.

- Os globs `paths:` de `arquitetura`, `dados`, `ia-e-prompts` e `integracoes` estão provisórios (`**/*.py`): estreitar quando o F01 criar o pacote.
- Não edite esses arquivos à mão: o manifesto trata edição manual como conflito. Edite o rascunho em `.claude/.init-claude-rules-last-stage/` e rode o `render` de novo (passo a passo em `.claude/COMO-ATUALIZAR-REGRAS.md` e na etapa 1.9 do `DEVLOG.md`).
