import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException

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
        try:
            with urlopen(request, timeout=26) as response:
                result = json.load(response)
        except HTTPError as error:
            error.close()
            if error.code == 429:
                raise HTTPException(status_code=429, detail="Limite de uso da IA atingido") from error
            raise HTTPException(status_code=503, detail="Capacidade de IA indisponível") from error
        except (URLError, TimeoutError) as error:
            raise HTTPException(status_code=503, detail="Capacidade de IA indisponível") from error
        return result["choices"][0]["message"]["content"]
