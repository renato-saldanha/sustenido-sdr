# Sustenido SDR - Atendente para loja de instrumentos musicais

## Como rodar

**Pré-requisitos:** Python 3.11 ou superior, o [uv](https://docs.astral.sh/uv/) e, para o `make check`, o GNU make (sem make, use os comandos `uv run` do passo 4).

1. **Instalar as dependências** nas versões exatas do `uv.lock`:

   ```bash
   uv sync          # ou: make install
   ```

2. **Criar o `.env`** a partir do modelo e preencher a chave do Gemini (Google AI Studio):

   ```bash
   cp .env.example .env     # PowerShell: Copy-Item .env.example .env
   ```

   Só a `GOOGLE_API_KEY` é obrigatória, e só no modo `gemini`. As outras variáveis aparecem comentadas no `.env.example` com o valor padrão. As variáveis de ambiente têm precedência sobre o `.env`. Para rodar sem chave e sem rede, use `LLM_MODE=fake`: o chat e os embeddings viram dublês determinísticos. `REFERENCE_DATE` (`AAAA-MM-DD`, que vira 10:00, ou `AAAA-MM-DDTHH:MM`) congela o relógio da aplicação no fuso America/Campo_Grande, para testes e exemplos. O `.env` precisa estar em UTF-8: no PowerShell 5, `echo ... > .env` grava em UTF-16, e o `check` responde `Arquivo .env ilegível. Salve-o em UTF-8.` (salve pelo editor ou use `Set-Content -Encoding utf8`).

3. **Conferir a partida**, que valida a configuração, a chave e os arquivos de `data/` e imprime uma linha por verificação:

   ```bash
   uv run sustenido-sdr check      # também: uv run python -m sustenido_sdr check
   ```

   ```text
   Modo dos provedores: gemini
   Chave do Gemini: definida
   Dados: 6 arquivos CSV e o PDF de políticas encontrados
   Chave do Gemini: aceita
   Relógio: 01/11/2026 14:32 (relógio do sistema, America/Campo_Grande)
   Inicialização concluída.
   ```

   Qualquer problema encerra com código 1 e uma mensagem em português, como `Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example).` ou `Arquivo de dados não encontrado ou ilegível: <arquivo>. Confira se o arquivo está na pasta de dados.`. A chave nunca aparece na saída nem no log. No modo `gemini`, a verificação da chave faz uma chamada leve ao Gemini e precisa de rede.

4. **Verificação do projeto**: lint, formato e a camada de testes sem LLM, que roda sem chave e sem rede:

   ```bash
   make check
   ```

   Sem make, os comandos equivalentes:

   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run pytest
   ```

   Os testes com o Gemini real têm o marcador `live` e ficam fora do padrão. Para rodá-los (exigem `GOOGLE_API_KEY` e rede): `uv run pytest -m live`. Para formatar o código: `make format`.

A API (`sustenido-sdr serve`) e a conversa pela CLI (`sustenido-sdr chat`) chegam com as funcionalidades F12 e F13; por enquanto, o executável traz só o `check`.

## Decisões técnicas

- **Abordagem do agente:** LangChain com um roteador de intenção antes do RAG: o LLM classifica a mensagem (dados, políticas, pedido ou fora de escopo) e só então busca o contexto. A decisão de qual fonte consultar fica com o modelo, o que é mais consistente do que regras fixas. O RAG usa os CSVs tratados e o PDF de políticas, exposto por FastAPI. Os arquivos são poucos e pequenos, então um RAG simples basta. Se a massa de dados fosse maior, o recomendado seria criar um banco vetorizado com os dados.
- **Consulta de dados:** Depois que o roteador escolhe "dados", preço, estoque e status de pedido vêm de consulta exata com pandas, porque a busca por similaridade pode confundir modelos parecidos. Os vetores atendem às políticas e às perguntas abertas sobre produtos.
- **Armazenamento vetorial:** em memória (RAM), porque são poucos documentos. Os embeddings são do próprio Gemini, chamados pelo LangChain (`GoogleGenerativeAIEmbeddings`), com a mesma chave do modelo de chat e sem modelo local para baixar. O índice usa o `InMemoryVectorStore` do LangChain. Com um volume maior de dados, o FAISS seria o indicado, por trabalhar melhor com altos volumes.
- **Modelo e provedor:** Gemini, via API do Google.
- **Interface:** CLI, que conversa com o agente servido pelo FastAPI.
- **Persistência do histórico:** histórico por ID de sessão, usando o LangChain, com armazenamento em disco, para a assistente responder com contexto quando o cliente perguntar sobre algo que já passou.
- **Tratamento dos dados:** pandas para carregar, limpar e consultar os CSVs de `data/`.
- **Persona e estratégia de prompt:** a atendente se chama Morgana. O prompt combina um roteiro de raciocínio (skeleton of thoughts) com few-shots, para fixar o tom "informal mas profissional" da loja e o jeito de tratar perguntas fora de escopo.
- **Identificação do pedido:** o cliente informa o número do pedido, o que é mais básico por ser um piloto. Como os números são sequenciais (1 a 20) e fáceis de adivinhar, a consulta tem dois níveis: só o número libera o status e a previsão de entrega, e o número mais o telefone cadastrado libera os detalhes (itens, total, pagamento, rastreio e motivo do cancelamento). Os dados não têm CPF, então o telefone, que existe nos dados e não cria um dado pessoal novo no chat, é o segundo fator.
- **Anti-alucinação:** a resposta é redigida só com os fatos consultados e depois passa por um validador determinístico, que confere todo valor em reais, percentual, prazo, parcela, data, horário e contato contra esses fatos. Se algo não bater, a resposta é refeita uma vez e, persistindo, vira um texto seguro montado a partir dos fatos. Um filtro de privacidade barra dados pessoais de clientes.
- **Encaminhamento para a equipe:** reclamações e casos fora do alcance do agente viram um registro local simulado, fora do git, com retorno informado em até 24 horas úteis. É um piloto, e uma fila real seria a evolução para um MVP.
- **Encaminhamento: arquivo, trava e escrita atômica (F10):** o registro é uma linha JSON em `handoffs.jsonl`, dentro do diretório do histórico (`HISTORY_DIR`, fora do git). Cada gravação segura uma trava de arquivo (`filelock`, espera máxima de 5 s), lê e valida as linhas, grava o conteúdo completo em um arquivo temporário (com `fsync`) e troca com `os.replace`. Assim, ninguém lê uma linha cortada, e uma falha deixa o arquivo anterior intacto. A `filelock` é uma dependência pequena, em Python puro e multiplataforma, que evita manter uma trava por sistema operacional. Um arquivo com linha inválida é renomeado para `handoffs.jsonl.broken-<AAAAMMDDTHHMMSS>`, e o registro corrente vai para um arquivo novo. O protocolo (`ENC-AAAAMMDD-NNNN`, sequencial no dia, com a data de Campo Grande) só é devolvido depois que a linha está no disco: se a gravação falhar, a Morgana recebe o WhatsApp da loja e nenhum protocolo, e não afirma que registrou.
- **Encaminhamento: confirmação, duplicidade e higienização (F10):** reclamação é gravada sem pedir confirmação; os demais motivos só são gravados depois do aceite do cliente, informado pelo chamador (o F10 não guarda estado entre turnos). A mesma sessão, o mesmo motivo e o mesmo pedido em até 10 minutos reaproveitam o protocolo, e um contato que faltava é anexado ao registro existente. Antes de gravar, o resumo perde senha (a palavra-chave `senha`, `password`, `pin`, `cvv`, `cvc` ou `código de segurança` apaga o que vem depois até o fim da frase), cartão (13 a 19 dígitos) e CPF (11 dígitos), ambos com qualquer separador (`[removido]`), tem telefone e e-mail mascarados e é limitado a 300 caracteres, nesta ordem, para o corte nunca deixar um pedaço de número.
- **Avaliação:** testes sem LLM para dados e regras, casos "golden" e casos adversariais com o Gemini real, desenvolvidos com TDD (o teste nasce falhando e só depois vem a implementação).

Detalhes e alternativas em [DEVLOG.md](DEVLOG.md).

## Suposições

- Codebase e convenções em inglês, documentação e PR's em pt-BR
- O WhatsApp da loja, onde as perguntas chegam, é o `(67) 3321-4500` (seção 7 do manual). O `(67) 3341-4444`, que o manual rotula como "Telefone / WhatsApp" na seção 1.2, é usado para ligações.
- A consulta de pedido é feita só pelo número do pedido, sem outra verificação de identidade, por ser um piloto. Para ver os detalhes, o cliente confirma o telefone do cadastro (3 erros na sessão bloqueiam a verificação, e ela expira em 30 minutos). Depois de verificado, a Morgana pode usar o primeiro nome do cliente, e nunca expõe sobrenome, e-mail ou cidade.
- Parcelamento: vale a regra escalonada da seção 3.1 do manual (parcela mínima de R$ 50 até 3x, R$ 80 de 4x a 6x e R$ 100 de 7x a 12x). A tabela da seção 3 diz "parcela mínima de R$ 100" para tudo, e foi tratada como resumo.
- E-mail da loja: `contato@emporiodamusica.com.br`, a versão da capa do manual (a seção 1.2 traz o mesmo endereço com acento).
- Devolução: o arrependimento conta 7 dias do recebimento, mas os dados só têm a previsão de entrega. A Morgana estima o prazo pela `estimated_delivery`, avisa que é uma estimativa e encaminha à equipe para confirmar. A data atual vem do relógio (fuso America/Campo_Grande), e uma variável de ambiente permite fixá-la em testes e exemplos.
- Promoção: se um produto tiver mais de uma promoção ativa, vale a de maior percentual, sem acumular. A quantidade em estoque nunca é informada, só se o produto está disponível.
- Alternativas para produto esgotado, descontinuado ou em breve: até 3 produtos da mesma categoria, disponíveis, com preço dentro de ±30%. Sem nenhum nessa faixa, a Morgana oferece o de preço mais próximo e encaminha para a equipe.
- Acessórios além dos citados no manual (afinadores, correias, capotrastes, baquetas, suportes) recebem o mesmo redirecionamento. Não há lojas parceiras cadastradas, então a Morgana não indica nenhuma.
- Encaminhamento para a equipe: o prazo de "até 24 horas úteis", que o manual define para reclamações, é usado também para os demais motivos.
- Contato de retorno do encaminhamento (telefone ou e-mail): é opcional e gravado inteiro só no campo `contact` de `handoffs.jsonl`, porque um telefone mascarado não serve para a equipe retornar (decisão do dono, exceção explícita à Regra 10). Nunca vai para o resumo, o histórico, o estado, os logs nem o modelo. O que não for telefone brasileiro nem e-mail válido (inclusive CPF ou cartão digitado como contato) é descartado, e o registro segue sem contato.
- Encaminhamento: o e-mail digitado no resumo é mascarado (`f***@exemplo.com`), como o telefone, porque o resumo vem da conversa e é o que a equipe lê. O prazo é o mesmo para todos os motivos, e a sequência do dia vai até 9999 protocolos.
- Rate limiting da API (20 mensagens por minuto por sessão e 60 por minuto por IP) é uma suposição de uso, com valores ilustrativos de piloto e configuráveis. Serve para proteger a cota do Gemini e dificultar a tentativa de adivinhar pedidos e telefones. Só entra se for necessário.
- O manual não tem calendário de feriados, então a Morgana não afirma que "hoje é feriado" e apenas lembra que a loja fecha em feriados.

## Limitações conhecidas e próximos passos

- **Próximo passo, interface:** o piloto usa CLI, mas o canal real da loja é o WhatsApp. Como o FastAPI já expõe o agente, dá para acrescentar uma página de chat simples ou um webhook do WhatsApp.
- **Fila de atendimento:** o encaminhamento é um registro local simulado. Em um MVP, seria uma fila real (por exemplo, um endpoint `POST /handoffs` consumido por outro sistema), com retorno ao cliente.
- **Encaminhamento, arquivo local:** a trava de arquivo vale para processos na mesma máquina e o arquivo é reescrito inteiro a cada gravação, o que não pesa no piloto, mas não escala. No Windows, um programa que mantenha o `handoffs.jsonl` aberto (um editor, por exemplo) impede a troca atômica, e o encaminhamento falha com o WhatsApp da loja em vez de registrar. A fila é só um arquivo: ninguém é avisado, não há fechamento de registros nem controle do prazo de 24 horas úteis.
- **Encaminhamento, contato repetido:** se o cliente repete o pedido de encaminhamento dentro dos 10 minutos e passa um segundo contato, o registro existente já tem contato e o novo é descartado em silêncio (o resultado diz que há contato gravado, mas é o primeiro). Só depois da janela um novo pedido gera outro protocolo, com o contato novo.
- **Encaminhamento, higienização do resumo:** é uma rede de segurança por regras, não um classificador. A senha só é apagada quando a frase traz a palavra-chave (`senha`, `password`, `pin`, `cvv`, `cvc`, `código de segurança`); o que vem depois dela, até o fim da frase, é removido, o que pode apagar texto útil da mesma frase (por exemplo, `senha abc123 e o pedido é o 8` vira `senha [removido]`). Uma senha dita sem a palavra-chave, ou em outra frase, passa. CPF e cartão são reconhecidos com até 3 espaços, hífens ou pontos entre os grupos de dígitos; um número de 13 dígitos ou mais com esses separadores, ainda que seja outra coisa (um telefone com `+55`, por exemplo), também é removido. Quem escreve o número com outro separador (`/`, `_`) ou por extenso não é pego.
- **Encaminhamento, pendências do dono** (propostas, ainda não decididas):
  - A máscara de telefone do logger (F01) alcança o protocolo (`ENC-20260220-0001` sai como `ENC-*****-0220-0001` nos logs). A falha é segura, mas atrapalha cruzar o log com o registro. Proposta: a máscara ignorar o padrão `ENC-\d{8}-\d{4}`, com teste. Gatilho: antes de o F05 usar os logs de encaminhamento na operação, ou na revisão da onda 2.
  - A escrita atômica e o `.broken-<carimbo>` existem no F10 e no F11, cada um com implementação própria. Proposta: unificar em um utilitário comum do F01 ou alinhar o formato do carimbo. Gatilho: depois do merge da onda 2.
- **Rate limiting:** o contador fica em memória e não é distribuído. Com mais de uma instância, o indicado seria um armazenamento compartilhado, como o Redis.
- **Verificação do pedido:** o bloqueio após 3 erros vale por sessão, e abrir uma sessão nova o reinicia. Em produção, o limite deveria ser por pedido e por IP, e o segundo fator mais forte.
- **Dados e vetores:** os CSVs são lidos uma vez na partida e o índice vetorial fica em RAM. Com mais dados, o recomendado seria um banco vetorial com os dados indexados e o FAISS no lugar do índice em RAM.
- **Estimativa de devolução:** usa a previsão de entrega, não a data real de recebimento, que os dados não trazem.
- **Telefone como segundo fator:** é um dado de contato, não um segredo forte. O bloqueio vale por sessão e por pedido, e o telefone é mascarado antes de ir ao modelo e ao disco, mas em produção o segundo fator deveria ser mais forte.
- **Histórico em disco:** as conversas ficam sem expiração, e as respostas do nível 2 (primeiro nome, itens, total, rastreio) ficam gravadas. Os fatos consultados são enviados ao Gemini. Um MVP precisaria de retenção, anonimização e o aviso de privacidade correspondente.
- **Feriados:** sem calendário, o horário de reabertura traz a ressalva "se não for feriado".
- _Demais itens: a preencher._

## Uso de assistentes de código

**Ferramenta:** Claude Code (extensão do VS Code), com skills no projeto.

**Workflow:**

1. **Documentos iniciais.** Inicializei o `README.md` e o `DEVLOG.md` com a skill `init-docs`, para que o projeto siga uma padronização.
2. **Checklist de entregáveis.** Gerei o `CHECKLIST.md` com a mesma skill, com os entregáveis do desafio em ordem de execução e o critério e a origem de cada um.
3. **CLAUDE.md e revisão dos documentos.** Gerei o `CLAUDE.md` com o `/init`, a partir da descrição do projeto, e revisei a consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md antes de criar o repositório.
4. **PRD.** Rodei o `/prd-writer`, que leu o repositório inteiro e me entrevistou, uma pergunta por vez. Saíram o `docs/PRD.md` (15 funcionalidades em 7 ondas) e o `docs/prd_progress.json`. Os números do PRD foram conferidos contra os CSVs e o manual, e um agente Opus, independente e só de leitura, revisou o documento.
5. **Modelo por papel.** Fixei Opus nas skills que produzem documentação de planejamento (`prd-writer`, `spec-writer`, `init-claude-rules`, inclusive nos subagentes do batch do `spec-writer`) e mantive Sonnet na implementação, avaliação, correção e conflitos de merge. A razão é que os subagentes só leem o que está escrito no PRD e na spec. As skills são material meu, reaproveitado em outros projetos, e por isso o `.claude/` fica fora do repositório (está no `.gitignore`). O workflow está descrito aqui e no DEVLOG.
6. **Regras e agentes revisores.** Rodei o `/init-claude-rules` sobre o PRD e saíram 11 regras e 8 agentes revisores em `.claude/` (também fora do repositório), com 16 regras de domínio que citam a seção do PRD de origem. Um agente independente conferiu cada regra só contra o trecho citado, e as que diziam mais do que o trecho foram reduzidas. Comandos, pasta de testes e caminhos das regras são provisórios até o F01 criar o código, e a atualização é feita regerando a partir do rascunho, não editando as regras à mão (detalhes na etapa 1.9 do DEVLOG).

**Regras criadas em `.claude/rules/`** (como a pasta fica fora do repositório, segue um resumo de cada uma):

| Regra | Quando carrega | Para que serve |
|---|---|---|
| `core` | sempre | Visão geral do produto, fluxo da mensagem, stack, estrutura de pastas e comandos. |
| `regras-inviolaveis` | sempre | 16 regras de domínio, cada uma com a seção do PRD de origem (resposta só com fatos, validador de valores, disponibilidade, dinheiro em `Decimal`, promoção ativa, sem desconto fora do vigente, total do pedido, pedido em dois níveis, bloqueio por telefone errado, telefone mascarado, filtro de privacidade, só instrumentos, blindagem contra injeção de prompt, chave e logs, ID de sessão, encaminhamento). Traz também as regras de processo: evidência antes de dar como pronto, TDD, entrega por branch e PR, segredos e documentação no mesmo ciclo do código. |
| `zonas-vermelhas` | sempre | As 9 áreas em que um erro vira vazamento ou valor errado (consulta de pedido, dados pessoais, preço e parcelamento, disponibilidade, validador, prompts, chave do Gemini, ID de sessão e registro de encaminhamento) e que exigem revisão humana. |
| `limites-criticos` | sempre | Tabela dos limites numéricos do PRD: mensagem de 1 a 1000 caracteres, 20 mensagens por minuto por sessão, 3 telefones errados, 45 s por mensagem, 12 mensagens de contexto e outros. |
| `testes` | ao mexer em testes | TDD, dublês só na fronteira, três camadas de teste (sem LLM, golden e adversarial), relógio fixo, oráculo vindo dos dados e varredura de privacidade. |
| `dados` | ao mexer em `data/`, `.history/` e código Python | Tratamento dos CSVs, contagens esperadas, `specs`, disponibilidade, regras do pedido e persistência em disco com escrita atômica. |
| `arquitetura` | ao mexer em código Python | Camadas das 15 funcionalidades, o que cada uma não pode fazer e a direção das dependências (a CLI só fala HTTP com a API). |
| `ia-e-prompts` | ao mexer em código Python e em `eval/` | Persona Morgana, prompt de redação, roteador de intenção, orçamento de chamadas ao modelo e medição com o Gemini real. |
| `integracoes` | ao mexer em código Python e em `.env.example` | O Gemini como única integração externa, com timeout, novas tentativas, limite de concorrência e prazo total. |
| `convencoes-python` | ao mexer em `.py` e `pyproject.toml` | Código em inglês, mensagens ao cliente em pt-BR, `Decimal` a partir de texto, datas com fuso, tipos, erros, logs e dependências. |
| `documentacao` | ao mexer em `docs/` | Como escrever e manter a documentação: idioma, referências a outros documentos e proveniência do conteúdo. |

Os 8 agentes em `.claude/agents/` são revisores independentes, que recebem a PR sem a conversa de quem implementou: `revisor-de-pr`, `revisor-de-seguranca`, `revisor-de-documentacao`, `revisor-de-dados`, `revisor-de-prompt`, `revisor-de-api-e-integracoes` e `auditor-de-regras` (todos somente leitura), e o `escritor-de-testes`, o único que escreve, e só em pastas de teste.

**Onde a IA errou ou precisei corrigir:**

- O PRD foi escrito em Sonnet, porque o `prd-writer` não fixava modelo, mesmo com o balanceamento que eu tinha pedido. Percebi, a IA confirmou, e as skills foram corrigidas.
- Eu tinha proposto o CPF como segundo fator da consulta de pedido, e a IA apontou que os dados não têm CPF. Troquei pelo telefone do cadastro.
- A IA tratou os limites de rate limiting como requisito. Corrigi: são suposição de uso, com valores ilustrativos.

**O que eu decidi sozinho vs. o que deleguei:**

- **Decidi eu:** a stack (Gemini como modelo e provedor, FastAPI, LangChain com RAG básico, CLI como interface e persistência do histórico); a justificativa de que, com mais dados, o recomendado seria um banco vetorizado; que as skills do workflow já estavam prontas e não entram como decisão do projeto; o que fica de fora do repositório (o PDF do enunciado e o `.claude/` inteiro, com as skills e a configuração, por serem material privado meu); mover o PDF de políticas de volta para `data/`; o recorte do PRD (agente, exemplos e avaliação, deixando README, DEVLOG e envio no CHECKLIST); a consulta de pedido em dois níveis com o telefone do cadastro; o parcelamento pela seção 3.1; a estimativa de devolução pela previsão de entrega; o registro local de encaminhamentos; Opus nas skills de planejamento e Sonnet na implementação.
- **Deleguei ao Claude Code:** a leitura do enunciado e a extração dos entregáveis; a análise dos CSVs e do manual de políticas (valores de status, campos que exigem tratamento, inconsistências como os dois telefones da loja); a escrita do `CLAUDE.md`; a revisão de consistência entre README, DEVLOG, CHECKLIST e CLAUDE.md; a criação do `.gitignore`, do `.env.example` e do `.gitattributes`; o `git init` e o primeiro commit.
- **Corrigi o que a IA havia registrado:** o `CHECKLIST.md` dizia que o `CLAUDE.md` sairia do PRD, informação que eu não tinha dado, e o DEVLOG e o README descreviam alterações nas skills, que já estavam prontas. Pedi para corrigir os dois.

O registro passo a passo está em [DEVLOG.md](DEVLOG.md), e o histórico de commits reflete as mesmas etapas.

## Exemplos de interação

_A preencher: 3 a 5 conversas em `examples/`, ao menos uma não trivial (consulta a dados ou aplicação de política)._