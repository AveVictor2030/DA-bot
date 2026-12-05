# vault-auditor

A Cloudflare Worker that checks the Ideas Vault in Notion once a day.

- It writes what each row lacks into the **Missing** column in **🎞 Posts** and **💡 DA Ideas Vault**.
- It sends a short report to Telegram.
- It changes only the Missing column, and only when the value changed. It never touches any other field.

## What it checks

| Table | Tag | When |
|---|---|---|
| Posts | No cover | Cover file is empty |
| Posts | No date | Posted is empty |
| Posts | No handle | Handle is empty |
| Posts | No type | Post type is empty |
| Posts | No views | Reel without Views |
| Posts | No metrics date | Metrics read is empty |
| Posts | Stale metrics | Metrics read is older than `STALE_DAYS` (30) |
| Posts | No snapshot | No rows in Metric snapshots |
| Posts | No median | Reel without Brand median views |
| Vault | No example post | Example posts is empty |
| Vault | No card insight | Card insight is empty |
| Vault | No why | Insight (Proven) is empty |
| Vault | No industry | Industry is empty |
| Vault | No goal | Goal is empty |
| Vault | No insights | No linked Idea Insights |
| Vault | Post has gaps | A linked post has any Missing tag |
| Sources | Broken / Never ran / Late | Status is Broken, or a Running pump is past its cadence (Hourly 1 d, Daily 2 d, Weekly 8 d). Shown in the report only. |

Rejected ideas are skipped.

## Deploy (once)

1. **Notion:** open each of the 3 databases (💡 DA Ideas Vault, 🎞 Posts, 📡 Sources). Go to ⋯ → Connections and add the integration whose token you use. The `portal-visits` integration works.
2. **Telegram:** create a bot with @BotFather and get its token. Send the bot any message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to read your `chat.id`.
3. **Secrets and deploy:**

```bash
cd mules/vault-auditor
```

```bash
npx wrangler secret put NOTION_TOKEN
```

```bash
npx wrangler secret put TELEGRAM_BOT_TOKEN
```

```bash
npx wrangler secret put TELEGRAM_CHAT_ID
```

```bash
npx wrangler secret put AUDIT_KEY
```

```bash
npx wrangler deploy
```

## Run by hand

- `https://vault-auditor.<your-subdomain>.workers.dev/run?key=AUDIT_KEY&dry=1`: report only. It writes nothing and sends nothing.
- `https://vault-auditor.<your-subdomain>.workers.dev/run?key=AUDIT_KEY`: runs fully, the same as the daily cron.

## Settings (`wrangler.jsonc` vars)

- `STALE_DAYS`: days after which metrics count as stale. The default is 30.
- `MAX_WRITES`: the most rows updated per run. The default is 40, and the rest are updated on the next run.

## Test locally

```bash
node mules/vault-auditor/test/run.mjs
```
