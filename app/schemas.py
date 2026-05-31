from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


ChartType = Literal["bar", "line", "pie", "doughnut", "scatter", "table"]


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, description="Pregunta en lenguaje natural")
    max_attempts: int | None = Field(None, ge=1, le=5)


class ChartHint(BaseModel):
    chart_type: ChartType = "bar"
    x_column: str | None = None
    y_columns: list[str] = []
    title: str | None = None


class AgentTrace(BaseModel):
    attempt: int
    sql: str
    error: str | None = None


class AskResponse(BaseModel):
    question: str
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    chart: ChartHint
    explanation: str
    attempts: list[AgentTrace]


class SqlExecRequest(BaseModel):
    sql: str


class SqlExecResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int


class HealthResponse(BaseModel):
    app: str
    ollama_reachable: bool
    ollama_model: str
    ollama_base_url: str
    tables: list[str]


class SchemaResponse(BaseModel):
    description: str
    tables: list[dict[str, Any]]


class SamplesResponse(BaseModel):
    questions: list[str]
