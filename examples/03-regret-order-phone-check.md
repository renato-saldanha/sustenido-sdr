# Example 03: Policy and order: regretting a purchase

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the project's fictitious sample data (`data/`). No real person, API key or token appears here.

- **Scenario:** A customer who received an order this week regrets the purchase, identifies the order with its number and the phone number on file, and asks how to return it.
- **Reference date (`REFERENCE_DATE`):** `2026-02-19T10:00` (Thursday, 10:00, America/Campo_Grande)
- **Session ID:** `1xfbg93r4w`
- **Non-trivial:** Yes — applies the return policy (manual section 4.1) and the two-level order check
- **How it was generated:** `uv run python scripts/generate_examples.py 03`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão 1xfbg93r4w

- Data de referência (REFERENCE_DATE): 19/02/2026 10:00
- Gerada em: 10/12/2026 23:16

**Cliente:** Oi! Recebi o meu pedido 7 nesta semana e me arrependi da compra. Posso devolver?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento).

Na nossa política de trocas, você pode pedir a devolução em até 7 dias corridos depois de receber o produto, sem precisar justificar, desde que esteja na embalagem original e sem uso. O reembolso sai na mesma forma de pagamento em até 10 dias úteis. Seu pedido 7 está *entregue*. Quer conferir algum instrumento para uma nova troca?

Se quiser ver os itens, o valor e o código de rastreio, me confirma o telefone do cadastro.

**Cliente:** Meu telefone é (67) *****-0123

**Morgana:** Oi Letícia, seu pedido 7 está *entregue*, com total de R$ 159,90 e o item Shelby SU-21S Soprano Sunburst × 1. O código de rastreio é BRKR1122334BR e você pode consultar nos sites dos Correios ou da Jadlog. Quer ver outro instrumento por aqui?

**Cliente:** Como faço para devolver?

**Morgana:** Na nossa política de trocas, você pode pedir a devolução em até 7 dias corridos depois de receber o produto, sem precisar justificar, desde que esteja na embalagem original e sem uso. O reembolso sai na mesma forma de pagamento em até 10 dias úteis e o frete de devolução é por conta da loja. Quer conferir algum instrumento para uma nova escolha?

## What it demonstrates

Two sources in one conversation: the return policy (manual section 4.1, retrieved by vector search) and order 7, looked up in two levels. The first message does not ask for the status: the order number, found by rule, brings the order lookup even when the model routes the message to the policy alone. With only the order number, Morgana shares the status (level 1 also allows the estimated delivery date) and asks for the phone number on file to show more; with the phone number, she shares details (item, total from `total_brl` and tracking code) and uses only the customer's first name. The phone number is masked before it reaches the model, the history and this transcript. The eligibility estimate is a deferred item (ADR-001), so Morgana states the rule instead of computing the deadline.
