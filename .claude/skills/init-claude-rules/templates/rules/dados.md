<!--gerar-se:has_db-->
---
name: dados
description: Dados e persistência — banco, arquivos de dados, migrações, tratamento e qualidade.
paths:
<<PATHS_DE_DADOS: uma linha por glob no formato '  - "data/**"', cobrindo dados, migrações e consultas>>
---

## Dados e persistência

- **Dado de entrada é tratado antes de ser usado:** tipos, nulos, duplicatas e valores fora do domínio são decididos de forma explícita e documentados; nunca "corrigidos" em silêncio.
- **Dado bruto não se edita.** O tratamento gera uma saída nova e reproduzível por script versionado.
- **Valor vindo do usuário nunca é interpolado em consulta** (SQL ou equivalente); sempre parâmetro. Identificador dinâmico só de lista fechada.
- **Migração aplicada nunca é editada;** mudança é migração nova.
- **Zero, ausência de dado e erro são três coisas distintas,** com três mensagens.
- **A data de referência do dado é sempre rastreável** (de quando é a informação que o usuário recebe).
<<DADOS_DO_DOMINIO: zero ou mais linhas "- **Título.** ..." específicas do PRD (campos, chaves, regras de negócio sobre os dados), com (fonte: PRD §seção). Apague esta linha se não houver>>
