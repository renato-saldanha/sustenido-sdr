<!--gerar-se:has_tests-->
---
name: testes
description: Como escrever testes — estilo, dublês, TDD, dados sintéticos e o que nunca se edita para passar.
paths:
<<PATHS_DE_TESTE: uma linha por glob no formato '  - "tests/**"', conforme a estrutura do projeto>>
---

## Testes

- **Comando:** `{{V:test_cmd}}`. Os testes espelham a estrutura do código; um assert por conceito; o nome do teste diz o comportamento em {{V:idioma}}.
- **TDD** (Regra {{R:tdd}}): o teste vermelho vem antes e falha pelo motivo certo. O teste que reproduz o bug vem antes da correção.
- **Dublê só na fronteira** (cliente externo, relógio, arquivo, rede), nunca no módulo sob teste. Prefira dublê escrito à mão a mock; mock só para registrar chamada que é o comportamento.
<!--if:has_llm-->
- **Modelo de IA:** para provar o que **chega** ao modelo, use um dublê que registra a requisição, não um mock do ponto de chamada. Caminho que **não** deve chamar o modelo usa dublê que falha se for invocado. Medição de comportamento do modelo segue a Regra {{R:medicao-ia}}.
<!--endif-->
- **Oráculo independente:** o resultado esperado é calculado sem o código sob teste, a partir do dado bruto. Nunca derive o esperado do que está sendo testado.
- **Guarda que falha aberto** (`except Erro: log; continua`) testada só com mock pode estar quebrada e invisível. Exija prova de que o caminho feliz roda contra o serviço real ou um duplo fiel.
- **Snapshots, arquivos de referência e gabaritos não se editam para passar.**
- **Teste de integração** com git, arquivos ou rede usa diretório temporário e nunca toca o repositório real. Sem `sleep`; o relógio entra por parâmetro. Rede real só em teste marcado e fora da verificação padrão.
- **Teste que depende de ferramenta ausente** se adapta ou pula **com motivo explícito**; nunca falha por acidente nem passa em silêncio.
- Dado de teste é sintético (Regra {{R:dados-sinteticos}}).
<<TESTES_DO_DOMINIO: zero ou mais linhas "- **Título:** exigência de teste que vem dos critérios de aceite do PRD (seção 9), com (fonte: PRD §9). Apague esta linha se o PRD não pedir nada específico>>
