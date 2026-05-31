from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from app.config import settings
from app.database import run_readonly_sql, schema_description
from app.schemas import AgentTrace, ChartHint


SQL_SYSTEM_PROMPT = """Eres un analista de datos experto en SQL para SQLite.
Tu tarea: convertir una pregunta de negocio en español a UNA sola consulta SQL SELECT válida para SQLite.

Reglas estrictas:
- SOLO devuelve la consulta SQL, sin explicaciones, sin comentarios, sin markdown.
- NUNCA uses INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, REPLACE, TRUNCATE, ATTACH, PRAGMA.
- Usa los nombres EXACTOS de tablas y columnas que aparecen en el esquema.
- Cuando agregues columnas, usa alias claros y descriptivos en snake_case (ej: AS ventas_totales).
- Cuando la pregunta involucre fechas relativas (último trimestre, año pasado, últimos 12 meses), usa funciones de SQLite como date('now', '-3 months') o strftime('%Y-%m', sale_date).
- Limita los resultados a un máximo razonable (LIMIT 100) cuando la pregunta no especifique cantidad.
- Si haces GROUP BY por una expresión (ej. strftime('%Y-%m', sale_date)), INCLUYE esa expresión en el SELECT con un alias claro (ej. AS mes). De lo contrario las filas no se podrán leer.
- Cuando agrupes por mes ordena por la columna de mes ascendente.

Relaciones clave entre tablas (úsalas exactamente así):
- Una venta (sales) pertenece a un cliente (sales.customer_id = customers.id), y el cliente tiene una región (customers.region_id = regions.id). NO existe sales.region_id; para obtener la región de una venta debes pasar por customers.
- El gasto en marketing está en marketing_spend, ligado a una campaña (marketing_spend.campaign_id = marketing_campaigns.id), y la campaña tiene una región (marketing_campaigns.region_id = regions.id). NO existe marketing_spend.region_id.
- Para comparar ventas vs marketing por región, agrega ventas y gasto por región en subconsultas separadas y únelas por region_id (o por nombre de región). Ejemplo:

  WITH v AS (
    SELECT c.region_id, SUM(s.total) AS ventas_totales
    FROM sales s JOIN customers c ON c.id = s.customer_id
    WHERE s.sale_date >= date('now','-12 months')
    GROUP BY c.region_id
  ), m AS (
    SELECT mc.region_id, SUM(ms.amount) AS gasto_marketing
    FROM marketing_spend ms JOIN marketing_campaigns mc ON mc.id = ms.campaign_id
    WHERE ms.spend_date >= date('now','-12 months')
    GROUP BY mc.region_id
  )
  SELECT r.name AS region, COALESCE(v.ventas_totales,0) AS ventas, COALESCE(m.gasto_marketing,0) AS marketing
  FROM regions r
  LEFT JOIN v ON v.region_id = r.id
  LEFT JOIN m ON m.region_id = r.id
  ORDER BY ventas DESC;
"""

CHART_SYSTEM_PROMPT = """Eres un asistente que sugiere visualizaciones para un conjunto de datos.
Recibes: la pregunta original, las columnas del resultado y algunas filas de muestra.

Responde EXCLUSIVAMENTE con un objeto JSON válido (sin markdown, sin texto extra) con esta forma:
{
  "chart_type": "bar" | "line" | "pie" | "doughnut" | "scatter" | "table",
  "x_column": "<nombre de la columna del eje X o categoría>",
  "y_columns": ["<columna numérica 1>", "<columna numérica 2>"],
  "title": "<título corto y descriptivo>"
}

Heurísticas:
- Si hay una columna de fecha/mes/año -> "line".
- Si hay una categoría (región, producto, canal) con UNA métrica numérica y pocas filas -> "bar" o "pie".
- Si hay 2 métricas numéricas para comparar por categoría -> "bar" (varias series).
- Si hay muchas filas y datos detallados -> "table".
- "x_column" debe ser la dimensión categórica/temporal.
- "y_columns" deben ser SOLO columnas numéricas (no incluyas la x).
"""


@dataclass
class AgentResult:
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    chart: ChartHint
    explanation: str
    attempts: list[AgentTrace]


def _strip_sql(raw: str) -> str:
    """Remove fences and prose around the SQL produced by an LLM."""
    text = raw.strip()
    fence = re.search(r"```(?:sql)?\s*(.+?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    # Drop leading lines that aren't SQL (e.g. "Aquí está la consulta:")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    while lines and not re.match(r"^\s*(select|with)\b", lines[0], re.IGNORECASE):
        lines.pop(0)
    text = "\n".join(lines).strip()
    text = text.rstrip(";").strip()
    return text


def _strip_json(raw: str) -> str:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.+?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        return match.group(0).strip()
    return text


async def _ollama_generate(prompt: str, system: str) -> str:
    """Call Ollama /api/generate and return the text response."""
    url = f"{settings.ollama_base_url.rstrip('/')}/api/generate"
    payload = {
        "model": settings.ollama_model,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 512},
    }
    async with httpx.AsyncClient(timeout=settings.ollama_timeout) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data.get("response", "").strip()


async def ollama_is_reachable() -> bool:
    url = f"{settings.ollama_base_url.rstrip('/')}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            return resp.status_code == 200
    except Exception:
        return False


def _heuristic_chart(question: str, columns: list[str], rows: list[dict[str, Any]]) -> ChartHint:
    """Fallback chart picker when the LLM call fails."""
    if not columns or not rows:
        return ChartHint(chart_type="table", title=question[:80])

    sample = rows[0]
    numeric_cols: list[str] = []
    other_cols: list[str] = []
    date_like: str | None = None
    for c in columns:
        v = sample.get(c)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            numeric_cols.append(c)
        else:
            other_cols.append(c)
            if isinstance(v, str) and re.match(r"^\d{4}-\d{2}", v):
                date_like = c
            elif "fecha" in c.lower() or "date" in c.lower() or "mes" in c.lower() or "month" in c.lower() or "year" in c.lower() or "año" in c.lower():
                date_like = c

    if len(columns) > 6 or len(rows) > 30:
        return ChartHint(
            chart_type="table",
            x_column=other_cols[0] if other_cols else (columns[0] if columns else None),
            y_columns=numeric_cols,
            title=question[:80],
        )

    if date_like and numeric_cols:
        return ChartHint(chart_type="line", x_column=date_like, y_columns=numeric_cols, title=question[:80])

    if other_cols and numeric_cols and len(rows) <= 8 and len(numeric_cols) == 1:
        return ChartHint(chart_type="pie", x_column=other_cols[0], y_columns=numeric_cols, title=question[:80])

    if other_cols and numeric_cols:
        return ChartHint(chart_type="bar", x_column=other_cols[0], y_columns=numeric_cols, title=question[:80])

    return ChartHint(chart_type="table", title=question[:80])


async def _suggest_chart(question: str, columns: list[str], rows: list[dict[str, Any]]) -> ChartHint:
    fallback = _heuristic_chart(question, columns, rows)
    if not rows:
        return fallback

    sample_rows = rows[:5]
    prompt = (
        f"Pregunta del usuario: {question}\n"
        f"Columnas del resultado: {columns}\n"
        f"Muestra de filas (JSON): {json.dumps(sample_rows, ensure_ascii=False, default=str)}\n"
        f"Total de filas: {len(rows)}\n\n"
        "Devuelve solo el JSON con la sugerencia de visualización."
    )
    try:
        raw = await _ollama_generate(prompt=prompt, system=CHART_SYSTEM_PROMPT)
        data = json.loads(_strip_json(raw))
        chart_type = data.get("chart_type", fallback.chart_type)
        if chart_type not in {"bar", "line", "pie", "doughnut", "scatter", "table"}:
            chart_type = fallback.chart_type
        x_column = data.get("x_column") or fallback.x_column
        y_columns = data.get("y_columns") or fallback.y_columns
        y_columns = [c for c in y_columns if c in columns]
        if not y_columns:
            y_columns = fallback.y_columns
        title = data.get("title") or fallback.title or question[:80]
        return ChartHint(
            chart_type=chart_type,
            x_column=x_column if x_column in columns else fallback.x_column,
            y_columns=y_columns,
            title=title,
        )
    except Exception:
        return fallback


def _build_sql_prompt(question: str, previous_error: str | None) -> str:
    schema = schema_description()
    today = date.today().isoformat()
    parts = [
        f"Fecha de hoy: {today}. Cuando la pregunta mencione 'hoy', 'este año', 'el año pasado', 'último trimestre', etc., calcúlalo respecto a esta fecha. PREFIERE funciones relativas de SQLite como date('now','-12 months') o date('now','-1 year') en lugar de hardcodear años.",
        "",
        "Esquema de la base de datos (SQLite):",
        schema,
        "",
        f"Pregunta del usuario: {question}",
    ]
    if previous_error:
        parts.append("")
        parts.append(
            "Tu intento anterior produjo este error. Corrige la consulta:\n"
            f"{previous_error}"
        )
    parts.append("")
    parts.append("Escribe SOLO la consulta SQL final (una sola sentencia SELECT).")
    return "\n".join(parts)


async def answer_question(question: str, max_attempts: int | None = None) -> AgentResult:
    attempts: list[AgentTrace] = []
    last_error: str | None = None
    limit = max_attempts or settings.max_sql_attempts

    final_sql = ""
    result: dict[str, Any] | None = None

    for attempt in range(1, limit + 1):
        prompt = _build_sql_prompt(question, last_error)
        raw = await _ollama_generate(prompt=prompt, system=SQL_SYSTEM_PROMPT)
        sql = _strip_sql(raw)
        if not sql:
            last_error = "El modelo no devolvió ninguna consulta SQL."
            attempts.append(AgentTrace(attempt=attempt, sql=raw, error=last_error))
            continue

        try:
            result = run_readonly_sql(sql, limit=settings.max_rows_returned)
            attempts.append(AgentTrace(attempt=attempt, sql=sql, error=None))
            final_sql = sql
            break
        except Exception as exc:
            last_error = str(exc)
            attempts.append(AgentTrace(attempt=attempt, sql=sql, error=last_error))

    if result is None:
        raise RuntimeError(
            "El agente no pudo generar una consulta SQL válida después de "
            f"{limit} intentos. Último error: {last_error}"
        )

    chart = await _suggest_chart(question, result["columns"], result["rows"])

    explanation = (
        f"Se ejecutó la consulta tras {len(attempts)} intento(s) y devolvió "
        f"{result['row_count']} fila(s) con columnas: {', '.join(result['columns']) or '—'}."
    )

    return AgentResult(
        sql=final_sql,
        columns=result["columns"],
        rows=result["rows"],
        row_count=result["row_count"],
        chart=chart,
        explanation=explanation,
        attempts=attempts,
    )
