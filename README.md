# nonebot-plugin-uniperm

Cross-platform permission engine for NoneBot2, built on `nonebot-plugin-uninfo` and `nonebot-plugin-orm`.
The optional `/perm` application uses Alconna.

## Highlights

- **Unified cross-platform identity**: UniPerm maps sessions provided by `nonebot-plugin-uninfo`
  to a common subject model.
- **Permission nodes + wildcards**: hierarchical dot-notation nodes (`kb.read`, `kb.*`, `*`) with
  explicit `allow` / `deny` and deterministic precedence.
- **RBAC + direct ACL**: reusable roles with cycle-safe inheritance, per-subject direct grants and
  lazy TTL expiration (no scheduler).
- **Explainable decisions**: every check returns a `Decision` tracing the matched subject, rule and reason.
- **Optional `/perm` CLI** with `tarina.lang` i18n, guarded by the `uniperm.manage` node.
- **No deny text of its own**: rejection wording comes from your `on_deny(ctx, decision)` callback.

## Install

Install the GitHub release with Git, choosing only the extras you need:

```bash
pip install "nonebot-plugin-uniperm @ git+https://github.com/jhupo/nonebot-plugin-uniperm.git@v0.4.0"
# Optional commands and SQLite
pip install "nonebot-plugin-uniperm[commands,sqlite] @ git+https://github.com/jhupo/nonebot-plugin-uniperm.git@v0.4.0"
```

Install and configure platform adapters separately in your bot project.

Requires Python 3.11–3.14.

### Enable management commands

The core library does not import Alconna or register a matcher. Installing `[commands]` makes
commands available; it does **not** enable them. To keep using `/perm` after upgrading, install
the extra and add this to the bot's `.env` before loading `uniperm`:

```dotenv
UNIPERM_BUILTIN_PLUGINS=["commands"]
```

Alternatively, load the two plugins explicitly in order:

```python
from nonebot import require

require("uniperm")
require("uniperm.builtins.plugins.commands")
```

The old `uniperm.commands` import is removed. Existing grants and roles need no migration.
The examples use `/`; the actual prefix follows NoneBot `COMMAND_START`.

### Adapter support

`/perm` uses Alconna and UniSeg for message handling. UniPerm does not supply platform-specific
message parsers or identity adapters. Without uninfo support for an event, only `default` rules
apply to non-superusers, and `me` and `here` are unavailable. Existing grants remain stored but
only match when uninfo supplies the corresponding subjects.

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

`require_perm(node)` is always silent: NoneBot checks permissions before matching command rules.
For a reply, use a handler guard **instead of** a matcher permission on the same command:

```python
async def on_deny(ctx, decision) -> str | None:
    return f"Permission required: {decision.node} ({decision.reason})"


search_cmd = on_command("search")


@search_cmd.handle(parameterless=[perm_guard("knowledge.read", on_deny=on_deny)])
async def handle_search():
    await search_cmd.finish("Search allowed")
```

Returning `None` or omitting `on_deny` rejects silently. Only unsupported platforms or events use the
`default` subject alone. A registered loader failure, an invalid identity or an ambiguous missing
session from a supported event stops the check instead of falling back to anonymous grants.

### Permission semantics

- The most specific matching subject wins. For one subject, exact nodes beat prefix wildcards,
  including when `kb.*` matches `kb` itself. Deeper prefixes beat shallower ones; `*` ranks last.
  Only a standalone `*` or a final `.*` is valid.
- A decision expires no later than its winning rule or role assignment. Cache invalidation is
  process-local. Disable caching (`UNIPERM_CACHE_TTL_SECONDS=0`) for immediate cross-worker revocation.
- `Decision.allowed` and `SubjectEntry.priority` are derived properties, not constructor arguments.
  `PermContext.roles` lists platform roles, not RBAC assignments.
- Only the management plugin declares `uniperm.manage`. Disabling the plugin never removes grants.
- Successful changes are logged through NoneBot after commit. These logs are not an audit database.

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
`me` and `here` require a user or scene in the resolved chain; `here` is unavailable in private chats.
Help and `whoami` are public. Every management operation requires the `uniperm.manage` node.

## Configuration

| Env var | Default | Description |
| :-- | :-- | :-- |
| `UNIPERM_BUILTIN_PLUGINS` | `[]` | Optional applications; currently `["commands"]` |
| `UNIPERM_DEFAULT_EFFECT` | `deny` | Fallback when no rule and no node default |
| `UNIPERM_CACHE_TTL_SECONDS` | `300` | Max lifetime of a cached decision |
| `UNIPERM_CACHE_MAX_ENTRIES` | `4096` | LRU capacity of the decision cache |
| `UNIPERM_SUPERUSER_BYPASS` | `true` | Let NoneBot superusers bypass every check |

Either cache setting at zero disables the cache. Negative values are rejected.

## Translations

The `/perm` commands follow the active `tarina.lang` locale (`zh-CN` or `en-US`).
Edit translations in `src/uniperm/i18n/`. When changing keys, also update `.template.json`
and run `tarina-lang schema` followed by `tarina-lang model` in that directory.
Keep placeholders identical across both translations.

## Documentation

- Architecture, data model and semantics: [docs/design.md](docs/design.md)

## License

MIT
