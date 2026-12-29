# DevRely AI — Public Demo Edition

A **separate**, limited public version of the local DevRely AI project. The original Windows/Ollama installation is unchanged. Both the application UI and `/api` are served by **one Render web service**. No separate Vercel deployment is required. The frontend is built as a Next.js static export in the Docker build and served by FastAPI. PostgreSQL is hosted separately by Neon. This is for a small portfolio or college demonstration, not public production use.

## What works online
- Public landing page; registration with an invitation code and sign-in; account and profile management.
- Create and delete project drafts, import a complete prebuilt Todo example, browse and edit saved code, download ZIP, view real project activity/history.
- The imported sample is explicitly labeled a prebuilt example: no AI call or sandbox run occurs online.

## What stays local
Live Ollama generation, repair, Docker sandbox execution and live preview. Their submission routes are not registered in the public API and are also blocked by the public gateway middleware. The local AI agents/source are retained in the repository for reference, but the hosted entrypoint clears provider credentials. Do not point this version at your existing desktop database or include your local `.env` in GitHub.

## Deploy (one HTTPS link)
1. Extract this ZIP to a **new** folder. The Git repository root must contain `Dockerfile`, `render.yaml`, `backend/`, `frontend/`. Do not copy the desktop project or its database volumes.
2. Create a private GitHub repository (e.g. `devrely-public-demo`). Upload the files from this new folder, including `.gitignore` and `.dockerignore`, or use Git. Do not upload any secrets. A private repository is compatible with Render after granting repository access.
3. Sign up at https://neon.com/ and create a new Free PostgreSQL project dedicated to this demo. Copy its connection string from Connect. Keep it private; paste only into Render's secret field. The cloud launcher accepts `postgresql://` and converts it for psycopg, requiring TLS.
4. Sign up at https://dashboard.render.com/ and select **New → Blueprint**. Connect the GitHub repository above. The supplied `render.yaml` selects a free Docker web service, automatically generates `JWT_SECRET` and `DEMO_INVITE_CODE`, and asks you for `DATABASE_URL`. Paste the new Neon connection string. Review the plan: it should show just one Free web service; do not select a paid plan or create a duplicate database. Deploy.
5. Wait for the Docker build and `/health` check. Render provides your actual `https://...onrender.com` URL. Open it: the same host serves the web UI and `/api`. Free services may sleep when idle; the first request may be slow.
6. In Render's service Environment settings, retrieve `DEMO_INVITE_CODE` privately. Use it for the signup form, creating a new cloud account (do not reuse your local password). Share the public URL widely and the invitation code only with intended demo participants. No prior local accounts, tokens, user projects or passwords are migrated or uploaded.
7. Open New Project → Import Todo example → Code editor. Edit a file, save, and download. Verify the activity list reflects your actual actions. Do not try to start an online model or sandbox. Keep the local full version for your live AI demonstration.

## Limits / verification
The deployment is capped at 60 invited accounts and five saved projects per account, with bounded request sizes and per-service in-memory rate limits. It is not a production-hardened platform. Restrict the invitation code, do not enter sensitive source, and check current provider free limits. The free tier may sleep/restart; deployed AI execution is intentionally disabled. Use separate cloud credentials and PostgreSQL with TLS. The local project is not modified.

Cloud source preparation checks include Python syntax, a test of the public execution guard, and the original sample's backend CRUD checks. The Next.js production build, Render provisioning, PostgreSQL connectivity, routing and fully interactive browser behavior must be verified during deployment. No real cloud endpoint has yet been created. If a build fails, share only the redacted error lines, not environment secret values.
