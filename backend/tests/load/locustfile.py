"""Load test for the HumanScriptAI API (normal, non-LLM request paths).

    uv sync --group load
    # capacity test: raise the per-user limit on the target, e.g. RATE_LIMIT_PER_MINUTE=100000 for the api service
    .venv/bin/locust -f tests/load/locustfile.py --host http://localhost:8580 -u 50 -r 5 -t 2m --headless

AI generation is excluded on purpose: it is bound by Ollama throughput and rate-limited per user. This test checks
that normal API traffic stays fast while background workflows run. Auth endpoints are IP-rate-limited
(register 5/min, login 10/min), so one account is created at test start and its token is shared by the simulated users.
With the default per-user limit (120/min) you should expect 429s. That result is the rate limiter working as designed.
"""

import os
import uuid

import requests
from locust import HttpUser, between, events, task

SHARED: dict = {}


@events.test_start.add_listener
def _setup(environment, **_):
    host = environment.host.rstrip("/")
    email = os.getenv("LOAD_EMAIL") or f"load-{uuid.uuid4().hex[:10]}@example.org"
    password = os.getenv("LOAD_PASSWORD", "Load-Test-Passw0rd!")
    r = requests.post(f"{host}/api/v1/auth/login", json={"email": email, "password": password}, timeout=30)
    if r.status_code != 200:
        r = requests.post(f"{host}/api/v1/auth/register", timeout=30,
                          json={"email": email, "password": password, "full_name": "Load Tester"})
    r.raise_for_status()
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    p = requests.post(f"{host}/api/v1/projects", headers=headers, timeout=30, json={
        "title": "Load test project", "domain": "Computer Science",
        "topic": "Throughput of academic writing platforms under concurrent use.",
        "paper_type": "conference", "target_word_count": 5000, "citation_style": "ieee"})
    p.raise_for_status()
    project_id = p.json()["id"]
    sections = requests.get(f"{host}/api/v1/projects/{project_id}/sections", headers=headers, timeout=30).json()
    SHARED.update(headers=headers, project_id=project_id, section_ids=[s["id"] for s in sections])


class Researcher(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        self.headers = SHARED["headers"]
        self.project_id = SHARED["project_id"]
        self.section_id = SHARED["section_ids"][hash(self) % len(SHARED["section_ids"])]

    @task(5)
    def dashboard(self):
        self.client.get("/api/v1/dashboard", headers=self.headers)

    @task(5)
    def sections(self):
        self.client.get(f"/api/v1/projects/{self.project_id}/sections", headers=self.headers,
                        name="/projects/[id]/sections")

    @task(3)
    def autosave(self):
        html = "<p>" + "Retrieval-augmented generation grounds outputs in external evidence. " * 20 + "</p>"
        # no base_version: concurrent autosaves from shared sections must not produce 409s in a load test
        self.client.patch(f"/api/v1/sections/{self.section_id}", headers=self.headers, name="/sections/[id] PATCH",
                          json={"content_html": html, "change_source": "autosave"})

    @task(2)
    def analyze(self):
        self.client.post("/api/v1/quality/analyze", headers=self.headers, json={
            "text": "Dense retrievers outperform BM25 on open-domain QA. However, the gap narrows on entity "
                    "queries. Hybrid retrieval combines both. " * 10})

    @task(1)
    def references(self):
        self.client.get(f"/api/v1/projects/{self.project_id}/references", headers=self.headers,
                        name="/projects/[id]/references")
