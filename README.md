# DevRely AI — cloud-enabled edition

DevRely is a multi-agent development workspace: normal signup, project creation, live AI generation/progress, code editor, ZIP download, static analysis/repair, actual sandbox smoke checks, runtime repair with verification, temporary live previews, account/profile/settings, activity, history and admin controls.

This update targets the existing NagaRoopini/DevRely-AI GitHub repository and the existing devrely-public-demo Render service. The UI and API share the existing public HTTPS address. Neon remains the database. No local Ollama or Windows worker is needed for this deployment. Existing cloud accounts and saved projects remain in the same database; new tables are additive. The desktop version is not migrated or modified.

## Deploy the upgrade

**1. Configure free/trial provider accounts.** Create a Groq API key at https://console.groq.com/keys and a Daytona API key in the https://app.daytona.io/ dashboard. Use Groq Free and Daytona trial credits only. Confirm the Daytona account is not upgraded, has remaining trial balance and no paid auto top-up. The Daytona trial credit is finite, not a permanent free execution service. Never send either key in chat or commit it.

**2. Set Render environment variables.** Open the EXISTING devrely-public-demo web service in https://dashboard.render.com, then Environment. Keep DATABASE_URL and JWT_SECRET unchanged. Add these individually:

| Key | Value |
| --- | --- |
| GROQ_API_KEY | your Groq key |
| DAYTONA_API_KEY | your Daytona key |
| DAYTONA_TRIAL_ONLY | true (only after confirming your trial-only billing) |

Remove the obsolete DEMO_INVITE_CODE if it is still present; it is no longer read. Do not create another Render service or database. Keep the Free instance. The new source still uses the same service name in render.yaml. If you are asked to choose a paid instance, cancel.

**3. Apply this ZIP.** Extract the upgrade ZIP. Open PowerShell inside the existing GitHub deployment repository (the one with render.yaml, .git, backend and frontend). Use the included script. The repository must be on main, synchronized with GitHub, with no uncommitted changes. It verifies the repository/service, records the pre-upgrade commit, copies source only and commits/pushes. It does not remove unrelated files or touch the database/credentials.

```powershell
$u = Join-Path $env:TEMP ("devrely-cloud-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -LiteralPath "$HOME\Downloads\DevRely-AI-Cloud-Upgrade.zip" -DestinationPath $u
powershell -NoProfile -ExecutionPolicy Bypass -File "$u\devrely-cloud-upgrade\apply-cloud-upgrade.ps1" -ProjectPath (Get-Location).Path
```

**4. Confirm release.** In Render, wait for the new commit to build and for the health check to succeed. If the deployment does not start automatically, select Manual Deploy → Deploy latest commit for the existing service. Keep the free plan. Open https://devrely-public-demo.onrender.com/ and hard refresh. Registration no longer asks for an invitation.

## Validate the actual cloud providers

First sign in, choose **New project → Import Todo example**, then **Testing & reports → Run sandbox tests**. The provided sample supports Python syntax, FastAPI startup, Todo CRUD, and React bundle build checks. This verifies the execution provider without spending AI quota. Once the report passes, **Live preview → Start preview**. Check add, update and delete tasks, then stop the preview. Daytona may show a browser warning; use Open preview in new tab and proceed only if you trust this example. A new browser link expires within five minutes.

Then create a separate simple project with the prompt "Build a simple expense tracker application with React and FastAPI." Choose **Run AI workflow**. Progress updates during actual Groq calls. Review the files, test, repair where needed, and download/preview. A model may produce bugs, so a generated workflow is not proof of full correctness. If provider limits are reached, the workflow preserves saved files; a checkpoint may be resumed when available. Please do not continuously rerun failed jobs.

## Operational and safety limits

- Render Free sleeps/restarts while idle; the first request may be slow. Keep workspace open during generation and tests. Neon Free has its own quotas.
- Groq provider: fixed qwen/qwen3.8-27b via OpenAI-compatible API, reasoning disabled. Limits are shared across users; estimates throttle requests. Application limits: 6 AI operations globally / 3 per account per rolling 24 hours, 75 AI requests globally / 45 per account. The provider may stop calls sooner. No paid provider fallback.
- Daytona: trials may include one-time credits. This project caps sandbox requests at 10 globally / 5 per account per rolling day and 120 total, and reserves at most one active cloud job. Private sandbox, provider wall-clock TTL of 10 minutes, delete after tests or stop, five-minute signed browser link at most. Counters are not a billing guarantee. Recheck the provider dashboard. Do not enable paid billing or automatic recharge. Disable DAYTONA_TRIAL_ONLY or remove the secret if you no longer have free credits.
- Generated code never runs inside the Render server or against Neon. It is uploaded to a disposable external sandbox with a fixed dependency bundle; no arbitrary generated package-install commands are run. Provider firewall restrictions apply; free-tier allowed services may remain reachable. No confidential data, production credentials, or personal information in prompts or sample applications. This is portfolio/education deployment, not a hardened public code execution platform.
- Public signup is ordinary email/password (no demo code) with 60 accounts max and 5 saved projects per account. Email verification and self-service email password reset are not configured. Request quotas provide basic abuse safeguards, not production-grade abuse protection.
- Preview is supported for the bundled React + FastAPI architecture. Other Python applications may get syntax checks only; arbitrary frameworks, package dependencies, external services and terminal UIs are not guaranteed. The code editor and download remain available.

## Verification performed when preparing this release

Python source syntax checks and the trusted sample's six backend tests ran successfully locally. Cloud execution wrapper path validation and report handling were checked using a mock provider. This environment does not have the complete Docker build toolchain or your provider credentials, so a real Groq request, actual Daytona provisioning and the Render production build have not been tested here. Verify the new commit and provider credentials with the sequence above before relying on the deployment. Never share API keys, database URLs, JWT secrets, or signed preview links in troubleshooting logs.

Provider documentation: https://console.groq.com/docs/rate-limits ; https://www.daytona.io/pricing ; https://www.daytona.io/docs/en/python-sdk/ ; https://www.daytona.io/docs/en/network-limits/
