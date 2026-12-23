# 0007. Definir a cota de inferência do helpdesk

- Status: aceita
- Nível: corporativa

## Contexto

O helpdesk usa IA em quatro pontos do atendimento e um relatório mensal pode consumir dezenas de chamadas. Na v1, a borda encerrava a solicitação depois de 30 segundos e o serviço continuava gerando lotes. O custo de inferência precisa ter um responsável e um limite para essa operação.

## Opções consideradas

1. Acompanhar o consumo total periodicamente e ajustar o uso a partir dos relatórios.
2. Definir uma cota para a integração do helpdesk e bloquear novos pedidos de inferência quando o gasto contabilizado atingir esse limite.

## Decisão

O helpdesk tem uma cota de US$ 50 em uma janela de 30 dias para a sua integração de inferência. O valor usa os preços do simulador e permite validar a operação com períodos completos e cenários de contingência. A cota pertence à chave do helpdesk e é compartilhada pelas quatro capacidades. Um bloqueio por orçamento exige tratamento operacional, pois pode afetar qualquer uma delas.

## Consequências

A política torna o consumo atribuível ao helpdesk e limita novas chamadas depois que o gasto registrado alcança a cota. O custo de uma chamada em andamento é conhecido após o retorno da inferência. O gateway aplica o bloqueio às próximas admissões de acordo com o gasto contabilizado. O [ADR de governança](0001-governanca-do-gateway.md) define a aplicação técnica dessa política e o limite de requisições por minuto.

## Evidência

O [provisionamento](../../gateway/keys.py) configura `max_budget: 50` e `budget_duration: 30d` na chave da aplicação. O [roteiro de governança](../../README.md#roteiro-de-governança) usa uma chave temporária de cota reduzida para comprovar a recusa antes de uma nova chamada ao simulador.
