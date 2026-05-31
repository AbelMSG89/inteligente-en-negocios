# BI Agent — Habla con tus datos

API REST en **FastAPI** + frontend de ejemplo que permite hacer preguntas de negocio en lenguaje natural. Un agente con **Ollama** (LLM local) las traduce a SQL, ejecuta la consulta sobre una base **SQLite** con datos sintéticos de ventas y marketing, y devuelve los datos junto con una sugerencia de visualización lista para graficar.

```
Pregunta en español
       │
       ▼
   /api/ask  ──►  Agente Ollama (qwen2.5-coder)
                    │
                    ├── lee el esquema de SQLite
                    ├── genera SQL SELECT
                    ├── ejecuta sobre SQLite (modo solo lectura)
                    ├── reintenta si hay error de SQL
                    └── sugiere tipo de gráfico (bar / line / pie / …)
                              │
                              ▼
                  JSON { sql, columns, rows, chart, attempts }
                              │
                              ▼
                  example/ (UI con Chart.js)
```

## Requisitos

- [Python 3.13+](https://www.python.org/)
- [uv](https://docs.astral.sh/uv/) (gestor de dependencias)
- [Ollama](https://ollama.com/) corriendo en local

## Puesta en marcha

1. **Instala Ollama** y descarga un modelo. El default es `dolphin3:latest`, pero cualquier modelo instruction-tuned funciona:

   ```bash
   ollama pull dolphin3:latest          # default
   # o uno especializado en código:
   ollama pull qwen2.5-coder:7b
   # o uno más liviano:
   ollama pull llama3.2:latest
   ```

   Cambia el modelo en `.env` con `OLLAMA_MODEL=...`.

2. **Sincroniza las dependencias** con `uv` (crea el venv automáticamente):

   ```bash
   uv sync
   ```

3. (Opcional) copia la plantilla de configuración:

   ```bash
   cp .env.example .env
   ```

4. **Arranca la API**:

   ```bash
   uv run bi-serve
   ```

   o, equivalente:

   ```bash
   uv run uvicorn app.main:app --reload
   ```

   La primera vez se crea `data/bi.sqlite` con datos sintéticos (regiones, productos, clientes, ~6.500 ventas y campañas de marketing de los últimos 2 años).

5. **Abre la app**:

   - UI: <http://127.0.0.1:8000/>
   - Docs OpenAPI: <http://127.0.0.1:8000/docs>

## Endpoints

| Método | Ruta            | Descripción |
| ------ | --------------- | ----------- |
| GET    | `/api/health`   | Estado del servicio + disponibilidad de Ollama |
| GET    | `/api/schema`   | Esquema legible y estructurado de las tablas |
| GET    | `/api/samples`  | Preguntas de ejemplo |
| POST   | `/api/ask`      | Pregunta en lenguaje natural → SQL + datos + sugerencia de gráfico |
| POST   | `/api/sql`      | Ejecuta SQL `SELECT` directo (solo lectura) |

Ejemplo de uso con `curl`:

```bash
curl -X POST http://127.0.0.1:8000/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Top 5 productos por ventas en el último año"}'
```

Respuesta (resumida):

```json
{
  "sql": "SELECT p.name AS producto, SUM(s.total) AS ventas_totales FROM sales s JOIN products p ON p.id = s.product_id WHERE s.sale_date >= date('now','-12 months') GROUP BY p.name ORDER BY ventas_totales DESC LIMIT 5",
  "columns": ["producto", "ventas_totales"],
  "rows": [ ... ],
  "chart": { "chart_type": "bar", "x_column": "producto", "y_columns": ["ventas_totales"], "title": "Top 5 productos" },
  "attempts": [ ... ]
}
```

## Datos sintéticos

Generados con [Faker](https://faker.readthedocs.io/) y una semilla fija para que sean reproducibles. Esquema:

- `regions` (6 regiones de México)
- `products` (12 SKUs en 4 categorías)
- `customers` (~220 empresas, 4 segmentos)
- `sales` (~6.500 transacciones, últimos 24 meses, con estacionalidad en Q4)
- `marketing_campaigns` (1 por trimestre × región × canal)
- `marketing_spend` (gasto diario por campaña)

Para regenerarlos, borra `data/bi.sqlite` y reinicia la app.

## Seguridad

El endpoint `/api/sql` (y el agente) solo permiten `SELECT` / `WITH … SELECT`. Cualquier `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, `TRUNCATE`, `ATTACH` o `PRAGMA` se rechaza antes de tocar SQLite.

## Estructura del proyecto

```
inteligente-en-negocios/
├── app/
│   ├── agent.py       # Agente NL→SQL (Ollama) + sugerencia de gráfico
│   ├── config.py      # Settings (Pydantic)
│   ├── database.py    # Modelos SQLAlchemy + datos sintéticos
│   ├── main.py        # FastAPI app + endpoints
│   └── schemas.py     # Pydantic request/response
├── example/
│   ├── index.html     # Dashboard
│   ├── style.css      # Estilos (tema oscuro glassmorphism)
│   └── app.js         # Lógica + Chart.js
├── data/              # SQLite (autogenerado, ignorado en git)
├── pyproject.toml
└── .env.example
```
