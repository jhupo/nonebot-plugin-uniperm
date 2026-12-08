# nonebot-plugin-uniperm

Cross-platform permission engine for NoneBot2, built natively on
**`nonebot-plugin-alconna` + `nonebot-plugin-uninfo` + `nonebot-plugin-orm`**.

## Highlights

- **Unified cross-platform identity**: built on `nonebot-plugin-uninfo`, so QQ / DingTalk / Feishu /
  Telegram / Discord / Satori and custom adapters all resolve to the same subject model.
- **Permission nodes + wildcards**: hierarchical dot-notation nodes (`kb.read`, `kb.*`, `*`) with
  explicit `allow` / `deny` and deterministic precedence.
- **RBAC + direct ACL**: reusable roles with cycle-safe inheritance, per-subject direct grants and
  lazy TTL expiration (no scheduler).
- **Explainable decisions**: every check returns a `Decision` tracing the matched subject, rule and reason.
- **Built-in `/perm` CLI** with `tarina.lang` i18n, guarded by the `uniperm.manage` node.
- **No deny text of its own**: rejection wording comes from your `on_deny(ctx, decision)` callback.

## Install

```bash
pip install nonebot-plugin-uniperm
# optional extras
pip install "nonebot-plugin-uniperm[sqlite]"
pip install "nonebot-plugin-uniperm[dingtalk]"
```

Requires Python 3.11–3.14.

## Quick start

```python
from nonebot import on_command, require

require("uniperm")
from uniperm import NodeSpec, PermCtx, declare, perm_guard, require_perm

declare(NodeSpec("knowledge.read", description="Search knowledge bases"))
declare(NodeSpec("knowledge.write", description="Edit knowledge bases"))

# 1. Standard NoneBot2 matcher permission
search_cmd = on_command("search", permission=require_perm("knowledge.read"))

# 2. Handler-level guard (works as a `handle()` parameter or `parameterless` entry)
# @kb_cmd.assign("add", parameterless=[perm_guard("knowledge.write")])

# 3. Resolved identity + subject chain via dependency injection
@search_cmd.handle()
async def _handle(ctx: PermCtx):
    print(ctx.scope, ctx.user_id, [entry.key for entry in ctx.subjects])
```

### Rejection wording

uniperm never sends a rejection message on its own — provide one if you want one:

```python
async def on_deny(ctx, decision) -> str | None:
    return f"需要权限 {decision.node}（原因：{decision.reason}）"

search_cmd = on_command("search", permission=require_perm("knowledge.read", on_deny=on_deny))
```

Returning `None` (or omitting `on_deny`) rejects silently.

### Managing permissions

```
/perm whoami                              # identity + resolved subject chain
/perm nodes [prefix]                      # declared permission nodes
/perm check <node>                        # verdict + match trace for yourself
/perm rules <subject>                     # direct rules + assigned roles
/perm grant <subject> <node> [--deny] [--ttl 24h]
/perm revoke <subject> <node>
/perm assign <subject> <role> [--ttl 7d]
/perm unassign <subject> <role>
/perm role create|delete|list|grant|revoke|inherit|uninherit
```

`<subject>` accepts `me`, `here`, `@user` or an explicit subject key
(`user:<scope>:<id>`, `scene:<scope>:<id>`, `role:<scope>:<id>`, `scope:<scope>`, `default`).
Every subcommand except `whoami` requires the `uniperm.manage` node.

## Configuration

| Env var | Default | Description |
| :-- | :-- | :-- |
| `UNIPERM_DEFAULT_EFFECT` | `deny` | Fallback when no rule and no node default |
| `UNIPERM_CACHE_TTL_SECONDS` | `300` | Max lifetime of a cached decision |
| `UNIPERM_CACHE_MAX_ENTRIES` | `4096` | LRU capacity of the decision cache |
| `UNIPERM_SUPERUSER_BYPASS` | `true` | Let NoneBot superusers bypass every check |

## Documentation

- Architecture, data model and semantics: [docs/design.md](docs/design.md)
- Refactor decisions: [docs/refactor-design.md](docs/refactor-design.md)

## License

MIT
