# `nonebot-plugin-uniperm` 架构设计文档

> 核心是权限库。管理命令是独立的 NoneBot 子插件，默认不加载。

## 1. 定位与边界

uniperm 是 NoneBot2 的跨平台权限引擎：把「谁（主体）在什么场景下能不能做某件事（权限节点）」这件事
统一到一套模型里，业务插件只声明节点、挂守卫，其余全部由 uniperm 负责。

框架依赖按实际用途加载：

| 依赖 | 用途 |
| :-- | :-- |
| `nonebot-plugin-alconna`（可选） | `/perm` 命令解析、`At` 段识别 |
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
5. **只对明确不支持的事件降级**：已注册的身份集成出错不能继承匿名授权。
6. **不留兼容层**：旧公开 API（`uniperm_service` / `dispatch_perm` / `evaluate_subjects` / 模块级别名 /
   `check()` / `register_*`）全部删除。

## 3. 目录结构

```text
src/uniperm/
├── __init__.py            # require 依赖插件 + 公开 API 导出 + PluginMetadata
├── config.py              # Config（UNIPERM_* 环境变量）
├── i18n/                  # tarina.lang 模板、生成模型、Schema 和中英文语言包
├── errors.py              # ErrorCode + 单一 UniPermError(code, **params)
├── utils.py               # Effect / utcnow / ensure_utc / is_expired / earliest / parse_duration
├── nodes.py               # 节点语法、declare、match_node 特异度
├── subjects.py            # 主体键语法、主体链、PermContext、resolve_context
├── models.py              # 5 张 SQLAlchemy 2.0 ORM 模型（无外键）
├── decision.py            # RuleRecord / Decision / decide（纯函数）
├── cache.py               # DecisionCache（LRU + 有效期钳制），模块级实例 cache
├── store.py               # 模块级异步函数：角色 / 授权 / 查询
├── engine.py              # evaluate()：装载规则 -> decide -> 缓存
├── dependencies.py        # explain / require_perm / perm_guard / PermCtx / DenyHandler
├── consts.py              # NoneBot 日志入口
├── builtins/plugins/commands/  # 可选管理插件
│   ├── __init__.py        # Alconna 定义、perm_cmd、manage_guard、reply、主体参数解析
│   ├── grant.py           # grant / revoke / assign / unassign / rules
│   ├── role.py            # role create|delete|list|grant|revoke|inherit|uninherit
│   ├── dingtalk.py        # 仅供 /perm 使用的局部消息扩展
│   └── inspect.py         # whoami / nodes / check
├── integrations/
│   └── dingtalk/          # 原版和 DWS 身份映射，不依赖命令插件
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

- `normalize_node()` 去除两端空白、转小写并校验。通配符只能是独立的 `*` 或末尾的 `.*`。
- `match_node()` 返回 `(匹配类别, 前缀深度)`，未命中返回 `None`。精确匹配 `(2, 0)` 优先于
  前缀匹配 `(1, 深度)` 和全局匹配 `(0, 0)`。例如 `kb.*` 同时匹配 `kb` 和 `kb.read`，但都让位于精确规则。

- `declare(NodeSpec(name, default=None, description=""))`：完全相同的规格重复声明是幂等的，
  同名不同规格抛 `UniPermError(NODE_CONFLICT)`，不再静默覆盖。
- 只有命令子插件声明 `uniperm.manage`。关闭子插件不删除已有规则。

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

`context_from_session(session)` 把 uninfo 的 `Session` 翻译成一条**从最具体到最宽泛**的链：

- 私聊场景不产出带 `scene_id` 的主体（`scene_user` / `scene_role` / `scene`）；
- 平台身份（群管理员、钉钉内部/外部）统一建模为 `Member.roles`，不另开主体类型；
- 先全部场景内角色、再全部平台角色，保证链按优先级单调不降；`dict.fromkeys` 去重。

### 6.3 上下文与降级

`PermContext`（frozen dataclass）：`scope / user_id / user_name / scene_id / scene_name /
scene_type / roles / subjects / session`。

`resolve_context(bot, event)`：

- `get_session()` 抛异常 → 向上抛出，不使用可能已有授权的 `default` 主体；
- 无适配器或无对应事件处理器时，仅使用 `default`，仍应用节点和全局默认值。
- uninfo 也可能把加载失败、已匹配处理器抛出的 `NotImplementedError` 转换成 `None`。仅在空结果时核对
  注册表和事件处理器；加载失败或匹配处理器（含 wildcard）但无结果时抛出异常，不查询权限规则。
- 规范化一次用户、场景和平台角色，同时构造显示数据与主体链。身份段为空或含主体分隔符时不参与授权。

## 7. 决策语义

`decide(chain, rules_by_subject, node, *, node_default=None, default_effect) -> Decision`：

1. 主体链按优先级升序遍历；
2. 每个主体只遍历一次存储层返回的有效规则，保留匹配项中排名最高的一条：
   **`(节点特异度, 来源权重[直接=2 > 角色=1], 角色优先级, deny 权重)`**；
3. 取第一个候选即结论 —— 语义是**最具体主体胜出**：广域 deny 压不住具体 allow，
   deny 只在同一主体的同层规则之间生效；
4. 链上没有任何规则时回退：节点声明的 `default` → 全局 `uniperm_default_effect`。

`Decision.reason` 取值：`superuser` / `matched_direct` / `matched_role` / `node_default` / `default`。

`Decision.allowed` 由 `effect` 推导；`SubjectEntry.priority` 由 `kind` 推导，展示主体标识使用 `key`。

## 8. 存储层（`store.py`）

全部是模块级异步函数，签名统一为 `(..., *, expires_at=None)`，写操作统一 `cache.invalidate()`：

- 角色：`create_role` / `delete_role`（显式级联删 `RolePermission` / `SubjectRole` / 双向 `RoleInheritance`）/
  `add_role_inheritance`（成环检测） / `remove_role_inheritance` / `grant_role_permission` /
  `revoke_role_permission`
- 主体：`assign_role` / `unassign_role` / `grant_subject` / `revoke_subject`
- 查询：`list_roles` / `list_rules` / `subject_summary` / `load_rules(subject_keys, *, now)`

`load_rules` 的要点：角色图只展开一次；角色指派 `SubjectRole` 与 `RolePermission` 的
`expires_at` 取 `earliest`；没有任何有效规则的主体不会留下空 bucket。

写事务由 `_write_session` 统一提交并使本进程缓存失效。SQLite 先用 `BEGIN IMMEDIATE` 预留写事务；
支持行锁的数据库在修改角色关联前锁定角色，修改继承图时按 ID 顺序锁定角色集合，再检查环。
需要读取数据库生成值时先 `flush()`，
避免 `commit()` 后属性 expire 在异步下触发 `MissingGreenlet`。

## 9. 缓存（`cache.py`）

- 键：`(subject_keys, node)`。写事务提交或声明带默认值的新节点时，清空本进程缓存并递增版本。
  异步读取前记录版本，返回后版本不一致时不写回旧结果。多进程若要求即时撤权，应禁用本地缓存。
- 缓存截止时间取 `now + ttl` 与胜出规则过期时间的较早者。未胜出规则过期不会改变当前判定。
- `OrderedDict` 实现 LRU，超过 `uniperm_cache_max_entries` 淘汰最久未用；`ttl=0` 或 `max_entries=0` 即禁用。

## 10. 编排（`engine.evaluate`）

```python
async def evaluate(subjects: Sequence[SubjectEntry], node, *, now=None) -> Decision
```

`now is None` 走缓存；传入 `now` 时跳过缓存（测试与回溯用）。

## 11. 依赖注入与拒绝文案

```python
DenyHandler = Callable[[PermContext, Decision], Awaitable[str | None]]
PermCtx = Annotated[PermContext, Depends(_handler_context)]

async def explain(bot, event, node, *, context=None) -> Decision
def require_perm(node) -> Permission
def perm_guard(node, *, on_deny=None) -> DependsInner
```

- `require_perm`、`perm_guard` 与 `PermCtx` 通过同一个依赖复用单次事件的身份。超级用户直接通过权限检查，
  仅处理器明确请求 `PermCtx` 时才为其查询身份。`explain()` 主动调用同一旁路规则，可复用已有上下文。
- 平台身份扩展交给 uninfo，消息扩展交给 Alconna，拒绝反馈交给 `on_deny`。第三方管理界面直接使用公开 API，
  不需要继承基类。没有可覆盖判定结果的钩子，也没有第二套插件管理器。
- `require_perm` 在命令匹配前只返回布尔值，不发送消息。需要拒绝文案时改用处理器级 `perm_guard`，
  在匹配后调用 `on_deny(ctx, decision)` 并通过 `matcher.finish(text)` 结束；无文案则静默结束。
- uniperm 不内置任何拒绝文案，也没有 `uniperm_deny_reply` 配置项。
- `perm_guard` 是 `Depends`，可直接作为 `handle()` 参数；也可以放进
  `on_alconna(...).assign(..., parameterless=[...])`。

## 12. 可选管理插件（`builtins/plugins/commands/`）

安装 `nonebot-plugin-uniperm[commands]` 后，在加载核心前设置 `UNIPERM_BUILTIN_PLUGINS=["commands"]`，
或先 `require("uniperm")` 再 `require("uniperm.builtins.plugins.commands")`。两者均由 NoneBot 去重。
未安装命令依赖却显式启用时报告缺少的 extra。核心不依赖 Alconna，关闭命令仍可使用全部身份集成。
根帮助使用 `get_help()`，角色组使用 `format_node([arp.header_result, "role"])`。前缀跟随 NoneBot。

单个 matcher `perm_cmd = on_alconna(perm_alc, use_cmd_start=True, auto_send_output=True,
block=True, priority=5)`；使用 `@perm_cmd.assign("路径", parameterless=[manage_guard])`，
由 Alconna 先匹配路径，再执行管理守卫。`whoami` 不挂守卫。

| 命令 | 说明 | 守卫 |
| :-- | :-- | :-- |
| `/perm whoami` | 当前身份、会话信息与主体链 | 无 |
| `/perm nodes [prefix]` | 已声明节点列表 | `uniperm.manage` |
| `/perm check <node>` | 校验**当前发言人**并输出命中轨迹 | `uniperm.manage` |
| `/perm rules <subject>` | 主体的直接规则与绑定角色 | `uniperm.manage` |
| `/perm grant <subject> <node> [--deny] [--ttl <duration>]` | 授予/拒绝主体节点 | `uniperm.manage` |
| `/perm revoke <subject> <node>` | 撤销主体节点 | `uniperm.manage` |
| `/perm assign <subject> <role> [--ttl <duration>]` | 为主体分配角色 | `uniperm.manage` |
| `/perm unassign <subject> <role>` | 移除主体角色 | `uniperm.manage` |
| `/perm role create\|delete\|list\|grant\|revoke\|inherit\|uninherit` | 角色、角色权限与继承 | `uniperm.manage` |

- `manage_guard` 复用 `perm_guard`，拒绝时使用 `error.denied`，不执行写操作。
- `me` 和 `here` 只从已解析的主体链选择用户或场景。私聊没有 `here`，无会话时两者都不可用。
- `@reply` 保留处理器签名并 统一收敛错误：`UniPermError` → `lang.require("uniperm", f"error.{code}").format(**params)`，
  框架控制流原样传播，其他异常 → `error.internal_error`。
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

静态文案使用 `Lang.uniperm` 下的生成属性；动态错误码和判定原因使用 `lang.require`。
原始 `Decision.reason`、节点名、主体键和 `Effect` 不翻译。仅命令层把判定原因转换成用户文案。
格式化缺参会报错，不保留未替换的占位符。未预期异常的详情只写日志，用户收到通用提示。

Alconna 帮助和内置节点描述用 `LangItem.cast()` 延迟到显示时翻译。插件元数据在加载时取字符串；
`CommandMeta.example` 在注册时需要调用字符串的 `replace()`，因此也立即取值。

在 `src/uniperm/i18n/` 内维护 `.template.json` 和 `zh-CN.json`、`en-US.json`。
新增或修改键后，在该目录依次运行 `tarina-lang schema` 和 `tarina-lang model`，同步提交生成文件。
不要手改生成的 Python 模型和 Schema。仅调整译文时无需重新生成。

日志复用 `logger_wrapper("UniPerm")`。配置和筛选由 NoneBot 负责。身份集成注册用 DEBUG，规则计算用 TRACE，
已提交的角色、继承、指派、授权变更用 INFO。日志中的动态标签与换行先转义；回滚和重复请求不记录成功变更。
运行日志不是带操作者、完整前后快照的审计记录。

## 14. 配置

| 环境变量 | 默认 | 说明 |
| :-- | :-- | :-- |
| `UNIPERM_BUILTIN_PLUGINS` | `[]` | 仅接受 `commands`，默认关闭 |
| `UNIPERM_DEFAULT_EFFECT` | `deny` | 节点未声明默认效果、链上无规则时的兜底 |
| `UNIPERM_CACHE_TTL_SECONDS` | `300` | 判定缓存最长存活时间 |
| `UNIPERM_CACHE_MAX_ENTRIES` | `4096` | 判定缓存条目上限 |
| `UNIPERM_SUPERUSER_BYPASS` | `true` | superuser 是否直接放行 |

两个缓存参数均必须非负，任一为零即关闭判定缓存。

## 15. 钉钉集成（`integrations/dingtalk/`）

`dingtalk/__init__.py` 分别探测 `nonebot.adapters.dingtalk` 和 `nonebot.adapters.dingtalk_dws`，
按适配器名称向 uninfo 注册 Loader。两者可独立安装或共存；首次获取 fetcher 时才导入对应事件类型。
`fetcher.py` 复用用户、场景和角色映射，不提供远程查询。两者共享 `SupportScope.ding`，
相同主体键命中同一份规则，不推断不同 ID 的账号关系。

- `main.py`：原版钉钉处理群聊、私聊和卡片回调。按 `is_admin` 生成 `ADMINISTRATOR` 或 `MEMBER`，
  按 `identity` 追加 `INTERNAL` 或 `EXTERNAL`。非群聊以用户 ID 作为私聊场景。
- `dws.py`：仅处理群消息。`me` 使用事件的 `user_id`（优先 `senderOpenDingTalkId`，否则 `senderId`），
  `here` 使用 `group_id`，不按话题拆分。仅 `sender_type=user` 具有 `MEMBER`；会话缓存键包含发送者类型，
  防止同 ID 的机器人复用成员角色。DWS 不推断管理权限或内外部身份。
- `/perm` 的局部 Alconna 扩展读取两种钉钉适配器处理后的纯文本，允许适配器去除对机器人的提及。
  其他提及、附件等非文本段不参与命令解析。目标用 `me`、`here` 或显式主体键。
  不注册全局 uniseg loader、builder、exporter 或 `send_to`。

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
from nonebot import on_command, require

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

此次子插件拆分不改表结构，不清理未声明的节点或已有授权。

## 18. 测试与 CI

- `tests/conftest.py`：模块级 `nonebot.init()`（收集期就要 import uniperm）+ 注册假 uninfo fetcher +
  `FakeEvent` / `FakeMessage` / `FakeSegment`；每次 pytest 会话使用独立 SQLite 临时文件；`fresh_db` 每个用例重建表并 `cache.invalidate()`。
- 覆盖：`test_nodes` / `test_decision` / `test_cache` / `test_subjects` / `test_store` /
  `test_commands`（走真实 matcher，含 `on_deny` 回调与守卫）/ `test_dingtalk` / `test_dingtalk_dws`。
- `test_plugins` 使用独立进程验证默认、显式加载、前缀和缺依赖行为，`test_dependencies` 不依赖 Alconna。
- CI：Python 3.11 / 3.12 / 3.13 分核心与完整两组执行 Ruff 和 pytest。
