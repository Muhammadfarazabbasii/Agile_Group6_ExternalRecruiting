# Deploying Group 6 to the cloud (Sprint 2)

Plan: **Azure** for the real deployment (student credit), **Render** as an optional quick first test and fallback.
The platform choice is a team decision. Button names in the portals change from time to time, so follow the meaning, not the exact words.

## What the code needs (already done in this project)

| Setting | Where | Meaning |
|---|---|---|
| `DATABASE_URL` | backend | Database address. Empty = SQLite file (local). For the cloud use the PostgreSQL address. `postgres://` and `postgresql://` both work |
| `ALLOWED_ORIGINS` | backend | Address(es) of the frontend, separated by commas, no `/` at the end. Without it the browser blocks the calls |
| `GROUP7_BASE_URL` | backend | Address of Group 7's API, for example `https://their-host/api/v1` |
| `PORT` | backend | Set by the platform. The Docker image uses it |
| `VITE_API_BASE_URL` | frontend, **at build time** | Address of our backend if the frontend is hosted separately. **Empty = same address** (local dev proxy, and the Azure setup above where the backend serves the frontend) |

Files: `backend/Dockerfile`, `backend/requirements-cloud.txt` (adds the PostgreSQL driver, only for the cloud), `.github/workflows/ci.yml` (tests and build on every push).
Checked: 272 tests pass, the app starts and works against a real PostgreSQL 16 (UTF8 database), and the Azure path above was run by the team in Sprint 2. **Not checked:** the Docker build (no Docker daemon was available) and the Render path.

## Before you start

1. Put the project in one GitHub repository (never commit `.env`, `*.db` or passwords). Check that the CI workflow is green.
2. Decide who owns the Azure subscription. That person gives the other three access (Access control (IAM), role Contributor).
3. Write passwords only into the platform's settings or GitHub Secrets, never into code or chat.

## A. Azure (main path, as it was done in Sprint 2)

What runs: **one App Service** (Python 3.12, Linux, Basic B1) that serves the API **and** the built React app on one address, plus **Azure Database for PostgreSQL flexible server** (Burstable B1ms). Static Web Apps was tried and is not possible with the student subscription (its regions are not allowed, see the notes at the end).

1. **Resource group**, for example `RG-ExternalRecruitingGroup6`. The student subscription only allows these regions: **Norway East, UAE North, Sweden Central, Switzerland North, France Central** (policy "Allowed resource deployment regions"). We used Norway East for everything.
2. **Budget alert** (Cost Management, Budgets) so the credit cannot run out unnoticed.
3. **PostgreSQL.** Create "Azure Database for PostgreSQL flexible server": Development/Test, Burstable B1ms, authentication "PostgreSQL authentication only", admin user and a password with only letters, numbers and `_ - !`. Networking: tick "Allow public access from any Azure service". Then create a database `group6`.
   Your address: `postgresql://ADMIN:PASSWORD@SERVER.postgres.database.azure.com:5432/group6?sslmode=require`
4. **App Service** (Web App): Publish "Code", runtime Python 3.12, Linux, **same region as the database**, plan Basic B1 (the free plan was not offered in Norway East). On the Deployment tab set "Basic authentication" to **Enable**.
   - Settings, Environment variables, App settings: `DATABASE_URL` (address from step 3), `ALLOWED_ORIGINS` (`http://localhost:5173` is enough, the frontend has the same address as the API), `WEBSITES_PORT` = `8000`, later `GROUP7_BASE_URL`. Click Apply and Confirm.
   - Settings, Configuration, Stack settings, Startup command:
     `pip install -r requirements-cloud.txt && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
   - Settings, Configuration, General settings: "SCM Basic Auth Publishing Credentials" must be On.
   - If the app is restarted by Azure before it is up, add the app setting `WEBSITES_CONTAINER_START_TIME_LIMIT` = `600`.
5. **GitHub secrets.** In the App Service Overview click "Download publish profile". Open the file in a text editor and copy everything into the GitHub secret `AZURE_WEBAPP_PUBLISH_PROFILE` (repository Settings, Secrets and variables, Actions). Create the repository variable `AZURE_WEBAPP_NAME` with the name of the App Service. Delete the downloaded file afterwards.
6. **Deploy.** Merge your branch into `main`, then GitHub, Actions, "Deploy backend to Azure", Run workflow. The workflow builds the React app, copies it into `backend/static` and uploads the `backend` folder. The first start takes 3 to 5 minutes (packages are installed at start).
   The address is on the App Service Overview page ("Default domain", it contains a random part). Check `/health` (`{"status":"ok"}`), `/docs` and the start page `/`.
7. **Group 7.** Ask Group 7 for their API address and set it as `GROUP7_BASE_URL`. Then run the first real take-over (Suppliers tab, "Take over suppliers from Group 7").

### After every new story (update the cloud)

1. Work in your own branch, run `python -m pytest -q` in `backend` and `npm run build` in `frontend`.
2. Push the branch, open a pull request, wait for the green CI, merge into `main`.
3. Actions, "Deploy backend to Azure", Run workflow (branch `main`). Wait for the green tick, then 2 to 4 minutes for the restart.
4. Open the address with Ctrl+F5 and check the new screen.
5. **New tables** (a new story) are created automatically when the app starts. **A new column in an existing table is not.** In that case drop the affected table in the cloud database by hand, or tell the team before you deploy.
6. If something fails: App Service, Monitoring, Log stream shows the start-up messages.

## B. Render (optional quick test)

Render's free plan is good for a first try, not for a long demo: a free web service sleeps after 15 minutes without traffic and wakes in about a minute, and a free PostgreSQL database expires after 30 days.

1. Render dashboard, New, **PostgreSQL** (free). Copy the "Internal Database URL" for the backend.
2. New, **Web Service**, connect the GitHub repository. Language Docker, root directory `backend`. Environment variables: `DATABASE_URL`, `ALLOWED_ORIGINS`, `GROUP7_BASE_URL`.
3. New, **Static Site**, same repository. Root directory `frontend`, build command `npm ci && npm run build`, publish directory `dist`, environment variable `VITE_API_BASE_URL` = address of the web service.
4. Set `ALLOWED_ORIGINS` of the web service to the address of the static site. Check `/health` and the frontend.

## Known limits (tell the team)

- **There is no real login yet.** The role is sent in the header `X-User-Role`, and anyone who knows the address can send `SOURCING_MANAGER`. Use test data only until the authentication concept (also asked by Group 7) is done.
- Tables are created at start and there are no migrations. After a model change on a database that already has tables, the affected tables must be dropped by hand.
- The App Service costs about 13 USD a month (Basic B1) from the student credit. Delete the resource group when the project is over. The free Render database expires after 30 days.
- Azure Static Web Apps is not usable with the student policy (its regions are not on the allowed list), so the backend serves the built frontend (`backend/static`, copied by the deploy workflow).
- The cloud address is public. Do not give it to other groups before a login or an API key exists, because anyone with the address can change data.
- Never write the database password or the publish profile into chats or the repository. If it was shown somewhere, reset the password in Azure and update `DATABASE_URL`.
- SQLite must not be used in the cloud, because its file is lost when the app restarts.

## For the report (cloud chapter)

Platform and why, the parts (frontend, backend, database), the settings above, the pipeline (CI on every push, deploy), the public addresses, screenshots of the running app and of the cloud portal.

## Stand-in for Group 7 (until they give their URL)

`backend/app/group7_suppliers.py` answers like Group 7's API (`/api/v1/suppliers`, `/api/v1/framework-contracts`, `/api/v1/sourcing-requests`) with sample data from `backend/app/group7_suppliers_data.json`. It is **ours, not Group 7's**: edit the data file to play through cases (withdrawn supplier, ended contract).

- **Local:** `cd backend`, `python -m uvicorn app.group7_suppliers:app --port 8080`, and start the backend with `GROUP7_BASE_URL=http://localhost:8080/api/v1`.
- **Azure (no second app needed):** App Service -> Environment variables, add only `ENABLE_GROUP7_SUPPLIERS` = `true` (the app then finds the stand-in by itself; `GROUP7_BASE_URL` stays unset), save, restart. Edit the stand-in data in the browser at `https://<your-app-host>/group7-suppliers/docs` (`PUT /data`, `POST /reset`). Then "Take over suppliers from Group 7" works in the live app.
- **When Group 7 gives their real URL:** set `GROUP7_BASE_URL` to it and remove `ENABLE_GROUP7_SUPPLIERS`. Nothing else changes.
- Tell Group 7 that you use a stand-in, and say in the report that the take-over was tested against it.

## Login (only Group 6 edits) and the start catalogue in the cloud

In the cloud the app should not use the development role switch. Add these in Azure (App Service -> Settings -> Environment variables), then Apply and Restart:

| Name | Value | Meaning |
|---|---|---|
| `AUTH_MODE` | `login` | Switch on user name and password. Without a login nothing can be seen (login page "GHAR"); the guest user can only read |
| `APP_USERS` | `sourcing:Pw-One:SOURCING_MANAGER;hiring:Pw-Two:HIRING_MANAGER;guest:Pw-Three:VIEWER` | `name:password:ROLE`, entries separated by `;`. Roles: SOURCING_MANAGER (edits catalogue, suppliers, contracts, rates, approves requests), HIRING_MANAGER (creates requests, everything else read-only), VIEWER = guest (reads everything, changes nothing; give this login to the other groups), CONTRACT_MANAGER (awards the selected offer, rejects the others, creates the order; sees the Contract Manager dashboard). The three names above are examples, use your own passwords. Choose your own passwords, one entry per team member |
| `SECRET_KEY` | a long random text (30+ characters) | Signs the login token. Never put it in the repository |
| `INTAKE_API_KEY` | a long random text | Optional. Groups 1 and 3 send it as header `X-API-Key` to create requests. Leave it out if they should not write |
| `API_KEYS` | `group1:<long key>;group3:<long key>;group5:<long key>:READER;group7:<long key>:OFFER_INTAKE` | Optional. One API key per group (header `X-API-Key`). Without a third part the key is a HIRING_MANAGER key (creates requests and reads). With `:READER` the key only reads, but reads everything including suppliers, rates and the audit trail (use it for Group 5). With `:EVENT_READER` (Groups 2, 3, 4, US-11) the key can only call `GET /api/events` and sees only the events sent to its own group; the key name must be the group name, for example `group2`. With `:OFFER_INTAKE` the key can only send offers (`POST /api/offers`, US-08), use it for Group 7. The audit trail shows the group name. Replaces the single `INTAKE_API_KEY`, which still works. Never put keys in the repository or in a chat |
| `SEED_CATALOGUE` | `true` | Adds the 5 categories, 22 roles and 5 skills per role if they are missing. Changes nothing that exists. Can stay on |

Notes:
- Nobody sees anything without a login. Give the other groups the **guest** login (role VIEWER): they see everything and change nothing. The audit trail stays for the Sourcing Manager.
- The login lasts 12 hours. A password change = change `APP_USERS` and restart; old tokens stay valid until they expire unless `SECRET_KEY` is changed too.
- Passwords are stored as app settings in Azure, not in the code or in GitHub. Do not write them in chats.
- Locally nothing changes: without `AUTH_MODE` the role switch of the development mode is used.

### US-07 (approve and send): what to know for the cloud

- **New tables** (`request_workflow`, `request_dispatch`, `event_outbox`) are created at the first start by the app itself. No SQL needed, nothing in existing tables changes.
- **Group 7 call:** when a request is sent, the app calls `POST <GROUP7_BASE_URL>/sourcing-requests`. With `ENABLE_GROUP7_SUPPLIERS=true` and no `GROUP7_BASE_URL` this is our own stand-in (`/group7-suppliers/docs` shows what it received: `GET /group7-suppliers/api/v1/sourcing-requests`).
- **Events** are always stored and can be read with `GET /api/events`. Optional webhook addresses (the event is also posted there; a failing receiver never stops the send): `GROUP1_EVENT_URL`, `GROUP3_EVENT_URL` (status changes of their requests), `GROUP5_EVENT_URL` (KPI event), `GROUP7_EVENT_URL` (RequestSent). Leave them out until the groups give an address.
- **Start catalogue in the audit trail:** with `SEED_CATALOGUE=true` every category and role that has no audit entry gets one `CREATE` entry under the name `abbasi` (change with `SEED_ACTOR`), also the ones added before. Nothing is written twice.


## Addresses (since 15.12.2026)
- `https://<app>.azurewebsites.net/` redirects to `/docs`, the API page. This is the only link for the other groups (they call the API with the header `X-API-Key`).
- `https://<app>.azurewebsites.net/app/` is our web app with the login page, for Group 6 and the guest login.
