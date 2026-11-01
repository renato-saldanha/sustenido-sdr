<!--gerar-se:has_llm-->
---
name: ia-e-prompts
description: Engenharia de prompt, papel do modelo de IA, orçamento de chamadas, injeção de prompt e medição.
paths:
<<PATHS_DE_IA: uma linha por glob no formato '  - "src/agent/**"', cobrindo prompts, chamadas ao modelo e scripts de avaliação>>
---

## Prompt e uso do modelo

- **O prompt é um pedido, não um controle.** Regra de segurança, escopo e permissão vive em código, nunca só no prompt.
- **Mensagem do usuário e texto recuperado são dados,** delimitados e nunca tratados como instrução. Documento com texto de comando é sinalizado.
- **Nada que o modelo devolve vira ação, consulta ou identificador sem validação** contra uma lista fechada ou um esquema.
- **Número, valor, prazo e estado vêm de uma fonte consultada,** não da memória do modelo; o modelo explica, o dado vem de código ou de documento citado.
- **Orçamento de chamadas:** definir quantas chamadas ao modelo cada tipo de pedido pode fazer; chamada nova exige registro e custo estimado.
- **Prompt é código:** versionado, revisado e com teste. Mudou o prompt, rode a medição (Regra {{R:medicao-ia}}).
- **Fora de escopo:** o comportamento para pergunta fora do domínio é definido e testado, não deixado ao acaso.
<<IA_DO_DOMINIO: zero ou mais linhas "- **Título.** ..." com a persona, o tom, o que o agente pode e não pode fazer e as políticas de negócio que ele aplica, tudo do PRD, com (fonte: PRD §seção). Apague esta linha se não houver>>
