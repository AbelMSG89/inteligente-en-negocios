from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect

from app.agent import answer_question, ollama_is_reachable
from app.config import PROJECT_ROOT, settings
from app.database import (
    SAMPLE_QUESTIONS,
    engine,
    init_db,
    run_readonly_sql,
    schema_description,
)
from app.schemas import (
    AskRequest,
    AskResponse,
    HealthResponse,
    SamplesResponse,
    SchemaResponse,
    SqlExecRequest,
    SqlExecResponse,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "API REST que traduce preguntas de negocio en lenguaje natural a SQL, "
        "ejecuta la consulta y devuelve datos listos para graficar. "
        "Usa Ollama como motor LLM local."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse, tags=["meta"])
async def health() -> HealthResponse:
    reachable = await ollama_is_reachable()
    inspector = inspect(engine)
    return HealthResponse(
        app=settings.app_name,
        ollama_reachable=reachable,
        ollama_model=settings.ollama_model,
        ollama_base_url=settings.ollama_base_url,
        tables=inspector.get_table_names(),
    )


@app.get("/api/schema", response_model=SchemaResponse, tags=["meta"])
async def get_schema() -> SchemaResponse:
    inspector = inspect(engine)
    tables = []
    for table in inspector.get_table_names():
        fks = {fk["constrained_columns"][0]: fk for fk in inspector.get_foreign_keys(table)}
        cols = []
        for col in inspector.get_columns(table):
            entry = {
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": col.get("nullable", True),
            }
            if col["name"] in fks:
                entry["references"] = (
                    f"{fks[col['name']]['referred_table']}."
                    f"{fks[col['name']]['referred_columns'][0]}"
                )
            cols.append(entry)
        tables.append({"name": table, "columns": cols})
    return SchemaResponse(description=schema_description(), tables=tables)


@app.get("/api/samples", response_model=SamplesResponse, tags=["meta"])
async def samples() -> SamplesResponse:
    return SamplesResponse(questions=SAMPLE_QUESTIONS)


@app.post("/api/ask", response_model=AskResponse, tags=["agent"])
async def ask(body: AskRequest) -> AskResponse:
    if not await ollama_is_reachable():
        raise HTTPException(
            status_code=503,
            detail=(
                f"No se puede contactar Ollama en {settings.ollama_base_url}. "
                "Inicia Ollama y descarga el modelo configurado."
            ),
        )
    try:
        result = await answer_question(body.question, max_attempts=body.max_attempts)
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error inesperado: {exc}") from exc

    return AskResponse(
        question=body.question,
        sql=result.sql,
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        chart=result.chart,
        explanation=result.explanation,
        attempts=result.attempts,
    )


@app.post("/api/sql", response_model=SqlExecResponse, tags=["agent"])
async def execute_sql(body: SqlExecRequest) -> SqlExecResponse:
    try:
        result = run_readonly_sql(body.sql, limit=settings.max_rows_returned)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return SqlExecResponse(**result)


EXAMPLE_DIR = PROJECT_ROOT / "example"
if EXAMPLE_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(EXAMPLE_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        index_file = EXAMPLE_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"message": "Front-end no encontrado en example/."})


def run() -> None:
    """Entry point used by the bi-serve script."""
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=9000, reload=False)


if __name__ == "__main__":
    run()
