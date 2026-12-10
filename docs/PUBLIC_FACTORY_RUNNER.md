# Public Actions runner for the private AI Content Factory

The public `MotionStudio-HTML-Renderer` repository is the GitHub-hosted execution host.
The private `YouTube-Automation-Factory` repository remains the source of truth for
factory code, configuration, queued HTML, releases and Supabase-backed production data.

## Workflows

- **Private AI Content Factory - Main Workflow**: dispatches the AI Technology channel every day at 00:20 Asia/Baghdad (21:20 UTC).
- **Private AI Factory Orchestrator**: manually validate the private branch, or run one AI Technology production cycle. It does not publish to YouTube.
- **Private AI Factory Telegram Approval Poller**: polls Telegram callbacks every five
  minutes and rebuilds revision requests through the existing public MotionStudio renderer.

Generated HTML, MP4 files, API responses and tracebacks are deliberately not uploaded as
public Actions artifacts or printed to public logs. Video storage and renderer releases
remain in the private factory repository / private Supabase bucket.

## Required Actions secrets in THIS public repository

Open **Settings → Secrets and variables → Actions** for
`MotionStudio-HTML-Renderer` and add the following secret names. Secrets in the private
factory repository are not automatically available to this public repository.

| Secret | Used for |
|---|---|
| `PRIVATE_FACTORY_READ_TOKEN` | Already configured; checkout private factory code and queued HTML |
| `PRIVATE_FACTORY_WRITE_TOKEN` | Already configured; queue HTML and read/write private render releases |
| `SUPABASE_URL` | Factory database and private media storage |
| `SUPABASE_SERVICE_ROLE_KEY` | Private Supabase access |
| `GEMINI_API_KEY` | Gemini research verification and HTML authoring |
| `TELEGRAM_BOT_TOKEN` | Telegram review and approval callbacks |
| `TELEGRAM_REVIEW_CHAT_ID` | Private review chat |
| `TELEGRAM_APPROVER_IDS` | Allow-list of Telegram approvers |

Both scheduled public jobs are gated by the Actions repository variable `PUBLIC_FACTORY_RUNNER_ENABLED`. Leave this variable unset while configuring and validating; set it to `true` only after a manual daily production run has successfully delivered a video to Telegram.

Optional source credentials can also be added when their use is permitted:
`PRODUCT_HUNT_API_TOKEN`, `REDDIT_CLIENT_ID`, and `REDDIT_CLIENT_SECRET`.
Their opt-in variables remain false unless deliberately changed.

The public workflow uses its short-lived `GITHUB_TOKEN` with Actions write permission
to dispatch the renderer workflow in this same public repository. The private factory
write token is separately scoped to the private factory repository. Never put token
values in workflow YAML, source files, logs, or chat messages.

## First run

1. Add the required secrets above to the public renderer repository.
2. Open **Actions → Private AI Factory Orchestrator → Run workflow**.
3. First choose `validate`. This checks out the private branch, compiles the modules,
   and runs offline regression tests without contacting Gemini, Supabase or Telegram.
4. After validation succeeds and the required secrets are present, run `daily`.
5. Confirm the generated video arrives in the configured Telegram review chat.
6. Only after the manual daily run succeeds, set `PUBLIC_FACTORY_RUNNER_ENABLED=true` to activate the daily Main Workflow and five-minute Telegram poller.

The Main Workflow keeps the configured daily 00:20 Asia/Baghdad schedule and dispatches the channel workflow on this same public runner. The Telegram poller retains its five-minute schedule. The channel workflow can also be started manually in validate or daily mode. YouTube publishing is intentionally not moved into this public workflow and remains separately gated by the private publisher's explicit
`ENABLE_LIVE_PUBLISHING=true` switch.
