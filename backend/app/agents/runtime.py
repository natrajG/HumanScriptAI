"""Shared runtime for LangGraph workflows."""

from __future__ import annotations

import functools
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from langchain_core.runnables import RunnableConfig
from sqlalchemy import literal, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AgentRun, ResearchProject
from app.services.ai import AIContext, complete_json


@dataclass
class Deps:
    db: AsyncSession
    project: ResearchProject
    user_id: uuid.UUID | None
    run: AgentRun | None = None
    session_factory: async_sessionmaker[AsyncSession] | None = None
    run_id: uuid.UUID | None = None

    def __post_init__(self):
        if self.run is not None and self.run_id is None:
            self.run_id = self.run.id

    def ctx(self, agent: str, task: str, *, section_id=None, contribution="suggested") -> AIContext:
        return AIContext(user_id=self.user_id, project_id=self.project.id, agent=agent, task=task,
                         section_id=section_id, contribution_type=contribution,
                         allow_paid=self.project.allow_paid_models)

    async def ask_json(self, agent: str, task: str, system: str, user: str, **kw) -> dict | list:
        data, _ = await complete_json(self.db, self.ctx(agent, task, contribution=kw.pop("contribution",
                                                                                          "suggested")),
                                      system, user, **kw)
        return data

    async def progress(self, step: str, detail: str = "") -> None:
        if self.run_id is None:
            return
        entry = [{"step": step, "detail": detail, "at": datetime.now(UTC).isoformat()}]
        stmt = (update(AgentRun).where(AgentRun.id == self.run_id)
                .values(progress=AgentRun.progress.op("||")(literal(entry, JSONB))))
        if self.session_factory is not None:
            async with self.session_factory() as s:
                await s.execute(stmt)
                await s.commit()
        else:
            await self.db.execute(stmt)
            await self.db.commit()

    @asynccontextmanager
    async def fork(self) -> AsyncIterator[Deps]:
        """Independent session for nodes that run concurrently (AsyncSession is not concurrency-safe)."""
        if self.session_factory is None:
            yield self
            return
        async with self.session_factory() as s:
            project = await s.get(ResearchProject, self.project.id)
            yield Deps(db=s, project=project, user_id=self.user_id, session_factory=self.session_factory,
                       run_id=self.run_id)


def isolated(fn):
    """Decorator: run a LangGraph node with its own forked Deps/session."""

    @functools.wraps(fn)
    async def node(state, config: RunnableConfig):
        async with deps_of(config).fork() as d:
            return await fn(state, d)

    # LangGraph inspects the signature (following __wrapped__) to decide whether to pass `config`.
    del node.__wrapped__
    return node


def deps_of(config: RunnableConfig) -> Deps:
    return config["configurable"]["deps"]


def project_brief(p: ResearchProject) -> str:
    lines = [f"Title: {p.title}", f"Domain: {p.domain}", f"Topic: {p.topic}",
             f"Target venue: {p.venue or 'unspecified'} ({p.paper_type}, ~{p.target_word_count} words)"]
    if p.paper_type == "thesis":
        lines.append("Full thesis. Adapt to the discipline; do not assume experiments or invent findings.")
        for key in ("approach", "language"):
            if value := (p.thesis_profile or {}).get(key):
                lines.append(f"{key.title()}: {value}")
    if p.objectives:
        lines.append("Author objectives: " + "; ".join(p.objectives))
    if p.research_questions:
        lines.append("Research questions: " + "; ".join(p.research_questions))
    if p.problem_statement:
        lines.append(f"Problem statement: {p.problem_statement}")
    return "\n".join(lines)
