# Plano de refatoração para a v2

## Objetivo

Preservar o contrato HTTP síncrono da `v1-coupled` e concentrar a integração com os modelos atrás do gateway. A suíte de caracterização da v1 e a régua em `metrics/measure.py` são os critérios de aceite.

## Plano inicial

| Componente | Estratégia |
|---|---|
| `classification`, `extraction`, `suggestion` e `report` | Inverter a dependência. Cada feature recebe uma porta de geração com nome lógico e mantém a validação e a montagem da resposta no lugar. |
| `llm` | Substituir os dois clientes de SDK por uma porta abstrata e um cliente HTTP concreto do gateway. Só `main` monta o cliente. |
| `config` | Mover modelos e credenciais para o gateway e manter no módulo apenas os parâmetros de leitura e lote. |
| `schemas` | Preservar os modelos do contrato HTTP e avaliar seu acoplamento pelo papel que exercem na API. |

O piloto migra só a classificação, com `ticket-classification` apontando para o mesmo modelo `large` da v1. O piloto termina quando a classificação passa pela borda e pelo gateway com o mesmo JSON, os testes ficam verdes e a métrica mostra que a feature sai da dependência direta de `config` e `llm`. Na v2, as quatro features devem ficar fora da zona de dor e o adaptador só pode ter `main` como dependente. A aplicação usa uma chave local do gateway e cada capacidade mantém o destino `large` da v1.

## Piloto de classificação

A classificação passou a receber `CompletionGateway` de `main`. O novo cliente passou a traduzir a chamada para a API do LiteLLM Proxy. Sugestão, relatório e extração continuaram no caminho da v1 durante o piloto.

Os oito testes de caracterização passaram em 28,735 s. O gateway registrou uma chamada `POST /v1/chat/completions` com `200`. O simulador registrou a classificação `8892eda302d5` em `gpt-fake-large`, com `200` e `stream: false`.

| Componente | v1 Ca / Ce / I / A / D | Piloto Ca / Ce / I / A / D |
|---|---|---|
| `classification` | 1 / 3 / 0,75 / 0,00 / 0,25 | 1 / 2 / 0,67 / 0,00 / 0,33 |
| `config` | 6 / 0 / 0,00 / 0,00 / 1,00 | 5 / 0 / 0,00 / 0,00 / 1,00 |
| `llm` | 4 / 1 / 0,20 / 0,00 / 0,80 | 3 / 1 / 0,25 / 0,00 / 0,75 |
| `ports` | — | 2 / 0 / 0,00 / 1,00 / 0,00 |
| `gateway_client` | — | 1 / 1 / 0,50 / 0,00 / 0,50 |

### Revisão após medir o piloto

O plano inicial preservava `config` para o caminho dos tickets e o tamanho dos lotes. O piloto reduziu `Ca` de 6 para 5 e o módulo continuou em `D = 1,00`: a métrica mostrou que só retirar consumidores não resolve o papel de módulo central concreto. O caminho fixo pertence à leitura em `tickets`, e o tamanho dos lotes pertence ao relatório. A revisão remove `config` e mantém as configurações do cliente HTTP na composição da aplicação.

O `D` da classificação aumentou de 0,25 para 0,33 porque reduzir `Ce` reduziu `I` com `A = 0`. A feature permaneceu fora da zona de dor e trocou dois vínculos concretos por um contrato. O aceite combina a posição na métrica com a inspeção de quais dependências foram eliminadas e com o comportamento capturado pela suíte.
