# 【部署Agent·部署与运维】一键部署与常用运维命令
# 需要 GNU Make；Windows 可用 WSL/Git Bash
SHELL := /usr/bin/env bash
COMPOSE := docker compose

.PHONY: help build up down restart logs ps health ready metrics init backup restore archive shell

help:
	@echo "targets:"
	@echo "  build     构建应用镜像"
	@echo "  up        启动全部服务（后台）"
	@echo "  down      停止并清理容器"
	@echo "  restart   重启 app/syslog/scheduler"
	@echo "  logs      跟随日志 (svc=...)"
	@echo "  ps        服务状态"
	@echo "  health    调用 /health"
	@echo "  ready     调用 /ready"
	@echo "  metrics   打印 /metrics 前 50 行"
	@echo "  init      一键初始化（建库+迁移+管理员）"
	@echo "  backup    执行数据库备份"
	@echo "  restore   从备份恢复 (FILE=path)"
	@echo "  archive   立即运行归档任务"
	@echo "  shell     进入 app 容器 bash"

build:
	$(COMPOSE) build

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart app syslog scheduler

logs:
	$(COMPOSE) logs -f --tail=200 $(svc)

ps:
	$(COMPOSE) ps

health:
	@curl -fsS http://127.0.0.1:8000/health | sed 's/,/,\n  /g'

ready:
	@curl -sS http://127.0.0.1:8000/ready | sed 's/,/,\n  /g'

metrics:
	@curl -sS http://127.0.0.1:8000/metrics | head -n 50

# M2-S1 部署测试任务
test-alembic:
	@echo "Running Alembic migration test..."
	bash scripts/test_alembic.sh

test-docker-perf:
	@echo "Running Docker performance test..."
	bash scripts/test_docker_performance.sh

test-compose-startup:
	@echo "Running docker-compose startup test..."
	bash scripts/test_docker_compose_startup.sh

test-m2s1: test-alembic test-docker-perf test-compose-startup
	@echo "All M2-S1 deployment tests completed"

init:
	bash scripts/init.sh

backup:
	bash scripts/backup.sh

restore:
	@test -n "$(FILE)" || { echo "usage: make restore FILE=/data/backups/xxx.sql.gz"; exit 2; }
	bash scripts/restore.sh "$(FILE)"

archive:
	bash scripts/archive.sh

shell:
	$(COMPOSE) exec app bash
