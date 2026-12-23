import json
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPException as HTTPProtocolError
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fastapi import HTTPException

from .ports import CompletionGateway, StreamingGateway


class GatewayClient(CompletionGateway, StreamingGateway):
    def __init__(self, base_url: str, api_key: str):
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._api_key = api_key

    @contextmanager
    def _request(self, capability: str, prompt: str, *, stream: bool, timeout: float):
        payload = {
            "model": capability,
            "messages": [{"role": "user", "content": prompt}],
            "stream": stream,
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
            with urlopen(request, timeout=timeout) as response:
                yield response
        except HTTPError as error:
            error.close()
            if error.code == 429:
                raise HTTPException(status_code=429, detail="Limite de uso da IA atingido") from error
            raise HTTPException(status_code=503, detail="Capacidade de IA indisponível") from error
        except (OSError, HTTPProtocolError) as error:
            raise HTTPException(status_code=503, detail="Capacidade de IA indisponível") from error

    def complete(self, capability: str, prompt: str, *, timeout: float) -> str:
        with self._request(capability, prompt, stream=False, timeout=timeout) as response:
            return json.load(response)["choices"][0]["message"]["content"]

    def stream(self, capability: str, prompt: str, *, timeout: float) -> Iterator[str]:
        finished = False
        with self._request(capability, prompt, stream=True, timeout=timeout) as response:
            for raw_line in response:
                line = raw_line.strip()
                if line == b"event: error":
                    break
                if not line.startswith(b"data:"):
                    continue

                data = line.removeprefix(b"data:").strip()
                if data == b"[DONE]":
                    if finished:
                        return
                    break
                try:
                    frame = json.loads(data)
                except ValueError as error:
                    raise HTTPException(status_code=503, detail="Stream inválido do gateway") from error
                if frame.get("error"):
                    break
                for choice in frame.get("choices", []):
                    if choice.get("finish_reason") in {"stop", "length"}:
                        finished = True
                    chunk = choice.get("delta", {}).get("content")
                    if chunk:
                        yield chunk

        raise HTTPException(status_code=503, detail="Stream interrompido pelo gateway")
