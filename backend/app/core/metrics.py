from prometheus_client import Counter, Histogram

HTTP_LATENCY = Histogram(
    "hsai_http_request_seconds", "HTTP request latency", ["method", "route", "status"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
LLM_CALLS = Counter("hsai_llm_calls_total", "LLM calls", ["provider", "status", "agent"])
LLM_TOKENS = Counter("hsai_llm_tokens_total", "LLM tokens", ["provider", "kind"])
LLM_LATENCY = Histogram(
    "hsai_llm_latency_seconds", "LLM latency", ["provider"], buckets=(0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600)
)
TASKS = Counter("hsai_background_tasks_total", "Background tasks", ["task", "status"])
