# Wave Status Template

Formato fixado de **dois artefatos** produzidos pelo `implement-and-evaluate-wt` na finalização:

1. `<wave-dir>/wave-status.md` — artefato persistido, irmão de `wave.meta` e de `status/`. Sobrevive ao fechamento da janela do Windows Terminal.
2. O **relatório no chat** que a sessão principal do Claude (Main) emite ao fim do Passo 7. Mesma forma, um pouco mais enxuto.

Os dois seguem a mesma estrutura: um resumo compacto no topo e, depois, uma seção de detalhe por equipe que falhou. A entrega depende de `delivery` (gravado no `wave.meta`):

- `delivery=pr` (padrão): cada equipe `success` já subiu a branch **e abriu a PR**. O dono só revisa e **confirma o merge, ato a ato**; nenhum agente da onda faz merge.
- `delivery=push-only`: cada equipe `success` subiu a branch, **sem PR**. O dono abre a PR (a pedido) e confirma o merge.

Todo o texto, inclusive títulos e nomes de campo, é escrito em pt-BR; permanecem literais os valores de status (`success`, `stuck`, `all-success`, …), os IDs e os valores de `abort_reason`. **Toda equipe que não terminou em `success` mostra o `abort_reason` do arquivo de status** — nenhuma falha pode aparecer sem motivo.

---

## Modelo do `wave-status.md`

```markdown
# Status da onda — `<wave-tag>` (execução `<run-id>`)

**Status:** `all-success | partial-success | all-failed | aborted`
**Entrega:** `pr | push-only`
**Início:** `<ISO-8601>`
**Fim:** `<ISO-8601>` (`<HhMM>`m decorridos)
**Janela do Windows Terminal:** `iaet-<wave-tag>-<run-id>` (feche à mão quando terminar a inspeção)
**Funcionalidades selecionadas:** `F0X, F0Y, F0Z` (`<N>` total)
**max-parallel:** `<N>` · **team-timeout:** `<Nm>`
**Base:** `<branch>` · **Comando de verificação descoberto:** `<comando | não descoberto>`

---

## Equipes

| ID | Slug | Status | Ciclos | Commits | Duração | Push | PR | Diário |
|---|---|---|---|---|---|---|---|---|
| F03 | video-upload  | ✓ success         | 2 | 4 | 16m | enviado | #142 https://github.com/.../pull/142 | docs/F03-video-upload/orchestration-<ts>.md |
| F05 | transcription | ✗ stuck           | 4 | 3 | 18m | —       | —                                    | docs/F05-transcription/orchestration-<ts>.md |
| F07 | admin-panel   | ✓ success ⚠ sem PR (pr-nao-aberta) | 1 | 2 | 12m | enviado | — (abrir à mão: ver "Entrega ao dono") | docs/F07-admin-panel/orchestration-<ts>.md |
| F08 | reports       | ✗ aborted `tab-did-not-start` | — | — | 2m | — | — | — |
| F09 | exports       | … not-dispatched  | — | — | —   | —       | —                                    | — |

**PRs abertas:** `<M>` de `<N>` (`delivery=pr`) · ou: **Branches enviadas:** `<M>` de `<N>` (`delivery=push-only`; nenhuma PR foi aberta por agente).
A coluna *Commits* é a contagem real de `git rev-list --count <base>..feat/F<ID>-<slug>`. A coluna *Push* é `enviado` quando `git rev-list --count origin/feat/F<ID>-<slug>..feat/F<ID>-<slug>` é 0 e a branch existe no remoto, senão `não enviado` com o motivo. Em `delivery=pr`, `success` sem URL de PR é sinalizado (`pr_warning`).

---

## Worktrees preservados

*(Todos os worktrees ficam, sucesso incluído: o worktree pode guardar commits ou arquivos ainda não publicados. Vazia só com `clean worktrees`.)*

- `.claude/worktrees/F03-video-upload/` — branch `feat/F03-video-upload`
- `.claude/worktrees/F05-transcription/` — branch `feat/F05-transcription` — falhou; remover só depois de decidir: `git worktree remove .claude/worktrees/F05-transcription`

---

## Entrega ao dono

*(Um bloco por equipe `success`, em ordem lexicográfica do ID. O dono confere `git log --oneline <base>..feat/F<ID>-<slug>` e o diff. **O merge só acontece com a confirmação explícita do dono, a cada ato**; nenhum agente da onda o executa.)*

### F03 video-upload

- **Worktree:** `.claude/worktrees/F03-video-upload/`
- **Branch:** `feat/F03-video-upload` — **Push:** `<enviado: origin/feat/F03-video-upload | não enviado: motivo>`
- **PR:** `<URL da PR aberta pela equipe | não aberta: pr_warning>`
- **Commits (`<N>` reais):** um por fase concluída e por ciclo de correção — detalhes no journal `<caminho>`
- **Roteiro:**
  ```
  cd .claude/worktrees/F03-video-upload
  git log --oneline <base>..feat/F03-video-upload
  # delivery=pr:        revisar a PR <URL> e, com sua confirmação, fazer o merge
  # delivery=push-only: gh pr create --title "feat(F03): …" --body-file <corpo da PR, se a equipe o deixou>
  ```
- **Depois do merge (com confirmação do dono):** `git worktree remove .claude/worktrees/F03-video-upload`

---

## Arquivos tocados por mais de uma equipe

*(Cálculo só de leitura. Conflitos entre as branches da onda são do dono. Ordem de merge sugerida: Fundações primeiro, depois a ordem da Seção 8 do PRD. Omitir a seção se não houver.)*

- `pyproject.toml` — F03, F07

---

## Não despachadas

*(Funcionalidades que dependem de uma Fundação pendente da onda e não puderam começar, porque a Fundação ainda não está `done` na branch base. Omitir a seção se não houver.)*

- F09 aguardou a Fundação F01; depois que o dono integrar F01 em `<base>`, rode `/implement-and-evaluate-wt F09`

---

## Detalhe das falhas

*(Um bloco por equipe que não esteja em `success`. As equipes `success` já estão cobertas pela tabela.)*

### F05 transcription — stuck

- **Motivo:** disjuntor acionado no ciclo 4 (mesmo conjunto de FAIL, nenhum PASS novo)
- **abort_reason:** `<valor do arquivo de status, ou —>`
- **Itens ainda reprovados:** `API-TRANSCRIBE-CONCURRENT-01`, `EVENT-TRANSCRIPTION-PARTIAL-02`
- **Último eval-report:** `docs/F05-transcription/eval-report-<ts>.md`
- **Worktree:** `.claude/worktrees/F05-transcription/`
- **Para rodar de novo:** `cd .claude/worktrees/F05-transcription && claude /implement-and-evaluate F05` (retoma do estado atual da branch e da árvore)

---

## Avisos não bloqueantes (soft-fails) da onda

- *(nenhum)*

*(Fontes: `soft-fails.txt` do diretório da onda — trava órfã sobrescrita, worktree/branch pré-existente recusado —, journal sem bloco final, `rollback.sh` que manteve algo, `pr_warning`/`push_warning` de equipes `success`.)*

---

## Overrides aplicados

- `max-parallel=3` (padrão)
- `team-timeout=90m` (padrão)
- `delivery=pr` (padrão)
- *(repassados a cada equipe:)* *(nenhum)*

## Overrides ignorados

- *(nenhum)*  *(ex.: `keep worktrees` — já é o padrão)*
```

---

## Modelo do relatório no chat

Emitido ao fim do Passo 7. A sessão Main imprime isto literalmente no chat. Um pouco mais compacto que o arquivo persistido (pula as seções vazias).

```
implement-and-evaluate-wt — Onda <wave-tag> (<N> equipes) — entrega: <pr | push-only>

Status da onda: <all-success | partial-success | all-failed>
Início: <ISO-8601>
Fim:    <ISO-8601> (<HhMM>m decorridos)
Janela do Windows Terminal: iaet-<wave-tag>-<run-id>  (ainda aberta; feche à mão)

Equipes:
  ✓ F03 video-upload      success     ciclos 2  commits 4  PR #142 https://github.com/.../pull/142
  ✗ F05 transcription     stuck       ciclos 4  commits 3  sem PR   diário: docs/F05-transcription/orchestration-<ts>.md
  ✓ F07 admin-panel       success     ciclos 1  commits 2  ⚠ sem PR (pr-nao-aberta)
  ✗ F08 exports           aborted     [tab-did-not-start]
  … F09 reports           not-dispatched        aguarda a Fundação F01 (rode de novo depois que o dono integrar F01)

PRs abertas: <M> de <N>.  (ou, em push-only: Branches enviadas: <M> de <N>; nenhum agente abriu PR.)
Nenhum merge foi feito: o merge é do dono, com confirmação explícita a cada ato.

Worktrees mantidos (<K>, todos; sucesso incluído):
  - .claude/worktrees/F03-video-upload/   branch feat/F03-video-upload
  - .claude/worktrees/F05-transcription/  branch feat/F05-transcription  (falhou)

Entrega ao dono (por equipe success):
  F03: PR #142 pronta para revisão; depois do merge (com sua confirmação): git worktree remove .claude/worktrees/F03-video-upload
  F07: sem PR — abra à mão: cd .claude/worktrees/F07-admin-panel && gh pr create --title "feat(F07): …" --fill

Arquivos tocados por mais de uma equipe (conflitos são do dono; ordem sugerida: Fundações, depois §8 do PRD):
  - pyproject.toml   (F03, F07)                       (omitir se não houver)

────────────────────────────────────────
Detalhe das falhas

F05 transcription — stuck
  Motivo: disjuntor acionado no ciclo 4 (mesmo conjunto de FAIL, nenhum PASS novo)
  abort_reason: —
  Itens ainda reprovados: API-TRANSCRIBE-CONCURRENT-01, EVENT-TRANSCRIPTION-PARTIAL-02
  Eval-report: docs/F05-transcription/eval-report-<ts>.md
  Para rodar de novo: `cd .claude/worktrees/F05-transcription && claude /implement-and-evaluate F05`
────────────────────────────────────────

Arquivo de status da onda: .claude/worktrees/.wave-<run-id>/wave-status.md
prd_progress.json: <Regime A: não tocado (cada estado chega à base quando o dono integra a branch) | Regime B: reconciliado a partir dos journals>.

Avisos não bloqueantes (soft-fails) da onda:
  - <linha>     (omitir a seção se não houver)

Overrides aplicados: max-parallel=3 (padrão), team-timeout=90m (padrão), delivery=pr (padrão), <tail repassado ou nenhum>
Overrides ignorados: (nenhum)                                                (omitir se não houver)
```

---

## Vocabulário de status da onda

| Status | Significado |
|---|---|
| `all-success` | o status terminal de toda equipe foi `success` |
| `partial-success` | pelo menos uma `success` E pelo menos uma que não seja `success` |
| `all-failed` | nenhuma `success` |
| `aborted` | a sessão Main abortou antes de qualquer equipe terminar (erros dos Passos 0/1/2 ou do primeiro despacho). Sem tabela de equipes. |

## Vocabulário de status por equipe

O mesmo do status de veredito final do `/implement-and-evaluate`, mais `timeout` (gravado pelo `team-driver.sh` quando o relógio passa de `team-timeout`):

`success` · `human-review-required` · `manual-pending` · `stuck` · `exhausted` · `aborted` · `pr-blocked` · `timeout`

Pseudo-status só de relatório (nenhum arquivo de status é gravado): `not-dispatched` — a funcionalidade espera uma Fundação pendente da onda que ainda não está `done` na branch base. Não é `success` nem falha para o status da onda; vale `partial-success` se alguma equipe teve sucesso e qualquer outra falhou ou não foi despachada.

## `abort_reason` (campo do arquivo de status)

Sempre presente quando o status é `aborted` ou `timeout`; copie-o para a linha da equipe e para o *Detalhe das falhas*.

| Valor | Quem grava | Significado |
|---|---|---|
| `journal-not-found` / `journal-missing-final-verdict` | team-driver | o claude saiu sem deixar o diário ou sem o bloco *Final Verdict* desta execução |
| `claude-exit-<N>` | team-driver | o claude saiu com código N (acrescentado ao motivo do diário quando ambos existem) |
| `timeout-<N>s` | team-driver | passou de `team-timeout` |
| `worktree-missing` / `worktree-inacessivel` | team-driver | o worktree sumiu ou não abriu |
| `signing-key-missing` | team-driver | `signing_key` do `wave.meta` aponta para arquivo inexistente |
| `driver-exited-unexpectedly-rc<N>` | team-driver (trap) | o script do driver caiu por erro próprio ou aba fechada (HUP/INT/TERM) |
| `crashed-without-status` | wave-tick | aba fechada à força / claude derrubado sem o driver gravar o terminal (PID morto **e** heartbeat velho) |
| `tab-did-not-start` | wave-tick | o wt foi chamado mas a aba nunca gravou status dentro da carência |
| `wt-failed-rc<N>` | wave-tick | o `wt.exe` retornou erro ao abrir a aba |
| `git-worktree-add-failed-rc<N>` | wave-tick | o git não conseguiu criar o worktree |
| `preexisting-worktree` / `preexisting-branch` | wave-tick | worktree/branch já existia antes da onda: recusado, nada foi apagado nem reutilizado |

---

## Notas para quem escreve

- **Os marcadores da tabela usam Unicode (UTF-8)**: `✓`, `✗`, `⚠`, `●` — acompanham o vocabulário do dashboard. O terminal precisa suportar UTF-8.
- **As equipes que falharam renderizam o bloco de detalhe em ordem lexicográfica do ID da funcionalidade**, para que a mesma execução da onda seja estável byte a byte em duas renderizações consecutivas (gravação idempotente).
- **As equipes bem-sucedidas não ganham bloco de detalhe de falha**, só a linha da tabela e o bloco "Entrega ao dono" (caminhos, URL da PR, contagem de commits e roteiro; sem prosa que apodrece conforme a PR evolui).
- **Worktrees preserved lista todo worktree** (sucesso incluído) e só omite o título depois que `clean worktrees` removeu todos. `*(nenhum)*` é reservado para sub-itens, não para seções inteiras. "Arquivos tocados por mais de uma equipe" e "Não despachadas" omitem o título quando vazias.
- **As linhas `Re-run`** das equipes que falharam SEMPRE começam com `cd <worktree>`, para o usuário cair na branch e na árvore corretas. Rodar de novo a partir do repositório principal cairia em outra branch.
- **Nunca escreva "tudo certo" sem ter lido os arquivos de status**: o relatório é montado a partir de `status/*.status`, `created.log` e `soft-fails.txt`, não de memória.
