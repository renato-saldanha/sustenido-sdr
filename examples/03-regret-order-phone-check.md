# Example 03: Policy and order: regretting a purchase

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the fictitious sample data of the challenge (`data/`). No real person, API key or token appears here.

- **Scenario:** A customer who received an order this week regrets the purchase, identifies the order with its number and the phone number on file, and asks how to return it.
- **Reference date (`REFERENCE_DATE`):** `2026-02-19T10:00` (Thursday, 10:00, America/Campo_Grande)
- **Session ID:** `sdr8tx7qs1`
- **Non-trivial:** Yes — applies the return policy (manual section 4.1) and the two-level order check
- **How it was generated:** `uv run python scripts/generate_examples.py 03`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão sdr8tx7qs1

- Data de referência (REFERENCE_DATE): 19/02/2026 10:00
- Gerada em: 06/11/2026 14:41

**Cliente:** Oi! Recebi o meu pedido 7 nesta semana e me arrependi da compra. Como está o status dele e posso devolver?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento). Se for outro assunto, eu aviso com jeitinho.

Seu pedido 7 está *entregue*. Na nossa política de trocas, você pode pedir a devolução em até 7 dias corridos depois de receber o produto, sem precisar justificar, desde que esteja na embalagem original e sem uso. Quer ver outros instrumentos pra gente trocar?

Se quiser ver os itens, o valor e o código de rastreio, me confirma o telefone do cadastro.

**Cliente:** Meu telefone é (67) *****-0123

**Morgana:** Consegui confirmar estas informações: status do pedido: entregue; previsão de entrega: 17/02/2026; item do pedido: Shelby SU-21S Soprano Sunburst × 1; total do pedido: R$ 159,90; forma de pagamento: cartão de crédito em 3 vezes; código de rastreio: BRKR1122334BR; onde acompanhar o rastreio: O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog; primeiro nome do cliente: Letícia.

**Cliente:** Como faço para devolver?

**Morgana:** Letícia, na nossa política de trocas, para devolver você pede em até 7 dias corridos depois de receber, sem precisar justificar, com o produto na embalagem original e sem uso. O frete de devolução é por conta da loja e o reembolso sai na mesma forma de pagamento em até 10 dias úteis. Quer ver outros instrumentos para a gente trocar?

## What it demonstrates

Two sources in one conversation: the return policy (manual section 4.1, retrieved by vector search) and order 7, looked up in two levels. With only the order number, Morgana shares the status and asks for the phone number on file to show more; with the phone number, she shares the details (estimated delivery date, item, total from `total_brl`, payment method and tracking code) and uses only the customer's first name. The phone number is masked before it reaches the model, the history and this transcript. The eligibility estimate is a deferred item (ADR-001), so Morgana states the rule instead of computing the deadline.
