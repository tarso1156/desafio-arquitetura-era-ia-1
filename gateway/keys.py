"""Provision the Helpdesk key or demonstrate the gateway's budget and RPM limits."""

import argparse
from hashlib import sha256
import json
import os
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GATEWAY_URL = os.getenv("GATEWAY_URL", "http://127.0.0.1:4000")
PROVIDER_CALLS = "http://provider-fake:8090/admin/calls?last=5000"
CAPABILITIES = ["ticket-classification", "reply-suggestion", "topics-report", "order-extraction"]
DEMO_REQUEST = {
    "model": "ticket-classification",
    "messages": [{
        "role": "user",
        "content": "TASK: classify\nMeu pedido #481516 não chegou e já passou do prazo, urgente",
    }],
}


def request_json(url, *, key=None, payload=None):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data=data, headers=headers)
    try:
        response = urlopen(request, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def admin_request(path, payload=None):
    return request_json(
        f"{GATEWAY_URL}{path}",
        key=os.environ["LITELLM_MASTER_KEY"],
        payload=payload,
    )


def require_ok(status, body):
    if status != 200:
        raise RuntimeError(f"Requisição de administração recusada com HTTP {status}")
    return body


def key_info(key):
    # The raw key stays out of the gateway's URL and access logs.
    query = urlencode({"key": sha256(key.encode("utf-8")).hexdigest()})
    return admin_request(f"/key/info?{query}")


def bootstrap():
    key = os.environ["HELPDESK_GATEWAY_KEY"]
    if key == os.environ["LITELLM_MASTER_KEY"]:
        raise RuntimeError("A chave da aplicação deve ser diferente da chave administrativa")

    status, body = key_info(key)
    if status == 404:
        status, body = admin_request("/key/generate", {
            "key": key,
            "key_alias": "helpdesk-app",
            "key_type": "llm_api",
            "models": CAPABILITIES,
            "max_budget": 50,
            "budget_duration": "30d",
            "rpm_limit": 120,
        })
    require_ok(status, body)
    print("Chave de inferência do helpdesk provisionada.")


def provider_snapshot():
    status, body = request_json(PROVIDER_CALLS)
    if status != 200:
        raise RuntimeError(f"Não foi possível ler /admin/calls: HTTP {status}")
    return len(body), body[0]["id"] if body else None


def wait_for_spend(key, previous):
    deadline = monotonic() + 20
    while monotonic() < deadline:
        spend = require_ok(*key_info(key))["info"]["spend"]
        if spend > previous:
            return spend
        sleep(0.25)
    raise RuntimeError("O gateway não contabilizou custo para a inferência")


def check_limit(name, policy, markers):
    key = require_ok(*admin_request("/key/generate", {
        "key_type": "llm_api",
        "models": [DEMO_REQUEST["model"]],
        **policy,
    }))["key"]
    try:
        spend = 0
        accepted = 0
        for _ in range(5):
            before = provider_snapshot()
            status, body = request_json(
                f"{GATEWAY_URL}/v1/chat/completions", key=key, payload=DEMO_REQUEST
            )
            after = provider_snapshot()
            if status == 200:
                accepted += 1
                if after[1] == before[1]:
                    raise RuntimeError("A requisição aceita não chegou ao simulador")
                if "max_budget" in policy:
                    spend = wait_for_spend(key, spend)
                    print(f"{name}: HTTP 200, gasto acumulado de US$ {spend:.8f}")
                else:
                    print(f"{name}: HTTP 200 antes de atingir o limite")
                continue

            error = json.dumps(body).lower()
            if not accepted or status != 429 or not any(marker in error for marker in markers):
                raise RuntimeError(f"{name}: resposta inesperada do gateway (HTTP {status})")
            if before != after:
                raise RuntimeError(f"{name}: a recusa alterou /admin/calls")
            print(f"{name}: HTTP {status}, chamadas em /admin/calls: {before[0]} → {after[0]}")
            return
        raise RuntimeError(f"{name}: o gateway aceitou todas as requisições")
    finally:
        require_ok(*admin_request("/key/delete", {"keys": [key]}))


def demo():
    check_limit("Orçamento", {"max_budget": 0.0002}, ("budget",))
    check_limit("Limite de requisições", {"rpm_limit": 1}, ("rate", "rpm"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["bootstrap", "demo"])
    if parser.parse_args().action == "bootstrap":
        bootstrap()
    else:
        demo()
