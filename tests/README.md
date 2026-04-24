# SOAR 测试套件

【测试Agent·测试与质量】

本目录为"轻量化 SOAR + 安全告警降噪 Agent V1"的测试工程产物，严格对标 SRS 验收标准。

## 结构

```
tests/
├── conftest.py              # pytest 全局 fixtures / 测试隔离
├── unit/                    # 单元测试（≥120 条）
├── integration/             # 集成/端到端测试
├── performance/             # Locust 压测 + DB benchmark
├── test_data/               # 测试样本数据集
└── TEST_REPORT_TEMPLATE.md  # 测试报告模板
```

## 运行

```bash
# 全量单元 + 集成
pytest -v --cov=app --cov=core --cov=connectors --cov=executors \
       --cov-report=term-missing --cov-report=html:reports/coverage

# 仅单元
pytest tests/unit -v

# 仅集成
pytest tests/integration -v

# 性能压测（100 req/s × 10 min）
locust -f tests/performance/locustfile.py \
       --headless -u 200 -r 20 -t 10m \
       --host http://localhost:8000

# 数据库 benchmark
python tests/performance/db_benchmark.py
```

## 覆盖率门禁

- 单元测试覆盖率目标：**≥ 80%**（pytest-cov enforce）
- 用例分布（最低要求）：
  - 采集 ≥ 50、降噪 ≥ 30、处置 ≥ 20、安全 ≥ 15、Web/API ≥ 20

## 标记规范

- `@pytest.mark.asyncio` — 异步用例
- `@pytest.mark.unit` / `integration` / `performance` — 层级标记
- `@pytest.mark.pending_impl` — 依赖尚未实现的业务模块（自动 skip，
  实现完成后由相应 Agent 移除标记激活执行）
- `@pytest.mark.security` — 安全/鉴权用例
- `@pytest.mark.slow` — 耗时用例
