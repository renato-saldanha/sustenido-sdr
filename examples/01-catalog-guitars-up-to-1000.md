# Example 01: Catalog: acoustic guitars up to R$ 1.000

> **Fictitious data.** Every customer, phone number, order, product and price in this conversation comes from the fictitious sample data of the challenge (`data/`). No real person, API key or token appears here.

- **Scenario:** A customer looks for acoustic guitars up to R$ 1.000 and then asks about a specific model that is out of stock.
- **Reference date (`REFERENCE_DATE`):** `2026-11-07T10:00` (Saturday, 10:00, America/Campo_Grande)
- **Session ID:** `8thvxbczk5`
- **Non-trivial:** No
- **How it was generated:** `uv run python scripts/generate_examples.py 01`, which sends the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the reference date above. The transcript below is the file the CLI saved, unedited.

# Conversa com a Morgana

## Sessão 8thvxbczk5

- Data de referência (REFERENCE_DATE): 07/11/2026 10:00
- Gerada em: 10/11/2026 20:19

**Cliente:** Quais opções de violões disponíveis custando até R$ 1.000?

**Morgana:** Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a consultar preço e disponibilidade de instrumentos, status de pedido e as regras da loja (trocas, horários, pagamento).

Tenho ótimas opções de violões disponíveis por menos de R$ 1.000,00:

- Tagima Memphis AC-39 Nylon Natural por R$ 429,90
- Rozini RC-104 Nylon Estudante por R$ 459,90
- Shelby SN-100 Folk Aço Preto por R$ 549,00
- Giannini GF-1R Aço Folk Sunburst por R$ 579,90
- Yamaha C40 Nylon Natural por R$ 599,90

Quer saber mais detalhes sobre algum desses modelos?

**Cliente:** E o Giannini GF-3D, tem?

**Morgana:** O Giannini GF-3D Dreadnought Sunburst está temporariamente indisponível. Tenho estas opções parecidas disponíveis agora:

- Shelby SGD-195E Elétrico Aço Sunburst por R$ 799,00
- Tagima Dallas Tuner Aço Natural por R$ 749,00
- Tagima Woodstock Dreadnought Natural por R$ 899,00

Quer saber mais detalhes sobre algum deles?

## What it demonstrates

Data source: the exact catalog query over `products.csv`, not the vector index. Only products with status `active` and stock above zero count as available: Morgana lists the 5 cheapest acoustic guitars up to R$ 1.000 (a list shows at most 5 items). The data have 12 such guitars, and the PRD asks Morgana to say how many more there are; this reply does not (see the README limitations). The Giannini GF-3D is `active` but has no stock, so it is not offered as available; Morgana offers up to three alternatives of the same category within 30% of its price, and the stock quantity is never revealed.
