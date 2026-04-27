# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Lightweight SOAR (Security Orchestration, Automation and Response) platform for SMBs. Provides alert ingestion → normalization → denoising → incident correlation → automated response → audit trail in a single-instance deployment.

**Critical constraints:**
- No external LLM dependencies
- No message queues (Kafka/RabbitMQ)
- No microservices architecture
- Single-instance Docker Compose deployment
- Default dry-run mode for all response actions

## Development Commands

```bash
# Environment setup
docker compose -f docker-compose.dev.yml up -d db redis    # Start PostgreSQL + Redis
python -m venv .venv && source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -e ".[dev]"                                    # Install dependencies
cp .env.example .env                                       # Edit .env with DATABASE_URL, REDIS_URL, JWT_SECRET_KEY
alembic upgrade head                                       # Run migrations

# Run services (from project root)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000   # API server with auto-reload
python -m connectors.syslog                                 # Syslog collector (separate terminal)

# Testing
pytest tests/unit/ tests/integration/ -v                    # Full test suite
pytest tests/unit/test_denoise.py -v                        # Single test file
pytest --cov=app --cov=core --cov-report=term-missing      # With coverage report
# Coverage: ≥80% overall, ≥90% for denoise/response/audit

# Code quality
black . && ruff check . && flake8 .                         # Format + lint
mypy core/ app/ connectors/ executors/                     # Type check
pre-commit install                                          # Enable pre-commit hooks

# Database
alembic revision --autogenerate -m "description"           # Create migration
alembic upgrade head                                       # Apply migrations
alembic downgrade -1                                       # Rollback one version

# Production
docker compose up -d                                       # Full stack deployment
curl http://localhost:8000/health                          # Health check
docker compose logs -f soar-app                            # View logs
```

## Architecture

### Data Flow
```
External alerts → connectors/ → app.ingest → app.normalize → app.denoise → app.incident → app.response → executors/
                       ↓             ↓              ↓              ↓              ↓
                   raw_alerts   normalized   rule_metrics   incidents   approval_tasks + audit_logs
```

### Core Modules
- **core/**: Config (pydantic-settings), db (async SQLAlchemy), schemas (12 ORM tables), models (Pydantic), auth, logging, metrics, middleware
- **app/**: Ingest, normalize, denoise (5-stage pipeline), incident, response (approval + dispatch + rollback), audit, api (business logic layer)
- **connectors/**: Alert source adapters (webhook, syslog, vendor-specific parsers)
- **executors/**: Response actions (firewall, EDR, notification, webhook); discovery via registry pattern
- **web/**: Vue.js 3 + Element Plus frontend (build-based, not CDN), served by Nginx
- **deploy/**: Docker configs, postgres init, nginx, healthcheck

### Key Design Patterns
1. **Async-first**: SQLAlchemy 2.0 async + httpx async client
2. **Pydantic v2**: All data models for validation
3. **Registry pattern**: `@register_executor` / `@register_adapter` decorators for executor and adapter discovery
4. **Middleware stack**: TraceId → SecurityHeaders → RateLimit → Prometheus → CORS
5. **Append-only audit**: `audit_logs` table protected by DB trigger (no UPDATE/DELETE/TRUNCATE allowed)

### Denoise 5-Stage Pipeline
`app/denoise/engine.py` implements: whitelist → dedup → aggregation → noise suppression → severity recalculation

## Engineering Rules

### Code Standards
- Type annotations required on all functions/methods
- Docstrings required (purpose, inputs, outputs, exceptions)
- No bare `except` — catch specific exceptions only
- No hardcoded values — all config in environment/config files
- SQLAlchemy ORM only — no raw SQL
- All tables: primary key, created_at, updated_at
- Database changes via Alembic only

### API Contract
- Response format: `{"code": 200, "msg": "success", "data": {...}, "trace_id": "uuid"}`
- Code conventions: 200=success, 400=bad request, 401=unauthorized, 403=forbidden, 404=not found, 500=server error
- All routes under `/api/v1/`
- Auth: Bearer JWT (exempt: `/health`, `/ready`, `/metrics`, `/api/v1/auth/login`)
- RBAC: `admin` (full) vs `analyst` (read-only + execute approved)

### Security & Compliance
- All response actions logged to `audit_logs` (append-only, trigger-protected)
- High-risk actions (IP ban, account disable, process kill) require impact assessment
- Auto-rollback mandatory when enabled
- Dry-run default (`SOAR_DRY_RUN=true`)
- No plaintext credentials in config/code

### Quality Gates (before merge)
- All unit tests pass
- Coverage ≥80%
- black/flake8/ruff pass
- No security scan alerts
- Integration tests pass

## Common Workflows

### Adding a New Alert Source
1. Create adapter in `connectors/` extending `BaseAdapter`, implement `parse()` → `RawAlert`
2. Register with `@register_adapter("source_name")`
3. Add field mapping in `app/normalize/field_mapper.py`
4. Add tests in `tests/unit/test_connectors.py`

### Adding a New Response Action
1. Create executor in `executors/` extending `BaseExecutor`, implement `execute()` + `rollback()`
2. Register with `@register_executor("action_type")`
3. Add impact check logic if high-risk
4. Add tests in `tests/unit/test_executors.py`

### Adding a New Denoise Rule
1. Add rule in `app/denoise/rules/` (YAML or Python)
2. Implement logic in `app/denoise/engine.py`
3. Add to ruleset in `deploy/config.template.yaml`
4. Add tests in `tests/unit/test_denoise.py`

### Modifying API Endpoints
1. Update route in `app/api/`, Pydantic models in `core/models.py`
2. Tests in `tests/integration/`
3. Update docs in `docs/design/03-接口契约规范.md` and `docs/api/API参考手册.md`

## Key Files
| File | Purpose |
|------|---------|
| `app/main.py` | FastAPI entry, middleware, lifespan events |
| `core/config.py` | Settings via pydantic-settings |
| `core/db.py` | Async SQLAlchemy engine + session factory |
| `core/schemas.py` | ORM table definitions (12 tables, RANGE partitioning) |
| `core/models.py` | Pydantic v2 request/response models |
| `app/schemas/` | Per-module Pydantic schemas (alert, incident, response, etc.) |
| `app/denoise/engine.py` | 5-stage pipeline: whitelist → dedup → aggregation → noise → severity_recalc |
| `app/response/router.py` | Approval flow, executor dispatch, rollback |
| `executors/registry.py` | Executor registration + discovery via `@register_executor` |
| `connectors/base.py` | Base adapter interface + `@register_adapter` |

## Documentation
- `docs/01-需求规格说明书SRS.md` — Requirements
- `docs/02-驾驭工程强制规范.md` — Engineering standards
- `docs/design/01-系统架构设计.md` — Architecture
- `docs/design/02-数据库设计.md` — Database schema
- `docs/design/03-接口契约规范.md` — API contract
- `docs/dev/开发文档.md` — Development guide
- `docs/user/用户手册.md` — User manual
- `docs/ops/问题排查手册.md` — Troubleshooting

Online (after startup): Swagger UI `http://localhost:8000/docs`, ReDoc `http://localhost:8000/redoc`

## Tech Stack
Python 3.10+ · FastAPI ≥0.100 · SQLAlchemy 2.0 (async) · Pydantic v2 · APScheduler · PostgreSQL 14 · Redis 7 · Docker Compose ≥2.0 · Alembic · Prometheus metrics
