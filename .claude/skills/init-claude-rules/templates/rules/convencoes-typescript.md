<!--gerar-se:lang=typescript-->
---
name: convencoes-typescript
description: Nomes, tipos, erros, logs, datas, dinheiro e dependências no código TypeScript do projeto.
paths:
  - "**/*.ts"
  - "**/*.tsx"
  - "**/package.json"
---

## Convenções de código TypeScript

- **Idioma:** documentação, comentários, mensagens ao usuário e textos de erro em {{V:idioma}}. Identificadores seguem a convenção já usada no código; em código novo, `camelCase` para valores, `PascalCase` para tipos e componentes, constantes em `MAIÚSCULAS`.
- **Tipos:** `strict` ligado no `tsconfig`. `any` proibido sem comentário dizendo por quê; prefira `unknown` e estreite. Toda função exportada tem tipo de retorno. Dado que vem de fora (rede, arquivo, entrada do usuário) é validado na borda por um esquema, não por asserção de tipo.
- **Dinheiro e datas:** dinheiro em inteiro de centavos ou biblioteca decimal, nunca `number` de ponto flutuante com arredondamento solto; datas em ISO 8601 com fuso, UTC no armazenamento.
- **Constantes:** variável de ambiente é lida e validada em um único módulo de configuração; número de domínio vira constante nomeada.
- **Erros:** lance `Error` específico com `cause`; nunca `catch {}` vazio. A mensagem de erro nunca interpola corpo de resposta de terceiro nem dado sensível.
- **Logs:** estruturados, sem `console.log` em código de produção.
- **Assíncrono:** toda `Promise` é aguardada ou tratada; nada de promessa solta. Sem `await` em laço quando as chamadas são independentes.
- **Comentários explicam o porquê,** não o quê. Referência a documento é `arquivo.md §Seção`, nunca número de linha.

## Dependências

- Declarar em `package.json` e versionar o arquivo de lock; instalar sempre a partir dele (`npm ci` ou equivalente). Versão nova se valida num ambiente limpo.
- Dependência de runtime nova que muda a stack é decisão de arquitetura: registre-a.
- Biblioteca de terceiros: antes de adivinhar a API, ler a documentação da versão fixada.
