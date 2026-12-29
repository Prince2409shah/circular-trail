# Debugging log

Real problems only: symptom, root cause, fix, lesson.

## 2026-12-19: integration tests fail with "password authentication failed"

- **Symptom:** `uv run pytest -m integration` failed: Postgres said `password authentication failed for user "circulartrail"`, Qdrant refused the connection.
- **Root cause:** two separate issues. (1) Docker Desktop was not running, so neither container existed (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`). (2) A PostgreSQL 18 server installed directly on Windows (`postgresql-x64-18`) owns port 5432, so the test reached *that* server, which rejected our credentials.
- **Fix:** start Docker Desktop; map the container to host port 5433 via `CT_POSTGRES_PORT` in `.env` and `docker-compose.yml`.
- **Lesson:** a "wrong password" error while your own container is down means a different server answered. Check who is listening (`Get-NetTCPConnection -LocalPort 5432`) before debugging credentials.

## 2026-12-19: Docker Desktop crashes at startup

- **Symptom:** Docker Desktop showed an error and stopped during startup.
- **Root cause:** it could not remove a leftover file (`dockerInference`) from 7 December under `%LOCALAPPDATA%\Docker\run`.
- **Fix:** with Docker closed, rename the folder (`Rename-Item "$env:LOCALAPPDATA\Docker\run" "run-old-20261219"`), then restart the computer; Docker started normally. Avoided "Reset to factory defaults", which deletes all images and volumes.
- **Lesson:** prefer reversible fixes (rename, not delete) on tool state you do not own.

## 2026-12-19: project inside OneDrive

- **Symptom/risk:** project in `OneDrive\Desktop`; OneDrive would sync `.venv` (166 MB) and `.git`, risking file locks.
- **Fix:** moved to `C:\dev\circular-trail`, `.venv` rebuilt with `uv sync --locked`.
- **Lesson:** keep build artifacts out of sync folders.

## 2026-12-25: Evaluation took over 26 minutes on Windows

- **Symptom:** scoring 100 questions had not finished after 26 minutes on the laptop; the same code took 7 seconds on Linux.
- **Cause:** `localhost` on Windows was tried over IPv6 first, where Docker does not listen. Measured: 2.05 s per connection, against 0.0006 s for `127.0.0.1`. The Qdrant client opens a new connection per request for local servers, and one evaluation makes 1,200.
- **Fix:** `CT_QDRANT_URL=http://127.0.0.1:6333`. A full evaluation now takes about 2.5 minutes.

## 2026-12-22: Scores differed between two identical evaluations

- **Cause:** equal scores came back from Qdrant in a different order after each index rebuild.
- **Fix:** `break_ties` in `retrieval/search.py`. Longer versions of both stories: C2.1 and C2.2 in `docs/learning/CHALLENGES_AND_SOLUTIONS.md`.

## 2026-12-26: Gemini was overloaded during a long run

- **Symptom:** the run that writes training questions stopped six times with error 503 ("high demand"). It was not the daily limit.
- **Cause:** Google's free service was busy. Our client tries a 503 again a few times, then gives up.
- **Way around it:** a small loop around the command. After a 503 it waited one minute and started again, and every finished reply came from the saved ones. On any other error, such as the daily limit, it stopped.
- **Not changed:** the loop is not part of the program.
- **Lesson:** save each result as it arrives. Then starting again costs nothing.

## 2026-12-27: The page says "No change is recorded" for a rule that changed (page fixed, missing link open)

- **Symptom:** for clause 5(1)(iv)(a) of the 2025 Direction (beneficial owner, 10%), the page shows no change. The limit was 25% until 28 April 2023.
- **Found by:** Prince's first question on the page with a real Gemini answer. The answer itself was right.
- **Cause:** the clause has no link to its 2016 counterpart, 3(a)(iv)(a)(1). `trail.describe` warns about this case, but `TrailOut` in `api/schemas.py` does not pass `has_predecessor` on, so the page cannot warn.
- **Fixed, the warning:** `ClauseTrail.predecessor_unknown` is true when the document replaced an older one and no older clause was matched. The API sends it. The page then says "This history may be incomplete" instead of "No change is recorded".
- **Still open, the link:** 5(1)(iv)(a) of 2025 is not linked to 3(a)(iv)(a)(1) of 2016, so the page cannot show the change from 25% to 10%.
- **Lesson:** when the data has a known gap, every output must say so, not only the command line.

## 2026-12-29: The image could not download the models (fixed)

- **Symptom:** the image build stopped with "Could not load model BAAI/bge-small-en-v1.5 from any source".
- **Cause:** `useradd` made the user `app` without a home folder. The download library of Hugging Face writes to `~/.cache` and got "Permission denied". The message about the model hides this; the real error is some lines higher.
- **Also affected:** the server package of 27 December, which downloads the models with the same user. Its search index was never built in a container, so nobody saw it.
- **Fix:** `useradd --create-home` in the `Dockerfile`. The image was built again and ran.
- **Lesson:** read upwards from the last error to the first one. And "not tested" in the status file was a real warning.

## 2026-12-29: Docker did not start on the laptop (worked around)

- **Symptom:** Docker Desktop crashed at the start ("dockerInference: The file cannot be accessed by the system"), when it was started from the assistant's app. Started from Windows it ran, but the engine then hung with about 1 GB of memory left.
- **Way around it:** ending the hung processes, `wsl --terminate docker-desktop`, and starting Docker Desktop from Windows. The cause of the crash was not looked into further.
- **Lesson:** on this laptop, close other programs before starting the containers. The export of the search index copies the vectors and does not compute them again, which also saves memory.
