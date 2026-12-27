from pathlib import Path
import re
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl

BASE_DIR = Path(__file__).resolve().parent

# Fixed provisional key: UGC-NET December 2026, Psychology, 150 questions.
ANSWER_KEY = {}
for line in (BASE_DIR / "key.txt").read_text(encoding="utf-8").splitlines():
    if line.strip():
        question_id, option = line.split()
        ANSWER_KEY[question_id] = int(option)

app = FastAPI(title="UGC-NET Score Checker", version="1.0.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

class ScoreRequest(BaseModel):
    url: HttpUrl


def validate_digialm_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise HTTPException(400, "Please enter an HTTPS answer-sheet URL.")
    if not (host == "digialm.com" or host.endswith(".digialm.com")):
        raise HTTPException(400, "For safety, only Digialm-hosted answer-sheet URLs are supported.")
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError("No DNS records")
        # Reject private, loopback, link-local and reserved destinations.
        import ipaddress
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])
            if not ip.is_global:
                raise HTTPException(400, "The supplied host does not resolve to a public address.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "Could not validate the answer-sheet host.")


def parse_responses(html: str) -> dict[str, dict]:
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.select("table.menu-tbl")
    if not tables:
        # A few Digialm variants use a different table class. Inspect tables
        # containing a Question ID label as a conservative fallback.
        tables = [t for t in soup.find_all("table") if "Question ID" in t.get_text(" ", strip=True)]

    responses = {}
    for table in tables:
        text = re.sub(r"\s+", " ", table.get_text(" ", strip=True))
        qid_match = re.search(r"Question\s*ID\s*:?\s*(\d+)", text, re.I)
        if not qid_match:
            continue
        qid = qid_match.group(1)
        status_match = re.search(r"Status\s*:?\s*(Answered|Not\s*Answered|Not\s*Visited|Marked\s*For\s*Review(?:\s*&\s*Answered)?)", text, re.I)
        chosen_match = re.search(r"Chosen\s*Option\s*:?\s*(\d+)", text, re.I)
        chosen = int(chosen_match.group(1)) if chosen_match else None
        status = status_match.group(1).lower() if status_match else ("answered" if chosen else "not answered")
        if qid in responses:
            continue
        responses[qid] = {"chosen": chosen, "status": status}
    return responses


@app.get("/")
def home():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "key_questions": len(ANSWER_KEY)}


@app.post("/api/score")
async def score(request: ScoreRequest):
    url = str(request.url)
    validate_digialm_url(url)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20.0),
            follow_redirects=False,
            headers={"User-Agent": "Mozilla/5.0 (compatible; UGCNETScoreChecker/1.0)"},
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException:
        raise HTTPException(504, "Digialm took too long to respond. Please try again.")
    except httpx.HTTPError:
        raise HTTPException(502, "Could not retrieve that answer sheet. Check the URL and try again.")

    if response.status_code in (301, 302, 303, 307, 308):
        raise HTTPException(400, "The answer-sheet URL redirected. Please paste the final Digialm answer-sheet URL.")
    if response.status_code != 200:
        raise HTTPException(502, f"Digialm returned HTTP {response.status_code}. The sheet may be private or expired.")
    if len(response.content) > 8 * 1024 * 1024:
        raise HTTPException(413, "The answer sheet is unexpectedly large (over 8 MB).")

    responses = parse_responses(response.text)
    if not responses:
        raise HTTPException(422, "I couldn't find question responses in that page. Make sure it is the candidate response HTML, not the answer-key page.")

    missing = sorted(set(ANSWER_KEY) - set(responses))
    extra = sorted(set(responses) - set(ANSWER_KEY))
    if missing:
        raise HTTPException(422, f"This answer sheet does not match the embedded 150-question Psychology key. {len(missing)} keyed question IDs were not found.")

    correct_rows, incorrect_rows, unattempted_rows = [], [], []
    for qid, correct_option in ANSWER_KEY.items():
        item = responses[qid]
        chosen = item["chosen"]
        row = {"question_id": qid, "chosen": chosen, "correct": correct_option}
        if chosen is None:
            unattempted_rows.append(row)
        elif chosen == correct_option:
            correct_rows.append(row)
        else:
            incorrect_rows.append(row)

    total = len(ANSWER_KEY)
    correct = len(correct_rows)
    incorrect = len(incorrect_rows)
    unattempted = len(unattempted_rows)
    marks = correct * 2
    return {
        "exam": "UGC-NET December 2026 — Psychology",
        "total_questions": total,
        "matched_questions": total,
        "correct": correct,
        "incorrect": incorrect,
        "unattempted": unattempted,
        "marks": marks,
        "maximum_marks": total * 2,
        "percentage": round(marks / (total * 2) * 100, 2),
        "marking_scheme": "+2 for each correct answer; no negative marking",
        "incorrect_questions": incorrect_rows,
        "unattempted_questions": unattempted_rows,
        "note": "Calculated against the embedded provisional answer key. Final marks may change if NTA revises the key or accepts challenges.",
    }
