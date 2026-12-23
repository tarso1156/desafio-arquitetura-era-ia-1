# 0003. Escolher o modo de entrega pelo contrato de cada feature

- Status: aceita
- Nível: solução

## Contexto

A borda encerra requisições sem resposta após 30 segundos. Na v1, a sugestão chegou em um único bloco após 15,97 s, e o relatório mensal retornou `504`.

## Opções consideradas

1. Responder com o resultado completo na própria requisição.
2. Transmitir o resultado progressivamente por SSE.
3. Aceitar a solicitação e disponibilizar estado e resultado em URLs consultáveis.

## Decisão

### F1 — Classificação síncrona

**Alguém está esperando agora? Cabe no orçamento de latência?** O cliente espera a confirmação ao abrir o ticket. Categoria e prioridade formam uma saída curta, e a v1 já entregava o JSON em cerca de 1,08 s. A rota mantém a resposta completa. O gateway limita cada tentativa a 3 s, e o cliente do gateway usa timeout de E/S de 14 s.

### F2 — Sugestão em streaming

**É consumível aos poucos?** O atendente começa a ler e editar antes do fim da geração. A aplicação converte os trechos recebidos do gateway em SSE e envia `X-Accel-Buffering: no` para a borda repassá-los imediatamente. O stream termina com `end` no sucesso e `error` na interrupção, pois os headers HTTP já foram enviados. O texto parcial permanece disponível para quem está editando.

### F3 — Relatório assíncrono

**Alguém está esperando agora?** O painel interno solicita um relatório de até 5.000 tickets e pode consultar seu status. Ele não oferece callback. A API usa Asynchronous Request-Reply com `202`, `Location` e `Retry-After`. Durante a execução, o status retorna `200` com o estado. O sucesso redireciona com `303` para o resultado e a falha retorna `200` com o motivo.

O estado vive no processo da API. Um executor compartilhado limita a doze os trabalhos de leitura e inferência em paralelo. O primeiro lote funciona como verificação de disponibilidade antes do envio dos demais. O resultado junta as respostas na ordem original dos lotes, preservando a ordem dos exemplos. A aplicação atribui até 55 s por pedido desde a aceitação, incluindo a espera por capacidade no executor.

### F4 — Extração síncrona

**Cabe no orçamento de latência? É consumível aos poucos?** A automação precisa do número e do produto juntos antes de prosseguir. A saída curta cabe na resposta síncrona. O cliente usa timeout de E/S de 14 s, e esgotar os destinos equivalentes devolve erro explícito. A decisão de qualidade está no [ADR de fallback](0002-politica-de-fallback.md).

## Consequências

Classificação e extração mantêm a conexão aberta até o resultado ou o erro. A sugestão mantém a conexão aberta enquanto transmite trechos e comunica falhas após a abertura pelo próprio stream. O consumidor do relatório precisa consultar o status após o aceite. Um reinício interrompe os relatórios em execução e descarta os status e resultados em memória.

## Evidência

Os comandos e os critérios observados pela borda estão no [README](../../README.md#fluxos). A suíte da versão final mede o primeiro trecho de F2, confirma o evento de interrupção, cobre o relatório de 5.000 tickets e verifica que a falha dos dois provedores chega ao cliente como estado terminal.

| Verificação pela borda | Resultado observado |
|---|---|
| F1 em modo normal | `200` em 1,138 s |
| F1 com o primário em timeout | `200` em 4,116 s, via fallback |
| F2 em modo normal | Primeiro trecho em 0,852 s, sugestão completa em 18,032 s |
| F2 com interrupção após trechos | `200` com evento terminal `error` |
| F3 no mês completo | `202` em 0,002 s, resultado com 5.000 tickets em 40,112 s |
| F3 com os dois provedores indisponíveis | `failed` com motivo em 8,061 s |
| F4 com os dois provedores em timeout | `503` em 6,085 s |
