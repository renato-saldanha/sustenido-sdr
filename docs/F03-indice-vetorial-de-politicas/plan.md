# Implementation Plan: F03. Índice Vetorial de Políticas

**Prerequisites:**
- F01 implementado e na `main` (configuração, provedores, registro de verificações de partida, logger com máscara e comando `check`)
- Python 3.11 ou superior e `uv`; GNU make para o `make check` (sem make, os comandos `uv run` do README)
- `data/políticas_da_loja.pdf` (manual v2.1, 8 páginas), já versionado e somente leitura
- `GOOGLE_API_KEY` e rede só para a calibração do limiar e para as verificações com o Gemini real; o restante roda com `LLM_MODE=fake`, sem chave e sem rede

### Stage 1: Dependência e configuração

**1. Leitor de PDF** - Acrescentar o `pypdf` às dependências de execução, com piso de versão igual ao que o `uv.lock` resolver, e atualizar o lock. Seguir a §3 da spec.

**2. Limiar configurável** - Criar a variável `POLICY_MIN_SIMILARITY` em todos os pontos que a regra de arquitetura exige para variável nova, com a validação de 0 a 1 e a mensagem genérica do F01. O valor padrão definitivo sai da calibração do passo 9 (§3 e §6 da spec).

### Stage 2: Manual de políticas

**3. Extração do texto** - Implementar a leitura página a página do PDF com o `pypdf` carregado só quando usado, a normalização do texto e a conversão de qualquer falha de leitura na mensagem de arquivo ilegível do F01, silenciando os avisos do `pypdf`. Seguir a §4 e a §5 da spec.

**4. Limpeza e divisão em seções** - Remover capa, cabeçalho, rodapé e colofão, conferir páginas, versão e qualidade do texto, e dividir o manual nos 25 trechos pela lista fechada de títulos da versão 2.1, com seção, título, título-pai e página. A ordem das conferências e as mensagens estão na §5 da spec; a lista e as páginas, na §6.

**5. Tabelas reconstruídas** - Implementar a estrutura esperada das tabelas 1.2, 2, 3 e 5.2, a normalização para comparação, a conferência linha a linha, a conferência dos contatos da suposição do PRD e a renderização em texto estruturado e em linhas tipadas, falhando fechado na divergência (§3 e §6 da spec).

**6. Carregador do manual** - Expor o carregamento do manual a partir do arquivo e a interpretação a partir do texto das páginas, devolvendo o manual com os 25 trechos e as tabelas conferidas, conforme as interfaces da §5 da spec.

### Stage 3: Índice e recuperação

**7. Índice vetorial em memória** - Construir o índice dos 25 trechos com os embeddings recebidos por parâmetro e o vector store em memória carregado só quando usado, sem nenhuma gravação em disco, e classificar as falhas do provedor em erros tipados sem texto de terceiro (§3 e §5 da spec).

**8. Busca** - Implementar a busca com até 4 trechos, limiar mínimo, ordenação determinística e lista vazia quando nada passa do limiar ou a consulta está vazia, conforme a §5 da spec.

**9. Calibração do limiar padrão** - Medir, com o Gemini real e o conjunto de consultas da §3 da spec, a separação entre consultas de política e consultas alheias, fixar o padrão pelo ponto médio e registrá-lo na configuração, no `.env.example` e no README com as medidas. Sem separação, parar e reportar ao dono.

### Stage 4: Partida e documentação

**10. Verificações de partida** - Implementar o contêiner de resultado e as duas verificações (manual e índice), com orçamentos próprios, prazo duro e novas tentativas na construção do índice, tradução dos erros para as mensagens da §5 e registro explícito no registro do F01, sem efeito colateral no import do pacote.

**11. Comando `check`** - Registrar as verificações do F03 no comando `check`, depois das do F01, e acompanhar o que o F01 fixou para a saída e o tempo do comando, conforme a §3 (impacto no F01) e a §4 da spec.

**12. Documentação** - Atualizar o README com o leitor de PDF, o índice em RAM e a recomendação de banco vetorial com FAISS para volumes maiores, o limiar e a variável nova; registrar a etapa no DEVLOG e no CHECKLIST; conferir a lista de documentos da §7 da spec e deixar as propostas ao dono sobre o contrato do F01, o `CLAUDE.md` e as regras.
