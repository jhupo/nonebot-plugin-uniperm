# nonebot-plugin-uniperm

Cross-platform RBAC and permission-node engine for NoneBot2, built natively on **`nonebot-plugin-alconna` + `nonebot-plugin-uninfo` + `nonebot-plugin-orm`**.

## Highlights

- **Unified Cross-Platform Identity**: Built on `nonebot-plugin-uninfo`, seamlessly supporting QQ, DingTalk, Feishu, Telegram, Discord, Satori, and custom adapters.
- **Permission Nodes + Wildcards**: Hierarchical dot-notation nodes (`knowledge.read`, `knowledge.*`, `*`) with explicit `allow` / `deny` and deterministic precedence.
- **RBAC + Direct ACL**: Reusable role groups with inheritance (cycle-safe) alongside per-subject direct grants and optional TTL expiration (no `apscheduler` required).
- **Explainable Evaluation**: Every check returns an `EvalResult` tracing the exact matched subject, role, and rule.
- **Alconna CLI + `tarina.lang` i18n**: Built-in `/perm` management commands integrated with `/help` and `/lang`.

## Quick Start

```python
from nonebot import on_command, require

require("uniperm")
from uniperm import PermCtx, check_perm, perm_guard, register_node, require_perm

register_node("knowledge.read", description="Search knowledge bases", default="deny")
register_node("knowledge.write", description="Edit knowledge bases", default="deny")

# 1. Standard NoneBot2 Matcher permission
search_cmd = on_command("search", permission=require_perm("knowledge.read"))

# 2. Alconna subcommand guard
# @kb_cmd.assign("add", parameterless=[perm_guard("knowledge.write")])

# 3. Dependency injection for resolved uninfo identity & subjects
@search_cmd.handle()
async def _handle(ctx: PermCtx):
    ...
```

## Documentation

- Architecture, data model, and flowcharts: [docs/design.md](docs/design.md)
