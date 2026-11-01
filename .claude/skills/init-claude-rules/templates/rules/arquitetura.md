<!--gerar-se:has_arch-->
---
name: arquitetura
description: Camadas, direção das dependências e papel de cada módulo do projeto.
paths:
<<PATHS_DA_ARQUITETURA: uma linha por glob no formato '  - "src/**"', cobrindo o código que obedece a essas camadas>>
---

## Camadas e dependências

<<CAMADAS: tabela "| Camada | O que contém | Não pode |" com as camadas ou módulos que o PRD define, e a direção permitida das dependências. (fonte: PRD §seção)>>

## Regras de construção

- Dependências sempre apontam num único sentido; import circular é erro.
- Colaboradores chegam por construtor ou parâmetro; proibido instanciar dependência concreta dentro de regra de negócio.
- Configuração vem de um único ponto; variável nova entra no mesmo lugar em que as outras são documentadas.
<<REGRAS_DE_ARQUITETURA_DO_DOMINIO: zero ou mais linhas "- ..." específicas do PRD, com (fonte: PRD §seção). Apague esta linha se não houver>>
