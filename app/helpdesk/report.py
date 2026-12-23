import asyncio
import json
from collections.abc import Callable
from concurrent.futures import Executor

from . import tickets
from .ports import CompletionGateway
from .schemas import PeriodInput, Topic, TopicsReport

TICKETS_PER_CALL = 150


def _summarize(batch: list[dict], gateway: CompletionGateway) -> list[dict]:
    content = "\n".join(f"[{ticket['id']}] {ticket['text']}" for ticket in batch)
    text = gateway.complete("topics-report", f"TASK: topics\n{content}", timeout=26)
    return json.loads(text)["topics"]


async def topics(
    period: PeriodInput,
    gateway: CompletionGateway,
    executor: Executor,
    progress: Callable[[int, int], None],
) -> TopicsReport:
    loop = asyncio.get_running_loop()
    selected = await loop.run_in_executor(executor, tickets.in_period, period.start, period.end)
    total = len(selected)
    batches = [selected[first:first + TICKETS_PER_CALL] for first in range(0, total, TICKETS_PER_CALL)]
    processed = 0
    progress(processed, total)

    async def summarize(batch: list[dict]) -> list[dict]:
        nonlocal processed
        items = await loop.run_in_executor(executor, _summarize, batch, gateway)
        processed += len(batch)
        progress(processed, total)
        return items

    answers = []
    if batches:
        # Uma falha no primeiro lote encerra o relatório antes de disparar os demais.
        answers.append(await summarize(batches[0]))
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(summarize(batch)) for batch in batches[1:]]
        answers.extend(task.result() for task in tasks)

    totals: dict[str, dict] = {}
    for answer in answers:
        for item in answer:
            current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
            current["count"] += item["count"]
            current["examples"] = (current["examples"] + item["examples"])[:3]

    items = [Topic(topic=name, **data) for name, data in totals.items()]
    items.sort(key=lambda t: (-t.count, t.topic))
    return TopicsReport(start=period.start, end=period.end, total_tickets=total, topics=items)
