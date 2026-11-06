# Implementation Plan: F06. Catálogo, Preço e Alternativas

**Prerequisites:**
- F01 e F02 implementados na branch de trabalho (`feat/onda-3`, empilhada sobre a `feat/onda-2`): configuração, provedores, contrato de fatos, registro de verificações de partida e a camada de dados com armazém, busca por nome, filtros, categorias e promoções
- O comando `check` da branch já registra as verificações do F03 (onda 2 integrada); a linha nova do F06 entra depois delas, e o pacote do catálogo não importa o F03
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; nenhuma dependência nova (o `langchain-core` já traz o vector store em memória)
- GNU make para `make check` (sem make, os comandos `uv run` equivalentes do README)
- Os 6 CSVs em `data/` (versionados, somente leitura)
- Nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede
- Zona vermelha (`zonas-vermelhas.md`): a Stage 1 inteira (preço, PIX, parcelamento, promoção e disponibilidade; Regras 3, 4, 5 e 6) e a Stage 4 (disponibilidade nas alternativas; Regra 3); o texto indexado da Stage 3 é adjacente (Regra 1). Cada commit dessas fases é marcado "zona vermelha", e a aprovação é humana

### Stage 1: Preço, promoção e ficha do produto (zona vermelha: Regras 3, 4, 5 e 6)

**1. Tipos do catálogo** - Criar o pacote do catálogo com a requisição, a resposta, o item com papel e situação, os resultados e os papéis, imutáveis e com a validação da requisição descrita na §5 e na §6 da spec.

**2. Cálculo de preço** - Implementar o preço no PIX, o preço promocional e o plano de parcelamento escalonado em aritmética decimal com meio para cima, com o desconto, o teto de parcelas e as faixas como constantes nomeadas, conforme a §6 da spec (Regras 4 e 5).

**3. Fatos de produto** - Montar os fatos de um produto nos dois formatos da §6 da spec (resumo e ficha), com a situação vinda do F02, a promoção aplicada só a produto disponível, os rótulos e as specs em português, as origens pelo F02 e nenhum fato derivado do estoque (Regras 3 e 5).

**4. Leitura da mensagem** - Implementar as leituras determinísticas da §6 da spec sobre a mensagem mascarada: quantidade pedida, menção a promoção, pista de recomendação sem saudações e qualificadores de tipo.

**5. Resposta de produto** - Implementar o serviço de catálogo para o produto citado pelo nome com resultado único: a ficha, a promoção citada que não está ativa e a quantidade não garantida com a oferta de encaminhar; o produto indisponível sai só com a ficha, sem alternativas por enquanto (§5 e passo 1 da Ordem de decisão da §6).

### Stage 2: Nome, categoria, listagens e promoções

**6. Nome ambíguo, inexistente e categoria sem produtos** - Tratar o nome com vários candidatos, o nome sem candidato e a categoria que existe sem produtos, pelo produto citado e pela categoria, reaproveitando a busca e a resolução de categoria do F02 (passos 2, 3 e 5 da Ordem de decisão da §6).

**7. Listagem por filtro** - Implementar a listagem de produtos disponíveis por categoria, preço máximo e qualificadores de tipo, na ordem do F02, com até 5 itens, o total e os restantes (§6).

**8. Promoções ativas** - Implementar a resposta à menção a promoção sem produto, com as promoções ativas de produtos disponíveis, até 5 itens, sem nenhuma campanha do manual (§6; Regra 6).

### Stage 3: Perguntas abertas e índice de produtos

**9. Índice de produtos** - Implementar o índice semântico em memória sobre nome, categoria, descrição e specs de cada produto, sem preço, estoque, situação nem promoção no texto, com a busca que devolve só ids e o erro tipado sem texto do provedor (§3 e §6 da spec; Regras 1 e 14).

**10. Pergunta aberta** - Ligar a busca semântica ao serviço pela Ordem de decisão da §6: candidatos filtrados pela consulta exata do F02 (disponibilidade, categoria, preço máximo e tipo), até 3, com a ficha.

**11. Verificação de partida** - Implementar o contêiner de resultado e a verificação "Índice de produtos", com orçamento próprio, prazo duro, mensagem de falha e só imports leves no topo do módulo; registrá-la na raiz de composição do comando `check` depois das do F03 e atualizar as linhas esperadas e o teto de tempo dos testes do `check` (§3, §4 e §5 da spec).

### Stage 4: Alternativas (cortável pelo gatilho da ADR-001 §5)

**12. Alternativas e disponível mais próximo** - Acrescentar à resposta de produto indisponível até 3 alternativas da mesma categoria, disponíveis e em ±30% do preço, na ordem da §6 da spec, e, sem nenhuma na faixa, o disponível de preço mais próximo com a oferta de encaminhar (Regra 3). Se o gatilho da ADR-001 §5 disparar, esta fase sai inteira e o produto indisponível segue só com a ficha, com a limitação registrada no README.

### Stage 5: Documentação

**13. Documentação** - Atualizar o README (saída nova do `check`, decisões do catálogo, regras de leitura da mensagem, suposições e limitações da §3 da spec), registrar a etapa no DEVLOG e o avanço no CHECKLIST, e conferir um a um os documentos que a mudança pode deixar velhos: as specs e os contratos do F01, do F02 e do F03 que fixam a saída do `check` (Suposição 25 da spec, proposta ao dono), as divergências da §3 da spec e o `.claude/` (`core.md` §Estrutura e os globs das regras), sempre pelo rascunho e pelo `render`, nunca à mão.
