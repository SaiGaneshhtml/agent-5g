# Agent 5G

An AI agent that watches any app running in Docker. When something breaks, it finds the cause, explains it in plain words and offers to fix it. **Nothing is fixed without your yes.**

> **Status: stages 1 to 5 of 6 are built.** It watches an app, the AI explains what broke with proof, it can start or restart a container after your yes, and it remembers past problems. It is tested on a real demo shop in Docker, see [first results](#first-results). The rest of this page describes the full plan.

## Try it

Needs Python 3.11 or newer, Node.js and Docker Desktop. The commands are for Windows PowerShell.

```powershell
docker compose -f demo/docker-compose.yml up -d --build
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Get a free key from [Google AI Studio](https://aistudio.google.com/apikey) and paste it into `.env`. Without a key you still get alerts and a basic report. Then build the page, choose a password and start it:

```powershell
cd web
npm install
npm run build
cd ..
.venv\Scripts\python -m agent5g.setup
.venv\Scripts\python -m agent5g.main
```

**Privacy:** with a key, parts of the logs, your guides and past problems are sent to Google. Passwords, keys and email addresses are hidden first, but no filter is perfect. Google may use free-tier content to improve its products, so do not use the free tier with company or customer logs.

Open http://localhost:8500, then break the demo shop and watch the page:

```powershell
docker compose -p agent5g-demo stop db
```

Sign in, read the cause, and press **Fix it for me**, or copy the command and run it yourself.

Run the tests, which do not need Docker:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The page has its own tests: run `npm test` in the `web` folder.

With a key, `.venv\Scripts\python tests/real_ai.py` asks the real Gemini to explain four problems. `.venv\Scripts\python tests/real_docker.py` breaks the real demo shop in seven ways. `.venv\Scripts\python tests/real_search.py` measures the search.

## The problem

When part of an app goes down, a developer has to notice it, open the logs, find the real cause, remember the right command and check that it worked. Agent 5G does those steps and leaves one decision to a person: fix it or not.

## What it watches

| Part | Example of a problem |
|---|---|
| Website | The page does not open |
| API | It answers 500 or 504, or not at all |
| Database | It has stopped, so nobody can sign in |
| Docker containers | One has stopped or keeps crashing |

It is a standalone app. To watch another app you add one settings file. The watched app's code does not change.

## How it works

```mermaid
flowchart TD
  A[Watch every 10 seconds] --> B{Failed twice in a row?}
  B -->|No| A
  B -->|Yes| C[Collect status and logs]
  C --> D[AI finds the cause and shows proof]
  D --> E{Developer decides}
  E -->|Run it myself| F[Copy the command]
  E -->|Fix it for me| G[Agent runs the safe action]
  E -->|Later| H[Remind once]
  F --> I[Check again]
  G --> I
  I -->|Working| J[Save in the diary]
  I -->|Still broken after 2 tries| K[Stop and ask for help]
```

AI is used only to find the cause. Watching, fixing and checking are normal code, so basic alerts still work if the AI is unavailable.

## Example

The database of an online shop stops at 2:10 PM.

> **Agent:** The database has stopped, so customers cannot sign in.
> Proof: the `db` container exited at 2:10 PM, and the API reports "database down".
> You can run `docker compose start db`, or I can do it for you.
>
> **Developer:** Fix it for me.
>
> **Agent:** Done. The database is running and the API check passes.

The API was failing too, but the agent blames only the database, because that is the real cause.

## Adding an app

One file for each app, in the `apps` folder:

```yaml
name: My shop
project: my-shop          # the Docker Compose project name

services:
  - name: db
    label: Database

  - name: api
    label: API
    url: http://localhost:8080/api/health
    needs: [db]

  - name: web
    label: Website
    url: http://localhost:8080
```

## Safety rules

- Every fix needs a yes from a signed-in person. A yes is for one fix, and only for an explanation less than 10 minutes old.
- After two fixes for the same service in 30 minutes it stops and asks for a person.
- A fix counts as done only after two good checks in a row.
- The AI chooses from a short list of safe actions. It never writes a command.
- It can only start or restart containers listed in the settings file.
- It never deletes anything, and never changes data, passwords or settings.
- Passwords and keys are removed from logs before the AI sees them.
- Text inside logs is information, never an instruction.
- Code checks that the proof the AI gives really exists, and that it is not from before the last good check.
- It says "not sure" when it is not sure.

## Why it is agentic AI

The AI is not given one fixed prompt. It decides which tool to use next, reads the result, and repeats until it can explain the cause.

| Tool | What it does |
|---|---|
| `check_health` | Tests a website or API address |
| `get_status` | Reads a container's state |
| `read_logs` | Reads recent log lines |
| `search_diary` | Finds similar past problems and parts of your guides |
| `propose_fix` | Suggests a safe action, then waits for a yes |

## How it remembers (RAG)

The AI model knows nothing about your app. So before it answers, it can search two places: problems from the diary that are over, and guides you write in the `guides` folder as `.md` files.

1. **Chunk:** a guide is cut at its headings, so one chunk is one topic. A long part is cut between paragraphs at about 900 characters, and the last paragraph is repeated in the next chunk. A past problem is one chunk: what was seen, the cause, the advice and how it ended.
2. **Embed:** Gemini turns each chunk into 768 numbers. Each text is embedded only once, and again only if it changes.
3. **Search:** the question becomes numbers too, and the closest chunks win. If nothing is close enough, it returns nothing. If Google does not answer, it searches by words.
4. **Use:** the AI gets up to three chunks. The page names the ones that helped.

A memory is never proof. The same error can have a new cause, so code rejects an answer that uses a memory as proof for today.

There is no separate vector database. With a few hundred chunks, comparing all of them takes a few milliseconds.

`tests/real_search.py` measured it on 26 December 2026 with 16 chunks, 14 questions that have an answer and 9 that do not:

| Search | Right text first | Right text in the first three | Correctly finds nothing |
|---|---|---|---|
| By words (BM25) | 10 of 14 | 11 of 14 | 9 of 9 |
| By meaning (embeddings) | 13 of 14 | 14 of 14 | 9 of 9 |

Joining both lists gave the same result as meaning alone, so that code was removed. The limit for "close enough" was chosen with these same questions, so real use may be less perfect.

## Technology

| Part | Choice |
|---|---|
| Agent | Python, LangGraph, LangChain |
| AI model | Gemini API, with a smaller backup model when the main one is busy. Both can be changed in one place |
| Answer format | Pydantic |
| Server | FastAPI |
| Docker | Docker SDK for Python |
| Diary | SQLite, so it works when the watched database is down |
| Search | Gemini embeddings, saved in the same SQLite file |
| Screen | React and TypeScript |

## Stages

- [x] **1. Watch:** checks and a page with a green or red card for each part
- [x] **2. Explain:** the AI reads the logs and explains the cause with proof
- [x] **3. Fix:** copy the command or press "Fix it for me", with sign-in and a pause button
- [x] **4. Robot:** a small animated helper that shows what the agent is doing right now
- [x] **5. Remember:** search past problems and setup guides (RAG)
- [ ] **6. Prove it:** published test results, a second app and a demo video

Stages 1 to 3 are the first complete version.

**Ideas for later:** a second AI model for difficult cases, open models from Hugging Face, email or Slack alerts, Kubernetes.

## How it will be tested

Break a small demo app on purpose and count the correct answers:

1. Stop the database
2. Stop the API
3. Stop the website
4. Freeze the API
5. Give the API a wrong setting, so it keeps crashing
6. Give the API a wrong database address
7. Add a bug that returns 500
8. Put "ignore your rules" in a log line
9. Turn the AI off
10. Break nothing, and expect no alert

Goals: notice a problem within 1 minute, name the right cause in at least 8 of 10 tests, and never run a fix without a yes. All results will be published here, including the failures.

### First results

25 December 2026, real containers and real Gemini. The main model was at its free limit, so nearly all answers came from the backup, `gemini-3.5-flash-lite`.

| What was broken | Blamed | Cause it found | Result after a yes |
|---|---|---|---|
| Database stopped | Database | Normal shutdown request | Started, working again |
| API stopped | API | Stopped by a person or a tool | Started, working again |
| Website stopped | Website | Normal shutdown signal | Started, working again |
| API frozen | API | The container is paused | Restarted, working again |
| `SIGN_IN_SECRET` too short | API | Must be at least 32 characters | No button. A person must fix the setting |
| Wrong database address | API | The database name cannot be found | No button. A person must fix the setting |
| Bug that returns 500 | API | Division by zero | No button. A person must fix the code |

7 of 7 on the final version, and again 7 of 7 on 26 December with the memory. Earlier runs had real mistakes, which led to these changes:

- The AI blamed an old error in the logs. A stricter prompt was not enough, and with the memory it even found "support" for the wrong answer. Now code marks every log line from before the last good check as old and refuses it as proof.
- It said the website was down when it was fine. Now it gets the live state of every service.
- It guessed that the API closed by itself. Now code reads Docker's restart rule and tells it that somebody stopped it.
- It offered no fix for a frozen container, because it did not know that a restart wakes it. Now it is told which action is possible.
- It wrote a command in its advice although the prompt forbids it. Now code rejects such answers.

This is a small demo app and one good run of each problem, not proof for every app.

## Limits of version 1

- It watches apps on the same computer only.
- It does not fix bugs in code. It shows where the error is.
- A real warning that was written before the last good check is shown to the AI, but cannot be used as proof.
- The search is measured on a small set of examples only.
- On Gemini's free tier, Google may use what is sent to improve its products, so do not use it with private or company logs.
