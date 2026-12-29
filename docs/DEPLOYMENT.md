# Put CircularTrail online with Google Cloud Run and Neon

Time: about 45 minutes, most of it waiting. Cost: expected to be between nothing and a few rupees a month for light use. Google does not guarantee zero: use above the free allowance is charged.

**What was tested (29 December 2026, on the laptop):** see "Tested and not tested" at the end. The site is online since that evening.

```
browser --https--> Cloud Run: one container (login, page, API, models, search index)
                       |--> Neon: PostgreSQL
                       \--> Gemini (free key)
```
Cloud Run starts the container when somebody visits and stops it when nobody does. The container keeps nothing, so the clauses live in Neon. The search index never changes between two versions, so it is inside the image.

## 1. Neon (you)
1. Sign up at https://neon.com. The free plan is enough.
2. Create a project `circulartrail` on AWS in **Singapore**. The region cannot be changed later.
3. Press **Connect**, switch **Connection pooling** off, and leave the page open. You need the connection string in step 4. It holds a password: never paste it into a chat.

## 2. Google Cloud (you)
1. Sign up at https://console.cloud.google.com and add a payment method under **Billing**.
2. Use a project that has billing and nothing else in it. Prince used "My First Project", which Google made with the trial. Do not use the project of your Gemini key: with billing, that key could leave the free tier.
3. **Billing > Budgets & alerts > Create budget**: 100 rupees, alerts at 50% and 100%. This sends an email. It does **not** stop the spending.

## 3. Pack the app (laptop)
Docker must be running.

```powershell
cd C:\dev\circular-trail
docker compose up -d --wait
uv run python -m circulartrail.retrieval.cli export
uv run python deploy/pack.py
```
This makes `data\server.tgz`. It holds no key, no `.env` and nothing from `docs/`.

## 4. Start it (Google Cloud Shell)
1. In the Google Cloud console, choose that project and press **Activate Cloud Shell** (the `>_` sign at the top right).
2. In the Cloud Shell menu (three dots), choose **Upload** and pick `data\server.tgz`.
3. Run:

```bash
tar xzf server.tgz
bash circulartrail/deploy/cloud_run.sh
```
The script shows the project and waits for `yes`. Then it asks for the Neon connection string, the Gemini key and a new password for the page. Nothing you type is shown. The values go to Google Secret Manager.

## 5. Check it
1. Open the printed address in a private window. Only the login may be visible.
2. Log in and ask: "What share makes someone the beneficial owner of a company?", once with the date 1 June 2020 (25 percent) and once without (10 percent).
3. Type a wrong password six times in another private window. The sixth try must say "Too many attempts".
4. Log out. The page must be closed again.

## Good to know
| Topic | What happens |
|---|---|
| First visit after a break | Slow, because the container starts and loads the models |
| Login | Ends when the container stops, because sessions are kept in memory. Log in again |
| Speed figures on the quality page | Start from zero when the container stops |
| New version | Do steps 3 and 4 again. The saved secrets are used again |
| End of the free trial | 90 days after the sign-up (Prince: 30 March 2027) Google stops everything unless the account is upgraded, and deletes it after about 30 more days. After an upgrade the monthly free allowance stays, and use above it is charged |
| New password | `gcloud secrets delete ct-password-hash`, then run the script again |
| Delete everything | Delete the Google Cloud project and the Neon project |

What keeps the cost low: at most one container, none while nobody visits, and old images are deleted. Never type customer data into the page.

## Tested and not tested
**Tested on the laptop, 29 December 2026**, with the finished image, 1 CPU, 2 GB of memory and an empty PostgreSQL 16 in place of Neon:
- The RBI pages loaded in 21 seconds: 1,230 clause versions and 764 links, as in the laptop's own database.
- The first page came after 16 seconds. The highest memory use was 1.3 GB. The image is 1.6 GB, about 0.48 GB packed.
- Login, search on two dates, the history of a clause, the local claim check, and the limit on guessing with made-up addresses.
- 360 searches gave the same clauses in the same order as the Qdrant server.
- The script ran to its end with a stand-in for `gcloud` that only writes down the commands.

**Checked on the real site, 29 December 2026:**
- The script ran to its end, and the job loaded the RBI pages into Neon.
- Without a login, the page, the API and the list of endpoints are closed. `http` leads to `https`.
- The limit on guessing works: five tries with a new made-up address each time, and the sixth was refused. A visitor from another address was not blocked.
- Prince logged in and says that it works.

**Not checked yet:** the two questions of step 5 with their expected answers, the time of a cold start on Google, and the real cost after a month.

**Known limit:** one person can have very many IPv6 addresses, and each has its own five tries. So the password must be long.

The earlier plan, a server of our own, is in `docs/DEPLOYMENT_OWN_SERVER.md`.
