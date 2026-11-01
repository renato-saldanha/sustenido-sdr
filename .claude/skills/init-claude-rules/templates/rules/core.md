---
name: core
description: Visão geral do produto, stack, arquitetura, estrutura e comandos do projeto. Carregado sempre.
---

## Projeto

<<PROJETO: o que o produto é, para quem e onde está a fonte da verdade (caminho do PRD). 3 a 6 linhas, só o que está no PRD>>

## Arquitetura

<<ARQUITETURA: as peças principais e o fluxo principal, a partir do PRD. Se o PRD não define arquitetura, escreva "A definir; a decisão entra em docs/ quando tomada" e nada além>>

## Stack

<<STACK: linguagem, frameworks, banco, provedor de IA e ferramentas que o PRD ou o repositório já fixam. O que não estiver decidido, diga "a definir">>

## Estrutura

<<ESTRUTURA: pastas principais e o papel de cada uma, só as que existem ou que o PRD define>>

## Comandos

<<COMANDOS: como instalar, verificar e rodar testes, só comandos que existem no repositório. Se ainda não existem, escreva "ainda não definidos">>

## Fluxo de trabalho

Código novo e bugfix seguem as regras de processo de `regras-inviolaveis.md` (Regras {{R:evidencia,escopo}}). Ao introduzir elemento novo (biblioteca, padrão, convenção ou camada), e antes de finalizar, avalie se uma regra inviolável, uma regra por caminho, o `CLAUDE.md` ou a documentação precisam mudar.
