from collections.abc import Iterator
from typing import Protocol


class CompletionGateway(Protocol):
    def complete(self, capability: str, prompt: str, *, timeout: float) -> str: ...


class StreamingGateway(Protocol):
    def stream(self, capability: str, prompt: str, *, timeout: float) -> Iterator[str]: ...
