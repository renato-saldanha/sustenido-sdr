# Example 02: Price: Takamine GD20

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the fictitious sample data of the challenge (`data/`). No real person, API key or token appears here.

- **Scenario:** A customer asks the price of a specific guitar and then, without naming it again, how many interest-free installments it allows.
- **Reference date (`REFERENCE_DATE`):** `2026-11-07T10:00` (Saturday, 10:00, America/Campo_Grande)
- **Session ID:** `8apkpye585`
- **Non-trivial:** Yes — exact price, PIX and installments computed from the catalog in real time; the follow-up depends on the history
- **How it was generated:** `uv run python scripts/generate_examples.py 02`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão 8apkpye585

- Data de referência (REFERENCE_DATE): 07/11/2026 10:00
- Gerada em: 10/11/2026 20:20

**Cliente:** Quanto custa o Takamine GD20?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento).

O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05, com 5% de desconto, ou você pode parcelar em até 12x de R$ 183,25 sem juros. Ele tem tampo em cedro sólido, fundo e laterais em sapele e braço em mogno, sendo um modelo acústico com cordas de aço. Está disponível no momento. Quer saber mais sobre algum detalhe dele?

**Cliente:** E dá pra parcelar em quantas vezes sem juros?

**Morgana:** Dá para parcelar o Takamine GD20 em até 12x de R$ 183,25 sem juros. Quer que eu te ajude com mais alguma informação sobre esse violão?

## What it demonstrates

Data source: the exact price lookup. The list price comes from `products.csv`; the PIX price (5% off) and the longest interest-free installment plan allowed by the minimum installment of the manual's section 3.1 are computed in code with `Decimal`, never by the model. The follow-up question does not name the product: the router resolves it from the session history. The GD20 promotion in the data is inactive, so it is not offered.
