<!--gerar-se:has_zones-->
---
name: zonas-vermelhas
description: Áreas em que um erro vira vazamento, número errado ou perda de dado e que exigem revisão humana. Carregado sempre.
---

## Zonas vermelhas (revisão humana obrigatória)

Mexer em qualquer item abaixo exige: (1) dizer **antes** que é zona vermelha e qual regra de `regras-inviolaveis.md` está em jogo; (2) a menor mudança possível; (3) teste que prova o comportamento de segurança; (4) a entrega marcada "zona vermelha", com o que foi provado. O agente **nunca aprova a própria mudança** nessas áreas, e uma suíte verde não substitui a revisão.

| Zona | Onde fica | Risco |
|---|---|---|
<<TABELA_ZONAS: uma linha por zona no formato "| descrição | pasta ou módulo | consequência do erro |", derivada do PRD (segurança, dado pessoal, dinheiro, política de negócio, dado irreversível). Cite a regra de domínio quando houver, usando a sintaxe de referência descrita no SKILL.md>>
