#!/usr/bin/env python3

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

from host import Host
from preflight import Preflight

INTERVAL_SECONDS = 15
FENCE_SECONDS = 45


class Agent:
    def __init__(self, host: Host, post, state_file: Path, clock=time.monotonic) -> None:
        self.host = host
        self.post = post
        self.state_file = state_file
        self.clock = clock
        self.preflight = Preflight(host, clock)
        self.last_contact = clock()
        self.error = ""
        self.lock = threading.Lock()
        self.starting = False
        self.job: threading.Thread | None = None
        self.state = {"drained": None, "taken": None, "stopped": False, "fence": False}
        if state_file.exists():
            self.state |= json.loads(state_file.read_text())

    def step(self) -> None:
        try:
            command = self.post(self._report())
        except Exception as error:
            print(f"回報失敗：{error}", flush=True)
            self._fence()
            return
        self.last_contact = self.clock()
        self._save(fence=command["fence"])
        self._start_job(lambda: self._apply(command))
        self.preflight.update(command.get("revision", ""), command.get("active", False))

    def _report(self) -> dict:
        return {
            "backend": self.starting or self.host.backend_running(),
            "fence": self.state["fence"],
            "received": self.host.received(),
            "drained": self.state["drained"],
            "taken": self.state["taken"],
            "diskPercent": self.host.disk_percent(),
            "error": self.error,
            **self.preflight.report(),
        }

    def _lost(self) -> bool:
        return self.state["fence"] and self.clock() - self.last_contact >= FENCE_SECONDS

    def _fence(self) -> None:
        if not self._lost():
            return
        try:
            if self.host.backend_running():
                print("太久連不上切換頁，停止 backend", flush=True)
                self._stop()
        except Exception as error:
            print(f"停止失敗：{error}", flush=True)

    def _start_job(self, action) -> None:
        if self.job and self.job.is_alive():
            return
        self.job = threading.Thread(target=self._guard, args=(action,), daemon=True)
        self.job.start()

    def _guard(self, action) -> None:
        try:
            action()
            self.error = ""
        except Exception as error:
            self.error = str(error)
            print(f"動作失敗：{error}", flush=True)
        finally:
            self._fence()
            self.starting = False

    def _apply(self, command: dict) -> None:
        action, switch_id = command["action"], command["id"]
        if action == "serve" and self.state["stopped"]:
            self._start()
        elif action == "standby" and self.host.backend_running():
            self._stop()
        elif action == "drain" and (self.state["drained"] or {}).get("id") != switch_id:
            self._save(stopped=True)
            target = self.preflight.older(command.get("revision", ""))
            self._save(drained={"id": switch_id, "sha": self.host.drain(target)})
        elif action == "take_over" and self.state["taken"] != switch_id:
            if self.host.backend_running():
                self._stop()
            self.starting = True
            self.host.take_over(command["sha"])
            self._start()
            self._save(taken=switch_id)

    def _start(self) -> None:
        self.starting = True
        if self._lost():
            raise RuntimeError("太久連不上切換頁，不啟動 backend")
        self.host.start()
        if not self._lost():
            self._save(stopped=False)

    def _stop(self) -> None:
        self._save(stopped=True)
        self.host.stop()

    def _save(self, **changes) -> None:
        with self.lock:
            self.state |= changes
            temporary = self.state_file.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.state))
            temporary.replace(self.state_file)


def http_post(url: str, token: str):
    def post(report: dict) -> dict:
        request = urllib.request.Request(
            f"{url}/agent/report",
            data=json.dumps(report).encode(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "squicrates-agent",
            },
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    return post


def main() -> None:
    state_dir = Path(os.environ.get("STATE_DIRECTORY", Path.home() / ".local/state"))
    state_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = Path(os.environ.get("BACKUP_DIR", Path.home() / "db-backups"))
    post = http_post(os.environ["SWITCH_URL"], os.environ["AGENT_TOKEN"])
    agent = Agent(Host(backup_dir), post, state_dir / "squicrates-agent.json")
    while True:
        started = time.monotonic()
        agent.step()
        time.sleep(max(1, INTERVAL_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
