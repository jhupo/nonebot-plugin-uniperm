# `nonebot-plugin-uniperm` 架构设计文档

> 本文描述**当前实现**（0.2.x）。重构决策与取舍见 [refactor-design.md](refactor-design.md)。

## 1. 定位与边界

uniperm 是 NoneBot2 的跨平台权限引擎：把「谁（主体）在什么场景下能不能做某件事（权限节点）」这件事
统一到一套模型里，业务插件只声明节点、挂守卫，其余全部由 uniperm 负责。

技术底座只有三个插件，没有别的：

| 依赖 | 用途 |
| :-- | :-- |
| `nonebot-plugin-alconna` | `/perm` 命令解析、`At` 段识别 |
| `nonebot-plugin-uninfo` | 跨平台身份（`Session` = user / scene / member.roles） |
| `nonebot-plugin-orm` | 规则与角色的持久化、alembic 迁移 |

**不做**的事：不做消息收发、不做 uniseg loader/exporter、不做定时任务（过期惰性判定）、
不做任何业务侧的拒绝文案（由业务方 `on_deny` 回调提供）。

## 2. 设计原则（硬约束）

1. **唯一声明入口是 `declare(NodeSpec(...))`**。角色、授权、主体链、判定、缓存都不需要注册动作。
2. **封装层级只有 `DecisionCache` + ORM 模型 + dataclass**。没有门面类、服务容器、Manager、`Protocol`。
3. **判定是纯函数**（`decision.decide`）：不碰数据库、不碰全局状态，可单独测试。
4. **主体键语法严格**：写命令时校验、读命令时构造，两边共用 `SubjectEntry.parse()`，
   不允许出现「写进去永远匹配不上」的键。
5. **不抛异常降级**：适配器没有 uninfo 支持时只 `warn`，主体链退化为 `(default,)`。
6. **不留兼容层**：旧公开 API（`uniperm_service` / `dispatch_perm` / `evaluate_subjects` / 模块级别名 /
   `check()` / `register_*`）全部删除。

## 3. 目录结构

```text
src/uniperm/
├── __init__.py            # require 依赖插件 + 公开 API 导出 + PluginMetadata
├── config.py              # Config（UNIPERM_* 环境变量）
├── i18n.py                # tarina.lang 封装，t() 缺参容错
├── locales/               # zh-CN.json / en-US.json
├── errors.py              # ErrorCode + 单一 UniPermError(code, **params)
├── utils.py               # Effect / utcnow / ensure_utc / is_expired / earliest / parse_duration
├── nodes.py               # 节点语法、declare、match_node 特异度
├── subjects.py            # 主体键语法、主体链、PermContext、resolve_context
├── models.py              # 5 张 SQLAlchemy 2.0 ORM 模型（无外键）
├── decision.py            # RuleRecord / Decision / decide / earliest_expiry（纯函数）
├── cache.py               # DecisionCache（LRU + 有效期钳制），模块级实例 cache
├── store.py               # 模块级异步函数：角色 / 授权 / 查询
├── engine.py              # evaluate()：装载规则 -> decide -> 缓存
├── dependencies.py        # explain / require_perm / perm_guard / PermCtx / DenyHandler
├── commands/              # /perm 命令层
│   ├── __init__.py        # Alconna 定义、perm_cmd、require_manage、run、主体参数解析
│   ├── grant.py           # grant / revoke / assign / unassign / rules
│   ├── role.py            # role create|delete|list|grant|revoke|inherit|uninherit
│   └── inspect.py         # whoami / nodes / check
├── integrations/
│   └── dingtalk/          # 仅 uninfo InfoFetcher（发现到适配器才 import）
└── migrations/            # alembic 0001 / 0002
```

## 4. 数据模型

5 张表，**没有任何外键约束**（级联删除由 `store.delete_role` 显式完成，避免不同数据库的 FK 行为差异）。

| 表 | 关键列 | 约束 |
| :-- | :-- | :-- |
| `uniperm_role` | `name`、`priority`、`description`、`created_at` | `name` unique + index |
| `uniperm_role_inherit` | `role_id`、`parent_role_id` | `uq_uniperm_role_inherit(role_id, parent_role_id)` |
| `uniperm_role_permission` | `role_id`、`node`、`effect`、`expires_at` | `uq_uniperm_role_perm_node(role_id, node)` |
| `uniperm_subject_role` | `subject_key`、`role_id`、`expires_at` | `uq_uniperm_subject_role` + `idx_uniperm_subject_role_key` |
| `uniperm_subject_permission` | `subject_key`、`node`、`effect`、`expires_at` | `uq_uniperm_subject_perm_node` + `idx_uniperm_subject_perm_key` |

`effect` 用 `Enum(Effect, values_callable=..., native_enum=False, length=16)` 落库为 `"allow"` / `"deny"`。
所有时间列都是 `DateTime(timezone=True)`，写入前经 `ensure_utc()` 归一为 UTC。

## 5. 权限节点

- 语法：`NODE_PATTERN = ^(?:\*|[a-z0-9_-]+(?:\.(?:[a-z0-9_-]+|\*))*)$`，即 `kb.write`、`kb.*`、`*`；
  不允许空段、`**`、尾随点。`normalize_node()` 去空白 + 小写 + 校验。
- `match_node(pattern, target)` 是全库唯一的节点匹配实现，返回**特异度**（越大越具体）：

| pattern | target | 特异度 |
| :-- | :-- | :-- |
| `kb.write` | `kb.write` | `len(target) + 1` |
| `kb.*` | `kb.write` | `len("kb") + 1` |
| `*` | 任意 | `0` |

- `declare(NodeSpec(name, default=None, description=""))`：完全相同的规格重复声明是幂等的，
  同名不同规格抛 `UniPermError(NODE_CONFLICT)`，不再静默覆盖。
- 模块底部内置声明 `uniperm.view` / `uniperm.manage`。

## 6. 主体模型

### 6.1 主体键语法

`前缀:段:段...`，任一段为空或含空白即非法；scope 段统一小写。

| 键形态 | 类型 | 优先级（越小越具体） |
| :-- | :-- | :--: |
| `user:<scope>:<scene_id>:<user_id>` | `scene_user` | 10 |
| `user:<scope>:<user_id>` | `user` | 20 |
| `role:<scope>:<scene_id>:<role_id>` | `scene_role` | 50 |
| `role:<scope>:<role_id>` | `role` | 60 |
| `scene:<scope>:<scene_id>` | `scene` | 70 |
| `scene_type:<scope>:<type>` | `scene_type` | 80 |
| `scope:<scope>` | `scope` | 90 |
| `default` | `default` | 100 |

### 6.2 主体链

`build_subject_chain(session)` 把 uninfo 的 `Session` 翻译成一条**从最具体到最宽泛**的链：

- 私聊场景不产出带 `scene_id` 的主体（`scene_user` / `scene_role` / `scene`）；
- 平台身份（群管理员、钉钉内部/外部）统一建模为 `Member.roles`，不另开主体类型；
- 先全部场景内角色、再全部平台角色，保证链按优先级单调不降；`dict.fromkeys` 去重。

### 6.3 上下文与降级

`PermContext`（frozen dataclass）：`scope / user_id / user_name / scene_id / scene_name /
scene_type / roles / subjects / session`。

`resolve_context(bot, event)`：

- `get_session()` 抛异常 → `warn`，按无会话处理；
- 返回 `None`（适配器无 uninfo 支持）→ `warn` 一次，主体链退化为 `(default,)`，scope 取适配器名小写。
  不抛异常、不加配置项。

## 7. 决策语义

`decide(chain, rules_by_subject, node, *, now, default_effect) -> Decision`：

1. 主体链按优先级升序遍历；
2. 每个主体收集「命中该节点（精确或通配）且未过期」的规则，组内按排序键降序：
   **`(节点特异度, 来源权重[直接=2 > 角色=1], 角色优先级, deny 权重)`**；
3. 取第一个候选即结论 —— 语义是**最具体主体胜出**：广域 deny 压不住具体 allow，
   deny 只在同一主体的同层规则之间生效；
4. 链上没有任何规则时回退：节点声明的 `default` → 全局 `uniperm_default_effect`。

`Decision.reason` 取值：`superuser` / `matched_direct` / `matched_role` / `node_default` / `default`。

`earliest_expiry()` 返回相关活跃规则里最早的 `expires_at`，供缓存钳制有效期。

## 8. 存储层（`store.py`）

全部是模块级异步函数，签名统一为 `(..., *, expires_at=None)`，写操作统一 `cache.invalidate()`：

- 角色：`create_role` / `delete_role`（显式级联删 `RolePermission` / `SubjectRole` / 双向 `RoleInheritance`）/
  `add_role_inheritance`（成环检测） / `remove_role_inheritance` / `grant_role_permission` /
  `revoke_role_permission`
- 主体：`assign_role` / `unassign_role` / `grant_subject` / `revoke_subject`
- 查询：`list_roles` / `list_rules` / `subject_summary` / `load_rules(subject_keys, *, now)`

`load_rules` 的要点：角色图只展开一次；继承链上 `RoleInheritance` 与 `RolePermission` 的
`expires_at` 取 `earliest`；没有任何有效规则的主体不会留下空 bucket。

异步 ORM 细节：写函数一律先 `await session.flush()` 读值再 `commit()`，
避免 `commit()` 后属性 expire 在异步下触发 `MissingGreenlet`。

## 9. 缓存（`cache.py`）

- 键：`(version, subject_keys, node)`；`version` 由 `invalidate()` 递增，任何写操作都会 bump + 清空。
- 条目有效期由调用方给出：`min(now + ttl, 相关规则里最早的 expires_at)`，
  因此「规则过期导致结论变化」不会因为缓存漏判。
- `OrderedDict` 实现 LRU，超过 `uniperm_cache_max_entries` 淘汰最久未用；`ttl=0` 或 `max_entries=0` 即禁用。

## 10. 编排（`engine.evaluate`）

```python
async def evaluate(subject_keys, node, *, now=None) -> Decision
```

`now is None` 走缓存；传入 `now` 时跳过缓存（测试与回溯用）。

## 11. 依赖注入与拒绝文案

```python
DenyHandler = Callable[[PermContext, Decision], Awaitable[str | None]]
PermCtx = Annotated[PermContext, Depends(resolve_context)]

async def explain(bot, event, node, *, context=None) -> Decision
def require_perm(node, *, on_deny=None) -> Permission
def perm_guard(node, *, on_deny=None) -> Depends
```

- `explain()` 是**唯一判定出口**：先 superuser 旁路（`uniperm_superuser_bypass`），再走主体链判定；
  `/perm check` 复用它，不会绕过旁路。
- 被拒时调用业务方的 `on_deny(ctx, decision)`：返回 `str` → `require_perm` 用 `bot.send(event, text)`，
  `perm_guard` 用 `matcher.finish(text)`；返回 `None` 或未提供回调 → 静默拒绝。
- uniperm 不内置任何拒绝文案，也没有 `uniperm_deny_reply` 配置项。
- `perm_guard` 是 `Depends`，可直接作为 `handle()` 参数；也可以放进
  `on_alconna(...).assign(..., parameterless=[...])`。

## 12. 命令层（`commands/`）

单个 matcher `perm_cmd = on_alconna(perm_alc, use_cmd_start=True, auto_send_output=True,
block=True, priority=5)`；每个子命令是一个独立的 `@perm_cmd.handle()`，用 `arp.find("路径")`
判断是否轮到自己，没有集中式分发表。

| 命令 | 说明 | 守卫 |
| :-- | :-- | :-- |
| `/perm whoami` | 当前身份、会话信息与主体链 | 无 |
| `/perm nodes [prefix]` | 已声明节点列表 | `uniperm.manage` |
| `/perm check <node>` | 校验**当前发言人**并输出命中轨迹 | `uniperm.manage` |
| `/perm rules <subject>` | 主体的直接规则与绑定角色 | `uniperm.manage` |
| `/perm grant <subject> <node> [--deny] [--ttl]` | 授予/拒绝主体节点 | `uniperm.manage` |
| `/perm revoke <subject> <node>` | 撤销主体节点 | `uniperm.manage` |
| `/perm assign <subject> <role> [--ttl]` | 为主体分配角色 | `uniperm.manage` |
| `/perm unassign <subject> <role>` | 移除主体角色 | `uniperm.manage` |
| `/perm role create\|delete\|list\|grant\|revoke\|inherit\|uninherit` | 角色、角色权限与继承 | `uniperm.manage` |

- 守卫 `require_manage(bot, event, matcher)` 必须在 `arp.find()` 命中**之后**调用
  （否则同一条消息会被每个处理器各判一次），被拒时用 uniperm 自己的 i18n 文案 `error.denied` 结束，
  不执行任何写操作。
- `run(matcher, coro)` 统一收敛错误：`UniPermError` → `t(f"error.{code}", **params)`，
  其他异常 → `error.internal_error`。
- 主体参数 `SubjectArg = At | str`（`At` 在前，真实 @ 段不会被字符串吞掉）：支持 `me` / `here` /
  `@用户` / 显式主体键。`@用户` 依赖适配器注册了 uniseg loader；钉钉不提供，用 `me` / `here` / 显式键。
- 子命令处理器必须先于兜底帮助 `_on_perm_help` 注册（`from . import grant, inspect, role` 放在
  `@perm_cmd.handle()` 之前），否则兜底会永远抢先 `finish`。

## 13. 错误与 i18n

```python
class ErrorCode(StrEnum):
    INVALID_NODE / INVALID_SUBJECT / INVALID_DURATION / ROLE_NOT_FOUND /
    ROLE_ALREADY_EXISTS / CYCLIC_INHERITANCE / NODE_CONFLICT / INTERNAL_ERROR

class UniPermError(Exception):
    def __init__(self, code: ErrorCode, **params: object) -> None: ...
```

每个 code 的 params 键固定（`node` / `subject` / `raw` / `role` / `child`+`parent` / `reason`），
`t()` 用 `format_map` 容错，缺参不炸。`locales/zh-CN.json` 与 `locales/en-US.json` 键保持对齐。

## 14. 配置

| 环境变量 | 默认 | 说明 |
| :-- | :-- | :-- |
| `UNIPERM_DEFAULT_EFFECT` | `deny` | 节点未声明默认效果、链上无规则时的兜底 |
| `UNIPERM_CACHE_TTL_SECONDS` | `300` | 判定缓存最长存活时间 |
| `UNIPERM_CACHE_MAX_ENTRIES` | `4096` | 判定缓存条目上限 |
| `UNIPERM_SUPERUSER_BYPASS` | `true` | superuser 是否直接放行 |

## 15. 钉钉集成（`integrations/dingtalk/`）

只解决一件事：**uninfo 不支持 `jhupo/adapter-ding`，我们补一个身份 fetcher**。

- `integrations/__init__.py` 用 `importlib.util.find_spec("nonebot.adapters.dingtalk")` 自动发现，
  装了就 import，没装就什么都不做，没有任何显式注册入口。
- `Loader.get_fetcher()` 内部延迟 import 适配器；`DingTalkFetcher.supply_self` 用 `SupportScope.ding`。
- `extract_scene`：只有 `scene_kind == "group"` 才用会话 ID 且类型为 GROUP，其余退化到 `user_id` + PRIVATE。
- `extract_member`：私聊也返回 Member，角色 `ADMINISTRATOR(10)` / `MEMBER(1)` + `INTERNAL(5)` / `EXTERNAL(0)`。
- 6 个 `query_*` 全部 `raise NotImplementedError`（uninfo 会吞成 `None`）。
- **不做** uniseg loader / builder / exporter / `send_to` / `Target`。

## 16. 公开 API

```python
from uniperm import (
    # 判定
    require_perm, perm_guard, explain, PermCtx, DenyHandler,
    # 节点
    declare, NodeSpec,
    # 管理
    create_role, delete_role, add_role_inheritance, remove_role_inheritance,
    grant_role_permission, revoke_role_permission, assign_role, unassign_role,
    grant_subject, revoke_subject, list_roles, list_rules, subject_summary,
    # 类型
    PermContext, SubjectEntry, SubjectKind, Decision, RuleRecord, Effect,
    RoleInfo, SubjectSummary,
    # 错误与配置
    UniPermError, ErrorCode, Config,
)
```

业务接入：

```python
from nonebot import require

require("uniperm")
from uniperm import NodeSpec, PermCtx, declare, perm_guard, require_perm

declare(NodeSpec("knowledge.read", description="检索知识库"))
declare(NodeSpec("knowledge.write", description="编辑知识库"))

search = on_command("search", permission=require_perm("knowledge.read"))

@search.handle()
async def _handle(ctx: PermCtx):
    ...
```

## 17. 迁移

| revision | 内容 |
| :-- | :-- |
| `0001_uniperm` | 建 5 张表（含外键、`granted_by`、`created_at`） |
| `0002_uniperm` | 用 `batch_alter_table` 删 4 个外键、删 `granted_by` / `created_at`（3 张表）、`effect` 改为非原生枚举 |

两者都提供完整 `downgrade()`；已验证 `upgrade → check（无差异）→ downgrade base → upgrade → check`
全链路通过。

## 18. 测试与 CI

- `tests/conftest.py`：模块级 `nonebot.init()`（收集期就要 import uniperm）+ 注册假 uninfo fetcher +
  `FakeEvent` / `FakeMessage` / `FakeSegment`；`fresh_db` 每个用例重建表并 `cache.invalidate()`。
- 覆盖：`test_nodes` / `test_decision` / `test_cache` / `test_subjects` / `test_store` /
  `test_commands`（走真实 matcher，含 `on_deny` 回调与守卫）/ `test_dingtalk`。
- CI：ruff + pytest，Python 3.11 / 3.12 / 3.13。
