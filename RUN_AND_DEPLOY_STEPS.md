# Arcanova External Recruiting: run it, put it on GitHub, put it on Azure

Project: backend (Python FastAPI) in `backend/`, frontend (React) in `frontend/`.
Never write passwords, `SECRET_KEY`, `DATABASE_URL` or the Azure publish profile into the repository or into chats.

## 1. Run it on your computer

### 1a. Quick way (role switch, no login page)
Terminal 1, folder `backend`:
```
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```
Windows PowerShell, before the uvicorn line, to get the suppliers of Group 7 (our stand-in) and the start catalogue:
```
$env:ENABLE_GROUP7_SUPPLIERS="true"
$env:SEED_CATALOGUE="true"
```
(CMD: `set ENABLE_GROUP7_SUPPLIERS=true` and `set SEED_CATALOGUE=true`.) Keep port 8000.

Terminal 2, folder `frontend`:
```
npm install
npm run dev
```
Open `http://localhost:5173`. At the top right you switch between Sourcing Manager and Hiring Manager. The login page is not used in this way.

### 1b. Like in the cloud (login page)
1. In `frontend`: `npm install`, then `npm run build`.
2. Copy the folder `frontend/dist` to `backend/static` (replace it if it exists).
3. In `backend` set the variables and start (PowerShell):
```
$env:AUTH_MODE="login"
$env:SECRET_KEY="a-long-random-text-of-30-characters-or-more"
$env:APP_USERS="abbasi:<password1>:SOURCING_MANAGER;hiring:<password2>:HIRING_MANAGER;contract:<password4>:CONTRACT_MANAGER;guest:<password3>:VIEWER"
$env:SEED_CATALOGUE="true"
$env:ENABLE_GROUP7_SUPPLIERS="true"
$env:API_KEYS="group1:<long-key-1>;group3:<long-key-3>;group5:<long-key-5>:READER;group7:<long-key-7>:OFFER_INTAKE"
python -m uvicorn app.main:app --port 8000
```
4. Open `http://localhost:8000/app/` and log in (the main address `http://localhost:8000` shows the API page for the other groups). Choose the passwords yourself.

### 1c. Tests
In `backend`: `python -m pytest` (376 tests). In `frontend`: `npm run build` must finish without an error.

## 2. Put it on GitHub (branch Muhammad-Faraz-Abbasi, then main)
1. Copy the files of this project into your repository folder (overwrite). Do not touch the `.git` folder.
2. In the repository folder:
```
git switch Muhammad-Faraz-Abbasi
git status
git add -A
git commit -m "Arcanova rebranding, new login page, dashboards, guest limits" -m "AI-Assisted: Claude, login page, dashboards, guest limits"
git push origin Muhammad-Faraz-Abbasi
```
   If Git opens an editor (Vim): press Esc, type `:wq`, press Enter.
3. If `git status` shows "On branch main": run `git switch Muhammad-Faraz-Abbasi` first. If Git refuses because of changes, tell the AI the message.
4. On GitHub: Pull requests, New pull request, base `main`, compare `Muhammad-Faraz-Abbasi`. Write a title, choose a teammate as reviewer, Create pull request.
5. Wait for the checks (CI) to turn green. Open Details of a red check if one fails.
6. The teammate approves. Then Merge pull request, Confirm merge.
7. Before you commit, run `git grep -n "<<<<<<<" -- backend/app backend/tests frontend/src`. It must print nothing.

## 3. Put it on Azure
1. App Service, Settings, Environment variables, App settings. They must exist (Apply after a change):

| Name | Value |
|---|---|
| `AUTH_MODE` | `login` |
| `APP_USERS` | `abbasi:<pw1>:SOURCING_MANAGER;hiring:<pw2>:HIRING_MANAGER;guest:<pw3>:VIEWER` |
| `SECRET_KEY` | a long random text (30+ characters) |
| `SEED_CATALOGUE` | `true` |
| `ENABLE_GROUP7_SUPPLIERS` | `true` (until Group 7 gives its real URL, then set `GROUP7_BASE_URL` and remove this) |
| `API_KEYS` | `group1:<long key 1>;group3:<long key 3>;group5:<long key 5>:READER;group7:<long key 7>:OFFER_INTAKE;group2:<long key 2>:EVENT_READER;group4:<long key 4>:EVENT_READER` (one key per group; `:EVENT_READER` = Groups 2 and 4 only read the events sent to them (Group 3 can use its own key or get `group3:<key>:EVENT_READER`); `:READER` = Group 5 only reads, but also reads the audit trail. Make the keys yourself, 30+ random characters. Give each group only its own key, in a private message) |
| `DATABASE_URL` | already set, do not change |

2. GitHub, Actions, "Deploy backend to Azure", Run workflow, branch `main`. Wait for the green check (2 to 5 minutes). It builds the frontend again, so it must run after every merge.
3. Azure, Overview, Restart. Wait 1 to 2 minutes.
4. Open `https://<your-app>.azurewebsites.net/app/` (Ctrl+F5). The Arcanova login page must appear. The main address `https://<your-app>.azurewebsites.net` shows the API page (`/docs`): that is the one link you give to the other groups. Check the three users:
   - `abbasi`: all four tabs, can approve and send, can change catalogue, suppliers and rates.
   - `hiring`: can create requests and change drafts, everything else is view only.
   - `guest`: Dashboard, Role Catalogue and Expert Requests only. No suppliers, contracts or rates.
5. Test the Group 3 key (PowerShell, replace the address and the key and a real `roleId` from `/api/catalogue`):
```
curl.exe -X POST https://<your-app>.azurewebsites.net/api/requests -H "X-API-Key: <long-key-3>" -H "Content-Type: application/json" -d "{\"source\":\"GROUP3_CAPACITY_GAP\",\"sourceReference\":\"test-1\",\"teamId\":\"team-1\",\"roleId\":\"<roleId>\",\"seniorityLevel\":\"SENIOR\",\"startDate\":\"2027-03-01\",\"endDate\":\"2027-08-31\",\"volumePersonDays\":60,\"fte\":0.5,\"responseDeadline\":\"2027-02-01\"}"
```
   `201` = the key works (`401` = wrong key or `API_KEYS` not set; `404 Role not found` = wrong roleId). This creates a real DRAFT request, so use a clearly named `sourceReference` like `test-1` and tell the team.
6. Give the other groups only the guest login (through a private channel, not in a public chat).
7. If something fails: no login page = check `AUTH_MODE`; "Group 7 API is not reachable" = check `ENABLE_GROUP7_SUPPLIERS=true` and restart; empty catalogue = `SEED_CATALOGUE=true` and restart; old page = Ctrl+F5.

## 4. Things you change later in one place
- Social media links: `frontend/src/config.js` (`SOCIAL_LINKS`: linkedin, instagram, facebook). Put the full address in the quotes, build and deploy again.
- Company name, headline, tagline, contact e-mail: the same file.
- Logo: it is drawn in code in `frontend/src/Logo.jsx` (arch with a star, in the teal colors of the app). The browser tab icon is `frontend/public/arcanova-mark.svg`. To use another logo, replace these two.

- Sample answers for Group 5: in `backend` run `python make_sample_responses.py`. It rewrites `docs/group5/SAMPLE_RESPONSES.md` and `sample-responses.json` from the running code. Do it again after you change a response format.
