# `nonebot-plugin-uniperm` 架构设计文档

## 1. 设计目标与定位

`nonebot-plugin-uniperm` 是面向 **NoneBot2 2.5+** 的跨平台统一权限引擎，基于现代单一技术栈 **`nonebot-plugin-alconna` + `nonebot-plugin-uninfo` + `nonebot-plugin-orm`** 构建，彻底消除旧一代 `nonebot-plugin-session` + `apscheduler` 历史包袱。

核心设计原则：
1. **跨平台零侵入**：依托 `uninfo` 统一抽象 QQ（OneBot v11/v12、QQ 官方）、钉钉、飞书、Telegram、Discord、Satori 等全部适配器的用户、群/频道与平台角色。
2. **RBAC + ACL 融合模型**：同时支持「角色组（含继承）授权」与「主体直接授权」，支持通配符权限节点（`knowledge.*`、`*`）与显式拒绝（`deny`）。
3. **惰性过期（零定时任务）**：临时授权（`expires_at`）在查询评估期惰性过滤，不引入 `apscheduler`。
4. **可解释决策（Explainable Eval）**：每次鉴权输出结构化 `EvalResult`，精准定位命中的主体、角色组与规则，方便 `/perm check` 排障。
5. **高性能内存缓存**：规则写入递增全局版本号并失效缓存，热路径鉴权 `< 0.1ms`。

---

## 2. 总体分层架构图

```mermaid
flowchart TD
    subgraph Adapters["多平台适配器层 (Adapters)"]
        QQ["OneBot v11 / QQ"]
        Ding["DingTalk Stream"]
        Feishu["Feishu / Telegram / Discord"]
    end

    subgraph Base["NoneBot2 现代底座 (Base Plugins)"]
        Alconna["nonebot-plugin-alconna\n(命令解析 / Help / tarina.lang / UniMessage)"]
        Uninfo["nonebot-plugin-uninfo\n(User / Scene / Member / Role)"]
        ORM["nonebot-plugin-orm\n(SQLite / PostgreSQL Async)"]
    end

    subgraph Uniperm["nonebot-plugin-uniperm 核心引擎"]
        direction TB
        Depends["接入层 depends.py\nrequire_perm() / check_perm() / explain_perm()"]
        CLI["命令层 commands/\n/perm grant|revoke|role|assign|check|nodes|whoami"]
        Registry["注册中心 registry.py\n权限节点元数据 + 自定义主体扩展钩子"]
        Subjects["主体解析器 subjects.py\nuninfo.Session -> 有序主体链"]
        Evaluator["决策引擎 evaluator.py\n通配符匹配 + 优先级仲裁 + 版本缓存"]
        Service["服务层 service.py\n角色/继承(环检测)/授权 CRUD"]
    end

    subgraph Business["业务插件层 (Consumers)"]
        KB["nonebot-plugin-knowledge\n(knowledge.read / write / admin)"]
        Log["plugin-log-analyzer\n(log.query / log.export)"]
        Agent["plugin-agent\n(agent.chat / agent.memory.write)"]
    end

    Adapters --> Uninfo
    Adapters --> Alconna
    Uninfo --> Subjects
    Alconna --> CLI
    Business --> Depends
    Business -. "启动注册节点" .-> Registry
    Depends --> Subjects
    Depends --> Evaluator
    CLI --> Service
    CLI --> Evaluator
    CLI --> Registry
    Subjects --> Registry
    Evaluator --> Service
    Service --> ORM
```

---

## 3. 核心领域模型与数据表（ER 图）

### 3.1 权限节点规范（Permission Node）
- 分层点号小写标识：`<plugin>.<resource>.<action>`，例如 `knowledge.read`、`knowledge.write`、`knowledge.admin`、`uniperm.manage`。
- 支持尾通配符与全局通配符：`knowledge.*`、`*`。
- 业务插件启动时通过 `register_node(node, description, default="deny")` 注册元数据；`/perm nodes` 可自动列出全机可分配节点。

### 3.2 有序主体链（Ordered Subject Chain）
由 `subjects.py` 根据 `uninfo.Session` 与自定义扩展钩子（`register_subject_provider`），按**从具体到宽泛**自动生成：

| 优先级 | 主体键格式 | 含义示例 |
| :---: | :--- | :--- |
| 1 | `user:<scope>:<scene_id>:<user_id>` | 指定群内的指定用户（`user:QQClient:10001:88888`） |
| 2 | `user:<scope>:<user_id>` | 指定平台上的指定用户（`user:Ding:staff_001`） |
| 3 | `tag:<scope>:<scene_id>:<tag>` | 自定义扩展：指定群内的组织/业务标签（如 `tag:Ding:cid1:internal`） |
| 4 | `tag:<scope>:<tag>` | 自定义扩展：平台级标签（如 `tag:Ding:internal`、`tag:Ding:dept_ops`） |
| 5 | `role:<scope>:<scene_id>:<role_id>` | 指定群内的平台角色（如 `role:QQClient:10001:ADMINISTRATOR`） |
| 6 | `role:<scope>:<role_id>` | 指定平台的平台角色（如 `role:Ding:ADMINISTRATOR`） |
| 7 | `scene:<scope>:<scene_id>` | 指定群 / 频道 / 私聊场景 |
| 8 | `scene_type:<scope>:<type>` | 指定平台的会话类型（`group` / `private` / `guild`） |
| 9 | `scope:<scope>` | 整个平台（`scope:Ding`、`scope:QQClient`） |
| 10 | `default` | 全局默认主体 |

### 3.3 数据库 ER 图（5 张核心表）

```mermaid
erDiagram
    UNIPERM_ROLE {
        int id PK
        string name UK "角色唯一名 (如 kb_editor)"
        string description "角色说明"
        int priority "同级冲突时的角色权重"
        datetime created_at
    }

    UNIPERM_ROLE_INHERIT {
        int id PK
        int role_id FK "子角色 ID"
        int parent_role_id FK "父角色 ID (写入时做 DAG 环检测)"
    }

    UNIPERM_ROLE_PERMISSION {
        int id PK
        int role_id FK
        string node "权限节点 (支持通配符)"
        string effect "allow | deny"
        datetime expires_at "可空, 惰性过期"
        string granted_by "操作人"
        datetime created_at
    }

    UNIPERM_SUBJECT_ROLE {
        int id PK
        string subject_key "主体键 (如 user:Ding:staff_001)"
        int role_id FK
        datetime expires_at "可空, 临时角色"
        string granted_by
        datetime created_at
    }

    UNIPERM_SUBJECT_PERMISSION {
        int id PK
        string subject_key "主体键"
        string node "权限节点 (支持通配符)"
        string effect "allow | deny"
        datetime expires_at "可空, 临时权限"
        string granted_by
        datetime created_at
    }

    UNIPERM_ROLE ||--o{ UNIPERM_ROLE_INHERIT : "inherits_from"
    UNIPERM_ROLE ||--o{ UNIPERM_ROLE_PERMISSION : "has_rules"
    UNIPERM_ROLE ||--o{ UNIPERM_SUBJECT_ROLE : "assigned_to"
```

---

## 4. 权限决策与优先级仲裁流程图

### 4.1 鉴权主流程（Runtime Evaluation Flow）

```mermaid
flowchart TD
    Start["收到事件 (bot, event) 请求校验 node"] --> SU{"SUPERUSER 命中\n且开启 bypass?"}
    SU -- "是" --> AllowSU["ALLOW (reason=superuser_bypass)"]
    SU -- "否" --> Extract["调用 uninfo.get_session(bot, event)\n构造有序主体链 subjects[0..N]"]
    Extract --> Custom["运行 register_subject_provider 钩子\n追加企业/自定义 tag 主体"]
    Custom --> Cache{"命中版本缓存\n(policy_ver, subjects, node)?"}
    Cache -- "是" --> RetCache["直接返回缓存 EvalResult"]
    Cache -- "否" --> Loop["按主体优先级从高到低遍历 subject"]
    Loop --> Collect["收集该 subject 的有效规则\n1) 直接规则 SubjectPermission\n2) 绑定角色及递归继承角色的 RolePermission\n(过滤 expires_at <= now)"]
    Collect --> Match{"是否存在匹配 node\n的精确/通配符规则?"}
    Match -- "否" --> NextSub{"还有下一个\n更宽泛的 subject?"}
    NextSub -- "是" --> Loop
    NextSub -- "否" --> Fallback["回退到节点注册默认策略\n或全局 uniperm_default_effect"]
    Match -- "是" --> Resolve["节点特异性排序:\n精确节点 > 前缀通配符 > 全局 *\n同层冲突: 直接规则 > 角色规则\n同级同源: DENY 优先于 ALLOW"]
    Resolve --> SaveCache["写入版本缓存并返回 EvalResult"]
    Fallback --> SaveCache
```

### 4.2 消息执行时序图（Sequence Diagram）

```mermaid
sequenceDiagram
    actor User as 用户 (QQ / 钉钉 / 飞书)
    participant NB as NoneBot2 Matcher
    participant Perm as uniperm.require_perm
    participant Uninfo as nonebot-plugin-uninfo
    participant Eval as Evaluator + Cache
    participant DB as ORM (SQLite / PG)
    participant Biz as 业务插件 (如 knowledge)

    User->>NB: 发送 /kb add demo doc.md
    NB->>Perm: 触发 Permission 检查 ("knowledge.write")
    Perm->>Uninfo: get_session(bot, event)
    Uninfo-->>Perm: Session(scope, scene, user, member.roles)
    Perm->>Eval: evaluate(session, "knowledge.write")
    alt 缓存未命中
        Eval->>DB: 加载主体直接规则 + 角色树规则
        DB-->>Eval: 有效规则集 (未过期)
        Eval->>Eval: 主体优先级 -> 节点特异性 -> Deny 优先
        Eval->>Eval: 缓存结果 (绑定 policy_version)
    end
    Eval-->>Perm: EvalResult(allowed, matched_rule, reason)
    alt allowed == True
        Perm-->>NB: 放行 (True)
        NB->>Biz: 执行 _on_add 业务逻辑
        Biz-->>User: 文档已导入
    else allowed == False
        Perm-->>NB: 拦截 (False)
        opt uniperm_deny_reply == True
            Perm-->>User: 权限不足：缺少权限节点 'knowledge.write'
        end
    end
```

---

## 5. 模块规划与对外 API 契约

### 5.1 包目录结构

```text
src/uniperm/
├── __init__.py          # PluginMetadata 与公开 API 导出
├── config.py            # Config (bypass / default_effect / deny_reply / cache_ttl)
├── i18n.py              # tarina.lang 封装
├── locales/             # .config.json / en-US.json / zh-CN.json
├── models.py            # 5 张 SQLAlchemy 2.0 ORM 模型
├── schemas.py           # PermNodeSpec / SubjectEntry / EvalResult / RoleInfo / RuleInfo
├── registry.py          # register_node() / list_nodes() / register_subject_provider()
├── subjects.py          # uninfo.Session -> SubjectChain 推导
├── evaluator.py         # 通配符匹配、优先级仲裁、DAG 展开、版本化内存缓存
├── services/            # 分层异步服务（角色/授权/裁决引擎）
│   ├── __init__.py      # UniPermService 门面与缓存协调
│   ├── common.py        # 过期校验与 DAG 角色展开
│   ├── roles.py         # 角色 CRUD、继承环检测与角色权限
│   ├── grants.py        # 主体直接授权、角色绑定与摘要查询
│   └── engine.py        # ORM 规则加载与带缓存策略裁决
├── depends.py           # require_perm() / perm_guard() / check_perm() / explain_perm() / PermCtx
├── commands/            # 基于 Alconna 的 /perm 管理子命令
│   ├── definition.py    # Alconna 命令树定义
│   ├── role_cmds.py     # /perm role create|delete|list|grant|revoke|inherit
│   ├── grant_cmds.py    # /perm grant|revoke|assign|unassign|rules
│   └── inspect_cmds.py  # /perm whoami|nodes|check
└── migrations/          # Alembic 初始迁移脚本
```

### 5.2 业务插件接入示例（1 行对接）

```python
from nonebot import require

require("uniperm")
from uniperm import perm_guard, register_node, require_perm

# 1. 启动时声明节点元数据（自动出现在 /perm nodes 中）
register_node("knowledge.read", description="Search knowledge bases", default="deny")
register_node("knowledge.write", description="Add or update documents", default="deny")
register_node("knowledge.admin", description="Manage KBs and reindex", default="deny")

# 2. 挂载到 Alconna 子命令（parameterless 守卫）或整条 Matcher（permission）
@kb_cmd.assign("search", parameterless=[perm_guard("knowledge.read")])
async def _on_search(...):
    ...

# 独立命令直接传 permission=require_perm(...)
kb_admin_cmd = on_alconna(Alconna("kb_admin"), permission=require_perm("knowledge.admin"))
```

### 5.3 `/perm` 管理命令清单

| 命令 | 说明 | 所需权限节点 |
| :--- | :--- | :--- |
| `/perm whoami` | 查看当前 `uninfo` 身份、解析出的完整主体链与角色组 | 默认所有人允许 |
| `/perm nodes [prefix]` | 列出全机已注册权限节点与说明 | `uniperm.view` |
| `/perm check <node> [--subject <key>]` | 模拟并输出命中轨迹（命中主体/角色/规则/原因） | `uniperm.view` |
| `/perm rules <subject>` | 查看某主体直接规则与角色绑定 | `uniperm.view` |
| `/perm grant <subject> <node> [--deny] [--ttl 24h]` | 直接授予或拒绝主体权限节点 | `uniperm.manage` |
| `/perm revoke <subject> <node>` | 撤销主体上的指定权限节点 | `uniperm.manage` |
| `/perm role create\|delete\|list\|grant\|revoke\|inherit` | 管理 RBAC 角色组、角色权限与角色继承 | `uniperm.manage` |
| `/perm assign <subject> <role> [--ttl 7d]` | 将角色组分配给主体 | `uniperm.manage` |
| `/perm unassign <subject> <role>` | 移除主体的角色组 | `uniperm.manage` |
