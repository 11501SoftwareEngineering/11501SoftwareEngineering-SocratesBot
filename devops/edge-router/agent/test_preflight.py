import unittest

from preflight import RETRY_SECONDS, Preflight


class FakeHost:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.image = "image-1"
        self.backup = {"stamp": "1", "sha": "x"}
        self.backup_is = "a"
        self.failing = ""

    def _act(self, name: str) -> None:
        self.calls.append(name)
        if self.failing == name:
            raise RuntimeError(f"{name} failed")

    def fingerprint(self) -> str:
        return self.image

    def revisions(self) -> list[str]:
        self._act("revisions")
        return ["b", "a"]

    def received(self):
        return self.backup

    def backup_revision(self) -> str:
        return self.backup_is

    def rehearse_upgrade(self, live: bool) -> None:
        self._act("upgrade live" if live else "upgrade")

    def rehearse_downgrade(self, revision: str) -> None:
        self._act("downgrade")


class PreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.host = FakeHost()
        self.now = 0.0
        self.preflight = Preflight(self.host, clock=lambda: self.now)

    def check(self, other: str = "b", active: bool = False) -> dict:
        self.preflight.update(other, active)
        self.preflight.thread.join()
        return self.preflight.report()

    def test_checks_an_image_once_and_again_when_it_changes(self) -> None:
        self.check()
        self.assertEqual(self.check()["revision"], "b")
        self.assertEqual(self.host.calls, ["revisions"])
        self.host.image = "image-2"
        self.check()
        self.assertEqual(self.host.calls, ["revisions", "revisions"])

    def test_reports_settings_that_do_not_load_and_retries_later(self) -> None:
        self.host.failing = "revisions"
        self.assertEqual(self.check()["problem"], "revisions failed")
        self.host.failing = ""
        self.assertEqual(self.check()["problem"], "revisions failed")
        self.now = RETRY_SECONDS
        self.assertEqual(self.check()["problem"], "")

    def test_a_changed_env_file_is_checked_at_once(self) -> None:
        self.host.failing = "revisions"
        self.check()
        self.host.failing, self.host.image = "", "image-1 new env"
        self.assertEqual(self.check()["problem"], "")

    def test_notices_a_backup_from_newer_code(self) -> None:
        self.assertFalse(self.check()["backupTooNew"])
        self.host.backup, self.host.backup_is = {"stamp": "2", "sha": "y"}, "c"
        self.assertTrue(self.check("c")["backupTooNew"])
        self.assertIsNone(self.check("c")["rehearsal"])

    def test_newer_code_rehearses_both_ways_once(self) -> None:
        passed = {"to": "a", "live": False, "upgrade": "", "downgrade": ""}
        self.assertEqual(self.check("a")["rehearsal"], passed)
        self.check("a")
        self.assertEqual(self.host.calls, ["revisions", "upgrade", "downgrade"])
        self.assertIsNone(self.check("b")["rehearsal"])

    def test_rehearses_again_on_live_data_after_taking_over(self) -> None:
        self.assertEqual(self.check("a")["rehearsal"]["downgrade"], "")
        self.host.failing = "downgrade"
        after = self.check("a", active=True)["rehearsal"]
        self.assertEqual((after["live"], after["downgrade"]), (True, "downgrade failed"))
        self.assertIn("upgrade live", self.host.calls)

    def test_keeps_rehearsing_while_the_running_vm_gets_new_rows(self) -> None:
        self.assertEqual(self.check("a", active=True)["rehearsal"]["downgrade"], "")
        self.host.failing = "downgrade"
        self.assertEqual(self.check("a", active=True)["rehearsal"]["downgrade"], "")
        self.now = RETRY_SECONDS
        self.assertEqual(self.check("a", active=True)["rehearsal"]["downgrade"], "downgrade failed")

    def test_a_failed_rehearsal_is_reported_and_retried_later(self) -> None:
        self.host.failing = "downgrade"
        self.assertEqual(self.check("a")["rehearsal"]["downgrade"], "downgrade failed")
        self.host.failing = ""
        self.assertEqual(self.check("a")["rehearsal"]["downgrade"], "downgrade failed")
        self.now = RETRY_SECONDS
        self.assertEqual(self.check("a")["rehearsal"]["downgrade"], "")

    def test_older_waits_for_the_check_unless_the_settings_are_broken(self) -> None:
        self.assertRaises(RuntimeError, self.preflight.older, "a")
        self.host.failing = "revisions"
        self.check()
        self.assertIsNone(self.preflight.older("a"))

    def test_waits_for_a_first_backup(self) -> None:
        self.host.backup = None
        self.assertIsNone(self.check("a")["rehearsal"])
        self.assertNotIn("upgrade", self.host.calls)


if __name__ == "__main__":
    unittest.main()
