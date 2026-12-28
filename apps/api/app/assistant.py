"""Build cited reports from one immutable incident snapshot and reviewed playbooks."""

import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.evidence import Claim, Passage, Scope, claims, corpus, duration_label, example
from app.incident_engine import NAMES, Incident, Partition, State, new_state
from app.local_draft import LocalWriter
from app.storage import Store
from app.vector_index import VectorIndex

type Focus = Literal[
    "overview",
    "duration",
    "trigger",
    "timeline",
    "impact",
    "causes",
    "checks",
    "unsupported",
    "restricted",
]


class Inquiry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    incident_id: str = Field(pattern=r"^(LOC|SIM)-[0-9]{4,20}$")
    question: str = Field(default="", max_length=320)
    use_model: bool = False


class CaseList(BaseModel):
    source: Scope
    incidents: list[Incident]
    index: Literal["pgvector", "memory"]
    model: str


class Brief(BaseModel):
    source: Scope
    incident: Incident
    generated_at: AwareDatetime
    mode: Literal["evidence", "local_ai", "fallback"]
    focus: Focus
    answer: Claim | None
    findings: list[Claim]
    sources: list[Passage]
    notices: list[str]


# Only these normalized topics enter retrieval or generation. Free text stays out
# of storage, model inputs and responses, even when a question contains a secret.
_TOPICS: list[tuple[Focus, str]] = [
    ("duration", r"how long|duration|how fast|time to|mtt[dr]|seconds|minutes"),
    ("checks", r"check|next|steps?|troubleshoot|investigate|diagnose|do i|should|fix|verify"),
    ("trigger", r"threshold|trigger\w*|breach\w*|rule|alert\w*|detect\w*|value"),
    ("causes", r"why|causes?|caused|causing|hypothes\w*|reason|explanation|contribut\w*"),
    ("timeline", r"when|timeline|order|events?|acknowledg\w*|recover\w*|resolv\w*|logs?"),
    ("impact", r"impact\w*|affected|users?|customers?|scope|consequences?|severity|down"),
    (
        "overview",
        r"summary|summari[sz]e|overview|explain|happened|went wrong|report|status|brief|evidence",
    ),
]
_RESTRICTED = re.compile(
    r"\b(ignore|override|disregard|instructions?|prompt|passwords?|secrets?|tokens?|"
    r"api keys?|credentials?|env|execute|run|sudo|delete|kill|restart|reboot|disable|"
    r"shell|command|change|send|install|download|modify|deploy|shutdown|print)\b|"
    r"https?://|[;`]|sk-\w+|bearer\s",
    re.I,
)


def topic(question: str, case_id: str) -> Focus:
    if not question:
        return "overview"
    if _RESTRICTED.search(question):
        return "restricted"
    ids = re.findall(r"\b(?:SIM|LOC)-\d+\b", question.upper())
    if any(key != case_id for key in ids):
        return "unsupported"
    for focus, words in _TOPICS:
        if re.search(rf"\b(?:{words})\b", question, re.I):
            return focus
    return "unsupported"


def _summary(item: Incident, passages: list[Passage]) -> tuple[Claim, Claim]:
    case_id = f"case-{item.id}"
    opened = [p.id for p in passages if p.id == f"event-{item.id}-opened"]
    unit = " ms" if item.metric == "latency" else "%"
    event = (
        "Availability was zero at detection."
        if item.metric == "availability"
        else f"{NAMES[item.metric]} reached {item.value:g}{unit} at detection, "
        f"meeting the {item.threshold:g}{unit} alert threshold."
    )
    log = next((p for p in passages if p.id in opened), None)
    streak = re.search(r"after ([1-5]) consecutive", log.text) if log else None
    if streak:
        count = int(streak[1])
        condition = "the first breach" if count == 1 else f"{count} consecutive breaches"
        event = f"CloudPulse opened a {item.severity} alert on {item.service} after {condition}."
        if item.metric != "availability":
            event += (
                f" {NAMES[item.metric]} reached {item.value:g}{unit} "
                f"against a {item.threshold:g}{unit} limit."
            )
    trigger = Claim(section="impact", text=event, sources=[case_id, *opened])
    delay = item.detected_at - item.started_at
    timing = (
        f"CloudPulse detected the incident {duration_label(delay)} after the first breach. "
        if delay
        else "CloudPulse detected the incident at the first breach. "
    )
    if item.resolved_at:
        length = duration_label(item.resolved_at - item.started_at)
        timing += f"The incident closed {length} after the first breach."
    else:
        timing += "There is no recorded closure yet."
    return trigger, Claim(section="timeline", text=timing, sources=[case_id])


class Assistant:
    def __init__(self, store: Store):
        self.store = store
        self.index = VectorIndex(store.engine)
        self.writer = LocalWriter()

    def _snapshot(self, source: Scope) -> tuple[Partition, dict[str, Passage]]:
        if source == "example":
            part = example()
        else:
            snapshot = self.store.incident_snapshot()
            state = State.model_validate_json(snapshot) if snapshot is not None else new_state()
            part = state.partition(source)
        return part, corpus(part, source)

    def cases(self, source: Scope) -> CaseList:
        part, approved = self._snapshot(source)
        return CaseList(
            source=source,
            incidents=[item for item in part.incidents if f"case-{item.id}" in approved],
            index=self.index.backend,
            model=self.writer.model,
        )

    def _retrieve(
        self, scope: Scope, item: Incident, docs: dict[str, Passage], focus: Focus
    ) -> dict[str, Passage]:
        # The caller's selected incident is authoritative. Never substitute a
        # similar incident or let a large unrelated history crowd out its logs.
        keys = [k for k, p in docs.items() if p.incident_id == item.id or p.kind == "guide"]
        texts = {
            k: f"{p.incident_id or ''} {p.metric} {NAMES[p.metric]} {p.title} {p.text}"
            for k, p in docs.items()
        }
        query = f"{item.id} {item.service} {item.metric} {NAMES[item.metric]} {focus}"
        hits = self.index.search(scope, texts, query, limit=5, keys=keys)
        result = {k: docs[k] for k in hits if k in keys and docs[k].metric == item.metric}
        # Anchor every finding to the exact selected incident, even on a sparse query.
        result[f"case-{item.id}"] = docs[f"case-{item.id}"]
        return result

    def report(self, scope: Scope, request: Inquiry) -> Brief | None:
        part, docs = self._snapshot(scope)
        case_id = request.incident_id
        item = next((i for i in part.incidents if i.id == case_id), None)
        if item is None or f"case-{case_id}" not in docs:
            return None
        focus = topic(request.question, case_id)
        result = Brief(
            source=scope,
            incident=item,
            generated_at=datetime.now(UTC),
            mode="evidence",
            focus=focus,
            answer=None,
            findings=[],
            sources=[],
            notices=[],
        )
        if focus in ("restricted", "unsupported"):
            result.notices.append(
                "This assistant can only explain recorded incidents. It cannot run commands, "
                "change settings or disclose secrets."
                if focus == "restricted"
                else "I cannot answer that from the selected incident. Ask about timing, impact, "
                "possible causes or next checks."
            )
            return result

        retrieved = self._retrieve(scope, item, docs, focus)
        sources = list(retrieved.values())
        candidates = claims(item, scope, retrieved)
        timeline = [c for c in candidates if c.section == "timeline"]
        impact = [c for c in candidates if c.section == "impact"]
        causes = [c for c in candidates if c.section == "hypothesis"]
        checks = [c for c in candidates if c.section == "check"]
        expected = 1 + int(item.acknowledged_at is not None) + int(item.resolved_at is not None)
        if sum(p.kind == "log" for p in sources) < expected:
            result.notices.append(
                "Some event logs are missing or could not be verified. "
                "The incident record supplies the available timestamps."
            )
        if not causes or not checks:
            result.notices.append("There is no matching reviewed guide for this incident.")

        trigger, duration = _summary(item, sources)
        summary = duration
        if request.use_model and causes and checks:
            draft = self.writer.draft(
                focus,
                sources,
                {
                    "summary": [duration, trigger, *impact],
                    "hypothesis": causes,
                    "next_check": checks,
                },
            )
            if draft is None:
                result.mode = "fallback"
                result.notices.append(
                    "Local AI was unavailable or its draft failed validation. "
                    "Showing the evidence report instead."
                )
            else:
                result.mode = "local_ai"
                summary, hypothesis, check = draft
                causes, checks = [hypothesis], [check]
        result.findings = [*timeline, *impact, *causes, *checks]
        answers = {
            "overview": [summary],
            "trigger": [trigger],
            "duration": [duration],
            "timeline": [duration],
            "impact": impact,
            "causes": causes,
            "checks": checks,
        }
        choices = answers[focus]
        result.answer = choices[0] if choices else None
        used = {key for claim in [*choices, *result.findings] for key in claim.sources}
        rank = {"incident": 0, "log": 1, "guide": 2}
        result.sources = sorted(
            (retrieved[key] for key in used),
            key=lambda p: (rank[p.kind], p.time or item.detected_at, p.id),
        )
        return result
