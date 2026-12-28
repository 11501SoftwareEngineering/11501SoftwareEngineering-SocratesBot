import json
import tempfile
import threading
import unittest
from pathlib import Path

from agent import FENCE_SECONDS, Agent


class FakeHost:
    def __init__(self) -> None:
        self.running = True
        self.calls: list[str] = []
        self.failing = False

    def backend_running(self) -> bool:
        return self.running

    def received(self):
        return None

    def disk_percent(self) -> int:
        return 50

    def fingerprint(self) -> str:
        return "image"

    def revisions(self) -> list[str]:
        return ["b", "a"]

    def rehearse_upgrade(self) -> None:
        """Nothing to do."""

    def rehearse_downgrade(self, revision: str) -> None:
        """Nothing to do."""

    def _act(self, name: str, running: bool) -> None:
        self.calls.append(name)
        if self.failing:
            raise RuntimeError(f"{name} 失敗")
        self.running = running

    def stop(self) -> None:
        self._act("stop", False)

    def start(self) -> None:
        self._act("start", True)

    def drain(self, downgrade_to=None) -> str:
        self._act(f"drain {downgrade_to}" if downgrade_to else "drain", False)
        return "a" * 64

    def take_over(self, sha) -> None:
        self._act(f"take_over {sha}", False)


class AgentTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state_file = Path(folder.name) / "state.json"
        self.host = FakeHost()
        self.now = 0.0
        self.reports: list[dict] = []
        self.command: dict | None = None
        self.agent = self.new_agent()

    def new_agent(self) -> Agent:
        return Agent(self.host, self.post, self.state_file, clock=lambda: self.now)

    def post(self, report: dict) -> dict:
        self.reports.append(json.loads(json.dumps(report)))
        if self.command is None:
            raise OSError("offline")
        return self.command

    def step(self, action: str | None, switch_id="s1", sha=None, fence=False, revision="") -> None:
        self.command = action and {"action": action, "id": switch_id, "sha": sha, "fence": fence}
        if self.command:
            self.command["revision"] = revision
        self.agent.step()
        for thread in (self.agent.job, self.agent.preflight.thread):
            if thread:
                thread.join()

    def test_serve_leaves_a_backend_it_did_not_stop_alone(self) -> None:
        self.host.running = False
        self.step("serve")
        self.assertEqual(self.host.calls, [])

    def test_standby_stops_and_serve_starts_again(self) -> None:
        self.step("standby")
        self.step("standby")
        self.step("serve")
        self.step("serve")
        self.assertEqual(self.host.calls, ["stop", "start"])

    def test_each_switch_drains_and_takes_over_once(self) -> None:
        self.step("drain")
        self.step("drain")
        self.assertEqual(self.reports[-1]["drained"], {"id": "s1", "sha": "a" * 64})
        self.step("take_over", "s2", "b" * 64)
        self.step("take_over", "s2", "b" * 64)
        self.assertEqual(self.host.calls, ["drain", f"take_over {'b' * 64}", "start"])
        self.assertEqual(self.reports[-1]["taken"], "s2")

    def test_hands_over_a_downgraded_database_to_older_code_only(self) -> None:
        self.step("serve")
        self.step("drain", "s1", revision="a")
        self.step("drain", "s2", revision="b")
        self.step("drain", "s3", revision="newer")
        self.assertEqual(self.host.calls, ["drain a", "drain", "drain"])

    def test_can_take_over_with_its_own_database(self) -> None:
        self.step("take_over", "s2", "own")
        self.assertIn("take_over own", self.host.calls)

    def test_failure_is_reported_and_retried(self) -> None:
        self.host.failing = True
        self.step("drain")
        self.host.failing = False
        self.step("drain")
        self.assertEqual(self.reports[-1]["error"], "drain 失敗")
        self.assertIsNone(self.reports[-1]["drained"])
        self.assertEqual(self.host.calls, ["drain", "drain"])
        self.step("standby")
        self.assertEqual(self.reports[-1]["error"], "")

    def test_failed_start_is_retried(self) -> None:
        self.step("standby")
        self.host.failing = True
        self.step("serve")
        self.host.failing = False
        self.step("serve")
        self.assertTrue(self.host.running)

    def test_fences_only_when_told_to_and_after_the_limit(self) -> None:
        self.step("serve", fence=True)
        self.now = FENCE_SECONDS - 1
        self.step(None)
        self.assertEqual(self.host.calls, [])
        self.now = FENCE_SECONDS
        self.step(None)
        self.assertEqual(self.host.calls, ["stop"])
        self.step("serve", fence=False)
        self.now += 1000
        self.step(None)
        self.assertEqual(self.host.calls, ["stop", "start"])

    def during(self, name: str, action) -> None:
        original = getattr(self.host, name)

        def wrapped(*args):
            action()
            return original(*args)

        setattr(self.host, name, wrapped)

    def test_reports_running_while_importing(self) -> None:
        self.step("standby", fence=True)
        seen: list[bool] = []
        self.during("take_over", lambda: seen.append(self.agent._report()["backend"]))
        self.step("take_over", "s2", fence=True)
        self.assertEqual(seen, [True])
        self.step("serve", fence=False)
        self.assertTrue(self.reports[-1]["fence"])

    def test_does_not_start_after_losing_contact_while_importing(self) -> None:
        self.step("standby", fence=True)
        self.during("take_over", lambda: setattr(self, "now", FENCE_SECONDS))
        self.step("take_over", "s2", fence=True)
        self.assertFalse(self.host.running)
        self.assertNotIn("start", self.host.calls)
        self.assertIsNone(self.agent.state["taken"])

    def test_stops_when_contact_is_lost_while_starting(self) -> None:
        self.step("standby", fence=True)
        self.during("start", lambda: setattr(self, "now", self.now + FENCE_SECONDS))
        self.step("serve", fence=True)
        self.assertFalse(self.host.running)
        self.now += 1
        self.step("serve", fence=True)

    def test_fence_does_not_wait_for_a_running_job(self) -> None:
        self.step("serve", fence=True)
        release = threading.Event()
        self.agent.job = threading.Thread(target=release.wait)
        self.agent.job.start()
        self.now, self.command = FENCE_SECONDS, None
        self.agent.step()
        release.set()
        self.assertEqual(self.host.calls, ["stop"])

    def test_restart_keeps_the_fence_and_finished_work(self) -> None:
        self.step("take_over", "s2", fence=False)
        self.step("serve", fence=True)
        self.agent = self.new_agent()
        self.step("take_over", "s2")
        self.assertEqual(self.host.calls, ["stop", "take_over None", "start"])
        self.step("serve", fence=True)
        self.agent = self.new_agent()
        self.now += FENCE_SECONDS
        self.step(None)
        self.assertFalse(self.host.running)


if __name__ == "__main__":
    unittest.main()
