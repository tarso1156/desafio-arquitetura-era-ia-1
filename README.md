# Helpdesk com IA

## Visão geral

O helpdesk classifica tickets e extrai dados de pedidos de forma síncrona, envia sugestões por streaming e entrega relatórios de temas de forma assíncrona. As quatro operações pedem capacidades lógicas ao LiteLLM Proxy. O gateway encaminha as chamadas aos provedores, controla o uso por chave virtual e registra o gasto por token.

Quando um destino falha, o gateway tenta um modelo `large` equivalente no outro provedor. Se os dois falharem, classificação, sugestão e relatório podem usar um `mini`. A extração devolve `503` para evitar que um número de pedido incorreto acione uma troca automática.

## Diagnóstico da v1

Para reproduzir os experimentos desta seção, use um checkout da tag `v1-coupled`. O ambiente foi iniciado com `docker compose up -d --build --wait`. As requisições do helpdesk passaram pela borda em `localhost:8000`. As chamadas de inferência foram conferidas no simulador em `localhost:8090`.

```bash
base=http://localhost:8000
admin=http://localhost:8090
ticket='{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
dia='{"start":"2026-08-01","end":"2026-08-01"}'

post() {
  curl -sS --max-time 35 -H 'Content-Type: application/json' -d "$2" \
    -w '%{stderr}HTTP %{http_code}; primeiro byte %{time_starttransfer}s; total %{time_total}s; %{content_type}\n' \
    "$base/$1"
}

calls() {
  curl -fsS "$admin/admin/calls?last=${1:-50}"
}

curl -fsS "$base/health"
post tickets/classification "$ticket"
post tickets/extraction "$ticket"
post tickets/reply-suggestion "$ticket" | jq '{ticket_id, caracteres: (.suggestion | length)}'
post reports/topics "$dia" | jq '{start, end, total_tickets, temas: (.topics | length)}'
calls 4 | jq -c '.[]'
```

| Feature | Status e tempo total pela borda | Resultado observado | Registro de inferência |
|---|---|---|---|
| F1 — Classificação | `200` em 1,083 s | `delivery`, prioridade `high` | `ebe49bf149c6`, OpenAI `gpt-fake-large`, 1.078 ms |
| F2 — Sugestão | `200` em 15,968 s | Sugestão de 2.424 caracteres | `8cfc0c7b1b1c`, Anthropic `claude-fake-large`, 15.951 ms |
| F3 — Relatório de um dia | `200` em 9,821 s | 137 tickets distribuídos em 15 temas | `fb02ba738a3c`, Anthropic `claude-fake-large`, 9.803 ms |
| F4 — Extração | `200` em 1,082 s | Pedido `#481516`, produto `null` | `2fd2b9068e06`, OpenAI `gpt-fake-large`, 1.076 ms |

### A sugestão deixa o atendente esperando

Na chamada de F2 acima, o primeiro byte chegou em **15,968437 s** e a resposta inteira terminou em **15,968464 s**, com `Content-Type: application/json`. O registro `8cfc0c7b1b1c` confirmou `stream: false` e 606 tokens gerados. Na v1, a rota em `app/helpdesk/main.py:20–22` chama `suggestion.suggest` em `suggestion.py:5–7`, que espera o texto completo retornado por `llm.call_anthropic` em `llm.py:20–26` antes de construir o JSON.

### A falha de um provider afeta duas features

```bash
curl -fsS -H 'Content-Type: application/json' \
  -d '{"provider":"anthropic","mode":"error_500"}' "$admin/admin/failures"
post tickets/reply-suggestion "$ticket"
post reports/topics "$dia"
post tickets/classification "$ticket"
post tickets/extraction "$ticket"
calls 8 | jq -c '.[]'
curl -fsS -H 'Content-Type: application/json' \
  -d '{"provider":"anthropic","mode":"normal"}' "$admin/admin/failures"
```

F2 e F3 devolveram `500 Internal Server Error` em **1,254 s** e **1,436 s**, respectivamente. O simulador registrou três tentativas de F2 (`dddd94fc7bdb`, `64a439f4b690`, `e49a57e0df93`) e três de F3 (`60046b6e2d41`, `81209b43ea97`, `e24df95f03af`), todas em `claude-fake-large`, com status `500` e sem tokens de saída. F1 e F4 continuaram retornando `200` em cerca de 1,081 s cada, com uma chamada à OpenAI por rota. Na v1, `suggestion.py:5–7` e `report.py:13–22` chamam a Anthropic via `llm.py:8–26`. O erro do SDK chega à rota após as tentativas padrão.

### O relatório mensal estoura o timeout e continua usando tokens

```bash
inicio=$(date -u +%Y-%m-%dT%H:%M:%S)
post reports/topics '{"start":"2026-08-01","end":"2026-08-31"}'

relatorio_calls() {
  calls 100 | jq -c --arg inicio "$inicio" '
    [.[] | select(.task == "topics" and .ts >= $inicio)] |
    {lotes_registrados: length,
     lotes_concluidos: (map(select(.duration_ms != null)) | length),
     tokens_saida_concluidos: (map(.output_tokens // 0) | add),
     ultimas: .[:3]}'
}

relatorio_calls
sleep 20
relatorio_calls
```

A borda devolveu **`504 Gateway Time-out` em 30,034 s**. Imediatamente depois, `/admin/calls` mostrava 4 lotes iniciados, 3 concluídos e 1.083 tokens de saída. Vinte segundos depois, eram 6 iniciados, 5 concluídos e 1.777 tokens de saída. Por exemplo, o lote `f54288e42f8e` começou após o `504` e terminou com `200` e 357 tokens de saída. O cliente já tinha recebido o erro quando o servidor iniciou novas chamadas.

Na v1, o handler em `app/helpdesk/main.py:30–32` aguarda o relatório inteiro. Em `report.py:11–26`, o serviço divide os 5.000 tickets em 34 lotes de até 150, tamanho definido em `config.py:17–18`, e faz uma chamada por lote em sequência. A borda encerra a espera após 30 segundos e a aplicação continua processando os lotes após a desconexão. [Timeout da borda](edge/nginx.conf#L18-L22)

### A troca de modelo exige reconstruir a aplicação

Para isolar o experimento, a alteração em `config.py` foi feita numa cópia temporária de `app/`. O simulador permaneceu em execução durante toda a troca.

```bash
teste=$(mktemp -d)
cp -a app "$teste/app"
sed -i 's/^CLASSIFICATION_MODEL = "gpt-fake-large"$/CLASSIFICATION_MODEL = "gpt-fake-mini"/' \
  "$teste/app/helpdesk/config.py"
diff -u app/helpdesk/config.py "$teste/app/helpdesk/config.py" || [ "$?" -eq 1 ]

classificar() {
  curl -fsS --retry 12 --retry-all-errors --retry-delay 1 --max-time 3 "$base/health" >/dev/null
  post tickets/classification "$ticket"
  calls 50 | jq -c '[.[] | select(.task == "classify")][0]'
  docker inspect --format 'container={{.Id}} image={{.Image}}' "$(docker compose ps -q app)"
}

classificar
arquivos=(-f compose.yaml)
if [ -f compose.override.yaml ]; then
  arquivos+=(-f compose.override.yaml)
fi
printf 'services:\n  app:\n    build:\n      context: "%s"\n' "$teste/app" |
  docker compose "${arquivos[@]}" -f - up -d --build --wait --no-deps app
classificar

docker compose up -d --build --wait --no-deps app
classificar
rm -rf -- "$teste"
```

| Etapa | Status e tempo pela borda | Registro em `/admin/calls` | Imagem da aplicação |
|---|---|---|---|
| Cópia editada, antes do build | `200` em 1,082 s | `accf1ed799d7`, `gpt-fake-large` | `7cc9b43fc037` |
| Após reconstruir e recriar `app` | `200` em 0,399 s | `d24d8144b4c9`, `gpt-fake-mini` | `7a70ad2a4318` |
| Após restaurar a imagem original | `200` em 1,100 s | `49cf8d0c312f`, `gpt-fake-large` | `7cc9b43fc037` |

A reconstrução e a recriação para testar a cópia levaram **14 s**. As três chamadas retornaram `delivery` e `high`. Na v1, `classification.py:10–15` lê o modelo físico de `config.py:9–13`, e o Dockerfile inclui esse módulo na imagem. O novo modelo apareceu no simulador somente após a nova imagem entrar em execução. [Dockerfile](app/Dockerfile#L4-L6)

## Como rodar

Execute na raiz do repositório com Docker e Docker Compose.

```bash
[ -f .env ] || cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://localhost:8000/health
```

O Compose inicia o gateway e o PostgreSQL e provisiona a chave virtual antes de subir a aplicação. Os comandos do diagnóstico usam `curl` e `jq`. Com o Compose em execução, o simulador em modo normal e sem chamadas concorrentes, execute a suíte da versão atual com Python 3, na raiz do repositório.

```bash
python3 -m unittest discover -s tests/characterization -v
```

A suíte usa a biblioteca padrão do Python. Ela compara as respostas pela borda em `localhost:8000`, incluindo os erros de entrada, o texto integral reconstruído do SSE e o JSON final do relatório. Também exercita o mês de 5.000 tickets e os cenários de indisponibilidade e interrupção do stream. As tags `v1-coupled` e `v2-decoupled` preservam a suíte original de oito casos.

### Falha de DNS durante o build

Se a subida falhar durante o `pip install` com `Temporary failure in name resolution`, o build do Docker não conseguiu resolver o endereço do índice de pacotes. Na validação em um clone limpo, isso ocorreu ao instalar `fastapi` na imagem de `provider-fake`.

Para contornar essa falha, crie um `compose.override.yaml` local ao lado de `compose.yaml`. Se já houver um override, acrescente `build.network: host` aos dois serviços abaixo.

```yaml
services:
  provider-fake:
    build:
      network: host

  app:
    build:
      network: host
```

O override usa a rede do host somente durante o build dessas duas imagens. Com o `.env` preparado como acima, repita a subida e confira a saúde da aplicação.

```bash
docker compose -f compose.yaml -f compose.override.yaml up -d --build --wait
curl -fsS http://localhost:8000/health
```

Com esse contorno, `/health` respondeu HTTP `200` com `{"status":"ok"}` logo após a subida.

### Medir o acoplamento

Para reproduzir as medições, rode o script desta branch sobre um checkout de cada tag e sobre a versão atual da aplicação.

```bash
metricas_venv=$(mktemp -d)
python3 -m venv "$metricas_venv"
"$metricas_venv/bin/python" -m pip install -r metrics/requirements.txt

for versao in v1-coupled v2-decoupled; do
  checkout=$(mktemp -d)
  git worktree add --detach "$checkout" "$versao"
  "$metricas_venv/bin/python" metrics/measure.py "$checkout/app/helpdesk" "$versao"
  git worktree remove "$checkout"
done
"$metricas_venv/bin/python" metrics/measure.py app/helpdesk main
```

O script recebe o caminho de `app/helpdesk/` e o nome da medição. Ele grava o CSV e o gráfico SVG em `metrics/results/`. A análise é estática e roda sem subir o helpdesk.

## Métrica

A [medição da v1](metrics/results/v1-coupled.csv) encontrou nove componentes, todos com abstração `A = 0,00`. No [gráfico A × I](metrics/results/v1-coupled.svg), os três módulos na zona de dor têm causas diferentes.

| Componente | Ca | Ce | I | D | Leitura |
|---|---:|---:|---:|---:|---|
| `config` | 6 | 0 | 0,00 | 1,00 | Seis módulos dependem da configuração que reúne modelos físicos, credenciais e parâmetros do relatório. |
| `llm` | 4 | 1 | 0,20 | 0,80 | As quatro features dependem do cliente concreto que integra diretamente os provedores. |
| `schemas` | 5 | 0 | 0,00 | 1,00 | Cinco módulos compartilham os tipos concretos de entrada e saída. |

Na [medição da v2](metrics/results/v2-decoupled.csv), `config` e `llm` deram lugar à configuração do gateway, à porta `CompletionGateway` (`A = 1,00`, `D = 0,00`) e ao [cliente HTTP](app/helpdesk/gateway_client.py) (`Ca = 1`, `I = 0,50`). Somente `main` importa esse cliente. As quatro features ficaram fora da zona de dor. [Gráfico da v2](metrics/results/v2-decoupled.svg)

Na [medição da main](metrics/results/main.csv), o coordenador `report_jobs` entrou com `I = 0,75` e `D = 0,25`. As quatro features e o adaptador continuam fora da zona de dor. `schemas` e `tickets` permanecem em `D = 1,00` pelas características estáveis dos tipos do contrato e da leitura da base fixa. [Gráfico da main](metrics/results/main.svg) · [ADR de leitura da métrica](docs/adr/0004-leitura-da-metrica.md)

## Tabela de capacidades

| Capacidade lógica | Feature | Primário | Fallback técnico | Último recurso | Máximo de tentativas por destino |
|---|---|---|---|---|---|
| `ticket-classification` | F1 — Classificação | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | OpenAI `gpt-fake-mini` | 2 / 2 / 2 |
| `reply-suggestion` | F2 — Sugestão | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | OpenAI `gpt-fake-mini` | 2 / 2 / 2 |
| `topics-report` | F3 — Relatório | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | OpenAI `gpt-fake-mini` | 2 / 2 / 2 |
| `order-extraction` | F4 — Extração | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | Erro explícito | 2 / 2 / — |

O gateway centraliza retry e fallback. Erros transitórios de servidor e `429` admitem uma repetição com backoff mínimo de 1 s por destino. Após um timeout, o roteador avança para o próximo destino. A configuração dos timeouts por capacidade está em [`gateway/config.yaml`](gateway/config.yaml).

## Tabela de fallback

| Feature | Resultado quando os dois modelos `large` falham |
|---|---|
| F1 — Classificação | `200` com categoria e prioridade geradas pelo `mini`. |
| F2 — Sugestão | `200` com trechos de uma sugestão mais curta via SSE, editável pelo atendente. |
| F3 — Relatório | `202` na aceitação, com os lotes afetados gerados pelo `mini`. Ao concluir, o status retorna `303` e o resultado retorna `200`. Se todos os destinos falharem, o status retorna `200` com `state: failed` e `reason`. |
| F4 — Extração | `503` com `{"detail":"Capacidade de IA indisponível"}`. |

A política e a comparação do simulador por feature estão no [ADR de fallback](docs/adr/0002-politica-de-fallback.md).

## Fluxos

### F1 e F4 — Resposta completa

As duas rotas retornam o JSON completo. Em caso de indisponibilidade da capacidade, o cliente recebe um erro HTTP explícito.

```bash
base=http://localhost:8000
ticket='{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'

curl -fsS "$base/tickets/classification" -H 'Content-Type: application/json' -d "$ticket"
curl -fsS "$base/tickets/extraction" -H 'Content-Type: application/json' -d "$ticket"
```

### F2 — Streaming SSE

```bash
curl -fsSN "$base/tickets/reply-suggestion" -H 'Content-Type: application/json' -d "$ticket"
```

Cada mensagem `data` traz um `chunk` de texto. O evento `end` identifica o ticket ao final da sugestão. Se a geração for interrompida, o evento `error` traz `ticket_id` e `message`. Na medição com `curl -N`, o primeiro trecho chegou em 0,852 s, e a sugestão completa chegou em 18,032 s.

### F3 — Aceitação assíncrona e consulta de status

```bash
report_headers=$(mktemp)
curl -fsS "$base/reports/topics" -H 'Content-Type: application/json' \
  -d '{"start":"2026-08-01","end":"2026-08-31"}' -D "$report_headers" -o /dev/null
cat "$report_headers"
status_path=$(awk 'tolower($1) == "location:" { gsub(/\r/, "", $2); print $2 }' "$report_headers")
rm -- "$report_headers"

curl -isS "$base$status_path"
curl -fsSL "$base$status_path"
```

O POST devolve `202`, a URL de status em `Location` e `Retry-After: 2`. Consulte o status a cada dois segundos. A resposta `200` informa `pending`, `running` ou `failed`. Durante o processamento, `progress` mostra os tickets processados e o total. Uma falha tem `reason`. A conclusão retorna `303` para a URL do resultado, que `curl -L` segue. Um ID desconhecido retorna `404`. A URL de resultado de um trabalho conhecido sem resultado disponível retorna `409`.

Na suíte pela borda, o mês foi aceito em 0,002 s e o relatório dos 5.000 tickets foi obtido em 40,112 s. O simulador registrou 34 chamadas `topics` bem-sucedidas. As decisões sobre execução e limites estão no [ADR de fluxos](docs/adr/0003-fluxos-de-execucao.md).

## Troca de modelo

Em [`gateway/config.yaml`](gateway/config.yaml), localize a entrada de `ticket-classification` em `model_list`. Dentro de `litellm_params`, troque `<<: *openai-large` por `<<: *openai-mini`. O perfil seleciona o modelo, a credencial do provedor e o preço. O comando abaixo reinicia apenas o gateway, espera a saúde do serviço e compara a identidade e o horário de início do contêiner da aplicação.

```bash
app_antes=$(docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$(docker compose ps -q app)")
docker compose restart gateway
docker compose up -d --no-deps --wait gateway

curl -fsS http://localhost:8000/tickets/classification \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
curl -fsS 'http://localhost:8090/admin/calls?last=1' | jq '.[0] | {task, model, status}'
test "$app_antes" = "$(docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$(docker compose ps -q app)")"
```

O registro da classificação deve mostrar `gpt-fake-mini`. Para restaurar o primário, volte para `<<: *openai-large` e execute `docker compose restart gateway` de novo.

## Roteiro de governança

A chave virtual `HELPDESK_GATEWAY_KEY` usa orçamento de US$ 50 em 30 dias e limite de 120 requisições por minuto. Execute o comando abaixo no ambiente local com o simulador em modo normal e sem chamadas concorrentes.

```bash
docker compose exec -T gateway python /app/helpdesk-gateway/keys.py demo
```

O roteiro usa chaves temporárias. A primeira tem orçamento de US$ 0,0002. Na validação, duas inferências acumularam US$ 0,00031500 e o gateway recusou a seguinte com `429`. A segunda chave tem limite de uma requisição por minuto. A primeira inferência retornou `200` e a seguinte recebeu `429`. Para cada recusa o roteiro verifica que a contagem e o registro mais recente em `/admin/calls` continuam iguais. [ADR de governança](docs/adr/0001-governanca-do-gateway.md)

## Mapa de decisões

O [plano de refatoração](docs/refactoring-plan.md) reúne o piloto, a revisão pela métrica e a validação da v2.

| ADR | Nível | Decisão |
|---|---|---|
| [0001 — Governança do gateway](docs/adr/0001-governanca-do-gateway.md) | solução | Usar chaves virtuais com gasto persistido e provisionamento automático. |
| [0002 — Política de fallback](docs/adr/0002-politica-de-fallback.md) | solução | Priorizar equivalência entre provedores e permitir degradação de acordo com o risco da feature. |
| [0003 — Fluxos de execução](docs/adr/0003-fluxos-de-execucao.md) | solução | Usar resposta síncrona, SSE ou consulta de status segundo as necessidades de quem consome cada feature. |
| [0004 — Leitura da métrica](docs/adr/0004-leitura-da-metrica.md) | software | Manter a régua fixa e justificar as exceções de `schemas` e `tickets`. |
| [0005 — Posição do gateway](docs/adr/0005-posicao-do-gateway.md) | solução | Operar o LiteLLM Proxy entre a aplicação e os provedores no Compose. |
| [0006 — Capacidades lógicas](docs/adr/0006-capacidades-logicas.md) | solução | Mapear cada capacidade do helpdesk para seus destinos físicos no gateway. |
| [0007 — Orçamento do helpdesk](docs/adr/0007-orcamento-do-helpdesk.md) | corporativa | Atribuir à integração de IA do helpdesk uma cota de US$ 50 por 30 dias. |
