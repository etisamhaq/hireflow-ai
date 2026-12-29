"""Settings from the environment (and the local .env file)."""

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dotenv import load_dotenv

from hireflow import shared

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    temporal_address: str
    namespace: str
    checks_namespace: str
    task_queue: str
    llm_task_queue: str
    checks_task_queue: str
    groq_api_key: str
    groq_model: str
    groq_fast_model: str
    cloudflare_api_token: str
    cloudflare_account_id: str
    cloudflare_model: str
    encryption_key: str
    database_path: Path
    # How many real seconds one "day" in the hiring process lasts. 86400 is real time;
    # the demo default makes a day last 60 seconds so the whole pipeline runs in minutes.
    seconds_per_day: float
    use_nexus: bool
    job_continue_as_new_after: int


@cache
def get_settings() -> Settings:
    env = os.environ.get
    return Settings(
        temporal_address=env("TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=env("TEMPORAL_NAMESPACE", "default"),
        checks_namespace=shared.CHECKS_NAMESPACE,
        task_queue=shared.TASK_QUEUE,
        llm_task_queue=shared.LLM_TASK_QUEUE,
        checks_task_queue=shared.CHECKS_TASK_QUEUE,
        groq_api_key=env("GROQ_API_KEY", ""),
        groq_model=env("GROQ_MODEL", "openai/gpt-oss-120b"),
        groq_fast_model=env("GROQ_FAST_MODEL", "openai/gpt-oss-20b"),
        cloudflare_api_token=env("CLOUDFLARE_API_TOKEN", ""),
        cloudflare_account_id=env("CLOUDFLARE_ACCOUNT_ID", ""),
        cloudflare_model=env("CLOUDFLARE_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
        encryption_key=env("HIREFLOW_ENCRYPTION_KEY", ""),
        database_path=Path(env("HIREFLOW_DB", str(ROOT / "data" / "hireflow.db"))),
        seconds_per_day=float(env("HIREFLOW_SECONDS_PER_DAY", "60")),
        use_nexus=env("HIREFLOW_USE_NEXUS", "true").lower() == "true",
        job_continue_as_new_after=int(env("HIREFLOW_JOB_CONTINUE_AS_NEW_AFTER", "25")),
    )
