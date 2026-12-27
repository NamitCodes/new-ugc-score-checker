# UGC-NET Score Checker

A small FastAPI + HTML app. A candidate pastes a public Digialm response-sheet URL; the backend fetches the HTML, extracts question IDs and chosen options, and compares them with the embedded 150-question UGC-NET December 2026 Psychology provisional key.

## Marking scheme
- +2 for each correct answer
- 0 for incorrect or unattempted answers (no negative marking)
- Maximum: 300

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000.

## Deploy on Render

1. Push this folder to a GitHub repository.
2. In Render, choose **New → Blueprint**, and connect the repository containing `render.yaml`.
3. Deploy. Render will provide the public URL.

## Important scope and limitations

- The embedded answer key is specific to this 150-question Psychology paper. It will reject response sheets whose question IDs do not match this key.
- Only publicly retrievable HTTPS URLs on `digialm.com` subdomains are accepted. If Digialm blocks automated retrieval, requires a session, or the sheet has expired, the app will show an error; it does not request candidate passwords.
- The parser targets Digialm's `table.menu-tbl` response format and includes a fallback for tables containing a Question ID label.
- This calculates an estimate against the embedded provisional key. It is not affiliated with NTA; official results take precedence.

## Updating the answer key

Replace `key.txt` with one `QUESTION_ID OPTION_NUMBER` pair per line. Keep exactly the question IDs belonging to the target paper. The backend loads this file at startup.
