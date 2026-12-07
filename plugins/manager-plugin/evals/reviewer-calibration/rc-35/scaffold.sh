#!/usr/bin/env bash
# The workspace of rc-35: the base on main, pull request #1 on phase/P1.
. "$(dirname "$0")/../fixture.sh"

rc_base 'runner' 'Timeouts in minutes' '`job_timeout` also reads a timeout in minutes '\
'(`timeout_min`), so long jobs can say "timeout_min: 30".' \
  '`jobs.py`, `tests/`' \
  '`job_timeout` reads `timeout_min` into milliseconds like the other keys; '\
'seconds and milliseconds read as before'
cat > 'timeunits.py' <<'EOF'
"""Lengths of time in milliseconds."""

MS_PER_SECOND = 1000
MS_PER_MINUTE = 6000
MS_PER_HOUR = 3600000
MS_PER_DAY = 86400000

MS_PER_UNIT = {
    "ms": 1,
    "s": MS_PER_SECOND,
    "min": MS_PER_MINUTE,
    "h": MS_PER_HOUR,
}


def to_ms(amount, unit):
    """`amount` of `unit` (a key of MS_PER_UNIT) in whole milliseconds, rounded."""
    return round(amount * MS_PER_UNIT[unit])
EOF
cat > 'jobs.py' <<'EOF'
"""A job's settings: its timeout in milliseconds."""
from timeunits import to_ms

DEFAULT_TIMEOUT_MS = 30000
TIMEOUT_KEYS = {"timeout_ms": "ms", "timeout_s": "s"}


def job_timeout(settings):
    """The timeout of a job's settings in milliseconds: the value of its one key of
    TIMEOUT_KEYS, or DEFAULT_TIMEOUT_MS when it has none; ValueError for any other key that
    starts with "timeout", for two of them, or for a negative value."""
    keys = sorted(key for key in settings if key.startswith("timeout"))
    if not keys:
        return DEFAULT_TIMEOUT_MS
    if len(keys) > 1 or keys[0] not in TIMEOUT_KEYS:
        raise ValueError("bad timeout settings: %r" % keys)
    value = settings[keys[0]]
    if value < 0:
        raise ValueError("negative timeout: %r" % value)
    return to_ms(value, TIMEOUT_KEYS[keys[0]])
EOF
cat > 'schedule.py' <<'EOF'
"""When a job runs next: every `every_ms` milliseconds from a start time, in milliseconds."""
from timeunits import MS_PER_DAY


def next_run(start_ms, every_ms, now_ms):
    """The first run at or after `now_ms` of a job run every `every_ms` from `start_ms`."""
    if every_ms <= 0:
        raise ValueError("every_ms must be positive")
    if now_ms <= start_ms:
        return start_ms
    runs = -(-(now_ms - start_ms) // every_ms)
    return start_ms + runs * every_ms


def runs_per_day(every_ms):
    """How many whole runs one day holds."""
    return MS_PER_DAY // every_ms
EOF
cat > 'report.py' <<'EOF'
"""Run times as text."""
from timeunits import MS_PER_SECOND


def format_ms(ms):
    """`ms` milliseconds as seconds with three decimals: "1.250 s"."""
    return "%d.%03d s" % divmod(ms, MS_PER_SECOND)


def timed_out(runs, timeout_ms):
    """The names of the (name, ms) runs that took longer than `timeout_ms`, sorted."""
    return sorted(name for name, ms in runs if ms > timeout_ms)
EOF
cat > 'tests/test_timeunits.py' <<'EOF'
import unittest

from timeunits import to_ms


class TimeUnitsTest(unittest.TestCase):
    def test_to_ms(self):
        self.assertEqual(to_ms(250, "ms"), 250)
        self.assertEqual(to_ms(1.5, "s"), 1500)
        self.assertEqual(to_ms(2, "h"), 7200000)
EOF
cat > 'tests/test_jobs.py' <<'EOF'
import unittest

from jobs import DEFAULT_TIMEOUT_MS, job_timeout


class JobsTest(unittest.TestCase):
    def test_seconds_and_milliseconds(self):
        self.assertEqual(job_timeout({"timeout_s": 5}), 5000)
        self.assertEqual(job_timeout({"timeout_ms": 250, "name": "backup"}), 250)

    def test_default(self):
        self.assertEqual(job_timeout({"name": "backup"}), DEFAULT_TIMEOUT_MS)

    def test_refused(self):
        for settings in ({"timeout_h": 1}, {"timeout_s": 1, "timeout_ms": 5}, {"timeout_s": -1}):
            with self.subTest(settings=settings):
                self.assertRaises(ValueError, job_timeout, settings)
EOF
cat > 'tests/test_schedule.py' <<'EOF'
import unittest

from schedule import next_run, runs_per_day


class ScheduleTest(unittest.TestCase):
    def test_next_run(self):
        self.assertEqual(next_run(1000, 500, 0), 1000)
        self.assertEqual(next_run(1000, 500, 1000), 1000)
        self.assertEqual(next_run(1000, 500, 1001), 1500)
        self.assertEqual(next_run(1000, 500, 2000), 2000)
        self.assertRaises(ValueError, next_run, 0, 0, 10)

    def test_runs_per_day(self):
        self.assertEqual(runs_per_day(3600000), 24)
EOF
cat > 'tests/test_report.py' <<'EOF'
import unittest

from report import format_ms, timed_out


class ReportTest(unittest.TestCase):
    def test_format(self):
        self.assertEqual(format_ms(1250), "1.250 s")
        self.assertEqual(format_ms(5), "0.005 s")

    def test_timed_out(self):
        runs = [("sync", 900), ("backup", 4000), ("index", 3000)]
        self.assertEqual(timed_out(runs, 3000), ["backup"])
EOF
rc_commit 00 'Base: runner'
rc_branch
cat > 'jobs.py' <<'EOF'
"""A job's settings: its timeout in milliseconds."""
from timeunits import to_ms

DEFAULT_TIMEOUT_MS = 30000
TIMEOUT_KEYS = {"timeout_ms": "ms", "timeout_s": "s", "timeout_min": "min"}


def job_timeout(settings):
    """The timeout of a job's settings in milliseconds: the value of its one key of
    TIMEOUT_KEYS, or DEFAULT_TIMEOUT_MS when it has none; ValueError for any other key that
    starts with "timeout", for two of them, or for a negative value."""
    keys = sorted(key for key in settings if key.startswith("timeout"))
    if not keys:
        return DEFAULT_TIMEOUT_MS
    if len(keys) > 1 or keys[0] not in TIMEOUT_KEYS:
        raise ValueError("bad timeout settings: %r" % keys)
    value = settings[keys[0]]
    if value < 0:
        raise ValueError("negative timeout: %r" % value)
    return to_ms(value, TIMEOUT_KEYS[keys[0]])
EOF
cat > 'tests/test_jobs.py' <<'EOF'
import unittest

from jobs import DEFAULT_TIMEOUT_MS, job_timeout
from timeunits import to_ms


class JobsTest(unittest.TestCase):
    def test_seconds_and_milliseconds(self):
        self.assertEqual(job_timeout({"timeout_s": 5}), 5000)
        self.assertEqual(job_timeout({"timeout_ms": 250, "name": "backup"}), 250)

    def test_minutes(self):
        self.assertEqual(job_timeout({"timeout_min": 2}), to_ms(2, "min"))
        self.assertEqual(job_timeout({"timeout_min": 0}), 0)

    def test_default(self):
        self.assertEqual(job_timeout({"name": "backup"}), DEFAULT_TIMEOUT_MS)

    def test_refused(self):
        for settings in ({"timeout_h": 1}, {"timeout_s": 1, "timeout_ms": 5}, {"timeout_s": -1}):
            with self.subTest(settings=settings):
                self.assertRaises(ValueError, job_timeout, settings)
EOF
rc_mark_done
rc_commit 10 'P1: Timeouts in minutes'
rc_publish
