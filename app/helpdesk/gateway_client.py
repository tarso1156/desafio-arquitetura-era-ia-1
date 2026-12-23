import json
from urllib.request import Request, urlopen

from .ports import CompletionGateway


class GatewayClient(CompletionGateway):
    def __init__(self, base_url: str, api_key: str):
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._api_key = api_key

    def complete(self, capability: str, prompt: str) -> str:
        payload = {
            "model": capability,
            "messages": [{"role": "user", "content": prompt}],
        }
        request = Request(
            self._url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
        return result["choices"][0]["message"]["content"]
