import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Host:

    def __init__(self, backup_dir: Path) -> None:
        self.backup_dir = backup_dir

    def backend_running(self) -> bool:
        check = 'source "$0" && if is_active_host; then echo yes; else echo no; fi'
        return self._run("bash", "-c", check, str(HERE / "../../backup/lib.sh")).strip() == "yes"

    def received(self) -> dict[str, str] | None:
        try:
            stamp, sha = (self.backup_dir / "latest").read_text().split()
        except (FileNotFoundError, ValueError):
            return None
        return {"stamp": stamp, "sha": sha}

    def disk_percent(self) -> int:
        usage = shutil.disk_usage("/")
        return round(usage.used / (usage.used + usage.free) * 100)

    def stop(self) -> None:
        self._run(str(HERE / "host.sh"), "stop")

    def start(self) -> None:
        self._run(str(HERE / "host.sh"), "start")

    def fingerprint(self) -> str:
        """Changes whenever the image or the settings of the backend change."""
        image = self._run("docker", "image", "inspect", "-f", "{{.Id}}", "socrates-backend:latest")
        env = (HERE / "../../../backend/.env").stat()
        return f"{image.strip()} {env.st_mtime_ns} {env.st_size}"

    def revisions(self) -> list[str]:
        """Load the settings in the image and list the migrations it has, newest first."""
        output = self._run(str(HERE / "host.sh"), "revisions")
        return re.findall(r"^revision=(\w+)$", output, re.MULTILINE)

    def backup_revision(self) -> str:
        return self._run(str(HERE / "copy.sh"), "backup-revision").strip()

    def rehearse_upgrade(self) -> None:
        source = "live" if self.backend_running() else "latest"
        self._run(str(HERE / "copy.sh"), "rehearse-upgrade", source)

    def rehearse_downgrade(self, revision: str) -> None:
        self._run(str(HERE / "copy.sh"), "rehearse-downgrade", revision)

    def drain(self, downgrade_to: str | None = None) -> str:
        output = self._run(str(HERE / "drain.sh"), *filter(None, [downgrade_to]))
        match = re.search(r"^sha256=([0-9a-f]{64})$", output, re.MULTILINE)
        if not match:
            raise RuntimeError("drain.sh 沒有回報備份的雜湊")
        return match.group(1)

    def take_over(self, sha: str | None) -> None:
        self._run(str(HERE / "take-over.sh"), sha or "latest")

    @staticmethod
    def _run(*command: str) -> str:
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[-400:]
            raise RuntimeError(f"{Path(command[0]).name} 失敗：{detail}")
        return result.stdout
