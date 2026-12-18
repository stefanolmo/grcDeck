from datetime import UTC, datetime, time, timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.jobs import runner
from apps.jobs.models import Job, Schedule
from apps.jobs.registry import PermanentJobError, job

pytestmark = pytest.mark.django_db
CALLS = []


@job("test.ok")
def _ok(payload):
    CALLS.append(payload)


@job("test.boom")
def _boom(payload):
    raise RuntimeError("esploso")


@job("test.permanent")
def _perm(payload):
    raise PermanentJobError("config mancante")


@pytest.fixture(autouse=True)
def _clean():
    CALLS.clear()
    Job.objects.all().delete()
    Schedule.objects.all().delete()  # le pianificazioni di default non devono interferire


def test_job_runs_once_and_is_marked_done():
    runner.enqueue("test.ok", {"n": 1})
    assert runner.run_due() == 1 and CALLS == [{"n": 1}]
    j = Job.objects.get()
    assert j.status == "done" and j.attempts == 1 and j.finished_at
    assert runner.run_due() == 0 and len(CALLS) == 1  # non si riesegue


def test_future_jobs_wait_for_their_time():
    now = timezone.now()
    runner.enqueue("test.ok", run_at=now + timedelta(hours=1))
    assert runner.run_due(now) == 0
    assert runner.run_due(now + timedelta(hours=2)) == 1


def test_failure_retries_with_exponential_backoff_then_fails():
    now = timezone.now()
    j = runner.enqueue("test.boom", max_attempts=3, run_at=now)
    assert runner.run_due(now) == 1
    j.refresh_from_db()
    assert (
        j.status == "queued"
        and j.attempts == 1
        and j.run_at == now + timedelta(seconds=30)
        and "esploso" in j.last_error
    )
    assert runner.run_due(now + timedelta(seconds=29)) == 0  # backoff non scaduto
    assert runner.run_due(now + timedelta(seconds=31)) == 1
    j.refresh_from_db()
    assert j.run_at == now + timedelta(seconds=31) + timedelta(seconds=60)
    assert runner.run_due(now + timedelta(hours=1)) == 1
    j.refresh_from_db()
    assert j.status == "failed" and j.attempts == 3


def test_permanent_and_unknown_jobs_fail_immediately():
    a = runner.enqueue("test.permanent")
    b = runner.enqueue("test.nessuno")
    runner.run_due()
    a.refresh_from_db(), b.refresh_from_db()
    assert (
        a.status == b.status == "failed" and a.attempts == 1 and "config mancante" in a.last_error
    )


def test_running_job_is_not_claimed_twice_and_stale_ones_are_requeued():
    now = timezone.now()
    runner.enqueue("test.ok", run_at=now)
    first = runner._claim(now, "w1")
    assert first is not None and runner._claim(now, "w2") is None
    assert runner.requeue_stale(now + timedelta(minutes=5)) == 0
    assert runner.requeue_stale(now + timedelta(minutes=20)) == 1
    assert runner._claim(now + timedelta(minutes=20), "w2") is not None


def test_two_jobs_are_claimed_by_different_workers():
    now = timezone.now()
    runner.enqueue("test.ok", {"i": 1}, run_at=now)
    runner.enqueue("test.ok", {"i": 2}, run_at=now)
    a, b = runner._claim(now, "w1"), runner._claim(now, "w2")
    assert a.pk != b.pk and runner._claim(now, "w3") is None


def test_schedules_interval_daily_weekly_next_runs():
    now = datetime(2027, 3, 10, 7, 30, tzinfo=UTC)  # mercoledì, 08:30 a Roma (CET)
    s = Schedule(key="a", kind="x", every_seconds=3600)
    assert runner.compute_next(s, now) == now + timedelta(hours=1)
    d = Schedule(key="b", kind="x", at_time=time(9, 0))  # ogni giorno 09:00 locali = 08:00 UTC
    assert runner.compute_next(d, now) == datetime(2027, 3, 10, 8, 0, tzinfo=UTC)
    assert runner.compute_next(d, datetime(2027, 3, 10, 8, 0, tzinfo=UTC)) == datetime(
        2027, 3, 11, 8, 0, tzinfo=UTC
    )
    w = Schedule(key="c", kind="x", at_time=time(9, 0), weekday=0)  # lunedì 09:00
    assert runner.compute_next(w, now) == datetime(2027, 3, 15, 8, 0, tzinfo=UTC)


def test_due_schedule_enqueues_once_and_advances():
    now = timezone.now()
    Schedule.objects.all().delete()
    Schedule.objects.create(
        key="t",
        kind="test.ok",
        payload={"s": 1},
        every_seconds=600,
        next_run_at=now - timedelta(seconds=1),
    )
    assert runner.run_due(now) == 1 and CALLS == [{"s": 1}]
    assert runner.run_due(now) == 0  # già avanzata
    s = Schedule.objects.get(key="t")
    assert s.next_run_at == now + timedelta(seconds=600) and s.last_run_at == now
    runner.run_due(now + timedelta(seconds=601))
    assert len(CALLS) == 2


def test_default_schedules_are_created_and_not_overwritten():
    runner.ensure_default_schedules()
    assert Schedule.objects.filter(key="notifications.digest").exists()
    Schedule.objects.filter(key="notifications.digest").update(enabled=False, every_seconds=7200)
    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="notifications.digest")
    assert not s.enabled and s.every_seconds == 7200


def test_worker_command_once_and_heartbeat():
    runner.enqueue("test.ok", {"via": "cmd"})
    assert not runner.worker_alive()
    call_command("run_worker", "--once")
    assert CALLS == [{"via": "cmd"}] and runner.worker_alive()
    with pytest.raises(SystemExit) as e:
        call_command("worker_health")
    assert e.value.code == 0


def test_worker_health_fails_when_heartbeat_is_stale():
    from apps.jobs.models import Heartbeat

    Heartbeat.objects.create(name="worker", beat_at=timezone.now() - timedelta(minutes=10))
    with pytest.raises(SystemExit) as e:
        call_command("worker_health")
    assert e.value.code == 1
