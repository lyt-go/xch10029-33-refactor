# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 专家评审 × 工程治理：意见采用请求收拢

专家评审与工程治理中的“意见采用 / 实际开工”请求统一收拢到
`backend/app/services/adoption.py` 的 `AdoptionService`：所有判定
（意见资格、施工段资格、处置凭据、段级排他争用、并发一致性）产出稳定的
`code` 与统一口径的中文 `message`（结果说明），评审服务与工程服务的新增
动作、专用路由共用同一判定器。事实台账（受理、意见版本、段资格、凭据、
开工实签、事件流水）落在 `app/adoption_ledger.py` 的独立 SQLite 表中，
与既有 18 个模块的 `modules` 表互不影响。

内置场景（可 `POST /api/adoption/reset` 恢复初始夹具）：

| 编号 | 含义 | 初始状态 |
| --- | --- | --- |
| `RV-372` | 宝兴蜂桶寨滑坡治理方案 V1（同一工程的已确认采纳版本） | 已采纳/已确认资格；含 `SG-MAIN` 主体施工段、`SG-DRAIN` 独立排水段 |
| `RV-373` | 同一工程的 V2 修订版意见 | 评审中（在审），**不得**用于工程申请或自动替换 RV-372 |
| `AD-618` | 按 RV-372 出具的待开工受理号（施工许可 `XK-AD-618`） | 原受理班组「蜀西地质工程一队」待命，现场未实际开工 |
| `CZ-AD618-RV372` | 评审采用处置凭据 | 绑定 AD-618/RV-372/两段许可范围；实际开工必须凭它确认所用意见 |
| `AD-512` / `RV-2501` / `CZ-AD512-RV2501` / `KG-AD512-01` | 历史已开工旧案（HP-25002 映秀崩塌，2026-09-01 实签） | 原受理、凭据、开工实签与 `engineering_treat-1` 均可回查 |

办理规则：

1. 工程申请只能使用**已确认有资格**的评审意见；引用在审 `RV-373` 一律拒绝，
   不自动换版、不凭在审意见补授权。
2. 评审席可按段撤销资格（`SG-MAIN` 撤销不影响独立排水段 `SG-DRAIN`）；
   已撤销段任何班组都不能办理开工，拒绝原因引用撤销记录。
3. 一个未撤销资格的施工段（尤其独立排水段）只能有一个实际开工班组，
   排他性以先完成的**开工实签**为准；原受理班组在实际开工前等待不取得段。
4. 撤段与开工确认并发时由 `BEGIN IMMEDIATE` 事务串行判定；从原受理
   `AD-618` 可查全部事实冲突与后续可办范围（含 `REVOKE_AFTER_START`、
   `SEGMENT_REVOKED_PENDING`、`PERMIT_CONTENTION_RESOLVED`、
   `UNDER_REVIEW_OPINION_REJECTED`）。

主要接口（业务拒绝仍返回 HTTP 200 + `{ok:false,code,message}`，与全站约定一致）：

```text
GET  /api/adoption/workbench/RV-372            # 按意见编号返回 AD-618 待开工受理与段状态
GET  /api/engineering_treat/workbench/RV-372   # 工程工作台同口径别名
GET  /api/expert_review/workbench/RV-372       # 评审工作台同口径别名
GET  /api/adoption/cases/AD-618                # 原受理全档：意见/段/凭据/实签/事件/冲突/可办范围
GET  /api/adoption/conflicts/AD-618            # 事实冲突与后续可办范围
GET  /api/adoption/opinions/RV-373             # 单份意见资格判定
POST /api/adoption/opinions/RV-372/segments/SG-MAIN/revoke
     body: {"reason":"...","operator":"评审席"}
POST /api/adoption/revoke-segment              # 同上，参数走 body
POST /api/adoption/start-requests               # 意见采用请求（段+班组+凭据）
POST /api/adoption/credentials/CZ-AD618-RV372/start
     body: {"segment_code":"SG-DRAIN","crew_name":"川南排水工程班", ...}
GET  /api/adoption/segments?case_no=AD-618      # 各段资格与实际开工班组（谁获得排水段）
GET  /api/adoption/trace?opinion=RV-2501&date=2026-09  # 按原项目/原意见/时间回查旧开工
GET  /api/adoption/events/AD-618               # 只追加事实流水
POST /api/adoption/reset                       # 恢复内置场景夹具
```

通用工作台动作也已接通同一判定器（`ActionPayload` 新增可选
`opinion_code/segment_code/segment_name/crew_name/credential_no/reason/...`）：

```text
POST /api/expert_review/{id}/actions        {"action":"撤销施工段","segment_code":"SG-MAIN",...}
POST /api/engineering_treat/{id}/actions    {"action":"凭据开工","segment_code":"SG-DRAIN","crew_name":"..."}
```

既有四个通用动作（组织评审/出具意见/采纳建议/记录争议；批准立项/开工登记/
竣工登记/验收通过）的状态流转与回执文案、各模块 CSV 导出表头与历史行口径
保持不变；关联编号仅作为记录扩展键与 `EXTRA_FILTER_FIELDS` 过滤项存在，
不进入 `LIST_FIELDS`，因此 CSV 列不变。同时修复了动作端点
`ActionResult(ok is not None, ...)` 的 `NameError`（此前所有动作调用都会 500）。

