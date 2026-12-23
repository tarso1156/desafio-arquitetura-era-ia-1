from typing import Protocol


class CompletionGateway(Protocol):
    def complete(self, capability: str, prompt: str) -> str: ...
