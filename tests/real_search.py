"""Measures the search with real Google embeddings. Run: python tests/real_search.py

Each question has one right text. "Found" means that it is among the first three. The last questions have no answer, so nothing should be found.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from agent5g import memory
from agent5g.diary import Diary

PAST = [
    ("Shop", "db", "The container has stopped (exit code 137)", "The database was killed because it ran out of memory during the nightly report.", "Raise the memory limit or make the report smaller."),
    ("Shop", "api", "Answered 500", "The payment company's certificate had expired, so every payment failed.", "Ask the payment company to renew the certificate."),
    ("Shop", "web", "Answered 502", "The web server was reloaded with a missing bracket in nginx.conf.", "Correct nginx.conf and test it before a reload."),
    ("Shop", "api", "Answered 500", "The disk was full, so the API could not write uploads.", "Delete old uploads and add an alert for free disk space."),
]
# question: the start of the title that must be found, and a word of its text
QUESTIONS = {
    "ERROR SIGN_IN_SECRET must be at least 32 characters": ("Guide: Demo shop, SIGN_IN_SECRET", ""),
    "failed to resolve host 'wrong-host': Name or service not known": ("Guide: D", "resolved"),
    "ZeroDivisionError: division by zero": ("Guide: Demo shop, BUG", ""),
    "why do people get price errors on every request": ("Guide: Demo shop, BUG", ""),
    "container exited with code 137, OOMKilled true": ("", "memory"),
    "the service is frozen and answers nothing but the logs look fine": ("Guide: Docker, A paused", ""),
    "it starts and dies in a loop": ("Guide: Docker, A container that keeps", ""),
    "bind: address already in use": ("Guide: Docker, Address", ""),
    "customers cannot pay": ("Past problem: api", "payment"),
    "x509: certificate has expired or is not yet valid": ("Past problem: api", "certificate"),
    "no space left on device": ("Past problem: api", "disk"),
    "nginx: [emerg] unexpected end of file, expecting }": ("Past problem: web", "nginx"),
    "why does the api need the website": ("Guide: Demo shop, How", ""),
    "the login key is too short": ("Guide: Demo shop, SIGN_IN_SECRET", ""),
}
NOTHING = ["redis cache eviction policy", "kafka consumer lag keeps growing", "how to rotate an expired JWT signing key", "react component renders twice", "git merge conflict in package-lock.json",
           "best recipe for chicken biryani", "who won the cricket match yesterday", "how do I learn to play the guitar", "cheap flights from Hyderabad to Delhi"]


def main() -> None:
    load_dotenv(ROOT / ".env")
    if not os.environ.get("GOOGLE_API_KEY"):
        sys.exit("No key yet. Paste it into .env after GOOGLE_API_KEY= and save the file.")
    diary = Diary(str(Path(tempfile.mkdtemp()) / "d.db"))
    for app, service, reason, cause, advice in PAST:
        number = diary.open(app, service, reason)
        diary.save_report(number, {"cause": cause, "advice": advice, "action": "none"}, True, 1)
        diary.close(app, service)
    by_meaning = memory.Memory(diary, ROOT / "guides", memory.make_embedder())
    chunks = by_meaning._load()
    if any(c.vector is None for c in chunks):
        sys.exit("The embedding model did not answer, so nothing was measured.")
    near = {q: by_meaning._similarities(q, chunks) for q in [*QUESTIONS, *NOTHING]}  # asked once, used twice
    if None in near.values():
        sys.exit("The embedding model did not answer, so nothing was measured.")
    by_meaning._similarities = lambda question, _: near[question]
    by_words = memory.Memory(diary, ROOT / "guides")

    print(f"{len(chunks)} chunks, model {by_meaning.model}\n")
    right = lambda c, want: c.title.startswith(want[0]) and want[1] in c.text.lower()
    for name, search in (("By words", by_words), ("By meaning", by_meaning)):
        first = found = quiet = 0
        for question, want in QUESTIONS.items():
            places = [right(c, want) for c in search.search(question)]
            first += places[:1] == [True]
            found += any(places)
            if not any(places):
                print(f"  {name} missed: {question}")
        for question in NOTHING:
            result = search.search(question)
            quiet += not result
            if result:
                print(f"  {name} should have found nothing: {question} -> {result[0].title}")
        print(f"{name}: right text first {first}/{len(QUESTIONS)}, in the first three {found}/{len(QUESTIONS)}, says nothing when there is no answer {quiet}/{len(NOTHING)}")
    print("\nSimilarity of the right text:", sorted(round(max(s for s, c in zip(near[q], chunks) if right(c, w)), 2) for q, w in QUESTIONS.items()))
    print("Best similarity when there is no answer:", sorted(round(max(near[q]), 2) for q in NOTHING))


if __name__ == "__main__":
    main()
