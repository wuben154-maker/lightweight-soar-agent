# 部署与运维测试脚本使用指南

【部署Agent·部署与运维】

本目录包含M2-S1硬截止任务的自动化测试脚本。

## 测试脚本清单

### 1. R2: Alembic迁移正反向测试

**脚本**：
- `test_alembic_migrations.py` - Python测试脚本
- `test_alembic.sh` - Bash执行包装器

**功能**：验证Alembic迁移在真实PostgreSQL 14环境的正反向执行

**测试流程**：
1. 显示当前revision
2. downgrade base（回退到空库）
3. upgrade head（正向迁移到最新）
4. downgrade -1（回退一个版本）
5. upgrade head（再次正向迁移）

**执行**：
```bash
# 确保docker-compose db服务运行
docker compose up -d db

# 执行测试
bash scripts/test_alembic.sh
```

**输出**：`docs/milestones/P2-alembic-real-run.log`

---

### 2. R4: Docker镜像性能测试

**脚本**：`test_docker_performance.sh`

**功能**：验证Docker镜像大小<500MB，启动时间<30s

**测试流程**：
1. 构建Docker镜像
2. 测量镜像大小
3. 启动容器并测量启动时间（直到/health返回200）
4. 清理测试容器

**执行**：
```bash
bash scripts/test_docker_performance.sh
```

**输出**：
- `docs/milestones/R4-docker-build.log`
- `docs/milestones/R4-docker-startup.log`

---

### 3. P2-I2: docker-compose完整启动验证

**脚本**：`test_docker_compose_startup.sh`

**功能**：验证docker-compose up -d完整启动 + /health、/ready、/metrics三端点联通

**测试流程**：
1. 检查.env配置文件
2. 执行docker-compose up -d
3. 等待服务就绪（db健康 + app运行）
4. 测试三端点：/health、/ready、/metrics
5. 汇总测试结果

**执行**：
```bash
# 首次执行需准备.env
cp .env.example .env
# 编辑.env，至少设置：
#   POSTGRES_PASSWORD=<strong-password>
#   JWT_SECRET_KEY=<openssl rand -hex 32>

# 执行测试
bash scripts/test_docker_compose_startup.sh
```

**输出**：`docs/milestones/P2-I2-docker-compose-startup.log`

---

## 依赖关系

- **R2**：需要PostgreSQL 14容器运行
- **R4**：独立执行，无外部依赖
- **P2-I2**：需要完整.env配置

## 验收标准

- **R2**：所有迁移步骤成功，无SQL错误，日志归档完整
- **R4**：镜像<500MB，启动<30s，日志归档完整
- **P2-I2**：所有服务启动，三端点返回200 OK，日志归档完整

## 故障排查

### R2失败
- 检查PostgreSQL容器状态：`docker compose ps db`
- 检查数据库连接：`docker compose exec db psql -U soar -d soar -c "SELECT 1;"`
- 查看迁移脚本：`ls -lh migrations/versions/`

### R4失败
- 镜像过大：检查Dockerfile依赖，移除不必要的包
- 启动超时：检查app日志，排查初始化阻塞

### P2-I2失败
- 服务未启动：`docker compose logs`
- 端点不通：检查端口映射、防火墙、容器网络
- /ready返回503：检查database/rule_engine/disk子检查失败原因

---

**M2-S1硬截止**：2026-05-08
**责任Agent**：部署与运维Agent
