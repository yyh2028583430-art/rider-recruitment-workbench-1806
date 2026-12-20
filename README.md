# 1806 骑手招募工作台 + 业务服务 · 可运行交付包

技术栈：Python 3.12 + FastAPI、PostgreSQL 16、Redis 7.2、React 18 + Ant Design 5、Docker Compose。所有数据均为合成数据，无真实个人信息。

## 1. 一键启动

在 `07-1806\build\` 目录下执行：

```bash
docker compose up -d --build
docker compose ps          # 4 个服务全部 healthy
```

服务与默认端口：

| 服务 | 镜像/构建 | 宿主机端口 | 说明 |
|---|---|---|---|
| db | postgres:16-alpine | 不发布 | 数据库 recruit1806（另建测试库 recruit1806_test） |
| redis | redis:7.2-alpine | 不发布 | 轮询游标 / 健康检查 |
| backend | ./backend（python:3.12-slim） | 8000 | FastAPI，启动前自动跑幂等 seed |
| frontend | ./frontend（node:20-alpine → nginx:1.27-alpine） | 3000 | SPA + `/api/` 反代到 backend:8000 |

> Windows 注意：若宿主机 3000 落在系统保留端口范围（`netsh interface ipv4 show excludedportrange protocol=tcp` 可查），用环境变量改宿主端口，容器与反代不变，例如：
> `FRONTEND_PORT=18081 docker compose up -d --build`
> 本文档后续以 3000 为例；本机实测用 18081。

首次启动 seed 幂等（station 非空即跳过），写入 2 个员工、3 个站点、若干时段、100 条 leads（去重后 92 个候选人）。

健康检查：

```bash
curl -s -o NUL -w "%{http_code}\n" http://localhost:8000/api/v1/health   # 200
curl -s -o NUL -w "%{http_code}\n" http://localhost:3000/                 # 200
curl -s -o NUL -w "%{http_code}\n" http://localhost:3000/api/v1/health    # 200（Nginx 反代）
curl -s http://localhost:8000/openapi.json                               # 30 paths / 37 operations
curl -s http://localhost:8000/docs                                       # Swagger UI
```

## 2. 演示账号（仅合成、仅本地演示）

| 用户名 | 口令 | 姓名 | 工号 | 角色 |
|---|---|---|---|---|
| zhang.wei | Demo@1806 | 张伟 | E1001 | recruiter |
| li.na | Demo@1806 | 李娜 | E1002 | manager |

所有手机号 `19900000001`–`19900000092` 为虚构号段，姓名 `样本01`–`样本92` 为合成姓名。完整号码只存在 vault mock，列表/审计/事件均为脱敏或 token。

## 3. 单命令测试

```bash
docker compose exec backend pytest -q
# 等价于无需先起容器：
docker compose run --rm backend pytest -q
```

实测：51 条用例全绿（9 个测试文件），连续两次运行结果一致。测试使用独立库 `recruit1806_test`，每会话重建 schema，不污染业务库。测试全部通过 httpx `ASGITransport` 打真实 FastAPI app + 真实 PostgreSQL；并发用例用 `asyncio.gather` + 真实行锁，不 mock 锁逻辑。

测试文件：`test_contract_openapi.py`、`test_leads_import.py`、`test_state_machine.py`、`test_booking_concurrency.py`、`test_outbox_webhook.py`、`test_candidates_api.py`、`test_stations_slots.py`、`test_auth_audit.py`、`test_mocks.py`。

## 4. 并发压测（AC3 / AC10）

```bash
docker compose exec backend python scripts/load_test_booking.py
```

脚本只用公开 HTTP API：登录 → 取 50 个 `seed-loadtest` 候选人并复用/新建 capacity=50 的时段 → **先取消该时段及候选人的历史预约（释放名额）** → 再把「并发测试站」`open_quota` 置为 5 → 断言 `open_quota==5 / booked_count==0 / remaining>=5` → 50 线程同时 `POST /bookings`。复位顺序保证任意次数重跑都得到同一结果（先取消、后置名额；反过来会因取消回补名额导致 10 成功）。

实测输出（连续 3 次运行输出逐字一致，退出码均为 0）：

```json
{"attempted":50,"succeeded":5,"failed":45,"conflict_quota_exhausted":45,"http_201":5,"http_409":45,"oversold":0,"final_open_quota":0,"slot_booked_count":5,"passed":true}
```

## 5. curl 最小示例

```bash
BASE=http://localhost:8000/api/v1
TOKEN=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" \
  -d '{"username":"zhang.wei","password":"Demo@1806"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
AUTH="Authorization: Bearer $TOKEN"

# 候选人列表（默认脱敏）
curl -s "$BASE/candidates?page_size=5" -H "$AUTH"

# 站点推荐 + 预约
curl -s "$BASE/stations/recommendations?lat=31.20&lng=121.46&limit=3" -H "$AUTH"

# 查看完整手机号（必须填原因，只显示一次）
curl -s -X POST "$BASE/vault/detokenize" -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"token":"<candidate.phone_token>","reason":"需电话确认面试时间"}'

# 状态流转（非法 hired -> booked 返回 409 {code,message}）
curl -s -X POST "$BASE/candidates/<id>/transitions" -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"to_status":"rejected","reason":"不匹配"}'

# 面试日程（日/周）
curl -s "$BASE/schedules?view=week&date=2026-12-21" -H "$AUTH"

# Outbox / Webhook 投递记录
curl -s "$BASE/events/outbox" -H "$AUTH"
curl -s "$BASE/webhooks/deliveries" -H "$AUTH"
```

Webhook 验签与幂等接收端：`python scripts/webhook_receiver.py 9000`（本地手工验证用）。注册端点时 URL 用 `http://host.docker.internal:9000/hook`，secret 与接收端一致（默认 `whsec_demo_secret_1806`）。签名串 = `X-Timestamp + "." + raw_body`，HMAC-SHA256。

## 6. 截图索引

`docs/screenshots/`：01 登录、02 候选人列表（脱敏+水印）、03 详情、04 编辑留痕、05 查看手机号原因必填、06 仅显示一次、07 标记不合适原因必填、08/09 日程日/周、10 站点名额、11 水印。

## 7. 依赖与许可证

后端依赖（见 `backend/requirements.txt`）全部 MIT / Apache-2.0 / BSD / PSF：FastAPI、Uvicorn、Pydantic、SQLAlchemy、asyncpg、redis-py、PyJWT、openpyxl、python-multipart、httpx、pytest、pytest-asyncio、greenlet。基础设施镜像：postgres:16-alpine（PostgreSQL License）、redis:7.2-alpine（BSD-3-Clause）、nginx:1.27-alpine（BSD-2-Clause）、python:3.12-slim（PSF-2.0）。不使用 GPL/AGPL 组件，不新增运行时付费依赖。

## 8. 数据边界

仅合成数据：手机号合成号段、姓名合成格式、站点与坐标虚拟。Any 响应不返回完整手机号/姓名明文，唯一例外是 `POST /api/v1/vault/detokenize`（按契约返回一次，带 `Cache-Control: no-store` 且写审计）。
