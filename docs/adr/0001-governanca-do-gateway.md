# 0001. Governar a inferência com chaves virtuais do gateway

- Status: aceita
- Nível: solução

## Contexto

O LiteLLM precisa identificar quem chama os modelos, contabilizar o custo do simulador e recusar chamadas fora das políticas antes de enviá-las aos provedores. A v2 usava uma chave compartilhada com o gateway sem persistência de gasto.

## Opções consideradas

1. Manter a chave compartilhada e implementar contadores na aplicação.
2. Usar chaves virtuais e a governança nativa do LiteLLM com PostgreSQL.

## Decisão

O LiteLLM autentica a chave virtual da aplicação com permissão de inferência para as quatro capacidades. A chave aplica a [cota corporativa de US$ 50 por 30 dias](0007-orcamento-do-helpdesk.md) e limita o uso a 120 requisições por minuto. O gateway usa os preços por token documentados pelo simulador em [`gateway/config.yaml`](../../gateway/config.yaml). A chave administrativa, o acesso ao banco e as credenciais de inferência dos provedores ficam fora da aplicação.

- `gateway-db` guarda chaves e gasto em PostgreSQL, com volume local. Essa persistência permite reiniciar o gateway para trocar modelos enquanto a aplicação continua usando a mesma chave.
- `gateway-init` provisiona a chave antes de a aplicação subir. O serviço de execução única espera o gateway saudável, consulta a chave pelo identificador e cria a entrada quando necessário. Usa a API de administração, sem acoplar a inicialização ao esquema do banco.

## Consequências

Um Compose recém-iniciado precisa aguardar o banco e o provisionamento. A conferência do orçamento usa o histórico de gasto registrado pelo LiteLLM. A janela de RPM é mantida pelo gateway único em execução neste ambiente. O roteiro usa chaves temporárias para que o exercício possa ser repetido com o volume preservado e sem consumir a cota da aplicação.

## Evidência

O [roteiro de governança](../../README.md#roteiro-de-governança) cria uma chave com orçamento baixo e outra com RPM 1. Cada demonstração comprova a recusa e compara `/admin/calls` antes e depois da tentativa recusada.

O [roteiro de troca de modelo](../../README.md#troca-de-modelo) também foi executado com o banco provisionado. Após reiniciar só `gateway`, a classificação chegou a `gpt-fake-mini`, com o mesmo ID e horário de início do contêiner da aplicação. O perfil original foi restaurado depois do teste.
