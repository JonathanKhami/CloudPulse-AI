"""Reviewed troubleshooting guidance. Each entry is advice, never an observed cause."""

from dataclasses import dataclass

from app.incident_engine import Metric


@dataclass(frozen=True)
class Runbook:
    hypotheses: tuple[str, str]
    checks: tuple[str, str]


RUNBOOKS: dict[Metric, Runbook] = {
    "availability": Runbook(
        hypotheses=(
            "A stalled worker could leave a health check unanswered.",
            "A network interruption could make a healthy service appear unavailable.",
        ),
        checks=(
            "Compare health check failures with service logs from the same interval.",
            "Check whether other services reported connection failures at the same time.",
        ),
    ),
    "cpu": Runbook(
        hypotheses=(
            "A scheduled job could be competing with other work for CPU time.",
            "A burst of requests could temporarily increase CPU demand.",
        ),
        checks=(
            "Review job schedules for work that overlapped the first CPU breach.",
            "Compare CPU usage with request volume and latency during the same interval.",
        ),
    ),
    "memory": Runbook(
        hypotheses=(
            "A growing queue of unfinished work could increase memory usage.",
            "A cache could keep data in memory after demand subsides.",
        ),
        checks=(
            "Compare memory usage before and after the first breach.",
            "Look for matching changes in queue depth or cache size if records are available.",
        ),
    ),
    "latency": Runbook(
        hypotheses=(
            "A slow dependency could delay API responses.",
            "A burst of requests could increase time spent waiting in a queue.",
        ),
        checks=(
            "Review existing request traces for time spent waiting on dependencies.",
            "Compare request volume and CPU usage with the API latency spike.",
        ),
    ),
    "error_rate": Runbook(
        hypotheses=(
            "A change in request format could increase client errors.",
            "A failed dependency could cause server errors.",
        ),
        checks=(
            "If request logs are available, compare counts of 4xx and 5xx responses.",
            "Look for dependency failures around the first increase in API errors.",
        ),
    ),
    "disk": Runbook(
        hypotheses=(
            "Accumulating logs or temporary files could be using more disk space.",
            "A large import could explain a sudden increase in disk usage.",
        ),
        checks=(
            "Review the disk usage trend for a sudden jump or sustained growth.",
            "Compare the timing with recent imports and existing storage reports.",
        ),
    ),
}
