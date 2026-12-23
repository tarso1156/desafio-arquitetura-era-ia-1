import json
from collections.abc import Iterator

from fastapi import HTTPException

from .ports import StreamingGateway
from .schemas import TicketInput


def _event(data: dict[str, str], name: str | None = None) -> str:
    event = f"event: {name}\n" if name else ""
    return f"{event}data: {json.dumps(data, ensure_ascii=False)}\n\n"


def suggest(ticket: TicketInput, gateway: StreamingGateway) -> Iterator[str]:
    try:
        for chunk in gateway.stream("reply-suggestion", f"TASK: suggest\n{ticket.text}", timeout=14):
            yield _event({"chunk": chunk})
    except HTTPException:
        yield _event({"ticket_id": ticket.ticket_id, "message": "A geração foi interrompida"}, "error")
    else:
        yield _event({"ticket_id": ticket.ticket_id}, "end")
