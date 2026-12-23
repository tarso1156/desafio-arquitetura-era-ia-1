# 0006. Dar um nome lógico a cada capacidade do helpdesk

- Status: aceita
- Nível: solução

## Contexto

Classificação, sugestão, relatório e extração têm consumidores e exigências diferentes. A política de degradação da extração, por exemplo, protege uma automação que usa o número de pedido sem revisão humana. Na v1, o nome físico de cada modelo estava no código da aplicação.

## Opções consideradas

1. Publicar um único alias de inferência para todas as features.
2. Usar aliases por provedor ou família de modelo.
3. Usar um alias por capacidade do helpdesk e resolver os destinos no gateway.

## Decisão

A chave virtual da aplicação autoriza os quatro aliases abaixo. As features selecionam uma capacidade e montam o conteúdo da tarefa. O gateway aplica o mapeamento em [`gateway/config.yaml`](../../gateway/config.yaml).

| Capacidade | Consumidor | Destino primário | `large` equivalente | Destino degradado |
|---|---|---|---|---|
| `ticket-classification` | F1 — Classificar ticket | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | OpenAI `gpt-fake-mini` |
| `reply-suggestion` | F2 — Sugerir resposta | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | OpenAI `gpt-fake-mini` |
| `topics-report` | F3 — Relatório de temas | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | OpenAI `gpt-fake-mini` |
| `order-extraction` | F4 — Extrair dados do pedido | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | Erro explícito |

Os primários mantêm a distribuição da v1 e os resultados fixados na caracterização da v2. Os destinos alternativos e o uso do `mini` seguem a evidência do [ADR de fallback](0002-politica-de-fallback.md).

## Consequências

Cada capacidade pode mudar de modelo, timeout e política sem alterar o nome que a feature usa. Renomear uma capacidade exige coordenar a configuração do gateway, a lista autorizada na chave virtual e o código da feature.

## Evidência

O [aceite da v2](../refactoring-plan.md#aceite-da-v2) registra as quatro tarefas e os destinos físicos observados em `/admin/calls`. Na versão atual, a [tabela de capacidades](../../README.md#tabela-de-capacidades) documenta o roteamento e as tentativas de cada destino.
