# Implementation Plan: F01. Base do Projeto e Configuração

**Prerequisites:**
- Python 3.11 ou superior e `uv` instalados; GNU make para o alvo `check` (sem make, os comandos `uv run` equivalentes do README)
- Git, para conferir o `.gitignore`
- Os 6 CSVs e `políticas_da_loja.pdf` em `data/` (já versionados)
- `.env` com `GOOGLE_API_KEY` só para as verificações com o Gemini real; o restante roda com `LLM_MODE=fake`, sem chave e sem rede

### Stage 1: Esqueleto do projeto

**1. Projeto Python e ferramentas** - Criar o `pyproject.toml` para Python 3.11+ com as dependências de execução e o grupo de desenvolvimento, o executável `sustenido-sdr`, a configuração do pytest (marcadores e padrão sem `live`) e do ruff, e gerar e versionar o `uv.lock`. Seguir a §3 e a §4 da spec, inclusive a tabela de convenções fixadas.

**2. Estrutura de pastas e alvo de verificação** - Criar o pacote `src/sustenido_sdr/`, a pasta de testes, as pastas de casos do F15 em `eval/cases/` e o `Makefile` com `install`, `check`, `test` e `format`, de modo que `make check` rode lint, formato e a camada sem LLM.

**3. Arquivos de ambiente e git** - Completar o `.env.example` com todas as variáveis da §6 da spec (a chave sem valor, as demais comentadas com o padrão) e acrescentar `eval/reports/` ao `.gitignore`, mantendo o que já existe.

### Stage 2: Núcleo de configuração

**4. Configuração central** - Implementar a classe única de configuração lida do `.env` e do ambiente, com a chave oculta, as validações de `LLM_MODE`, `REFERENCE_DATE` e limites, os caminhos dos arquivos de dados e a tradução dos erros para as mensagens da §5 da spec.

**5. Relógio da aplicação** - Implementar o relógio único em America/Campo_Grande, congelado na data de referência quando definida, e o relógio fixo que avança sob comando para uso em testes.

**6. Contrato de fatos** - Implementar o tipo de fato, os tipos aceitos, as formas canônicas sem dependência de `locale` e a lista de valores permitidos, conforme a §6 da spec.

**7. Logger com máscara** - Implementar a configuração de log com o formato da §6, o ID da requisição por contexto e a máscara de telefone, e-mail e segredos registrados em toda saída de log.

### Stage 3: Provedores e partida

**8. Provedores injetáveis** - Implementar a construção do chat e dos embeddings do Gemini a partir da configuração, sem chamada de rede na construção, os dublês determinísticos do modo `fake` e a validação leve da chave.

**9. Verificações de partida** - Implementar o registro extensível de verificações e as verificações do F01 na ordem da §5 da spec, com o limite de 5 s de relógio (orçamento interno de 3,4 s) e a falha fechada. Revisto em 10-11-2026 (etapa 1.54 do DEVLOG): limite de 10 s, orçamento interno de 8,4 s e a chave com 8 s.

**10. Comando `sustenido-sdr check`** - Implementar o executável com subcomandos, o subcomando `check` com uma linha por verificação, saída em UTF-8 em qualquer terminal e códigos de saída da §5 da spec.

### Stage 4: Documentação

**11. Como rodar** - Atualizar a seção "Como rodar" do `README.md` com instalação pelo `uv`, criação do `.env`, `make check`, `uv run sustenido-sdr check` e os comandos sem make, e registrar a etapa no `DEVLOG.md`.
