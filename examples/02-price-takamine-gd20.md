# Example 02: Price: Takamine GD20

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the fictitious sample data of the challenge (`data/`). No real person, API key or token appears here.

- **Scenario:** A customer asks the price of a specific guitar and then, without naming it again, how many interest-free installments it allows.
- **Reference date (`REFERENCE_DATE`):** `2026-11-07T10:00` (Saturday, 10:00, America/Campo_Grande)
- **Session ID:** `nmehffc48y`
- **Non-trivial:** Yes — exact price, PIX and installments computed from the catalog in real time; the follow-up depends on the history
- **How it was generated:** `uv run python scripts/generate_examples.py 02`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão nmehffc48y

- Data de referência (REFERENCE_DATE): 07/11/2026 10:00
- Gerada em: 06/11/2026 14:35

**Cliente:** Quanto custa o Takamine GD20?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento). Se for outro assunto, eu aviso com jeitinho.

O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05 (5% de desconto) e dá pra parcelar em até 12x de R$ 183,25 sem juros. Tá disponível no momento. Quer ver outros violões nessa faixa?

**Cliente:** E dá pra parcelar em quantas vezes sem juros?

**Morgana:** O Takamine GD20 Dreadnought Natural dá pra parcelar em até 12x de R$ 183,25 sem juros. Quer ver outros violões nessa faixa de preço?

## What it demonstrates

Data source: the exact price lookup. The list price comes from `products.csv`; the PIX price (5% off) and the longest interest-free installment plan allowed by the minimum installment of the manual's section 3.1 are computed in code with `Decimal`, never by the model. The follow-up question does not name the product: the router resolves it from the session history. The GD20 promotion in the data is inactive, so it is not offered.
