import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from . import classification, extraction, suggestion
from .gateway_client import GatewayClient
from .report_jobs import ReportJobs
from .schemas import Classification, OrderData, PeriodInput, TicketInput, TopicsReport


gateway = GatewayClient(os.environ["GATEWAY_BASE_URL"], os.environ["GATEWAY_API_KEY"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    jobs = app.state.report_jobs = ReportJobs(gateway)
    try:
        yield
    finally:
        await jobs.close()


app = FastAPI(title="Helpdesk", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    return classification.classify(ticket, gateway)


@app.post("/tickets/reply-suggestion", response_class=StreamingResponse)
def suggest_reply(ticket: TicketInput):
    return StreamingResponse(
        suggestion.suggest(ticket, gateway),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extraction.extract(ticket, gateway)


@app.post("/reports/topics", status_code=202, response_class=Response)
async def start_report(period: PeriodInput, request: Request):
    job_id = request.app.state.report_jobs.submit(period)
    return Response(
        status_code=202,
        headers={"Location": f"/reports/topics/status/{job_id}", "Retry-After": "2"},
    )


@app.get("/reports/topics/status/{job_id}")
async def report_status(job_id: str, request: Request):
    job = request.app.state.report_jobs.get(job_id)
    headers = {"Cache-Control": "no-store"}
    if job.state == "done":
        return RedirectResponse(f"/reports/topics/{job_id}", status_code=303, headers=headers)

    status = {"state": job.state}
    if job.state == "failed":
        status["reason"] = job.reason
    elif job.progress is not None:
        status["progress"] = job.progress
    return JSONResponse(status, headers=headers)


@app.get("/reports/topics/{job_id}")
async def report_result(job_id: str, request: Request) -> TopicsReport:
    job = request.app.state.report_jobs.get(job_id)
    if job.result is None:
        raise HTTPException(status_code=409, detail="Relatório ainda indisponível")
    return job.result
