# Implementation Plan: F09. Guardrails de Escopo, Privacidade e Anti-Alucinação

**Prerequisites:**
- F01, F02 e F04 implementados e integrados na branch da onda (`feat/onda-2`, base da `feat/onda-3`): contrato de fatos e logger com máscara, armazém de dados com o vocabulário do catálogo e os identificadores pessoais, e os tipos do roteamento
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; nenhuma dependência nova
- GNU make para `make check` (sem make, os comandos `uv run` equivalentes do README)
- Os 6 CSVs e o PDF em `data/` (versionados, somente leitura)
- Nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede
- Escopo: versão enxuta da ADR-001 §3, sem blocos Core e Full (full scope — no Core/Full split)
- **Zona vermelha** (`.claude/rules/zonas-vermelhas.md`): os passos 3 a 6 e 9 a 10 mexem no validador anti-alucinação, no texto seguro e no filtro de privacidade (Regras 1, 2, 10, 11 e 14), e os passos 7 e 8 no tratamento da tentativa de mudar as regras (Regra 13, adjacente). Avisar antes de mexer, fazer a menor mudança, provar o comportamento de segurança com teste e marcar a entrega como "zona vermelha"; a aprovação é humana, e o agente nunca aprova a própria mudança nessas áreas

### Stage 1: Tipos, textos fixos e extração de valores

**1. Pacote e tipos** - Criar o pacote dos guardrails com as enumerações e os registros imutáveis da §6 da spec (classes de valor, tipos de violação, tipos de resposta de escopo, situação e resultado do passo de guarda), com as violações sem nenhum valor pessoal.

**2. Textos fixos e constantes** - Declarar as respostas de escopo, os textos seguros, a mensagem fixa de encaminhamento, os contatos da loja, o prazo de retorno da equipe e os nomes das campanhas do manual, com o texto literal do PRD onde ele existe, e a renderização dos fatos usada pelo texto seguro e pelo pedido de desconto (§6 da spec, "Textos fixos").

**3. Extração de valores (zona vermelha, Regra 2)** - Implementar o reconhecimento das nove classes de valor na ordem fixa, com a forma canônica de cada uma, o número por extenso entre parênteses do manual e a máscara dos trechos de nome de produto com forma de valor tirados do vocabulário do catálogo, conforme a tabela "Formas reconhecidas" da §6 da spec.

### Stage 2: Validador e filtro de privacidade

**4. Lista de valores permitidos (zona vermelha, Regras 1 e 2)** - Montar a lista a partir da forma canônica e do rótulo de cada fato, dos valores extras do chamador, das constantes dos textos fixos e das classes permitidas da mensagem mascarada do cliente, com a exceção do pedido de desconto, aplicando o mesmo extrator a todas as origens (§6 da spec, "Lista de valores permitidos").

**5. Comparação e regra das campanhas (zona vermelha, Regras 2 e 6)** - Conferir cada valor da resposta contra a lista, gerar as violações na ordem da resposta e sem repetição, e reprovar o percentual dito na mesma frase que uma campanha do manual, mesmo quando ele está na lista.

**6. Filtro de privacidade (zona vermelha, Regras 10, 11 e 14)** - Detectar e-mail, telefone e nome completo de qualquer cliente, CPF e número de cartão, lendo os identificadores pessoais do armazém a cada conferência e descartando-os no fim dela, sem guardar nem expor o valor encontrado (§6 da spec, "Filtro de privacidade").

### Stage 3: Resposta de escopo

**7. Gatilhos da mensagem (Regras 11, 6 e 13)** - Implementar o reconhecimento determinístico de pedido de dado pessoal, pedido de exclusão de dados e pedido de desconto sobre a mensagem mascarada, com as listas fechadas de gatilhos e as exceções da §6 da spec.

**8. Resposta de escopo pelo roteamento (Regras 12 e 13)** - Montar a resposta de escopo a partir do roteamento do F04 e dos gatilhos, na precedência da spec: acessório com o rótulo do tipo, categoria sem produtos resolvida pelo armazém, texto neutro para assunto alheio e tentativa de mudar as regras, recusa de dado pessoal, encaminhamento da exclusão de dados e recusa de desconto com os fatos recebidos.

### Stage 4: Passo de guarda, interface pública e documentação

**9. Texto seguro (zona vermelha, Regras 1 e 2)** - Implementar o texto seguro com os fatos renderizados, o texto de encaminhamento quando não há fatos e o texto de privacidade, conforme a Suposição 5 da spec.

**10. Passo de guarda (zona vermelha, Regras 2 e 14)** - Implementar a conferência do rascunho com uma única chamada ao chamável de regeneração, a troca pelo texto seguro na segunda reprovação, a falha fechada quando a conferência dá erro, a propagação do erro do próprio chamável e o registro de cada violação no log sem valor nenhum (§5 da spec, "Fluxo de `guard`" e "Error Handling").

**11. Interface pública** - Expor pelo pacote a fachada dos guardrails, o texto seguro, os tipos e os textos fixos públicos que o F05 vai usar, e garantir que o pacote só importa F01, F02 e F04.

**12. Documentação** - Atualizar o `README.md` (decisões, suposições e limitações do validador, do filtro e dos gatilhos, da §3 da spec), registrar a etapa no `DEVLOG.md` e o avanço no `CHECKLIST.md`. Conferir um a um os documentos que a mudança pode deixar velhos (Regra 24): as specs de F02 e F04 citadas, a ADR-001 e, em `.claude/`, sempre pelo rascunho e pelo `render`, nunca à mão, a lista de subpacotes em `core.md` §Estrutura e a proposta da spec de acrescentar a resposta de escopo para assunto alheio (1 frase) em `limites-criticos.md`.
