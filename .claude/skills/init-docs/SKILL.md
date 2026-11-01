---
name: init-docs
description: Inicializa o `README.md`, o `DEVLOG.md` e o `CHECKLIST.md` na raiz do projeto a partir dos templates da skill, com a mesma estrutura usada neste repositório (README com como rodar, decisões técnicas, suposições, limitações, uso de assistentes de código e exemplos; DEVLOG com formato de entrada por etapa, tabela de decisões, suposições e erros da IA; CHECKLIST com os entregáveis do projeto em ordem, extraídos dos materiais do projeto). Também grava na memória a regra de manter o checklist ordenado. Use quando o usuário pedir `/init-docs`, "inicializar README e devlog", "criar a estrutura de documentação" ou começar um projeto novo que precisa documentar o workflow com IA. Não sobrescreve arquivos que já têm conteúdo sem confirmação.
---

# Init Docs

Cria `README.md`, `DEVLOG.md` e `CHECKLIST.md` na raiz do projeto com a estrutura padrão, usando os templates em `templates/`.

## Entrada

`/init-docs [título do projeto]`

- Com argumento: usa-o como título do README.
- Sem argumento: infere o título na ordem abaixo e só pergunta ao usuário se nada servir.
  1. Primeira linha `# ...` de um `README.md` existente.
  2. Título ou descrição do `CLAUDE.md`, se houver.
  3. Nome da pasta raiz do projeto.

## Passos

1. **Descobrir a raiz do projeto.** É o diretório de trabalho atual. Não suba pastas nem escreva fora dele.

2. **Verificar o estado de cada arquivo-alvo** (`README.md`, `DEVLOG.md`, `CHECKLIST.md`):
   - Não existe ou está vazio: pode criar.
   - Já tem conteúdo: **não sobrescreva**. Mostre ao usuário o que existe (tamanho e primeiras linhas) e pergunte se deseja (a) manter e pular, (b) sobrescrever, ou (c) gravar ao lado como `<nome>.template.md`. Sem resposta clara, mantenha e pule.
   - Trate cada arquivo de forma independente: pular um não impede criar os outros.

3. **Preencher os placeholders** dos templates:
   - `{{PROJECT_TITLE}}`: título definido na seção Entrada.
   - `{{DATE}}`: data de hoje no formato `DD-MM-AAAA` (o usado nas entradas do DEVLOG deste projeto). Obtenha a data real do sistema, não presuma.
   - Demais marcadores `_a preencher_` permanecem para o usuário preencher. Não invente decisões, suposições ou o conteúdo do workflow.

4. **Gravar `README.md` e `DEVLOG.md`** a partir de:
   - [templates/README.md](templates/README.md)
   - [templates/DEVLOG.md](templates/DEVLOG.md)

   Mantenha a estrutura, a ordem das seções e os links cruzados (`README` aponta para `DEVLOG` e vice-versa).

5. **Montar o `CHECKLIST.md`** a partir de [templates/CHECKLIST.md](templates/CHECKLIST.md), lendo o que o projeto tem:
   1. **Fontes, nesta ordem:** `CLAUDE.md`, `README.md`, documentos de enunciado ou requisitos em `docs/` (PDFs com `pdftotext -layout`, Markdown, texto) e a listagem de `data/`.
   2. **Extrair os entregáveis** que essas fontes pedem explicitamente (artefatos, documentos, exemplos, prazos, restrições obrigatórias). Cada entregável vira um item no padrão do template: título, critério e origem.
   3. **Ordenar por sequência de execução** (o que precisa existir antes vem primeiro), numerando de 1 a N. Itens de entrega final (revisão, prazo, envio) ficam por último.
   4. **Não inventar.** Só entram requisitos que estão nas fontes. Se uma data ou detalhe não estiver claro, escreva `a confirmar` no critério em vez de supor.
   5. **Sem fontes úteis** (projeto vazio): grave o template com o item de exemplo e avise o usuário para preenchê-lo.
   6. Preserve a seção "Antes da entrega" do template, acrescentando itens específicos do projeto se as fontes pedirem.

6. **Gravar a regra na memória.** Se ainda não existir uma memória sobre o checklist neste projeto, crie `checklist-deliverables.md` no diretório de memória do projeto, com frontmatter padrão (`type: feedback`) e o conteúdo abaixo, e adicione a linha no `MEMORY.md`:
   - Todo entregável do projeto deve constar no `CHECKLIST.md`, em ordem de execução, no padrão título, critério e origem.
   - Ao surgir um entregável novo, adicioná-lo na posição certa. Ao concluir um, marcar `[x]` e registrar a etapa no DEVLOG.
   - Seguir a estrutura, o tom e a linha de raciocínio do checklist existente. Em dúvida, perguntar.

   Se já existir, atualize em vez de duplicar.

7. **Não criar commit.** Apenas informe ao usuário o que foi criado ou pulado. Se o diretório for um repositório git, lembre que o DEVLOG e o CHECKLIST devem ser comitados junto com cada etapa para o histórico mostrar a evolução.

## Resposta final

Curta e em português:

- Lista de arquivos criados, pulados (e por quê) ou gravados como `.template.md`.
- Resumo dos entregáveis extraídos para o checklist e de qualquer item marcado como `a confirmar`.
- O que ainda está como `_a preencher_`.
- Lembrete de que o DEVLOG é atualizado a cada etapa relevante e o CHECKLIST a cada entregável concluído.

## Regras

- Idioma dos documentos: português do Brasil.
- Nunca apagar nem reescrever conteúdo existente do usuário sem confirmação explícita.
- Não preencher a seção "Onde a IA errou" nem o fluxo de uso de assistentes com conteúdo inventado. Apenas o esqueleto.
- Não deixar nos documentos gerados menções que deem a entender que o assistente de IA escreveu o conteúdo (autoria, atribuição).
