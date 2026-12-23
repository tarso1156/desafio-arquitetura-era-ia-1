# 0005. Colocar o LiteLLM Proxy entre o helpdesk e os provedores

- Status: aceita
- Nível: solução

## Contexto

Na v1, quatro features dependiam do módulo `llm`, que conhecia os dois SDKs e o endereço de cada provedor. A configuração dos modelos fazia parte da imagem da aplicação. A entrega precisa rodar por completo no Compose e preservar a borda como entrada do helpdesk.

## Opções consideradas

1. Manter os SDKs na aplicação e concentrar roteamento, chaves e limites em um módulo do helpdesk.
2. Construir e operar um proxy próprio para traduzir os dois formatos, rotear inferências e contabilizar uso.
3. Operar o LiteLLM Proxy como serviço interno do Compose.

## Decisão

O serviço `gateway` executa o LiteLLM Proxy. A borda encaminha a API do helpdesk para `app`. A aplicação chama a API de inferência do gateway com uma chave virtual e um nome lógico. O gateway resolve o destino e envia a chamada à API correspondente do simulador.

```mermaid
flowchart LR
    client[Cliente] --> edge
    edge --> app
    app --> gateway[LiteLLM Proxy]
    gateway --> provider["provider-fake"]
```

O LiteLLM reúne tradução dos formatos OpenAI e Anthropic, roteamento e governança por chave. A configuração versionada em [`gateway/config.yaml`](../../gateway/config.yaml) contém os modelos físicos e as referências às credenciais dos provedores. No código da aplicação, `main` monta o [cliente HTTP do gateway](../../app/helpdesk/gateway_client.py) e injeta a porta nas features.

## Consequências

O Compose passa a operar um serviço no caminho de cada inferência. A configuração e o estado operacional do proxy passam a ser responsabilidade da infraestrutura do helpdesk. A troca de destino por capacidade exige editar a configuração e reiniciar `gateway`. As chaves e os gastos persistem no banco descrito no [ADR de governança](0001-governanca-do-gateway.md).

## Evidência

O [roteiro de troca de modelo](../../README.md#troca-de-modelo) registrou a classificação em `gpt-fake-mini` após reiniciar o gateway e confirmou o mesmo ID e horário de início do contêiner `app`. Os [testes do fluxo](0003-fluxos-de-execucao.md#evidência) conferiram a entrega por SSE pela borda, incluindo a interrupção no meio da resposta.
