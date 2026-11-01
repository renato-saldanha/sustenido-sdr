# Sustenido SDR - Atendente para loja de instrumentos musicais

## Como rodar

_A preencher: configuração de ambiente, provedor do modelo, comandos._

## Decisões técnicas

- **Abordagem do agente:** LangChain com um RAG básico sobre os CSVs e o PDF de políticas, exposto por FastAPI. Os arquivos são poucos e pequenos, então um RAG simples basta. Se a massa de dados fosse maior, o recomendado seria criar um banco vetorizado com os dados.
- **Modelo e provedor:** Gemini, via API do Google.
- **Interface:** CLI, que conversa com o agente servido pelo FastAPI.
- **Persistência do histórico:** o histórico da conversa é persistido, para a assistente responder com contexto quando o cliente perguntar sobre algo que já passou.
- **Estratégia de prompt e tratamento dos dados:** _a preencher._

Detalhes e alternativas em [DEVLOG.md](DEVLOG.md).

## Suposições

- Codebase e convenções em inglês, documentação e PR's em pt-BR

## Limitações conhecidas e próximos passos

_A preencher._

## Uso de assistentes de código

**Ferramenta:** Claude Code (extensão do VS Code), com skills no projeto.

**Workflow:**

1. **Documentos iniciais.** Inicializei o `README.md` e o `DEVLOG.md` com a skill `init-docs`, para que o projeto siga uma padronização.
2. **Checklist de entregáveis.** Gerei o `CHECKLIST.md` com a mesma skill, com os entregáveis do desafio em ordem de execução e o critério e a origem de cada um.
3. **CLAUDE.md e revisão dos documentos.** Gerei o `CLAUDE.md` com o `/init`, a partir da descrição do projeto, e revisei a consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md antes de criar o repositório.

**Onde a IA errou ou precisei corrigir:** _(a preencher)_

**O que eu decidi sozinho vs. o que deleguei:** _(a preencher)_

O registro passo a passo está em [DEVLOG.md](DEVLOG.md), e o histórico de commits reflete as mesmas etapas.

## Exemplos de interação

_A preencher: 3 a 5 conversas em `examples/`, ao menos uma não trivial (consulta a dados ou aplicação de política)._