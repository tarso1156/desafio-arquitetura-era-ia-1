# 0004. Interpretar a métrica junto às dependências concretas

- Status: aceita
- Nível: software

## Contexto

A régua do desafio classifica um componente na zona de dor quando `A < 0,50`, `I < 0,50` e `D ≥ 0,50`. Na v1, `config`, `llm` e `schemas` ficaram nessa zona. O [plano de refatoração](../refactoring-plan.md) mostra que reduzir dependências concretas também pode aumentar `D` em um módulo com `A = 0`.

## Opções consideradas

1. Tratar todo ponto na zona de dor como motivo para introduzir abstrações.
2. Aplicar a régua fixa e justificar exceções somente para componentes estáveis por natureza.

## Decisão

Na versão final, as quatro features e `report_jobs` ficam fora da zona de dor. `CompletionGateway` e `StreamingGateway` formam a porta em `ports`, com `A = 1,00` e `D = 0,00`. O adaptador HTTP `gateway_client` tem `I = 0,50` e recebe um único import, a partir da composição em `main`.

As exceções são `schemas` e `tickets`, ambos com `D = 1,00`.

- `schemas` reúne tipos de entrada e resultado que expressam o contrato público do helpdesk. Seus dependentes compartilham os valores e formatos definidos no enunciado, estáveis ao trocar provedor, modelo ou estratégia de execução.
- `tickets` implementa a leitura da base JSONL fixa do exercício e o recorte por datas. O formato, o caminho montado e a origem são parte do contrato da base fornecida. A mudança de concorrência, estado de execução e destino da inferência ocorre nos componentes que usam a leitura.

## Consequências

Os resultados mantêm a régua do desafio nas três versões. As exceções representam componentes cuja estabilidade vem da definição do contrato. A posição das features e do adaptador continua sendo um critério obrigatório.

## Evidência

Os [CSVs versionados](../../metrics/results/) preservam a evolução entre a v1, a v2 e a versão final. O [README](../../README.md#métrica) documenta como reproduzir os gráficos.
