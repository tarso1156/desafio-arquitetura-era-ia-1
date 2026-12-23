# 0002. Priorizar modelos equivalentes e decidir o uso de mini por feature

- Status: aceita
- Nível: solução

## Contexto

Na v1, duas funcionalidades paravam quando o provedor que as atendia falhava. O simulador oferece dois modelos `large` com a mesma saída para a mesma entrada e modelos `mini` com diferenças que dependem da tarefa.

## Opções consideradas

1. Interromper a operação após falhar no provedor primário.
2. Usar um destino `large` equivalente e liberar degradação por feature conforme o resultado do simulador.
3. Usar um `mini` como última alternativa para todas as features.

## Decisão

O LiteLLM tenta o `large` do outro provedor após esgotar o primário. Para erros transitórios de servidor, indisponibilidade e `429`, cada destino tem até uma repetição com backoff mínimo de 1 s. Um timeout troca de destino sem repetir a tentativa. O gateway usa timeouts por modelo, e o cliente HTTP da aplicação usa timeout de E/S de 26 s ao falar com o gateway.

| Feature | Resultado observado no simulador | Decisão para a falta de modelos `large` |
|---|---|---|
| F1 — Classificação | Os dois tamanhos retornaram `delivery/high` para o mesmo ticket. A classificação simulada usa a mesma regra nos dois tamanhos. | Aceitar `gpt-fake-mini` e preservar os valores validados pela feature. |
| F2 — Sugestão | O texto passou de 2.424 para 1.066 caracteres na amostra. | Aceitar `gpt-fake-mini`. O atendente revisa e complementa o rascunho. |
| F3 — Relatório | Ambos os tamanhos produziram o mesmo JSON para os 137 tickets de 1º de agosto, com 15 temas, contagens e exemplos iguais. | Aceitar `gpt-fake-mini` e preservar a agregação por lote. |
| F4 — Extração | Com nota fiscal `123456` e pedido `#481516`, o `large` devolveu `#481516` e `fone de ouvido bluetooth`. O `mini` devolveu `#123456` e produto `null`. | Retornar HTTP `503` quando os destinos equivalentes falharem. Um número com formato válido pode apontar para o pedido errado e disparar uma troca automática. |

## Consequências

O fallback técnico aumenta a chance de resposta e pode adicionar latência e chamadas. O modo degradado de F2 entrega um rascunho menor. F4 falha de forma explícita quando faltam destinos equivalentes. As quantidades máximas de tentativas estão na [tabela de capacidades](../../README.md#tabela-de-capacidades).

## Evidência

Quando o provedor primário respondeu `500`, as quatro features voltaram com `200`. Em cada caso, `/admin/calls` mostrou duas tentativas no destino primário seguidas de uma chamada bem-sucedida ao equivalente. O intervalo entre as duas primeiras chamadas variou de 1,136 a 1,443 s. Em F1, o `429` do simulador produziu um intervalo de 2,461 s e, com o primário em `timeout`, o equivalente respondeu pela borda em 4,116 s.

Com ambos os `large` em `error_500`, o simulador registrou `gpt-fake-mini` com `200` para F1, F2 e F3. Na F4, foram registradas quatro chamadas com erro, todas para modelos `large`. A borda retornou `503`.

O modo `slow` acionou o timeout de F1 e o equivalente respondeu em 4,132 s. Na F2 síncrona, `midstream_error` produziu dois `500` no primário e o outro `large` entregou a sugestão em 18,820 s.
