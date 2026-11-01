<!--gerar-se:lang=python-->
---
name: convencoes-python
description: Nomes, tipos, erros, logs, datas, dinheiro e dependências no código Python do projeto.
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

## Convenções de código Python

- **Idioma:** documentação, docstrings, mensagens ao usuário e textos de erro em {{V:idioma}}. Identificadores seguem a convenção já usada no código; em código novo, `snake_case`, constantes em `MAIÚSCULAS`, termos de biblioteca com o nome dela.
- **Tipos:** anotação de tipo em toda função pública, com checagem estática (mypy ou pyright) se o projeto a tiver. `X | None` no lugar de `Optional[X]` quando a versão do Python permitir. `Any` só em fronteira com biblioteca sem tipos, com comentário dizendo por quê.
- **Imports:** absolutos a partir do pacote; ordem decidida pela ferramenta de formatação do projeto.
- **Dinheiro e datas:** `Decimal` de ponta a ponta, nunca `float`; datas sempre com fuso, UTC no armazenamento. `datetime.now()` sem fuso é erro.
- **Constantes:** variável de ambiente vira campo de uma única classe de configuração; número de domínio vira constante nomeada no topo do módulo.
- **Erros:** exceção específica, sempre `raise X(...) from e`. Nunca `except Exception: pass`; `except Exception` só no limite de um turno ou consumidor, com log e stack. A mensagem de erro nunca interpola corpo de resposta de terceiro nem dado sensível.
- **Logs:** estruturados, sem `print` em código de produção. Log de falha leva o tipo do erro e a stack.
- **E/S:** em código `async`, E/S é `async`; biblioteca síncrona vai para `asyncio.to_thread`. Nada de `time.sleep` em código `async`.
- **Comentários explicam o porquê,** não o quê. Referência a documento é `arquivo.md §Seção`, nunca número de linha.

## Dependências

- Declarar no arquivo de dependências do projeto (`pyproject.toml` ou equivalente) e versionar o arquivo de lock; instalar sempre a partir dele. Pin ou piso novo se valida num ambiente limpo, não só no ambiente local.
- Dependência de runtime nova que muda a stack é decisão de arquitetura: registre-a. Biblioteca utilitária pequena só pede justificativa na entrega.
- Biblioteca de terceiros: antes de adivinhar a API, ler a documentação da versão fixada.
