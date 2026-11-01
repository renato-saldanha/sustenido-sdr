# Sustenido SDR - Atendente para loja de instrumentos musicais

## Como rodar

_A preencher: configuração de ambiente, provedor do modelo, comandos._

## Decisões técnicas

- **Abordagem do agente:** LangChain com um roteador de intenção antes do RAG: o LLM classifica a mensagem (dados, políticas, pedido ou fora de escopo) e só então busca o contexto. A decisão de qual fonte consultar fica com o modelo, o que é mais consistente do que regras fixas. O RAG usa os CSVs tratados e o PDF de políticas, exposto por FastAPI. Os arquivos são poucos e pequenos, então um RAG simples basta. Se a massa de dados fosse maior, o recomendado seria criar um banco vetorizado com os dados.
- **Consulta de dados:** Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos.
- **Armazenamento vetorial:** em memória (RAM), porque são poucos documentos. Os embeddings são do próprio Gemini, chamados pelo LangChain (`GoogleGenerativeAIEmbeddings`), com a mesma chave do modelo de chat e sem modelo local para baixar. O índice usa o `InMemoryVectorStore` do LangChain. Com um volume maior de dados, o FAISS seria o indicado, por trabalhar melhor com altos volumes.
- **Modelo e provedor:** Gemini, via API do Google.
- **Interface:** CLI, que conversa com o agente servido pelo FastAPI.
- **Persistência do histórico:** histórico por ID de sessão, usando o LangChain, com armazenamento em disco, para a assistente responder com contexto quando o cliente perguntar sobre algo que já passou.
- **Tratamento dos dados:** pandas para carregar, limpar e consultar os CSVs de `data/`.
- **Persona e estratégia de prompt:** a atendente se chama Morgana. O prompt combina um roteiro de raciocínio (skeleton of thoughts) com few-shots, para fixar o tom "informal mas profissional" da loja e o jeito de tratar perguntas fora de escopo.
- **Identificação do pedido:** o cliente informa o número do pedido, o que é mais básico por ser um piloto.

Detalhes e alternativas em [DEVLOG.md](DEVLOG.md).

## Suposições

- Codebase e convenções em inglês, documentação e PR's em pt-BR
- O WhatsApp da loja, onde as perguntas chegam, é o `(67) 3321-4500` (seção 7 do manual). O `(67) 3341-4444`, que o manual rotula como "Telefone / WhatsApp" na seção 1.2, é usado para ligações.
- A consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade, por ser um piloto.

## Limitações conhecidas e próximos passos

- **Próximo passo, interface:** o piloto usa CLI, mas o canal real da loja é o WhatsApp. Como o FastAPI já expõe o agente, dá para acrescentar uma página de chat simples ou um webhook do WhatsApp.
- _Demais itens: a preencher._

## Uso de assistentes de código

**Ferramenta:** Claude Code (extensão do VS Code), com skills no projeto.

**Workflow:**

1. **Documentos iniciais.** Inicializei o `README.md` e o `DEVLOG.md` com a skill `init-docs`, para que o projeto siga uma padronização.
2. **Checklist de entregáveis.** Gerei o `CHECKLIST.md` com a mesma skill, com os entregáveis do desafio em ordem de execução e o critério e a origem de cada um.
3. **CLAUDE.md e revisão dos documentos.** Gerei o `CLAUDE.md` com o `/init`, a partir da descrição do projeto, e revisei a consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md antes de criar o repositório.

**Onde a IA errou ou precisei corrigir:** _(a preencher)_

**O que eu decidi sozinho vs. o que deleguei:**

- **Decidi eu:** a stack (Gemini como modelo e provedor, FastAPI, LangChain com RAG básico, CLI como interface e persistência do histórico); a justificativa de que, com mais dados, o recomendado seria um banco vetorizado; que as skills do workflow já estavam prontas e não entram como decisão do projeto; o que fica de fora do repositório (o PDF do enunciado) e o que entra (`.claude/settings.json`); mover o PDF de políticas de volta para `data/`.
- **Deleguei ao Claude Code:** a leitura do enunciado e a extração dos entregáveis; a análise dos CSVs e do manual de políticas (valores de status, campos que exigem tratamento, inconsistências como os dois telefones da loja); a escrita do `CLAUDE.md`; a revisão de consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md; a criação do `.gitignore`, do `.env.example` e do `.gitattributes`; o `git init` e o primeiro commit.
- **Corrigi o que a IA havia registrado:** o `CHECKLIST.md` dizia que o `CLAUDE.md` sairia do PRD, informação que eu não tinha dado, e o DEVLOG e o README descreviam alterações nas skills, que já estavam prontas. Pedi para corrigir os dois.

O registro passo a passo está em [DEVLOG.md](DEVLOG.md), e o histórico de commits reflete as mesmas etapas.

## Exemplos de interação

_A preencher: 3 a 5 conversas em `examples/`, ao menos uma não trivial (consulta a dados ou aplicação de política)._