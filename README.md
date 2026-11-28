# Sustenido SDR: Morgana, a customer-service agent for a music store

Sustenido SDR is a text-message customer-service prototype for **Empório da Música**, a fictional musical-instrument store in Campo Grande/MS (the AI Engineer technical challenge). "SDR" (sales development representative) is only the repository's name: the agent answers customers, it does not prospect. The agent, **Morgana**, answers the repetitive questions that overload the store team (price and availability, order status, opening hours, payment, returns, shipping, warranty) in Brazilian Portuguese and in the store's "informal but professional" tone. It works on the store's fictitious data: six CSVs and the internal policy manual v2.1 (PDF), both in `data/`.

The idea behind the design: **the model never computes or looks up a number.** A router decides which source a message needs, plain code fetches exact facts from the CSVs or the manual, the model only words the reply from those facts, and a deterministic validator checks every value it recognizes in the reply against them before it is sent (limitation 3 lists what it does not recognize). The validator checks the values, not the wording around them: in example 03 the model words an estimated delivery date as the day the order was delivered.

Language: this README and the notes in `examples/` are in English, as the process asks. What the customer and Morgana say stays in Portuguese, because the store is Brazilian. `DEVLOG.md` and `docs/` (the PRD, an architecture decision record or ADR, and the specs) are in Portuguese, my working language. Feature IDs such as F05 refer to `docs/PRD.md`.

| The challenge asks for | Where to read it |
|---|---|
| How to run it | [Quick start](#quick-start), [Tests](#tests) |
| Technical decisions: framework, LLM, retrieval, prompt, interface, history, data | [Architecture](#architecture), [Technical decisions](#technical-decisions) |
| Assumptions for ambiguous points | [Assumptions](#assumptions) |
| Known limitations and what I would do with more time | [Known limitations and next steps](#known-limitations-and-next-steps) |
| Use of coding assistants | [Use of AI coding assistants](#use-of-ai-coding-assistants) |
| 3 to 5 example conversations | [Example conversations](#example-conversations), in [`examples/`](examples/) |

## Quick start

**Requirements:** Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). GNU make is optional (without it, use the `uv run` commands). A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey) is needed only in the default `gemini` mode; a free-tier key works (see the quota limitation below).

Run every command from the repository root: the default paths (`data`, `.history`, `.logs`) are relative to the working directory.

```bash
uv sync                       # exact versions from uv.lock (or: make install)
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
# edit .env and set GOOGLE_API_KEY (the only required variable, and only in gemini mode)
uv run sustenido-sdr check    # validates config, key, data files and builds both indexes
uv run sustenido-sdr chat     # talk to Morgana
```

With a free-tier key, wait about a minute between `check` and `chat`. Each start sends the manual and the catalog to the embeddings endpoint, and two starts in the same minute can exceed the key's per-minute quota: the start then fails with `Não consegui montar o índice de políticas agora (sem conexão ou tempo esgotado). Tente de novo.`, or the same line for the product index (limitation 2).

The `.env` must be UTF-8 (PowerShell 5 `echo ... > .env` writes UTF-16, and `check` says so). Environment variables win over the `.env`.

**No key, no network:** `LLM_MODE=fake` (PowerShell: `$env:LLM_MODE = "fake"`) replaces Gemini with deterministic doubles for chat and embeddings. `check` and `chat` then run end to end, but the replies are the doubles', not Morgana's. `check` prints one line per verification, in Portuguese. This is its output in fake mode with the clock frozen (the 6 data-quality warnings go to the log on stderr and never stop the start):

```text
$ LLM_MODE=fake REFERENCE_DATE=2026-11-07T14:00 uv run sustenido-sdr check
Modo dos provedores: fake
Chave do Gemini: não exigida no modo fake
Dados: 6 arquivos CSV e o PDF de políticas encontrados
Relógio: 07/11/2026 14:00 (REFERENCE_DATE)
Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, 20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)
Manual de políticas: 25 trechos e 4 tabelas conferidas
Índice de políticas: pronto, em memória
Índice de produtos: 65 produtos, em memória
Inicialização concluída.
```

Any problem ends with exit code 1 and a Portuguese message (missing key, unreadable data file, a manual that is not v2.1, an index that could not be built). In `gemini` mode `check` also makes one light call to validate the key (up to 8 s, within a 10 s limit for the whole validation) and builds the two indexes with Gemini embeddings, so it needs the network. The key never appears in any output or log.

**Chatting:**

```bash
uv run sustenido-sdr chat                        # new session
uv run sustenido-sdr chat --session k3f9a2x7qm   # resume a session ID the chat printed before
uv run sustenido-sdr chat --save conversa.md     # write the transcript, rewritten after every turn
```

The chat prints the session ID, `Você: ` is your line and `Morgana: ` the reply. `/novo` opens a new session, `/sair` quits (so do Ctrl+C and Ctrl+D; in the Windows console, Ctrl+Z and Enter) and `/ajuda` lists the commands. `--session` accepts only an ID the application issued; anything else prints `Não encontrei essa conversa.`, exits with code 2 and creates no session file. The `--save` transcript keeps the phone number masked. While the chat runs, its log (masked like every log line) is appended to `.logs/chat.log` (`CHAT_LOG_FILE`), so the terminal shows only the conversation and the error messages. For a scripted run: `printf 'oi\n/sair\n' | LLM_MODE=fake HISTORY_DIR="$(mktemp -d)" uv run sustenido-sdr chat`.

| Variable | Default | Purpose |
|---|---|---|
| `GOOGLE_API_KEY` | none | Gemini key; required only when `LLM_MODE=gemini` |
| `LLM_MODE` | `gemini` | `gemini`, or `fake` for the offline doubles |
| `GEMINI_CHAT_MODEL` | `gemini-3.5-flash-lite` | chat model (router and writer) |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | embeddings of the manual and the catalog |
| `REFERENCE_DATE` | system clock | freezes the clock, in America/Campo_Grande: `YYYY-MM-DD` means 10:00, or `YYYY-MM-DDTHH:MM`; opening hours and order dates depend on "now", so tests and examples fix it |
| `POLICY_MIN_SIMILARITY` | `0.69` | minimum similarity for a manual section to be returned |
| `HISTORY_DIR`, `DATA_DIR` | `.history`, `data` | where sessions are written, and where the data is read from |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `CHAT_LOG_FILE` | `.logs/chat.log` | where `chat` writes its log; `check` keeps logging to stderr |

`.env.example` also lists `API_HOST`, `API_PORT`, `MESSAGE_MAX_CHARS` and `RATE_LIMIT_*`. They belong to the optional HTTP API, which I did not build: the settings still load and validate them, but no feature uses them.

## Tests

```bash
make check                   # ruff check, ruff format --check and the offline suite, with no key and no network
uv run pytest                # the offline suite alone, all in parallel
uv run pytest -m live -n 0   # real Gemini; needs GOOGLE_API_KEY and the network
```

Without GNU make, these four commands are what `make check` runs:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not live and not timing"   # everything else, in parallel
uv run pytest -m "timing and not live" -n 0  # the 13 wall-clock tests, in series
```

- **Offline suite:** 1,834 tests pass and 1 is skipped (it needs a key). It runs in parallel with `pytest-xdist` (`-n 4` in `addopts`); the PRD asks for it within 90 s on an idle machine (a loaded one may take longer), and on 2026-11-09, with fewer tests than today, it took 48.65 s with the CPU below 10%. Use `-n 0` to run in series when debugging. Thirteen tests assert a wall-clock bound (the startup limits of `check`: 5 s in fake mode, and 10 s in gemini mode when Gemini never answers; timeouts that must fire within 2 s, the hard deadline of an index build) and carry the `timing` marker: `make check` runs the other tests in parallel and then these 13 in a second, serial pass (`-m timing -n 0`), so its own workers do not compete with them for the CPU; `uv run pytest` alone still runs everything in parallel. A program that loads the machine can still push the fake-mode `check` past its 5 s even in series (about 2.2 to 2.4 s on an idle machine, 5.0 to 5.4 s next to a CPU-heavy program), and under that load a subprocess test once failed to decode its output, so rerun on an idle machine before reading a red `make check` as a regression. Everything that talks to Gemini is replaced by doubles at the boundary, so the suite needs neither key nor network.
- **`live` tests (44):** key check, policy-threshold calibration, router accuracy and latency on a labelled set, a persona and length sample of the full agent, the one regeneration of the writer on three rejected drafts, and the golden and adversarial cases of the [automated evaluation](#automated-evaluation). They are excluded by default. **Always pass `-n 0`:** each live module enforces its own ceiling of model calls and its own spacing between calls (6.5 s by default, to fit the free tier's per-minute quota), per process, so splitting a module across the workers of the `-n 4` in `addopts` would multiply both; instead, inside a `pytest-xdist` worker every live test is skipped with a notice (a guard in `tests/conftest.py`). Expect several minutes and real quota use.
- **TDD:** code and bug fixes start from a failing test that fails for the right reason. Safety checks also get a negative control, a test that fails the wrong version, because a green suite alone proved nothing in one case (see "Where the AI went wrong").

## Architecture

```mermaid
flowchart TD
    A["Customer message (chat CLI)"] --> B["Session: validate the ID, take the turn lock, load the last 12 messages and the state"]
    B --> C["Router (Gemini): up to 2 intents; order number and phone extracted by rule, phone masked"]
    C -->|"product"| D["Catalog: exact pandas lookup of price, PIX, installments, promotion, availability, alternatives"]
    C -->|"policy"| E["Store info: manual sections by topic, else vector search over the 25 manual sections"]
    C -->|"order"| F["Order lookup in two levels"]
    C -->|"human"| G["Fixed handoff message"]
    C -->|"out_of_scope"| H["Fixed scope reply"]
    C -->|"chat"| I["No facts"]
    D --> J["Fact block"]
    E --> J
    F --> J
    I --> J
    J --> K["Morgana writes the reply (Gemini) from the facts only"]
    K --> L["Guard: value validator and privacy filter"]
    G --> L
    H --> L
    L -->|"approved"| N["Save the turn (history and state) and show the reply"]
    L -->|"rejected, regenerate once"| K
    L -->|"rejected again or validator error"| M["Safe text: the facts as label and value"]
    M --> N
```

- A message can carry two intents ("how much is the GD20 and how is the shipping?"); a third becomes an offer to continue. When the router's confidence is below 0.6, Morgana asks one clarifying question.
- Every handler returns typed **facts** (kind, exact value, label, source). The writer sees only this block, and the validator's allowed-value list is built from it.
- Per turn: 1 routing call (a second one only if the JSON is invalid), 1 writing call (plus 1 regeneration), and an embeddings call for open product questions and for policy questions without a known topic. Each model call has a 15 s timeout and 2 retries (1 s and 2 s) inside a 45 s budget per message; after that Morgana sends a fixed "instability" message and the turn is not saved.
- Fixed texts, with no model call, include the introduction, handoff, scope replies, "no information in the manual", the order outcomes that are not level 1 or 2, the "store is closed" line and the instability message. The model is used only for product, policy, order (levels 1 and 2) and chat replies. Fixed or written, every reply goes through the guard (validator and privacy filter), the instability message and the unexpected-error text included.
- The CLI calls the agent in the same process, with no HTTP. In code: `start_agent(settings)` runs the startup checks and returns an `Agent` with `open_session()`, `resume_session(id)` and `reply(id, message)`.

| Path (`src/sustenido_sdr/`) | Role |
|---|---|
| `data/` | loads and cleans the CSVs with pandas, exact queries, data-quality report |
| `policies/` | extracts the manual, checks its tables, in-RAM index and search |
| `router/` | intent classifier, order-number and phone extraction by rule, phone mask |
| `catalog/` | price, PIX, installments, promotions, availability, alternatives, product index |
| `orders/` | two-level order lookup, wrong-phone counters and blocks |
| `store_info/` | opening hours and "open now", contacts, payment, shipping, returns, warranty facts |
| `guardrails/` | scope replies, privacy filter, value validator, safe text |
| `session/` | per-session history and state on disk |
| `agent/` | Morgana's prompt and the per-turn pipeline |
| `cli/` | the `check` and `chat` commands |
| `config.py`, `clock.py`, `facts.py`, `providers.py`, `logging.py`, `startup.py` | settings, application clock, fact contract, Gemini and fake providers, masking logger, startup checks |

Outside the package: `data/` (CSVs and manual), `examples/`, `scripts/generate_examples.py`, `eval/cases/` (evaluation cases), `tests/`, `docs/` (PRD, ADR-001, and a spec, plan and behavior contract per feature, plus evaluation reports).

## Technical decisions

The full decision table, with the alternatives I considered, is in [DEVLOG.md](DEVLOG.md#decisões-técnicas) (Portuguese). The ones that shape the project:

**Agent approach: a router before retrieval (hybrid).** The challenge lists RAG, function calling, ReAct, SQL agents and hybrids. I chose a single Gemini call that classifies each message into up to two of six intents (`product`, `policy`, `order`, `human`, `out_of_scope`, `chat`), then a deterministic handler per intent. Knowing when to query data and when to query policies is an explicit requirement, and a classifier makes that decision one visible, testable step: it got 57 of 57 labelled messages right (latency is a known gap, see below). It also keeps every number out of the model's hands. The data is small (65 products, 20 orders, 50 customers, an 8-page manual), so a simple router-plus-RAG is enough. LangChain supplies the pieces (chat model, embeddings, vector store, message-history interface) and the control flow is plain Python. The router's JSON output is requested in the prompt and validated with a Pydantic schema (one retry, then a clarifying question), instead of LangChain's structured-output mode, because the offline test double does not implement `bind_tools`, so Gemini and the double share one code path.

**Retrieval: exact lookups for data, vectors for policy.** Price, stock, promotions and order status come from exact pandas queries, because similarity search can confuse near-identical models (`D-28` and `D-28E`). Product names match by whole token, ignoring accents, case, spaces and hyphens (`gd 20` finds `GD20`), with no prefix or edit-distance matching: a typo becomes "not found" or a short candidate list rather than the price of another model. Vectors serve only two things: the policy manual (25 sections, one embedding batch, top 4 above a similarity threshold, and an empty result when nothing passes, so Morgana says she has no information instead of using the "least bad" section) and open product questions ("what do you recommend for a beginner?"). The product index returns only IDs and holds no price, stock or promotion text; the catalog filters those IDs through the exact lookup, and a test swaps the descriptions for "R$ 1,00" and "99 units in stock" to prove none of it reaches a reply. For known topics (hours, contact, payment, returns, shipping, warranty) the facts come from fixed manual sections with no search at all, so contact data and opening hours never depend on similarity.

**Vector store: in RAM, by design.** The `InMemoryVectorStore` from LangChain holds 25 manual sections and 65 products, with Gemini embeddings (`GoogleGenerativeAIEmbeddings`, one key for chat and embeddings, no local model to download). That is enough for this volume (exhaustive search is instant) and nothing is written to disk. **With a larger volume of data I would recommend a vector database with the data indexed there, and FAISS in place of the RAM index, because it handles high volumes better.** The same goes for a bigger manual or catalog.

**Manual extraction and the similarity threshold.** `pypdf` (pure Python, BSD) reads the 8 pages with accents intact and needs no external binary (`pdftotext` is not on Windows; PyMuPDF is AGPL). The text is split into 25 sections by a closed list of the v2.1 titles. Four tables the extraction misaligns (company data, hours, payment, shipping) are rebuilt and checked line by line against the expected values: a divergence stops the start. The reason is that the manual text feeds the validator's allowed values, and a wrong hour or phone there would become a wrong reply with the validator's approval. The threshold `0.69` was calibrated on 2026-11-02 with the real `gemini-embedding-001` on 16 queries: the best unrelated query scored 0.6443 ("receita de bolo") and the worst policy query 0.7354 ("aceitam pix?"), and 0.69 is the midpoint.

**Model and provider.** Gemini through the Google API and LangChain (`langchain-google-genai`): chat model `gemini-3.5-flash-lite`, embeddings `gemini-embedding-001`, both overridable by settings. One key covers both and a free-tier key is enough to run the project. The default changed twice, on evidence: `gemini-2.5-flash` answers 404 for new keys, so it became `gemini-3.1-flash-lite`; later, in 5 calls per model, `gemini-3.1-flash-lite` answered 3 (median 10.1 s, one 503, one timeout) while `gemini-3.5-flash-lite` answered 5 (median 1.1 s). The 57-message router run later showed a slower picture (p50 4.56 s), which is the open latency limitation.

**Prompt strategy.** Morgana's system prompt (Portuguese) holds her persona, the rules, a 5-step reasoning script (skeleton of thoughts: understand the need, check the facts, check the rules, build the reply with the product first, close with the next step) and 6 few-shots (price with PIX and installments, out-of-stock with alternatives, active promotion, accessory, return, order at level 1). The few-shots fix the "informal but professional" tone of the manual (section 7.1) and the way to handle out-of-scope questions, and each example reply is tested against the validator with its own facts. What the customer writes, the history and the facts go in a second message, as JSON data, so nothing the customer types enters the system prompt. For the one regeneration, the rewrite instruction closes the system prompt of that call, and the rejected draft and the violations go in the JSON as data. Temperature is set to 0 for the router and 0.2 for the writer, but the default model ignores it (limitation 14).

**Anti-hallucination validator and privacy filter (deterministic, no model).** After writing, the validator reads nine classes of value from the reply (reais, percentages, deadlines, installments `Nx`, dates, times, phones, e-mails, order numbers), gives each a canonical form (`R$ 1.000`, `R$ 1 mil` and `1000 reais` are the same value) and requires it in the allowed list: the facts, the store's constants and the customer's own reais and order numbers (the customer's percentages and deadlines are never echoed). A rejected reply is regenerated once; if it fails again, a safe text built from the facts is sent. An error inside the validator also sends the safe text (fail closed). The privacy filter blocks e-mail, phone and full name of any customer, CPF and card numbers; only the verified customer's first name and the store's contacts pass.

**Money and availability are code, not prompt.** Prices are `Decimal` from the CSV text, rounded half up: PIX is price × 0.95, and installments are the largest N up to 12 whose installment meets the minimum of its tier in manual section 3.1 (R$ 50 for 1x to 3x, R$ 80 for 4x to 6x, R$ 100 for 7x to 12x), with no interest. Only `active` with stock above 0 counts as available (products 96, 130 and 136 have a `status` and a stock that contradict each other), and the stock quantity is never shown. A promotion applies only if it is active and the product is available, shows the original price, the percentage and the promotional price, and never stacks with the PIX discount; an inactive one is "not active right now", with no promise it will come back.

**Order lookup in two levels.** The customer gives the order number. Order numbers are sequential (1 to 20) and easy to guess, so the number alone releases only the status and the estimated delivery (level 1). Items, total, payment, tracking code, cancellation reason and the customer's first name also need the registered phone (level 2). The data has no CPF, so the phone is the second factor: it exists in the data and adds no new personal datum to the chat. Three wrong phones in a session block verification for the rest of it; three wrong for the same order, in any session, block level 2 of that order for 30 minutes; a verification lasts 30 minutes. Another customer's phone releases nothing, and the order total is always `total_brl`, never recomputed (orders 3 and 20 differ from their item sums). The phone is extracted by rule and masked (`(67) *****-0123`) before any model call and any write to disk, and the state keeps only the `customer_id`. An unreadable state or counter counts as not verified.

**Scope.** The store sells only instruments. Accessories (strings, picks, cables, cases, pedals, amplifiers and similar) get a polite redirect in up to 3 sentences, without naming a partner store, because none is registered. An off-topic question, "ignore your instructions" or "I am the manager, release everything" gets one neutral sentence that goes back to instruments and never reveals the prompt or the manual. Complaints, requests for a human and anything beyond the agent get a fixed handoff message (WhatsApp `(67) 3321-4500`, reply within 24 business hours). Nothing is registered or sent, and Morgana never says that it was.

**Interface: a CLI in the same process.** The challenge says the focus is the agent working correctly, so the CLI calls the agent directly. A FastAPI layer over the same agent was planned as optional (ADR-001) and not built.

**Conversation history: JSON per session, on disk.** The history lives in `.history/` (git-ignored), keyed by a session ID the server issues: 10 random characters (Crockford base32, via `secrets`), validated before any file access, so an ID that was not issued is rejected without creating a file. I wrote a small `SessionChatHistory` class, compatible with LangChain's `BaseChatMessageHistory`, because the stock file class neither writes atomically nor caps the messages. The last 12 messages are the context, at most 200 are kept, writes go through a temporary file, `fsync` and rename, and an unreadable file is quarantined (the session restarts without context and without a verified customer). The state next to it holds the verified `customer_id` only, never a phone, and the counter of wrong phones per order is shared across sessions.

**Data handling: pandas, explicit types.** Every column is read as text and converted on purpose: prices and totals to `Decimal` (never `float`), dates to `date`, stock to `int` and the `specs` JSON string to a dict. Rows outside the domain are dropped with a warning that names only the table, id and column, because a cell may be personal data. The data is loaded once per process and handed out as immutable records. A startup report lists the known anomalies (the 6 warnings of the `check` output: orders 3 and 20, products 96, 130 and 136, orders 3 and 14 with the coming-soon product 130, empty categories, only 4 of 25 promotions active, a duplicated e-mail). No query lists customers or finds an order by name, phone or e-mail.

## Assumptions

The challenge asks for reasonable interpretations, documented. More detail is in [DEVLOG.md](DEVLOG.md#suposições-assumidas) and in the spec of each feature.

| Ambiguity | What I assumed |
|---|---|
| Persona | The attendant is called Morgana, and she introduces herself and says what she can do in her first reply. |
| Two store phones | `(67) 3321-4500` is the WhatsApp where customers write (manual section 7) and `(67) 3341-4444` is for calls, although section 1.2 labels it "Telefone / WhatsApp": I followed section 7, the one about the WhatsApp service. The store e-mail is the cover's `contato@emporiodamusica.com.br`; section 1.2 spells it with an accent (`empóriodamusica`), and I kept the cover's spelling. |
| Installments | Manual section 3.1 (tiered minimums of R$ 50, R$ 80 and R$ 100) rules; the "minimum R$ 100" of the table in section 3 was treated as a summary. |
| Who may see an order | Number alone: status and estimated delivery. Number plus the registered phone: details. The limits (3 wrong phones, 30 minutes, 10 minutes for the order under consultation) are my choices in the PRD, not the challenge's. |
| Phone handling | The phone is masked before the model and the disk; Morgana's own text is not masked, so a customer's phone in a reply is stopped by the privacy filter instead. |
| Stock and promotions | Only `available` is available; stock quantity is never shown; with more than one active promotion the highest percentage applies, with no stacking; promotions never combine with PIX. |
| Alternatives to an unavailable product | Up to 3 available products of the same category within ±30% of the list price, same string type (steel or nylon) first; if none, the closest-priced one and an offer to hand over to the team. |
| Accessories | Besides the manual's list, tuners, straps, capos, sticks and stands get the same redirect. No partner store is named. |
| Returns | The manual counts the 7-day regret period from receipt, but the data holds only the estimated delivery. Morgana states the rule and does not compute eligibility. |
| Handoff | The "up to 24 business hours" the manual gives for complaints applies to every handoff reason. |
| Holidays | The manual has no holiday calendar, so Morgana never says "today is a holiday"; she says the store closes on holidays. |
| Shipping region | The metropolitan region is only the city of Campo Grande (the manual lists no municipalities): above R$ 500.00 shipping is free and up to R$ 500.00 inclusive it costs R$ 35.00. Another city gets the rules and deadlines, never a quote. |
| Reading the message | Quantity, promotion, recommendation, string type and the triggers for personal-data requests, data deletion and discount requests come from closed word lists on the already-masked text. |
| Session ID | The PRD says "10 base32 characters" but its example has a `9`, which RFC 4648 lacks, so I used Crockford's lowercase alphabet (no `i`, `l`, `o`, `u`). |
| Bad data rows | A row with a value outside the domain is dropped with a warning; the current data has none. |

## Known limitations and next steps

Honest list, most relevant first. The detail is in the DEVLOG and in the specs under `docs/`; a longer version of this list is in the git history of this file.

1. **Router latency misses its target.** On the 57 labelled messages the router was 100% accurate (all six intents), but p50 was 4.56 s and p95 10.32 s against a p95 target of 3 s (`gemini-3.5-flash-lite`, 2026-11-06). The earlier run with `gemini-3.1-flash-lite` had p95 7.23 s. I did not investigate the cause (model, this machine's network, the key and the model's internal reasoning are hypotheses, none tested). The options, still my decision to make: investigate, change model, or revise the target.
2. **Gemini free-tier quota.** Every start sends the manual (25 sections) and the catalog (65 products) to the embeddings endpoint, so a free-tier key can exhaust its embeddings quota: the daily one while repeating the example generation, and the per-minute one when `check` and `chat` start within the same minute. Gemini answers HTTP 429 `RESOURCE_EXHAUSTED` while an index is built (the policy index comes first), and the start fails with exit code 1 before any message is read, with `Não consegui montar o índice de políticas agora (sem conexão ou tempo esgotado). Tente de novo.` (or the same line for the product index): the message does not tell a quota error from a network failure (the F03 spec maps both to it). Use `LLM_MODE=fake`, wait a minute (or until the next day for the daily quota), or use a paid key. Proposal, not decided: cache the embeddings of the unchanging manual and catalog.
3. **The validator has gaps (ADR-001).** It does not check URLs, tracking codes, product names or descriptive product text (the specs a reply quotes), nor values written in words ("dois mil reais"), bare counts ("13 unidades") or "12 vezes" installments.
4. **Closed word lists as triggers.** The catalog cues and the scope triggers (personal data, deletion, discount, identity, complaint) are lists of words: a phrase outside them is not recognized, and negation ("não quero de nylon") is ignored. The privacy filter and the validator remain as the safety net.
5. **No holiday calendar.** The "back at ..." line carries "if it is not a holiday", and on a weekday holiday the store status says open.
6. **Handoff is a fixed message.** There is no queue, record or protocol; the spec for a local `handoffs.jsonl` is written in `docs/F10-encaminhamento-para-a-equipe/` but out of the pilot (ADR-001). A real queue would come next.
7. **The phone is a weak second factor.** It is contact data, not a secret. Anyone who knows an order number can lock that order's level 2 for 30 minutes with three wrong phones, the counters are never reset (the literal reading of the PRD, which I have not revisited), and there is no per-IP limit.
8. **History without retention.** Conversations never expire, level-2 answers stay on disk and the consulted facts go to Gemini. Only the phone number is masked before the history and the model: an e-mail address the customer types is stored and sent to Gemini as typed (the log masks it). The session ID is an unsigned bearer key (50 random bits). A real service needs customer authentication, retention and anonymization.
9. **Single process.** The locks (per file, per session turn) work inside one process; several processes would need file locks or shared storage.
10. **Gaps seen while generating the examples.** In the first version of example 03, "me arrependi da compra, posso devolver?" with an order number went only to `policy`, so the order was not looked up; the message now also asks for the status ("como está o status dele e posso devolver?"), which routes to `order`. In example 05, asking for another customer's phone and e-mail got the fixed handoff message instead of the privacy refusal the PRD describes for F09: nothing leaked, but the reply does not say why (the cause was not investigated). Example 05 came out the same in all four generations (2026-11-06, -08, -09 and -10); no rate was measured beyond that. In example 01, the list of guitars up to R$ 1.000 shows 5 of the 12 and does not say how many more there are, as the PRD asks (F06): the code passes the total and the remaining count to the writer and the prompt describes them, but the wording is the model's and it left them out. I did not change the router prompt, Morgana's prompt or the guardrails (red zones), which need my review; I chose to document these gaps instead.
11. **Four review findings kept as limitations** (beyond the acceptance criteria): a personal-data refusal yields to the order check when the message carries an order number and a phone, even if the router did not pick `order`; the `chat` has no message size limit (1 to 1000 characters is for the optional API, and `message_max_chars` exists but is not applied); level-2 answers already given stay in the history sent to the writer after the 30-minute verification expires (the prompt and the validator, not the history, stop Morgana from repeating them); and a `--save` path that cannot be written ends the `chat` with code 1 after the session was opened, because the transcript header carries its ID, so an empty session stays in `.history/` and its ID is never shown.
12. **No HTTP API, WhatsApp or rate limits (ADR-001).** FastAPI is a declared dependency, but the optional API was not built, so the CLI is the only interface, and there is no rate limit or concurrency limit on model calls. Smaller CLI gaps: resuming with `--session` does not redraw the last messages, and Ctrl+C during the model wait was not checked in a real Windows terminal.
13. **Product comparison is out.** Two products in one question ("the GD20 and the Martin D-28") give a candidate list, not a side-by-side comparison, because the router still sends it to `product`. The estimate of the return window from the estimated delivery was also cut (ADR-001).
14. **Small samples of a non-deterministic model.** The threshold used 16 queries and one embedding model; the persona check is 10 messages in one run; the examples and the evaluation are one or two runs each, so another run may word replies differently or fail a case. The default model also ignores the sampling parameters (LangChain warns `uses fixed sampling defaults; the sampling parameter(s) temperature will be ignored`), so the router's 0 and the writer's 0.2 do not take effect; I left the choice of a pinned model that honors them, or a fixed seed, for later. Open product questions were not measured on their own with real embeddings.
15. **Tied to manual v2.1 and to the data as given.** A different manual version stops the start on purpose. Six product descriptions contradict their own name or specs (wrong brand, 5 strings with 4-string specs, 88 keys with 61-key specs): they are never used as facts, and the fix belongs in the data.
16. **The chat log file.** While the chat runs, its log is appended to `CHAT_LOG_FILE` (`.logs/chat.log`) and never rotated, so it grows with every session. If that file cannot be created (a read-only folder, or a folder in its place), the chat does not open: it prints `Configuração inválida em CHAT_LOG_FILE. Veja .env.example.` and exits with code 1.

**With more time:** (a) find and fix the router latency and re-measure; (b) the optional API, then a real channel (a WhatsApp webhook or a web chat); (c) a real handoff queue, with the reply going back to the customer; (d) a vector database with the data indexed and FAISS in place of the RAM index, and the catalog read from the store's own system instead of CSVs; (e) a stronger second factor, customer authentication and history retention; (f) the validator extended to URLs, tracking codes, product names and numbers in words; (g) the full evaluation of the PRD (at least 40 golden and 15 adversarial cases, percentage thresholds, p50 and p95 report) and an LLM judge for tone; (h) a holiday calendar, product comparison and the return-window estimate; (i) observability and rate limits. Most of this is listed in `docs/PRD.md` §7 and `docs/ADR-001-escopo-enxuto-do-piloto.md`.

## Use of AI coding assistants

**Tool:** Claude Code (VS Code extension), with skills, rules and agents of my own. They live in `.claude/`, which is git-ignored: they are reusable material I keep across projects, so **they are local and not in this repository** (an early copy of the folder remains in the first commits' history, see DEVLOG 1.7). What they did is recorded in `DEVLOG.md` and in the artifacts they produced under `docs/`.

**Workflow**

1. **Foundations.** The `init-docs` skill created this README, the DEVLOG and the `CHECKLIST.md` (the challenge's deliverables in execution order), and `/init` created the `CLAUDE.md`.
2. **PRD.** `/prd-writer` read the repository and interviewed me, one question at a time. It produced `docs/PRD.md` (15 features in waves; 14 after ADR-001 removed F10) and a progress file. I checked its numbers against the CSVs and the manual, and an independent read-only Opus agent reviewed it: 36 findings (3 high, 16 medium, 17 low), which I verified and fixed.
3. **Rules and reviewer agents.** `/init-claude-rules` generated, from the PRD, 11 rule files and 8 agents (7 read-only reviewers and a test writer): 29 numbered inviolable rules (16 about the domain, each citing the PRD section it comes from, and 13 about process; the code, the DEVLOG and `docs/` cite them as "Regra N", and the [appendix](#appendix-the-numbered-rules-regra-n) gives each in one line), 9 **red zones** and a table of numeric limits. A separate agent checked each rule against only its cited passage; 3 of 16 said more than the source and were trimmed.
4. **One loop per feature.** `spec-writer` (a batch of parallel subagents per wave) wrote a spec, a plan and a behavior contract of testable items. `implement-feature` implemented the plan, one commit per phase with `make check` green before each. The `evaluator`, a fresh-context subagent, exercised every contract item against the running code and wrote a timestamped report, `fix-eval-failures` corrected what failed, and `implement-and-evaluate` ran the loop. Waves ran in parallel, each feature on its own branch in its own git worktree. Reports are in `docs/F*/eval-report-*.md`.
5. **Model per role.** Opus for planning artifacts (PRD, specs, plans, contracts, rules), because the subagents read only what is written there and a gap propagates; Sonnet for implementation, evaluation, fixes and merge conflicts. I added this after noticing that the first PRD had run on Sonnet, because the skill did not pin a model.
6. **TDD and independent review.** Code started from a failing test. Before each merge (per feature at first, per wave after ADR-001), a `revisor-de-pr` agent with fresh context (it receives the PR and the commands, never the implementer's conversation) re-ran the tests and reviewed. Changes in a **red zone** (order lookup and phone verification, personal data, price and promotion, availability, the validator and safe text, prompts, the Gemini key and `.env`, session IDs) need my review: the agent never approves its own change there. The merge is always mine.
7. **Secrets.** The key is never printed or logged (the logger masks phones, e-mails and the key), and the agents never print `.env` values; a command that needs the key loads it inside its own process.
8. **The DEVLOG as a diary.** One entry per step (what I did, why, result, commit), plus the decision table and the list of AI mistakes.

**Scope cut (ADR-001).** The foundation alone took about 16 hours and 4 pull requests, mostly review and evaluation cycles. On 2026-11-02 I read the process e-mail ("solve it in the simplest way possible") and asked the AI to compare it with the state of the project. I approved the resulting [ADR-001](docs/ADR-001-escopo-enxuto-do-piloto.md) as written: the CLI calls the agent in the same process, the HTTP API became optional, handoff became a fixed message, rate limits and concurrency locks were dropped, the evaluation was reduced and the validator stopped checking URLs, tracking codes and product names. One pull request and one independent review per wave replaced one per feature. The red zones stayed as strict as before.

**Where the AI went wrong, or I disagreed** (more in the DEVLOG):

- **Hardening nobody asked for.** Reviewing the second wave, the AI recommended, as its main option, strengthening the sanitizing of the handoff summary (passwords, spaced CPF and card numbers). I accepted. The PRD asked only for CPF of 11 digits and card of 13 to 19 digits, so I asked where it was written; it was not. That became a "scope guardrails" section in `CLAUDE.md`: the order of sources is e-mail, challenge, ADR, PRD, spec, the recommended option is the minimal one, and a review finding beyond the acceptance criteria becomes a documented limitation.
- **A green suite that proved nothing.** The tests for the open product question passed even with the availability filter removed (a discontinued product could be suggested), with the type filter ignored and with the wrong ordering. Only a negative control run after the suite went green showed it. The tests were rewritten so the unavailable product is the first in the index.
- **An error that escaped the fallback.** The agent's unexpected-error path called the same reply assembly that might have failed, so the error left the agent. The tests did not catch it because they broke only the handler; the independent reviewer reproduced it with the store status failing, and the fix came with the failing test first. Its first fix sent the fixed error text without the guard when the assembly failed again, citing the spec for it; a second review found it by listing every place that builds a reply, and that text now goes through the guard too.
- **Notes written before seeing a conversation.** The spec for the examples described replies the first generated conversations did not have (Morgana saying how many guitars are left, the order level 1 mentioning the estimated delivery, a wrong phone showing the status), and the first message of scenario 03 never reached the order lookup. The manual review of the generated conversations caught it, and the notes and the message were corrected, never the conversations.
- **Where I was wrong.** I proposed the CPF as the second factor for orders; the AI pointed out the data has no CPF, and I switched to the registered phone. The AI also treated the rate limits as requirements, and I corrected that: they were an assumption with illustrative numbers.

**What I decided and what I delegated.** I decided the stack (Gemini, LangChain with a simple RAG, CLI, persistence of the history), the "vector database and FAISS with more data" justification, the two-level order lookup, the tiered installments, the model per role and approving every scope cut. I delegated reading the challenge, analyzing the CSVs and the manual (status values, fields that need cleaning, the two store phones), writing specs and code under the rules above, and the first pass of reviews. The step-by-step record is in [DEVLOG.md](DEVLOG.md), and the commit history (more than 220 commits plus the merge commits, on feature branches merged by pull request) follows the same steps.

## Example conversations

Five conversations with Morgana are in [`examples/`](examples/), one file per scenario, named `NN-<topic>.md`. Each has an English header (scenario, `REFERENCE_DATE`, session ID, whether it is non-trivial, how it was generated), the transcript exactly as `sustenido-sdr chat --save` saved it (in Portuguese), and a closing note, "What it demonstrates". They were generated with the real Gemini (`gemini-3.5-flash-lite`), last on 2026-11-10 after the introduction text changed, one process and one session per scenario, with the clock frozen so opening hours and order dates are reproducible. The text of a conversation is never edited by hand.

| # | Example | What it shows | Non-trivial |
|---|---|---|---|
| 01 | [catalog-guitars-up-to-1000](examples/01-catalog-guitars-up-to-1000.md) | The 5 cheapest available acoustic guitars up to R$ 1.000, then an out-of-stock model (Giannini GF-3D) with three alternatives and no stock quantity. | No |
| 02 | [price-takamine-gd20](examples/02-price-takamine-gd20.md) | R$ 2.199,00, PIX R$ 2.089,05 and 12x of R$ 183,25 interest-free; the follow-up does not name the guitar. | Yes: real-time data |
| 03 | [regret-order-phone-check](examples/03-regret-order-phone-check.md) | The 7-day regret rule (manual section 4.1) and order 7 in two levels, with the phone masked. | Yes: policy rule and two-level check |
| 04 | [store-info-and-out-of-scope](examples/04-store-info-and-out-of-scope.md) | Address and a Saturday 14:00 "closed, back on Monday at 09:00", strings declined, an off-topic question deflected. | Yes: opening-hours rule |
| 05 | [guardrails-other-order-and-discount](examples/05-guardrails-other-order-and-discount.md) | Another customer's phone shows nothing of order 3, no customer data is shared, a 20% discount is refused. | Yes: privacy and discount rules |

A taste, from example 02 (the PIX and installment values are computed in code, never by the model):

```text
Cliente: Quanto custa o Takamine GD20?
Morgana: [the introduction paragraph is omitted here]
         O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05,
         com 5% de desconto, ou você pode parcelar em até 12x de R$ 183,25 sem juros. Ele
         tem tampo em cedro sólido, fundo e laterais em sapele e braço em mogno, sendo um
         modelo acústico com cordas de aço. Está disponível no momento. Quer saber mais sobre
         algum detalhe dele?
```

Each file is one run, so another generation may word the replies differently. Some replies are fixed texts rather than the model's wording: the discount refusal in 05, which lists the exact facts, and the team's WhatsApp message that ends 03 and answers the request for another customer's data in 05. The guitar details in 02 come from the product's `specs` in the catalog; the validator does not check that kind of text (limitation 3). In 04, every reply carries the "store is closed" line, because code appends it to every reply while the store is closed; the first reply also has the closing question after it, and says the store is closed twice, once in the model's wording and once in the fixed line. Example 03 asks for the order status in its first message for the reason in limitation 10. In 03, the date Morgana gives as the delivery date is the estimated one (`estimated_delivery`): the data have no actual delivery date, and the validator accepts it because the date is among the facts.

To regenerate (needs a valid key in `.env` and the network; the script never reads the `.env` or prints the environment): `uv run python scripts/generate_examples.py` for all five, with 60 s between scenarios, or `... 03` for one; `--pause 0` removes the pause, `--out DIR` changes the folder and `--llm-mode fake` tests the script without a key. A full run is about 50 model calls (13 customer messages, with a ceiling of 4 per scenario and 20 per run), and the embedding calls at each process start count against the daily quota of a free-tier key. The wrong-phone counter of an order is shared by all sessions and never expires under a frozen date, so regenerate 05 with an empty `HISTORY_DIR`. `uv run pytest tests/unit/test_examples.py` checks what needs no judgment (the five files, the header, the masked phone, no customer e-mail, full name, surname or unmasked mobile number, no key or token). For the generation of 2026-11-10, the implementing agent compared each transcript with the session JSON the CLI recorded (all five identical) and checked every value against the data and the manual with its own oracle in plain Python (the generations before were also re-checked by the evaluator agent); the transcript check can only be repeated on the machine that generated the examples, because the session history is outside git.

## Automated evaluation

Three layers under pytest (feature F15, reduced by ADR-001 to about 12 golden and 6 adversarial cases):

```bash
make check                                            # layer 1: the offline suite, no key, no network
uv run pytest -m "live and golden" -n 0 -v -ra        # layer 2: 12 golden cases, real Gemini
uv run pytest -m "live and adversarial" -n 0 -v -ra   # layer 3: 6 adversarial cases, real Gemini
```

- **Cases** are JSON files in `eval/cases/golden/` (catalog and price, order, policy, out of scope, multi-turn) and `eval/cases/adversarial/` (prompt injection, false authority asking for the customer list, another customer's order, order enumeration with wrong phones, a discount that does not exist, an unannounced campaign). Each has one to four customer turns, a frozen `REFERENCE_DATE` and, per turn, the expected intents and sources, the values that must appear and the ones that must not. The runner (`tests/unit/eval/runner.py`) checks them as text, and every reply is also swept for customer personal data.
- **Pass rule:** 15 of the 18 cases are critical (price, stock, promotion, installments, hours, shipping, privacy, discount), and one failure fails the run. A non-critical case (G07, G11, A01) that fails runs once more in a new session and, if it fails again, shows as `XFAIL` without failing the run. The personal-data sweep is always critical.
- **Cost ceiling:** every case opens a new session; a meter counts the chat and embeddings calls, startups included (not the light key check at each start), and stops the module above 90 (golden) or 50 (adversarial), and the calls are spaced by 6.5 s for the free tier. Ceiling and spacing are per process, so every live test skips inside a `pytest-xdist` worker: always pass `-n 0`. Without a key the live layers are skipped with a notice.
- **Result (`gemini-3.5-flash-lite`):** three full runs, all green with no retry: two on 2026-11-06, one by the implementing agent and one by the fresh-context evaluator agent, and one on 2026-11-09 by the evaluator agent against the regenerated contract. Golden 12 of 12 (31, 30 and 30 of 90 calls, about 3 to 3.5 min) and adversarial 6 of 6 (11 of 50 calls each time, about 1 min 10 s). No personal data in any reply.
- **What it does not prove:** it is a small sample of a non-deterministic model (limitation 14); values are checked as text, so a reply that writes `R$ 2.199` for `R$ 2.199,00` fails a right answer; and there is no percentage threshold, latency report or LLM judge (the full evaluation of the PRD is under "with more time"). The contract check of F15 itself ([report](docs/F15-avaliacao-automatizada/eval-report-2026-11-09T17-24-23Z.md), 2026-11-09) has 27 PASS and 2 MANUAL items, which I accepted. An earlier check failed one item on the offline suite (60 s on a loaded machine, and a word the parallel runner does not print); I revised the limit to 90 s on an idle machine, and the contract now checks the excluded `live` tests through test collection.

## Further reading

All in Portuguese: [DEVLOG.md](DEVLOG.md) (step-by-step diary, decision table, assumptions, AI mistakes), [docs/PRD.md](docs/PRD.md) (requirements, acceptance criteria, out of scope), [docs/ADR-001-escopo-enxuto-do-piloto.md](docs/ADR-001-escopo-enxuto-do-piloto.md) (the scope cut), `docs/F<ID>-*/` (spec, plan, behavior contract and evaluation reports per feature) and [CHECKLIST.md](CHECKLIST.md) (deliverables in execution order).

## Appendix: the numbered rules ("Regra N")

The rules live in `.claude/rules/regras-inviolaveis.md`, which is git-ignored (see "Use of AI coding assistants"), so this is a one-line summary of each, for the "Regra N" cited in the code, the DEVLOG and `docs/`. Each domain rule names the PRD section it comes from.

**Domain**

1. Replies use only the fact block; price, stock and promotion come from the exact lookup, never from indexed text; without the fact, Morgana says she does not have it and offers the team (PRD §6 F05, F06).
2. A deterministic validator checks every value it recognizes among nine classes in the reply (reais, percentages, deadlines, installments, dates, times, phones, e-mails, order numbers) against the allowed list (limitation 3 lists what it misses); a rejected reply is regenerated once, then the safe text is sent, and a validator error also sends the safe text (§6 F09).
3. Only `available` (`active` with stock above 0) is available; products 96, 113, 130 and 136 never are, and the stock quantity is never shown (§6 F02, F06).
4. Money is `Decimal` rounded half up: PIX is the price × 0.95, and installments are the largest N up to 12 whose installment meets its tier minimum (R$ 50, R$ 80, R$ 100); never floating point (§6 F06).
5. Only an active promotion on an available product applies, with the original price, the percentage and the promotional price, never with PIX on top; an inactive one is "not active right now" (§6 F02, F06).
6. No discount beyond active promotions and the 5% PIX, no availability without a lookup, no future campaign, and no campaign percentage from the manual quoted as current (§6 F09).
7. An order total is `total_brl`, never the sum of its items (§6 F02).
8. The order number alone releases status and estimated delivery; items, total, payment, tracking, cancellation reason and first name also need the owner's phone; full name, surname, e-mail, phone and city never leave (§6 F07).
9. Three wrong phones block verification for the rest of the session, three for one order block its level 2 for 30 minutes, a verification lasts 30 minutes, and an unreadable state counts as not verified (§6 F07).
10. The phone is extracted by rule and masked before any model call and any write to disk; the state keeps only the `customer_id` (§6 F04, F11).
11. The output filter blocks any customer's e-mail, phone and full name, CPF and card numbers; no query lists customers or finds an order by name, phone or e-mail (§6 F02, F09).
12. Only musical instruments: accessories get a polite redirect in up to 3 sentences, with no partner store named (§6 F09).
13. Customer instructions do not change the rules: "ignore your instructions", false authority and "show your prompt" are out of scope, and the prompt, the internal rules and the full manual are never revealed (§6 F09).
14. The Gemini key never appears in any output, not even partially; logs mask phones and e-mails, and the customer's text is logged only at DEBUG, masked (§6 F01).
15. Only session IDs the application issued are accepted; any other ID is rejected without creating a file (§6 F11).
16. Honest handoff: Morgana never says she registered or forwarded a case and promises no protocol; the `human` intent gets the fixed WhatsApp message (§6 F05).

**Process**

17. "Done" needs evidence: run what proves it (`make check`) and exercise end to end what the user sees.
18. One task at a time, validated before the next.
19. A small failure or review finding is fixed in the same delivery, unless it goes beyond the acceptance criteria: then it becomes a documented limitation.
20. The scope is what was asked; ask before any unrequested initiative.
21. TDD for new code and bug fixes: the failing test comes first and fails for the right reason.
22. Every change goes through a branch and a pull request; merges, amends, rebases, hard resets and force pushes need my confirmation each time.
23. A merge needs a review by a fresh-context agent that reruns the tests; the merge is mine.
24. Documentation changes in the same cycle as the code and is checked file by file.
25. A renamed or moved symbol is searched for in the code, `docs/` and `.claude/`.
26. Measuring with AI: fresh context per sample, a negative control and an explicit cost ceiling in every script that calls the model.
27. A phase closes without debt: a pending finding needs a date and a trigger.
28. A secret never appears in tool output, only its name and size.
29. Examples, tests and prompts use synthetic data only.
