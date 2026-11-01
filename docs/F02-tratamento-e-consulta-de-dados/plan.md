# Implementation Plan: F02. Tratamento e Consulta de Dados

**Prerequisites:**
- F01 implementado e na `main`: configuração, registro de verificações de partida, logger com máscara e o comando `sustenido-sdr check`
- Python 3.11 ou superior e `uv`, com o projeto instalado por `uv sync`; o pandas já está declarado no `pyproject.toml` e nenhuma dependência nova é necessária
- GNU make para `make check` (sem make, os comandos `uv run` equivalentes do README)
- Os 6 CSVs em `data/` (versionados, somente leitura)
- Nenhuma variável de ambiente nova; tudo roda com `LLM_MODE=fake`, sem chave e sem rede

### Stage 1: Carga e tratamento dos CSVs

**1. Registros e enumerações** - Criar o pacote da camada de dados e os registros imutáveis que as outras funcionalidades vão receber (categoria, produto, promoção, pedido, item, dono do pedido, resultados de busca e de filtro, vocabulário, identificadores pessoais, relatório de qualidade) e o erro de carga com mensagem pronta. Seguir a §6 da spec, inclusive o `repr` dos identificadores pessoais sem os valores.

**2. Leitura e conversão** - Implementar a leitura dos 6 CSVs como texto, a conferência das colunas obrigatórias e do caractere U+FFFD, a conversão explícita de cada coluna e a política para valor fora do domínio, id duplicado e referência quebrada, conforme a tabela de conversão da §6 da spec.

**3. Specs e disponibilidade** - Interpretar o JSON de `specs` de cada produto em mapeamento somente leitura, com specs vazias e aviso para JSON inválido, e derivar a situação de disponibilidade de cada produto a partir de `status` e estoque, pela tabela da §6 (Regra 3).

**4. Relatório de qualidade** - Detectar as contagens divergentes e as anomalias de domínio listadas na §6 da spec e emitir uma linha de aviso por item no logger da camada, citando só tabela, códigos e ids, nunca dado pessoal.

### Stage 2: Consultas de catálogo

**5. Normalização e busca por nome** - Implementar a normalização de nomes, a aderência por termo com junção de termos adjacentes, termos de categoria e palavras vazias, a ordenação e o corte em 5 candidatos com o total, conforme a seção "Busca por nome" da §6 da spec.

**6. Categorias e busca por filtros** - Implementar a resolução de categoria por nome ou sinônimo, inclusive das categorias sem produtos, e a busca por categoria, faixa de preço e disponibilidade em ordem de preço crescente, distinguindo categoria desconhecida de categoria vazia.

**7. Promoções** - Implementar a consulta das promoções de um produto (ativas e inativas), a promoção vigente de maior percentual sem acumular e a lista das promoções ativas, com os desempates da §3 da spec.

**8. Vocabulário do catálogo** - Expor os nomes de produtos e de categorias, as categorias sem produtos e os sinônimos, para o F09 e o F06.

### Stage 3: Pedidos e clientes

**9. Pedidos e itens** - Implementar a consulta de pedido com seus itens, o total vindo de `total_brl` sem recálculo (Regra 7) e os rótulos de status e de forma de pagamento em português, sem nenhum dado de cliente no pedido.

**10. Dono do pedido e telefone** - Implementar o dono do pedido (só id e primeiro nome), a normalização de telefone e a conferência contra um cliente dado, que devolve só sim ou não e nunca registra o número (Regras 8 e 10).

**11. Identificadores pessoais e fronteira de privacidade** - Expor os três conjuntos de identificadores pessoais sem ligação entre si nem com os ids, e garantir que a interface pública do pacote não tem operação que liste clientes nem que busque cliente ou pedido por nome, telefone ou e-mail (Regra 11).

### Stage 4: Partida e documentação

**12. Armazém e verificação de partida** - Implementar a carga única por processo e a verificação `Dados carregados`, com a linha de contagens e de avisos, e registrá-la de forma idempotente pela raiz de composição do comando `check`, depois das verificações do F01. Seguir a §3 e a §5 da spec.

**13. Documentação** - Atualizar o `README.md` (saída nova do `check`, a decisão de consulta exata com pandas e a regra de busca por nome, e as suposições de dados da §3 da spec), registrar a etapa no `DEVLOG.md` e o avanço no `CHECKLIST.md`. Conferir um a um os documentos que a mudança pode deixar velhos: a saída do `check` na §5 da spec do F01, o item `CLI-CHECK-01` do contrato do F01 (stderr deixa de ser vazio; a regeneração é proposta ao dono, Suposição 16 da spec) e `.claude/` (`core.md` §Estrutura e o glob de `dados.md`, sempre pelo rascunho e pelo `render`, nunca à mão).
