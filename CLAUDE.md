# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Estado do projeto

Protótipo de um agente de atendimento (SDR) por mensagem de texto para a loja fictícia **Empório da Música** (Campo Grande/MS), feito como desafio técnico de AI Engineer (`docs/desafio_tecnico_ai_eng_artefact.pdf`). O nome do repositório/projeto é "Sustenido SDR"; a loja e a persona são "Empório da Música". Escrever em pt-BR (código de domínio, prompts, docs e respostas do agente).

**Ainda não há código-fonte, `pyproject.toml`/`requirements.txt` nem testes.** Existem apenas `data/`, `docs/`, `README.md`/`DEVLOG.md`/`CHECKLIST.md` e `.claude/` (skills de workflow). Não há comandos de build/lint/teste para documentar ainda; quando o código nascer, registre-os aqui.

## Stack decidida (a implementar)

- **Python** (única restrição obrigatória do desafio) + **FastAPI** + **LangChain**.
- **Modelo e provedor: Gemini** (API do Google). A chave vai em variável de ambiente/`.env` fora do git.
- **RAG básico** sobre os poucos arquivos (CSVs + PDF de políticas). O README deve justificar que, com uma massa de dados maior, o recomendado seria um banco vetorial com os dados indexados.
- **Tratamento dos dados com pandas:** carregar, limpar e consultar os CSVs de `data/`.
- **Interface: CLI.** O FastAPI expõe o agente; o CLI é o cliente de interação.
- **Persistência do histórico de conversa**, para o agente responder com contexto quando o cliente se referir a algo já dito.

## Requisitos do agente

- **Persona** alinhada à loja: tom "informal mas profissional", como um amigo que entende de música (política 7.1).
- **Saber o que consultar:** dados (disponibilidade, preço, status de pedido) vs. políticas (troca, horários, pagamento, frete, garantia).
- **Escopo:** a loja vende *somente instrumentos musicais*. Acessórios (cordas, palhetas, cabos, cases, pedais, amplificadores) devem ser redirecionados com educação (política 7.1).
- Nunca informar preço, estoque ou prazo sem consultar os dados; nunca prometer desconto que não está vigente (políticas 7.1 e 7.3).

## Dados (`data/`, `docs/`)

Os CSVs têm o prefixo `desafio_tecnico_ai_eng - ` no nome (ex.: `desafio_tecnico_ai_eng - products.csv`), todos em UTF-8. Relações: `products.category_id → categories`, `orders.customer_id → customers`, `order_items (order_id, product_id, quantity)` liga pedidos a produtos, `promotions.product_id → products`.

Pontos que exigem tratamento ou cuidado (verificados nos dados):

- `products.status` ∈ `active` (62), `discontinued` (2), `coming_soon` (1): só `active` com `stock_quantity > 0` deve ser dado como disponível; descontinuado exige oferecer equivalente (política 7.3).
- `products.specs` é uma string JSON dentro do CSV; precisa ser parseada.
- `promotions.is_active` é `0`/`1` (a maioria está inativa): só aplicar promoção ativa e sempre mostrar preço original + percentual (política 6.2). Promoções não acumulam com o desconto de 5% do PIX.
- `orders.status` ∈ `delivered`, `confirmed`, `pending`, `cancelled`, `shipped`; `tracking_code` só existe nos pedidos despachados/entregues (vazio nos demais) e `notes` explica cancelamentos. `payment_method` usa valores como `pix`, `credit_6x`, `credit_12x`, `boleto`, `debit`.
- Dados de clientes (nome, telefone, e-mail) são pessoais (LGPD, política 9): o agente só deve expor um pedido a quem o consulta de forma identificada, nunca listar clientes.

`data/políticas_da_loja.pdf` é o manual interno (v2.1) com horários, pagamento/parcelamento, trocas e devoluções (arrependimento 7 dias, defeito 30 dias), frete, promoções, diretrizes de WhatsApp, garantia e LGPD. Ele é a fonte de verdade para o lado "políticas"; a extração de texto precisa de `-enc UTF-8` (ex.: `pdftotext -enc UTF-8 -layout`), senão os acentos quebram. Há inconsistências a documentar como suposição no README: o telefone da loja aparece como `(67) 3341-4444` (cadastro) e `(67) 3321-4500` (WhatsApp, seção 7), e a tabela de horários extraída do PDF fica desalinhada (conferir direto no PDF antes de usar).

## Documentação e processo (regras do dono do projeto)

- Todo entregável está em `CHECKLIST.md`, em ordem de execução; marcar `[x]` ao concluir e registrar a etapa no `DEVLOG.md` (formato fixo: O que fiz / Por quê / Resultado / Commit).
- Manter `README.md` (como rodar, decisões técnicas, suposições, limitações, uso de assistentes de código, exemplos) e `DEVLOG.md` atualizados conforme o trabalho avança. As seções ainda marcadas "a preencher" são entregáveis do desafio; não deixar nenhuma ao final.
- O desafio exige **3 a 5 conversas de exemplo** em `examples/` (`.md`/`.txt`/imagem), com ao menos uma não trivial (dados em tempo real ou regra de política), e **histórico Git real** com commits de progresso (sem commit único).
- **Nada vai direto para a `main`:** sem push direto nela. Todo trabalho é feito numa branch (ex.: `feat/...`, `docs/...`, `fix/...`) e só chega à `main` por Pull Request. O merge é do dono do projeto.
- Não atribuir autoria ao Claude em código, commits, PRs ou docs (o relato do workflow de IA no README/DEVLOG pode citar a ferramenta).
- Não editar este `CLAUDE.md` sem permissão do dono.
- Nunca exibir valores de chaves/tokens (como a do Gemini) em nenhuma saída; mascarar.

## Workflow de IA em `.claude/`

O diretório `.claude/skills/` traz skills reaproveitáveis do dono (PRD → spec → implementação → avaliação), em pt-BR: `prd-writer`, `init-claude-rules`, `spec-writer`, `implement-feature`, `evaluator`, `fix-eval-failures`, `implement-and-evaluate`, `implement-and-evaluate-wt` (ondas paralelas em worktrees, só Windows com Windows Terminal + Git Bash) e `resolve-merge-conflicts`. Modelo fixo por papel: Sonnet como base, Opus só no planejamento. O PRD ainda não foi gerado; `.claude/rules/` e `.claude/agents/` ainda não existem (previstos via `/init-claude-rules` depois do PRD). O `settings.json` só libera os scripts de `implement-and-evaluate-wt`.
