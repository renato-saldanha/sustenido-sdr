<!--gerar-se:has_integrations-->
---
name: integracoes
description: Integrações externas — webhooks, APIs de terceiros, idempotência, limites e falhas.
paths:
<<PATHS_DE_INTEGRACAO: uma linha por glob no formato '  - "src/integrations/**"', cobrindo clientes e entradas externas>>
---

## Integrações externas

- **Assinatura de webhook** é conferida sobre o corpo bruto, com comparação em tempo constante (nunca `==`).
- **Toda escrita externa é idempotente** (chave de idempotência ou deduplicação pelo id da origem).
- **Chamada externa tem timeout, número limitado de tentativas e espera crescente.** Falha esgotada é registrada e visível, não engolida.
- **Endpoint público tem limite de taxa.**
- **Corpo de resposta de terceiro nunca entra em mensagem de erro ou log** sem passar por filtro; só tipo de erro, status e campos sabidamente seguros.
- **Falhar fechado:** se uma dependência crítica está ausente ou a identidade é ambígua, recusar com mensagem clara, não seguir com valor padrão.
<<INTEGRACOES_DO_DOMINIO: zero ou mais linhas "- **Título.** ..." sobre os canais e serviços que o PRD cita (formatos, limites de tamanho e ritmo, janelas de atendimento), com (fonte: PRD §seção). Apague esta linha se não houver>>
