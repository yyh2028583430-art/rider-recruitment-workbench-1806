# 1806 前端 · 骑手招募工作台（React 18 + Ant Design 5 + Vite 5）

PC 端员工工作台（Task 3/5 的 Frontend 部分）。对应设计：`../../设计/技术方案.md` §10、`../../设计/api-contract.md`。

## 目录

```text
frontend/
├─ Dockerfile            node:20-alpine 构建 → nginx:1.27-alpine 运行
├─ nginx.conf            监听 80；/api/ 原样反代 http://backend:8000；其余回退 index.html
├─ vite.config.ts        开发代理：/api → http://localhost:8000
├─ package.json          React 18.3 / antd 5 / react-router-dom 6 / dayjs 1.11 / Vite 5 / TS 5
└─ src/
   ├─ main.tsx  App.tsx  styles.css
   ├─ api/client.ts      统一 fetch 封装：/api/v1 相对路径、Bearer、错误体 {code,message}
   ├─ auth/AuthContext.tsx
   ├─ components/        AppLayout、PersonalWatermark、StatusTag、RevealPhoneModal、BookingModal、ReasonModal
   └─ pages/             LoginPage、CandidatesPage、CandidateDetailPage、SchedulePage、StationsPage
```

## 本地开发 / 构建

```bash
npm install
npm run dev      # http://localhost:5173，/api 代理到 http://localhost:8000
npm run build    # tsc --noEmit + vite build → dist/
```

## 与后端的联调（由根目录 `docker-compose.yml` 编排）

- 前端容器内 Nginx 监听 80，宿主机映射 `3000:80`；所有请求走相对路径 `/api/v1/...`，`/api/` 反代到 `backend:8000`（不改路径）。
- 验收：`http://localhost:3000/` → 登录页；`http://localhost:3000/api/v1/health` → 200（反代生效）。
- 演示账号（合成）：`zhang.wei / Demo@1806`（张伟 E1001）、`li.na / Demo@1806`（李娜 E1002）。

## 页面与要点

| 路由 | 页面 | 要点 |
|---|---|---|
| `/login` | 登录 | 员工用户名/密码 → `POST /auth/login`，token 存 sessionStorage |
| `/candidates` | 我的候选人 | 列表默认脱敏 `phone_masked`；状态/站点/兴趣/来源/关键词筛选与分页 |
| `/candidates/:id` | 候选人详情 | AI 画像字段可编辑并留痕（`PATCH /candidates/{id}` + 修改记录）；资格初筛 `✓ / !`；对话摘要；确认面试（站点推荐 + 时段）；改约/取消预约/标记已面试/录用；标记不合适必填原因；转人工跟进；查看完整手机号 |
| `/schedule` | 面试日程 | 日视图 / 周视图（7 列），按日期与站点筛选 |
| `/stations` | 站点与名额 | 查看/调整 `open_quota`；时段列表、关闭/开放、新建时段、编辑容量 |

- 所有登录后页面由 `PersonalWatermark` 包裹，平铺水印：`姓名 · 工号 · 日期`（如 `张伟 · E1001 · 2026-12-20`）。
- 查看完整手机号：必须填写原因 → `POST /api/v1/vault/detokenize` → 明文只保存在弹窗组件内存，关闭即清空，不写入任何缓存。
- 标记不合适：未填写原因时提交按钮禁用；后端也会返回 `400 REASON_REQUIRED` 兜底。
