# Design de Interface e Experiência Mobile-First (Modo Foco Visual v2.1)

> Sources: Documento de Design — Hub Financeiro Mobile-First (2026-10-25); Revisão Neurodivergente / TDAH & Storytelling Visual (2026-11-27)
> Updated: 2026-11-27

## Overview

A versão v2.1 redesenha a tela inicial (`OverviewPage`) e a navegação principal (`Sidebar` / `BottomNav`) para eliminar sobrecarga cognitiva em perfis com TDAH e aprendizado visual, aplicando **storytelling de dados em 3 atos**, **regra dos 3–5 indicadores**, **divulgação progressiva** e **acompanhamento semanal de gastos do dia a dia**.

## Arquitetura de Storytelling em 3 Atos

1. **Ato 1 — Pulso da Semana (Gastos do Dia a Dia):**
   - Endpoint dedicado: `GET /api/v1/dashboard/weekly-pulse` (`scope=day_to_day` por padrão, excluindo contas fixas mensais como Moradia, Contas Fixas e Conectividade; alternável para `all`).
   - Mostra **1 frase-conclusão** + semáforo acessível (cor + ícone + texto: *No ritmo*, *Ritmo acelerado*, *Acima do teto*) + número concreto de **"Livre até domingo"** e média diária disponível (eliminando matemática mental).
   - Dois gráficos limpos lado a lado: ritmo diário (`Seg–Dom`, com hoje em destaque) e últimas 4 semanas com linha tracejada do teto semanal.
   - Top 3 categorias da semana em pílulas + 5 maiores gastos da semana colapsados sob demanda.
2. **Ato 2 — Visão do Mês vs. Média dos Últimos 3 Meses:**
   - Suporte completo a `period=YYYY-MM` em `/dashboard/overview`, `/dashboard/cashflow` e `/dashboard/categories`.
   - 3 KPIs diretos: **Saídas do mês** (com badge `% vs 3m`), **Ritmo do orçamento** (barra com marcador vertical de `% do mês decorrido`) e **Sobra do mês**.
   - Gráfico de 4 barras (últimos 3 meses em cinza neutro + mês atual em destaque + linha tracejada da média móvel de 3 meses).
3. **Ato 3 — Divisão por Categorias + Detalhes Sob Demanda:**
   - Barra macro única comparando **Essenciais vs. Estilo de Vida**.
   - Top 5 categorias ordenadas por peso no mês, cada uma com barra de meta e badge de variação contra a média de 3 meses (`% vs 3m`).
   - Demais categorias e últimos lançamentos ficam colapsados em 1 clique (*Progressive Disclosure*), mantendo a tela principal calma e escaneável.

## Navegação Simplificada

- **4 itens essenciais** sempre visíveis (`Resumo`, `Transações`, `Categorias`, `Cartões`).
- Demais ferramentas (`Fluxo de Caixa`, `Orçamentos`, `Metas`, `Agenda & Projeção`, `Patrimônio`, `Conexões & Admin`) agrupadas em **"Mais ferramentas"** colapsável na Sidebar e na gaveta `Mais` no mobile.
- Rota `/_dev/components` mantida para desenvolvimento, mas removida do menu principal.

## See Also
- [Visão Geral e Arquitetura](visao-geral-arquitetura.md)
- [Status do Projeto e Próximos Passos](status-e-proximos-passos.md)
