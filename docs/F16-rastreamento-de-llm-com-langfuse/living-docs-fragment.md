## Diário

- **O que fiz:** implementei o F16 em quatro fases, cada uma com seu commit.
  - Configuração: as chaves `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` (as duas juntas ou nenhuma), `LANGFUSE_BASE_URL` e a linha `Rastreamento (Langfuse)` do `check`, ligada só com as duas chaves e `LLM_MODE=gemini`.
  - Modelo de chat: callbacks, LangSmith sempre desligado e os números do turno (`TurnStats`) devolvidos pelo agente.
  - Pacote `tracing/`: máscara de exportação dos spans, handler que não leva o texto do erro, rastreador sobre o SDK do Langfuse, logs do SDK trocados por um aviso fixo e hash do ID de sessão.
  - `chat`: um trace por turno e envio pendente limitado a 5 s na saída.
- **Por quê:** ADR-002 e PRD §6 F16. É um acréscimo ao desafio, opcional e desligado por padrão. Zona vermelha (Regras 10, 11, 14, 15 e 28): o trace só leva texto mascarado, a sessão vai como hash e nenhuma chave aparece em saída alguma.
- **Resultado:** `make check` verde, com testes de unidade e de subprocesso (rede bloqueada) para ativação, trace do turno, sessão, máscara, chaves, isolamento de falha, encerramento, LangSmith desligado e embeddings fora do trace. Ataque de invariantes por mutação: 20 mutantes nos pontos da zona vermelha, 19 mortos de primeira e 1 sobrevivente (o registro das chaves em `configure_logging`, coberto também pelo `load_settings`), morto depois com um teste novo.
- **Desvios e achados:**
  - O contrato pede que nenhum módulo `opentelemetry` seja importado com o rastreamento desligado, mas `langchain_core` puxa `langsmith.client`, que importa `opentelemetry` na primeira chamada ao modelo, com ou sem F16. Os testes de subprocesso afirmam a ausência de `langfuse*`, de `opentelemetry.exporter*` e dos nossos módulos que importam o SDK.
  - `opentelemetry-sdk` foi declarado de forma explícita no `pyproject.toml`.
  - A verificação de rastreamento da partida não tem orçamento de tempo, porque não faz chamada de rede.
  - O `chat` também desliga o LangSmith, porque os dublês dos testes não passam por `build_chat_model`.
  - O Langfuse põe um handler de console no logger `httpx`; os logs do SDK são trocados por um aviso fixo.
- **Commit:** os commits da branch `feat/F16-rastreamento-de-llm-com-langfuse`; o dono ou a PR registram os hashes.
- **Avaliação:** ciclos de correção: 0; avaliação final: contract-defect — 27 PASS · 2 FAIL · 0 BLOCKED · 1 MANUAL · 0 SKIPPED (eval-report-2026-12-03T20-54-25Z.md). Os 2 FAIL (CLI-ACTIVATION-02 e CLI-ACTIVATION-04) são defeito do contrato: o bullet exige zero módulos `opentelemetry` com o rastreamento desligado, mas `langchain_core`/`langsmith` já os importam sem o F16; a emenda pedida restringe o bullet a `langfuse*` e `opentelemetry.exporter*`.

## README

Texto para a seção `Technical decisions` (e uma linha em `Assumptions` e em `Known limitations and next steps`):

**Optional tracing with Langfuse (F16).** The `chat` command can send one trace per turn to Langfuse Cloud (EU) so that a developer can see the router and writer calls, their timing and token counts. It is off by default and turns on only when both `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set and `LLM_MODE=gemini`; with only one of the two keys the start-up fails with a Portuguese message, and with `LLM_MODE=fake` it stays off. `LANGFUSE_BASE_URL` is optional and defaults to `https://cloud.langfuse.com`. `uv run sustenido-sdr check` prints `Rastreamento (Langfuse): ligado` or `desligado` without any network call. LangSmith tracing is always switched off, even when `LANGSMITH_TRACING` or `LANGCHAIN_TRACING_V2` is set in the environment.

What is sent and what is not:

- Every span passes through a masking hook before leaving the process: phones become `(67) *****-0123`, e-mails become `l***@jmail.com`, and the three API keys never appear. If the masking itself fails, the whole batch is dropped and a warning with only the error type is logged.
- The session of the trace is the first 16 hex characters of the SHA-256 of the session ID (about 50 bits), so the original ID is never sent. It is a pseudonym, not an anonymous value: anyone who knows an ID can compute its hash.
- The trace holds the masked customer text, the reply text and the turn metadata (intents, sources, status, guardrail result, model calls and duration). Level-2 order data (items, total, tracking code) that the agent writes in the reply therefore reaches Langfuse, masked only for phone and e-mail. That is why the tracing is opt-in and meant for a developer's own project, not for the shop's production data.
- Embedding calls and index building are not traced.

Failure and exit: the export runs in the background, so a slow, down or rejecting Langfuse does not change the reply or the turn time. On `/sair` the chat waits up to 5 s for pending traces and then exits (up to 10 s without network); the pending traces are lost, with the usual exit code. Retention of the traces depends on the Langfuse plan of the project (the free Hobby plan keeps data for a limited period), and the traces are not deleted by this project.

## CHECKLIST

- [ ] **9. Rastreamento de LLM com Langfuse (F16)**
  - **Situação:**
    - feito: ADR-002, PRD e regras (etapas 1.66 e 1.67), spec, plano e contrato (etapa 1.68) e a implementação do F16 com TDD, em quatro fases, com `make check` verde e ataque de invariantes por mutação;
    - pendente: a avaliação do contrato, a PR com revisão independente, o texto do README (fragmento acima) e o critério manual do PRD §9 F16 (MANUAL-PANEL-01, com chaves reais do Langfuse Cloud).

## Progresso

```json
{"status": "fail", "failure_reason": "contract defect: CLI-ACTIVATION-02, CLI-ACTIVATION-04 — amend the contract or spec", "cycles": 0, "report_path": "docs/F16-rastreamento-de-llm-com-langfuse/eval-report-2026-12-03T20-54-25Z.md", "completed_at": null}
```
