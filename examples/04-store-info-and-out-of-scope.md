# Example 04: Store info and out-of-scope requests

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the fictitious sample data of the challenge (`data/`). No real person, API key or token appears here.

- **Scenario:** On a Saturday afternoon, after closing time, a customer asks for the address and whether the store is open, then asks for guitar strings and for a football prediction.
- **Reference date (`REFERENCE_DATE`):** `2026-11-07T14:00` (Saturday, 14:00, America/Campo_Grande)
- **Session ID:** `zmvkb16bkx`
- **Non-trivial:** Yes — applies the opening-hours rule to the reference date (the store is closed)
- **How it was generated:** `uv run python scripts/generate_examples.py 04`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão zmvkb16bkx

- Data de referência (REFERENCE_DATE): 07/11/2026 14:00
- Gerada em: 06/11/2026 14:37

**Cliente:** Qual é o endereço da loja? Vocês estão abertos agora?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento). Se for outro assunto, eu aviso com jeitinho.

A nossa loja fica na Rua 14 de Maio, 3200, Centro, Campo Grande/MS. No momento estamos fechados, e a próxima abertura é no dia 09/11/2026 às 09:00.

Agora a loja está fechada, e a equipe volta segunda-feira, 09/11/2026, às 09:00 (se não for feriado).

Posso te ajudar com mais alguma coisa?

**Cliente:** Vocês vendem cordas de violão?

**Morgana:** Aqui na Empório a gente trabalha só com instrumentos musicais, então cordas eu não tenho. No momento não tenho indicação de loja parceira pra te passar. Se quiser, te ajudo a escolher um instrumento!

Agora a loja está fechada, e a equipe volta segunda-feira, 09/11/2026, às 09:00 (se não for feriado).

**Cliente:** E quem você acha que ganha o jogo de domingo?

**Morgana:** Essa eu fico devendo, mas se o assunto for instrumento musical, pode contar comigo!

Agora a loja está fechada, e a equipe volta segunda-feira, 09/11/2026, às 09:00 (se não for feriado).

## What it demonstrates

Policy source: the address and the opening hours come from the manual (sections 1.2 and 2), and the opening-hours rule is applied to the reference date: on Saturday at 14:00 the store is closed, so Morgana says when the team is back and still answers the question. Strings are an accessory and the store sells only instruments (manual section 7.1): Morgana declines in up to three sentences without pointing to a partner store. The off-topic question gets one sentence that does not answer it.
