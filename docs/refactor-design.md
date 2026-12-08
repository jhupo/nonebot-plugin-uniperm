# uniperm 重构设计方案

> 目标版本：uniperm 0.x → 1.0（破坏性重构，不保留兼容层）
> 依赖基线：`nonebot2>=2.5`、`nonebot-plugin-uninfo>=0.11`、`nonebot-plugin-orm`、`nonebot-plugin-alconna>=0.62`、Python `>=3.11,<3.15`
> 可选：`uniperm[dingtalk]` → `nonebot-adapter-dingtalk>=0.4.0`

---

## 1. 项目定位与边界

**uniperm 是 NoneBot2 的通用权限控制插件库**：为其他插件提供「谁（主体）对哪个节点（node）能做什么（effect）」的**存储与判定**。

它只依赖两个外部能力：

| 方向 | 能力 | 来源 |
| :-- | :-- | :-- |
| 入 | 调用人身份（用户 / 场景 / 成员角色） | `nonebot-plugin-uninfo` 的 `Session` |
| 出 | 回一句纯文本 | `matcher.finish()` / `bot.send()`，由适配器自己完成 |

**明确不做**（越界即视为设计错误）：

- 不做消息收发、富文本、卡片、主动推送、`Target` 等能力（现 `adapters/dingtalk_uniseg.py` 全部属于此类，删除）。
- 不内置任何「权限拒绝」文案——文案由业务方通过回调提供（见 §11）。
- 不做业务逻辑、不做节点的业务语义解释。

---

## 2. 设计原则（硬约束）

1. **禁止过度封装 / 重复封装**
   - 不新增没有独立状态的类（无 Facade / Manager / Helper / Service 容器）。
   - 不写 `a()` 内部只有 `return b()` 的空壳函数。
   - 一个概念只允许一处实现：过期判断、节点匹配、scope 来源、主体链构建、命令分派。
   - 除 uninfo / uniseg 要求继承的基类外，不写 `ABC` / `Protocol`。
2. **目录命名**：不出现 `api/`、`services/`、`adapters/`（与 nonebot 适配器撞名）。只用 `commands/`、`integrations/` 两个包，其余顶层扁平。
3. **禁止显式注册**：不出现 `register_*()` 函数、不出现模块级别名表、不手动改第三方全局字典做注册。集成靠 import 自动发现 + 自安装。唯一保留的声明入口是**权限节点声明**（领域必需）。
4. **禁止兼容代码**：旧公开 API、旧 fallback、旧双轨分派全部删除，不留薄再导出。
5. **Python ≥ 3.11**：跟随 `jhupo/adapter-ding` v0.4.0。

---

## 3. 目录结构

```
src/uniperm/
  __init__.py          # 唯一 require 点 + PluginMetadata + 公开 API 再导出
  config.py            # Config / plugin_config
  errors.py            # UniPermError(code, **params) + ErrorCode 常量
  i18n.py              # t()（仅用于 uniperm 自身管理命令与自身错误）
  utils.py             # utcnow / ensure_utc / parse_duration / is_expired
  nodes.py             # 节点语法 + 匹配 + 节点声明表（模块级 dict + 函数）
  models.py            # ORM（5 张表）
  subjects.py          # SubjectKind / SubjectEntry / 主体链 / PermContext / resolve_context
  store.py             # DB 读写函数（角色、授权、规则加载、角色闭包）
  decision.py          # decide() 纯函数 + Decision / RuleRecord
  cache.py             # DecisionCache（唯一有状态的类）
  engine.py            # evaluate()（store + decision + cache 编排）
  dependencies.py      # PermCtx / explain / require_perm / perm_guard / DenyHandler
  commands/
    __init__.py        # matcher + Alconna 定义 + run() + import 三个 handler 模块
    grant.py
    role.py
    inspect.py
  integrations/
    __init__.py        # 探测并 import dingtalk（3 行）
    dingtalk/
      __init__.py      # 自安装：uninfo.adapters.loaders["dingtalk"] = Loader()
      constraint.py    # 唯一一处伪造 adapter 枚举（上游 SupportAdapter 缺 dingtalk）
      fetcher.py       # uninfo InfoFetcher（延迟 import 适配器）
tests/
  test_nodes.py  test_decision.py  test_cache.py  test_subjects.py
  test_store.py  test_commands.py  test_dingtalk.py
```

**依赖方向（单向，禁止反向）**

```
commands → dependencies → engine → { store → models, decision, cache, nodes }
                          ↘ subjects → uninfo
integrations/dingtalk → uninfo（+ 延迟 import 适配器）
```

**有状态的类只有**：`DecisionCache`、5 个 ORM 模型、4 个 dataclass（`SubjectEntry` / `PermContext` / `Decision` / `RuleRecord`）、uninfo 要求的 `InfoFetcher` 子类。

---

## 4. 数据模型（`models.py`）

沿用 5 张表：

| 表 | 说明 |
| :-- | :-- |
| `uniperm_role` | 角色：`name` 唯一、`priority`、`description` |
| `uniperm_role_inherit` | 角色继承：`(role_id, parent_id)` 复合主键 |
| `uniperm_role_permission` | 角色 → 节点规则 |
| `uniperm_subject_role` | 主体 → 角色指派 |
| `uniperm_subject_permission` | 主体 → 节点直接规则 |

改动：

- `effect` 列改为 `Enum(Effect)`（不再 `String(16)` + `cast`），非法值在 DB 层不可能存在。
- `subject_key` 入库前统一经 `SubjectEntry.parse()` 校验（§6），列长 256。
- **外键不依赖 DB cascade**：`store.delete_role()` 在同一事务显式删除 `role_permission` / `subject_role` / `role_inherit`（SQLite 默认 `foreign_keys=0`，已实测）。
- 时间统一 `DateTime(timezone=True)` + `utils.utcnow()`；读取侧统一 `utils.ensure_utc()`。
- 新增 alembic `0002`：effect 列转 Enum + 索引补齐。属破坏性 schema 变更，写迁移而非兼容层。

---

## 5. 节点（`nodes.py`）

```python
NODE_PATTERN = r"^(\*|[a-z0-9_-]+(\.[a-z0-9_-]+)*(\.\*)?)$"

@dataclass(frozen=True)
class NodeSpec:
    name: str
    default: Effect | None = None      # 未命中规则时的节点默认
    description: str = ""

def normalize_node(raw: str) -> str            # 小写 + 语法校验，非法抛 UniPermError(INVALID_NODE)
def match_node(pattern: str, target: str) -> int | None   # 命中返回 specificity，否则 None
def declare(spec: NodeSpec) -> None            # 唯一保留的声明式入口
def get_node(name: str) -> NodeSpec | None
def node_default(name: str) -> Effect | None
```

- specificity：精确匹配 `1000 + depth`；前缀通配 `a.b.*` 为 `100 + depth`；全局 `*` 为 `1`。
- `declare()` 幂等：同名且内容一致 → 忽略；同名但内容不同 → 抛 `UniPermError(NODE_CONFLICT)`（现状是静默覆盖）。
- 节点表是模块级 `dict[str, NodeSpec]`，不封装成类。

---

## 6. 主体模型（`subjects.py`）

**唯一来源**：主体链只从 `uninfo.Session` 推导。删除 `extract_fallback_subjects`、`_uninfo_supports_adapter`、`resolve_adapter_session`、subject provider 注册表、`tag:` 主体。

```python
class SubjectKind(StrEnum):
    SCENE_USER = "scene_user"      # 群内成员
    USER = "user"                  # 用户
    SCENE_ROLE = "scene_role"      # 群内角色
    ROLE = "role"                  # 平台角色
    SCENE = "scene"                # 场景
    SCENE_TYPE = "scene_type"      # 场景类型
    SCOPE = "scope"                # 平台
    DEFAULT = "default"            # 兜底

SUBJECT_PRIORITY: Mapping[SubjectKind, int]   # 集中一张表，禁止各处硬编码

@dataclass(frozen=True)
class SubjectEntry:
    key: str
    kind: SubjectKind
    priority: int
    label: str = ""

    @classmethod
    def parse(cls, raw: str) -> "SubjectEntry": ...   # 语法校验 + scope 小写归一

def build_subject_chain(session: Session) -> tuple[SubjectEntry, ...]: ...

@dataclass(frozen=True)
class PermContext:
    scope: str
    user_id: str
    user_name: str | None
    scene_id: str | None
    scene_name: str | None
    scene_type: str | None
    roles: tuple[str, ...]
    subjects: tuple[SubjectEntry, ...]
    session: Session | None

async def resolve_context(bot: Bot, event: Event) -> PermContext: ...
```

规则：

- `scene_type` 用 `SceneType(x).name.lower()`（删除手工复刻的 `_SCENE_TYPE_LABELS`）。
- **平台身份统一建模为 `Member.roles`**（如钉钉 `ADMINISTRATOR` / `INTERNAL` / `EXTERNAL`），不再有 `tag:` 主体和 provider 机制。
- 主体键语法：`<kind>:<scope>[:<scene_id>][:<id>]`；`SubjectEntry.parse()` 是入库与解析的**唯一**校验点（现状 `grant_subject("asdf")` 都能成功）。
- **无 uninfo 支持的适配器（跟 uninfo 一样处理）**：`get_session()` 返回 `None` 时不抛异常、不加配置项，只 `warn`，主体链退化为 `(default,)`，按全局默认效果判定（默认 deny，最保守）。

---

## 7. 决策语义（`decision.py`）

```python
@dataclass(frozen=True)
class RuleRecord:
    subject_key: str
    node: str            # 规则节点（可能是通配）
    effect: Effect
    source: Literal["direct", "role"]
    role_name: str | None
    role_priority: int
    expires_at: datetime | None

@dataclass(frozen=True)
class Decision:
    node: str
    allowed: bool
    effect: Effect
    reason: str                     # matched_direct / matched_role / node_default / default / superuser
    matched_subject: str | None
    matched_rule: RuleRecord | None
    checked_subjects: tuple[str, ...]

def decide(
    chain: tuple[SubjectEntry, ...],
    rules_by_subject: Mapping[str, Sequence[RuleRecord]],
    node: str,
    *,
    now: datetime,
    default_effect: Effect,
) -> Decision: ...
```

**语义（已确认保持不变）**

1. 按主体链**从最具体到最宽泛**遍历，**第一个存在匹配规则的主体直接胜出**（广域 deny 压不住具体 allow）。
2. 同一主体内排序键：`specificity` → `direct > role` → `role.priority` → `deny > allow`。
3. 无任何匹配 → 节点声明默认值（`node_default`）→ 全局 `uniperm_default_effect`。
4. 过期规则在装载与判定两侧共用同一个 `utils.is_expired()`（删除现有两份实现）。

> 语义必须写进 docstring + 决策矩阵单测（跨主体、广域 deny、角色优先级、通配符、过期各一条 case）。

---

## 8. 存储层（`store.py`）

模块级 async 函数，无类：

```python
# 角色
async def create_role(name, *, priority=0, description="") -> PermRole
async def delete_role(name) -> None                  # 显式级联删三张关联表
async def add_role_inheritance(role, parent) -> None # 环检测
async def remove_role_inheritance(role, parent) -> None
async def grant_role_permission(role, node, *, effect="allow", expires_at=None) -> RolePermission
async def revoke_role_permission(role, node) -> None
# 主体
async def assign_role(subject_key, role, *, expires_at=None) -> SubjectRole
async def unassign_role(subject_key, role) -> None
async def grant_subject(subject_key, node, *, effect="allow", expires_at=None) -> SubjectPermission
async def revoke_subject(subject_key, node) -> None
# 查询
async def list_roles() -> list[RoleInfo]
async def list_rules(subject_key) -> list[RuleRecord]
async def subject_summary(subject_key) -> SubjectSummary
async def load_rules(subject_keys, *, now) -> dict[str, list[RuleRecord]]   # 一次拿齐：直接规则 + 角色闭包 + 角色规则
```

- 角色图展开（继承闭包）只做一次，缓存未命中时不再全表拉 `RoleInheritance` 反复 BFS。
- 环检测与展开逻辑同处一处（现状分散在 service 与 engine）。
- 所有写操作后调用 `cache.invalidate()`（bump version + 清空）。

---

## 9. 缓存（`cache.py`）

```python
class DecisionCache:
    def __init__(self, *, ttl_seconds: int, max_entries: int) -> None: ...
    def get(self, key) -> Decision | None: ...
    def set(self, key, decision: Decision, *, valid_until: datetime) -> None: ...
    def invalidate(self) -> None: ...
```

- 条目有效期 = `min(ttl, 命中规则中最早的 expires_at - now)` → **惰性过期不再被缓存架空**（现状 P0：TTL 300s 会让 1s 后过期的规则继续生效）。
- LRU 上限（默认 4096），淘汰最久未用（现状无上限）。
- 存 frozen `Decision`（现状返回可变 pydantic 对象，调用方可改坏缓存）。
- key = `(version, subject_keys, node)`；写操作 bump version。

---

## 10. 编排（`engine.py`）

```python
async def evaluate(
    subject_keys: Sequence[str],
    node: str,
    *,
    now: datetime | None = None,
) -> Decision
```

流程：`cache.get` → 未命中则 `store.load_rules` → `decision.decide` → `cache.set`（`valid_until` 取 §9 规则）。

---

## 11. 依赖注入与文案回调（`dependencies.py`）

```python
DenyHandler = Callable[[PermContext, Decision], Awaitable[str | None]]

PermCtx = Annotated[PermContext, Depends(resolve_context)]

async def explain(bot: Bot, event: Event, node: str) -> Decision   # 含 superuser bypass

def require_perm(node: str, *, on_deny: DenyHandler | None = None) -> Permission
def perm_guard(node: str, *, on_deny: DenyHandler | None = None) -> Depends
```

**文案由业务方提供**（uniperm 不内置任何拒绝文案）：

- 判定被拒 → 调用 `on_deny(ctx, decision)`：
  - 返回 `str` → `require_perm` 用 `bot.send(event, text)`，`perm_guard` 用 `matcher.finish(text)`；
  - 返回 `None` → 静默拒绝（`return False` / `matcher.finish()`）。
- 未提供 `on_deny` → 静默拒绝。
- 删除 `uniperm_deny_reply` 配置项与 i18n 中的拒绝文案。
- `explain()` 是唯一判定出口；`/perm check` 复用它（现状自拼 `[target, "default"]` 且绕过 superuser）。
- 删除 `check()`（它只是 `explain(...).allowed` 的两行包装）。

---

## 12. 命令层（`commands/`）

- `commands/__init__.py`：创建 `perm_cmd` matcher + Alconna 定义 + `run()` 辅助函数 + import `grant` / `role` / `inspect`。
- `run(matcher, coro)`：统一执行并把 `UniPermError` 转成 `t(f"error.{code}", **params)`；`errors.py` 保证每个 code 的 params 键固定，缺参不再 `KeyError`。
- **删除 `dispatch_perm` 与 15 项分发表**：命令只有 `assign` 一条路径。
- 所有子命令统一挂 `perm_guard("uniperm.manage", on_deny=_uniperm_deny)`；`/perm whoami` 不加 guard（现状即如此）。
- `/perm grant` 的 subject 参数：`me` / `here` / 显式主体键 / `At`。**`At` 依赖该适配器已注册 uniseg loader**（OneBot 等 alconna 自带；钉钉不提供，帮助文案写明）。
- `At` 优先于 `str`：修掉「`@bob` 被解析成字符串、写入永不匹配的主体键」这个 P0。

---

## 13. 错误与 i18n

```python
class ErrorCode(StrEnum):
    INVALID_NODE = "invalid_node"
    INVALID_SUBJECT = "invalid_subject"
    INVALID_DURATION = "invalid_duration"
    ROLE_NOT_FOUND = "role_not_found"
    ROLE_EXISTS = "role_already_exists"
    CYCLIC_INHERITANCE = "cyclic_inheritance"
    NODE_CONFLICT = "node_conflict"
    INTERNAL = "internal_error"

class UniPermError(Exception):
    def __init__(self, code: ErrorCode, **params: object) -> None: ...
```

- 单一异常类 + code 常量（现状的子类树只被用来取 i18n key，无人按类型 `except`）。
- `t()` 使用 `format_map` 容错，缺参不炸。
- locale 文件保持 zh-CN / en-US 键对齐（已有对齐测试）。

---

## 14. 配置（`config.py`）

```python
uniperm_default_effect: Effect = "deny"      # Literal，不再 str + cast
uniperm_cache_ttl_seconds: int = 300
uniperm_cache_max_entries: int = 4096
uniperm_superuser_bypass: bool = True
```

删除：`uniperm_deny_reply`（改由业务回调）。

---

## 15. 钉钉集成（`integrations/dingtalk/`）

**只解决一件事：uninfo 不支持 `jhupo/adapter-ding`，我们补一个身份 fetcher。** 不做任何消息收发能力。

### 15.1 自动发现（无显式注册）

```python
# integrations/__init__.py
if importlib.util.find_spec("nonebot.adapters.dingtalk"):
    importlib.import_module(".dingtalk", __package__)
```

`uniperm/__init__.py` 只 `from . import integrations`，**没有 `register_*()` 调用**。

### 15.2 自安装到 uninfo

uninfo 的扩展缝（读 0.11.2 源码确认）：导入时扫描自身包目录，把 `Loader` 存进模块级 `loaders[loader.get_adapter().value]`；`get_session()` = `INFO_FETCHER_MAPPING.get(adapter) or alter_get_fetcher(adapter)`，后者查 `loaders` 并懒建 fetcher。**uninfo 没有 entry point**，所以：

```python
# integrations/dingtalk/__init__.py
from nonebot_plugin_uninfo.adapters import loaders
from .fetcher import Loader

loaders["dingtalk"] = Loader()      # key 必须等于 bot.adapter.get_name() == "dingtalk"
```

`constraint.py` 是**唯一**一处伪造 adapter 枚举（uninfo / uniseg 的 `SupportAdapter` 都没有 `dingtalk` 成员，需要 `.value == "dingtalk"`），文件头注释说明原因并建议给上游提 PR。

### 15.3 fetcher（照抄 uninfo 的延迟 import 写法）

```python
# integrations/dingtalk/fetcher.py —— 顶层不 import 适配器
class Loader(BaseLoader):
    def get_adapter(self) -> SupportAdapter: return DINGTALK_ADAPTER
    def get_fetcher(self) -> InfoFetcher:
        from .main import fetcher      # 只有真正需要时才 import nonebot.adapters.dingtalk
        return fetcher
```

`main.py` 中：

- `@supply` 处理 `MessageEvent` / `CardCallbackEvent`（v0.4.0 新增）；`supply_wildcard` 抛 `NotImplementedError`（通知类事件无会话）。
- `extract_user` / `extract_scene` / `extract_member` / `supply_self`（`BasicInfo{self_id, adapter, scope}`，scope 用 `SupportScope.ding`）。
- 身份映射：`is_admin → Role("ADMINISTRATOR", 10)`，否则 `Role("MEMBER", 1)`；`identity` 额外产出 `Role("INTERNAL", 5)` / `Role("EXTERNAL", 0)`。
- 6 个 `query_*` 抛 `NotImplementedError`（adapter-ding 无成员/群列表 API）。
- `Sender.{id,staff_id,display_name,identity,is_admin}`、`Conversation.{kind,id,name}`、`event.msg_id` 在 v0.4.0 均仍存在，字段级兼容。

**效果**：`UniSession()` / `ADMIN()` / 其他插件在钉钉下全部可用；uniperm 内部不再需要任何钉钉特判。

### 15.4 明确不做

- 不注册 uniseg loader（无 builder / exporter / `send_to` / `Target`）。
- 不再有伪造 Message / Segment 类的 fallback。
- 代价：钉钉下 `/perm grant @某人` 不可用，用 `me` / `here` / 显式主体键。

---

## 16. 公开 API（`__init__.py`）

只导出以下内容，直接 `from .store import ...` 再导出，**不经过任何包装函数**：

- **判定**：`require_perm`、`perm_guard`、`PermCtx`、`explain`、`DenyHandler`
- **节点**：`declare`、`NodeSpec`
- **管理**：`create_role`、`delete_role`、`add_role_inheritance`、`remove_role_inheritance`、`grant_role_permission`、`revoke_role_permission`、`assign_role`、`unassign_role`、`grant_subject`、`revoke_subject`、`list_roles`、`list_rules`、`subject_summary`
- **类型**：`PermContext`、`SubjectEntry`、`SubjectKind`、`Decision`、`RuleRecord`、`Effect`
- **错误**：`UniPermError`、`ErrorCode`
- **配置**：`Config`

---

## 17. 删除清单（无兼容层）

| 删除项 | 位置 |
| :-- | :-- |
| `dispatch_perm` + 15 项分发表 | `commands/__init__.py` |
| `extract_fallback_subjects` / `_uninfo_supports_adapter` / `resolve_adapter_session` | `subjects.py` / `adapters/dingtalk.py` |
| subject provider 注册表、`tag:` 主体 | `subjects.py` |
| `_SCENE_TYPE_LABELS` | `subjects.py` |
| `is_rule_active` + `is_not_expired` 双实现 | `evaluator.py` / `services/common.py` |
| `UniPermService`（13 方法 rebind + 13 模块级别名） | `services/__init__.py` |
| `GrantService` / `RoleService` / `PolicyEngine` 类 | `services/*` |
| `check()` | `depends.py` |
| `register_dingtalk_uniseg()` + uniseg Loader/Builder/Exporter/`send_to` + 伪造 Message 类 | `adapters/dingtalk_uniseg.py` |
| `uniperm_deny_reply` 配置 + 内置拒绝文案 | `config.py` / locales |
| 旧模块路径 | `evaluator.py`、`services/`、`depends.py`、`exceptions.py`、`adapters/` |
| 公开 API | `uniperm_service`、`perm_alc`、`perm_cmd`、`evaluate_subjects`、`registry` 单例等 |

---

## 18. 测试策略

- `test_nodes.py`：语法校验、通配 specificity、`declare` 幂等与冲突。
- `test_decision.py`：决策矩阵——跨主体、广域 deny、角色优先级、通配符、过期、节点默认、全局默认。
- `test_cache.py`：有效期钳制（TTL vs 最早 `expires_at`）、LRU 淘汰、`invalidate`。
- `test_subjects.py`：链顺序、键校验、scope 归一、无 session 退化。
- `test_store.py`：角色闭包、环检测、`delete_role` 无孤儿行。
- `test_commands.py`：**走真实 matcher + `perm_guard`**（不再只测内部 dispatch），含 `on_deny` 回调（返回文本 / 返回 None）与 `@用户` 端到端。
- `test_dingtalk.py`：仅在装 `uniperm[dingtalk]` 时运行；覆盖 fetcher（群 / 单聊 / 卡片回调 / 通知事件）。
- CI：ruff + pytest + mypy/pyright（清掉所有 `cast(Effect, ...)` 之类类型谎言）。

---

## 19. 迁移阶段

| 阶段 | 内容 | 行为变化 |
| :-- | :-- | :-- |
| **Phase 0** | 把现语义写成 characterization tests（决策矩阵、主体链、命令输出），重构期间保持全绿 | 无 |
| **Phase 1** | 目录/命名搬迁、删重复实现、删 `dispatch_perm`、`UniPermService` 拆成函数、错误类收敛 | 无 |
| **Phase 2** | 钉钉集成重写为「仅 uninfo fetcher」，删 uniseg 全部内容，`pyproject` 抬 Python + 加 extra | 钉钉下 `@用户` 不可用 |
| **Phase 3** | 修 P0/P1：缓存有效期钳制、`At` 优先、scope 统一、主体键校验、`delete_role` 级联、`/perm check` 复用 `explain`、节点冲突、拒绝文案回调 | 修 bug |
| **Phase 4** | alembic `0002`、重写 `docs/design.md`、CI 加类型检查、删旧测试 | 无 |

---

## 20. 决策记录

| 议题 | 决策 |
| :-- | :-- |
| deny 语义 | **保持「最具体主体胜出」**（广域 deny 压不住具体 allow） |
| 无 uninfo 支持的适配器 | **跟 uninfo 一样**：不抛异常、不加配置项，只 `warn`，主体链退化为 `(default,)` |
| 拒绝文案 | **由业务方通过 `on_deny` 回调提供**，uniperm 不内置；未提供则静默拒绝 |
| 钉钉集成范围 | **只做 uninfo `InfoFetcher`**；不做 uniseg loader / exporter / `send_to` |
| 钉钉集成位置 | 留在 uniperm 内，`uniperm[dingtalk]` optional extra |
| 公开 API | 直接删除/改名，不留薄再导出 |
| Python 版本 | `>=3.11,<3.15` |
| 封装层级 | 只有 `DecisionCache` 与 ORM/数据类；无门面类、无服务容器、无 `Protocol` |

## 21. 遗留待确认

- `uniperm` 自身管理命令（`/perm ...`）的输出文案仍由 uniperm 提供（i18n）；是否也需要开放给业务方覆盖？
