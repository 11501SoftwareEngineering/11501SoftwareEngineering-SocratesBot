import threading
import time

RETRY_SECONDS = 300


class Preflight:
    """Checks that this VM can take over, and that the database can move both ways.

    Runs in its own thread so a slow check never delays a report or the fence.
    """

    def __init__(self, host, clock=time.monotonic) -> None:
        self.host = host
        self.clock = clock
        self.known: list[str] = []
        self.problem = ""
        self.backup: dict | None = None
        self.backup_too_new = False
        self.rehearsal: dict | None = None
        self.checked: tuple[str, float] | None = None
        self.rehearsed: tuple[str, str, bool, float] | None = None
        self.thread: threading.Thread | None = None

    def report(self) -> dict:
        return {
            "revision": self.known[0] if self.known else "",
            "problem": self.problem,
            "backupTooNew": self.backup_too_new,
            "rehearsal": self.rehearsal,
        }

    def older(self, revision: str) -> str | None:
        """The revision, if it is one this code can downgrade to."""
        if revision and not self.known and not self.problem:
            raise RuntimeError("還沒檢查完 migration 版本")
        return revision if revision in self.known[1:] else None

    def update(self, other_revision: str, active: bool) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._run, args=(other_revision, active), daemon=True)
        self.thread.start()

    def _run(self, other_revision: str, active: bool) -> None:
        try:
            self._check()
            if self.problem:
                return
            received = self.host.received()
            if received != self.backup:
                self.backup_too_new = bool(received) and (
                    self.host.backup_revision() not in self.known
                )
                self.backup = received
            if self.older(other_revision):
                self._rehearse(self.checked[0], other_revision, active)
            else:
                self.rehearsal = self.rehearsed = None
        except Exception as error:
            print(f"檢查失敗：{error}", flush=True)

    def _check(self) -> None:
        fingerprint = ""
        try:
            fingerprint = self.host.fingerprint()
            if self.checked and self.checked[0] == fingerprint:
                if not self.problem or self.clock() - self.checked[1] < RETRY_SECONDS:
                    return
            self.backup = None
            self.known = self.host.revisions()
            self.problem = "" if self.known else "映像檔裡沒有任何 migration"
        except Exception as error:
            self.problem = str(error)
            print(f"backend 設定檢查失敗：{error}", flush=True)
        self.checked = (fingerprint, self.clock())

    def _rehearse(self, fingerprint: str, target: str, active: bool) -> None:
        usable = self.backup and not self.backup_too_new
        if not usable and not active:
            return
        key = (fingerprint, target, active)
        if self.rehearsed and self.rehearsed[:3] == key:
            failed = self.rehearsal["upgrade"] or self.rehearsal["downgrade"]
            # New rows on the running VM can break a downgrade that used to pass.
            repeat = active or failed
            if not repeat or self.clock() - self.rehearsed[3] < RETRY_SECONDS:
                return
        else:
            self.rehearsal = None
        result = {"to": target, "live": active, "upgrade": "", "downgrade": ""}
        for name, action in (
            ("upgrade", lambda: self.host.rehearse_upgrade(active)),
            ("downgrade", lambda: self.host.rehearse_downgrade(target)),
        ):
            try:
                action()
            except Exception as error:
                result[name] = str(error)
                print(f"migration 試跑失敗（{name}）：{error}", flush=True)
                break
        self.rehearsal = result
        self.rehearsed = (*key, self.clock())
