# DEVLOG

Registro curto das decisões e passos do projeto, incluindo o uso de assistentes de código.
Uma entrada por etapa relevante. O resumo curado está na seção "Uso de assistentes de código" do [README](README.md).

Formato de cada entrada:

- **O que fiz:** ação concreta (e qual ferramenta/skill, se houve)
- **Por quê:** a decisão ou o problema que motivou
- **Resultado / ajuste:** o que saiu da IA, o que eu corrigi ou descartei
- **Commit:** hash ou mensagem

---

## 31-10-2026

### 1.1 Leitura e organização do desafio
- **O que fiz:** li `docs/desafio_tecnico_ai_eng_artefact.pdf` e pedi ao Claude Code para extrair os requisitos e entregáveis.
- **Por quê:** entender e alinhar o escopo antes de escrever qualquer código.
- **Resultado / ajuste:** checklist de entregáveis: repositório público com histórico real de commits, README (setup, justificativas, limitações, uso de IA) e de 3 a 5 conversas de exemplo, sendo ao menos uma não trivial.
- **Commit:** `d6870e2` (mesmo commit da 1.2)

### 1.2 Inicialização do repositório
- **O que fiz:** criei o `README.md` e o `DEVLOG.md` na raiz com a skill `init-docs`, que já fazia parte do meu workflow.
- **Por quê:** documentar o workflow desde o início, já que o desafio pede o uso de assistentes de código e um histórico com progresso real, e manter a documentação padronizada.
- **Resultado / ajuste:** `README.md` e `DEVLOG.md` na raiz com seções fixas (decisões, suposições, limitações, uso de assistentes).
- **Commit:** `d6870e2`

### 1.3 Checklist de entregáveis
- **O que fiz:** gerei o `CHECKLIST.md` com a skill `init-docs`, a partir dos materiais do projeto (os entregáveis do PDF do desafio).
- **Por quê:** ter os entregáveis numa lista única e ordenada, para acompanhar o progresso e não deixar nenhum requisito do desafio de fora.
- **Resultado / ajuste:** `CHECKLIST.md` na raiz com 8 entregáveis em ordem de execução (critério e origem de cada um) e a seção "Antes da entrega".
- **Commit:** `d6870e2`

### 1.4 CLAUDE.md e revisão de consistência dos documentos
- **O que fiz:** rodei o `/init` com a descrição do projeto (stack, persona, escopo e persistência) para gerar o `CLAUDE.md`, e pedi uma revisão de consistência entre `README.md`, `DEVLOG.md`, `CHECKLIST.md` e `CLAUDE.md` antes de criar o repositório.
- **Por quê:** o repositório ainda não tinha código, então o `CLAUDE.md` registra as decisões de stack e os pontos dos dados que exigem tratamento. A revisão evita que os documentos entrem no primeiro commit contradizendo uns aos outros.
- **Resultado / ajuste:** corrigi a contagem de entregáveis (8), tirei do `CHECKLIST.md` a afirmação de que o `CLAUDE.md` sairia do PRD, removi referências a projetos externos, e preenchi as decisões técnicas no DEVLOG e no README. O PDF de políticas volta para `data/`.
- **Commit:** `d6870e2`, `6b8dff6` e `244c68c` (PR #1)

---

## Decisões técnicas

| Decisão | Escolha | Alternativas consideradas | Justificativa |
|---|---|---|---|
| Abordagem do agente | LangChain com roteador de intenção antes do RAG: o LLM classifica a mensagem (dados, políticas, pedido ou fora de escopo) e só então busca o contexto. Exposto por FastAPI | function calling, ReAct, agente de SQL, híbrido | A decisão de qual fonte consultar fica com o modelo, o que é mais consistente do que regras fixas. Poucos arquivos e pequenos (65 produtos, 20 pedidos, 1 PDF de 8 páginas), então um RAG simples basta. Com uma massa de dados maior, o recomendado seria um banco vetorizado com os dados. |
| Fontes do RAG | Os CSVs tratados e o PDF de políticas | só o PDF de políticas | O agente precisa dos dois lados: dados (preço, estoque, pedido) e políticas (troca, horários, pagamento). Os CSVs são tabelas relacionadas (produtos, categorias, pedidos, itens, clientes, promoções), então precisam de tratamento e de junção antes de virar contexto. Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos. |
| Armazenamento vetorial | Em memória (RAM) | FAISS, Chroma | Poucos documentos, então o índice em RAM basta. Com um volume maior de dados, o FAISS seria o indicado, por trabalhar melhor com altos volumes. Os embeddings são do próprio Gemini, chamados pelo LangChain (`GoogleGenerativeAIEmbeddings`), com a mesma chave do modelo de chat e sem modelo local para baixar. O índice usa o `InMemoryVectorStore` do LangChain. |
| Modelo e provedor | Gemini (API do Google) | outros modelos pagos, grátis ou locais | Modelo e provedor escolhidos pelo dono do projeto. |
| Interface | CLI | notebook, API, UI simples | O foco do desafio é o agente funcionando. O CLI conversa com o agente servido pelo FastAPI. |
| Persistência do histórico | Histórico por ID de sessão, usando o LangChain, com armazenamento em disco | sem persistência, só memória do processo | Melhora a experiência: o cliente pode se referir a algo que já passou, e o histórico sobrevive a reinícios. |
| Persona e prompt | Atendente Morgana, com prompt que combina roteiro de raciocínio (skeleton of thoughts) e few-shots | só instruções, sem exemplos | Os exemplos fixam o tom "informal mas profissional" da política 7.1 e o jeito de tratar perguntas fora de escopo. |
| Identificação do pedido | O cliente informa o número do pedido | telefone, e-mail ou login | É um piloto, então a identificação fica mais básica. |
| Tratamento dos dados | pandas para carregar, limpar e consultar os CSVs | módulo `csv` da biblioteca padrão, SQLite | Dados tabulares pequenos (65 produtos, 20 pedidos, 50 clientes), com campos que pedem tratamento, como o JSON em `specs` e os valores de `status`. O que exatamente será tratado fica registrado quando a etapa for implementada. |

## Suposições assumidas

- O WhatsApp da loja, onde as perguntas chegam, é o `(67) 3321-4500` (seção 7 do manual). O `(67) 3341-4444`, que o manual rotula como "Telefone / WhatsApp" na seção 1.2, é usado para ligações.
- A consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade, por ser um piloto.
- A atendente se chama Morgana.

## Onde a IA errou ou eu discordei

