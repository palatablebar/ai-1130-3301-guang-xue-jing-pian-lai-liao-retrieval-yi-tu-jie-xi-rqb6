from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import JsonValue

from . import __version__
from .allocation import STAGE as ALLOCATION_STAGE
from .allocation import allocate, inspect_allocation
from .documents import DocumentError, read_scenario
from .receipt import verify
from .workflow import STAGES, WorkflowError, probe, run


app = FastAPI(title="光学镜片来料检索意图解析", version=__version__)


@app.exception_handler(WorkflowError)
async def workflow_error(request, error):
    status = 404 if error.code == "UNKNOWN_STAGE" else 422
    return JSONResponse(status_code=status, content={"detail": error.as_dict()})


@app.get("/healthz", tags=["服务"])
def health():
    return {"status": "ready", "version": __version__}


@app.get("/api/scenarios/{name}", tags=["业务单据"])
def scenario(name: Literal["regular", "exception", "urgent"]):
    try:
        values = read_scenario(name)
    except DocumentError as error:
        raise HTTPException(503, str(error)) from error
    return {"case": name, "values": values}


@app.get("/api/demo/{name}", tags=["业务裁决"])
def demo(name: Literal["regular", "exception", "urgent"]):
    document = scenario(name)["values"]
    report = allocate(document) if name == "urgent" else run(document)
    return {key: report[key] for key in ("result", "receipt_sha256")}


@app.post("/api/run", tags=["业务裁决"])
def resolve(document: dict[str, JsonValue], stop_at: str | None = None):
    if "batches" in document or "stock" in document:
        if stop_at is not None:
            raise WorkflowError("UNKNOWN_STAGE", stop_at)
        return allocate(document)
    return run(document, stop_at=stop_at)


@app.post("/api/verify", tags=["业务裁决"])
def check_receipt(document: dict[str, dict[str, JsonValue]]):
    try:
        return verify(document.get("receipt", {}), document.get("source"))
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise HTTPException(422, "决策单格式错误") from error


def register_stage(name, module):
    def inspect(document: dict[str, dict[str, JsonValue] | None]):
        return probe(name, document.get("values"))

    app.get(f"/api/{name}/schema", name=name + "_schema", tags=[name])(module.schema)
    app.post(f"/api/{name}/inspect", name=name + "_inspect", tags=[name])(inspect)


for stage, service in STAGES.items():
    register_stage(stage, service)


def register_allocation():
    from .stock_allocation import service

    def inspect(document: dict[str, dict[str, JsonValue] | None]):
        return inspect_allocation(document.get("values"))

    app.get(f"/api/{ALLOCATION_STAGE}/schema", name="stock_allocation_schema", tags=["库存分配"])(service.schema)
    app.post(f"/api/{ALLOCATION_STAGE}/inspect", name="stock_allocation_inspect", tags=["库存分配"])(inspect)


register_allocation()


if 0:
    web = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=web), name="static")

    @app.get("/", include_in_schema=False)
    def workbench():
        return FileResponse(web / "index.html")
