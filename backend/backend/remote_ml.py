import json
import logging
import os
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import time
from pathlib import Path

from django.conf import settings


logger = logging.getLogger(__name__)
_worker_lock = threading.Lock()


class RemoteMLWorker:
    """A serialized EC2/SSH session used for layout inference only."""

    def __init__(self):
        self.instance_id = settings.ML_INSTANCE_ID
        self.region = settings.ML_AWS_REGION
        self.remote_user = settings.ML_REMOTE_USER
        self.remote_dir = settings.ML_REMOTE_PROJECT_DIR
        self.key_dir = None
        self.key_file = None
        self.host = None
        self.started_instance = False

    def _run(self, command, *, capture_output=False, check=True):
        return subprocess.run(
            command,
            check=check,
            text=True,
            capture_output=capture_output,
            timeout=settings.ML_COMMAND_TIMEOUT_SECONDS,
        )

    def _aws(self, *args, capture_output=False):
        return self._run(
            [settings.ML_AWS_CLI, *args, "--region", self.region],
            capture_output=capture_output,
        )

    def _instance_value(self, query):
        result = self._aws(
            "ec2", "describe-instances", "--instance-ids", self.instance_id,
            "--query", query, "--output", "text", capture_output=True,
        )
        return result.stdout.strip()

    def _ssh_base(self):
        return [
            settings.ML_SSH_CLI,
            "-i", str(self.key_file),
            "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=10",
        ]

    def _connect(self):
        self.key_dir = tempfile.TemporaryDirectory(prefix="digitization_ml_key_")
        self.key_file = Path(self.key_dir.name) / "worker_key"
        self._run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key_file)])

        self.host = self._instance_value("Reservations[0].Instances[0].PrivateIpAddress")
        availability_zone = self._instance_value("Reservations[0].Instances[0].Placement.AvailabilityZone")
        for _ in range(settings.ML_SSH_CONNECT_ATTEMPTS):
            self._aws(
                "ec2-instance-connect", "send-ssh-public-key",
                "--instance-id", self.instance_id,
                "--availability-zone", availability_zone,
                "--instance-os-user", self.remote_user,
                "--ssh-public-key", f"file://{self.key_file}.pub",
            )
            probe = self._run(
                [*self._ssh_base(), f"{self.remote_user}@{self.host}", "true"],
                check=False,
            )
            if probe.returncode == 0:
                return
            time.sleep(settings.ML_POLL_INTERVAL_SECONDS)
        raise RuntimeError(f"Could not connect to ML worker {self.instance_id} at {self.host}")

    def _start(self):
        state = self._instance_value("Reservations[0].Instances[0].State.Name")
        if state == "stopped":
            self._aws("ec2", "start-instances", "--instance-ids", self.instance_id)
            self.started_instance = True
        elif state != "running":
            raise RuntimeError(f"ML worker is in unsupported state: {state}")

        deadline = time.monotonic() + settings.ML_START_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._instance_value("Reservations[0].Instances[0].State.Name") == "running":
                self._connect()
                return
            time.sleep(settings.ML_POLL_INTERVAL_SECONDS)
        raise TimeoutError(f"ML worker {self.instance_id} did not start in time")

    def _stop(self):
        if settings.ML_STOP_INSTANCE_AFTER_JOB and (self.started_instance or settings.ML_STOP_PREEXISTING_INSTANCE):
            self._aws("ec2", "stop-instances", "--instance-ids", self.instance_id)

    def _ssh(self, *remote_command, capture_output=False, check=True):
        return self._run(
            [*self._ssh_base(), f"{self.remote_user}@{self.host}", *remote_command],
            capture_output=capture_output,
            check=check,
        )

    def _scp(self, source, destination):
        self._run([
            settings.ML_SCP_CLI,
            "-i", str(self.key_file),
            "-o", "IdentitiesOnly=yes",
            str(source), f"{self.remote_user}@{self.host}:{destination}",
        ])

    def _provision_project_files(self):
        self._ssh("mkdir", "-p", f"{self.remote_dir}/lpmodel/models", f"{self.remote_dir}/jobs")
        self._scp(settings.BASE_DIR / "remote_layout_detect.py", f"{self.remote_dir}/remote_layout_detect.py")

        required_files = [
            (settings.BASE_DIR / "lpmodel/models/config_publaynet.yaml", f"{self.remote_dir}/lpmodel/models/config_publaynet.yaml"),
            (settings.BASE_DIR / "lpmodel/models/model_final.pth", f"{self.remote_dir}/lpmodel/models/model_final.pth"),
        ]
        for local_path, remote_path in required_files:
            exists = self._ssh("test", "-f", remote_path, capture_output=True, check=False).returncode == 0
            remote_size = self._ssh("stat", "-c", "%s", remote_path, capture_output=True).stdout.strip() if exists else ""
            if remote_size != str(local_path.stat().st_size):
                self._scp(local_path, remote_path)

    def __enter__(self):
        _worker_lock.acquire()
        try:
            self._start()
            self._provision_project_files()
            return self
        except Exception:
            self.close()
            raise

    def detect(self, image_path):
        job_id = os.urandom(12).hex()
        remote_image = f"{self.remote_dir}/jobs/{job_id}.png"
        try:
            self._scp(image_path, remote_image)
            result = self._ssh(
                f"{self.remote_dir}/conda/bin/python",
                f"{self.remote_dir}/remote_layout_detect.py",
                remote_image,
                "--config", f"{self.remote_dir}/lpmodel/models/config_publaynet.yaml",
                "--weights", f"{self.remote_dir}/lpmodel/models/model_final.pth",
                capture_output=True,
            )
            return json.loads(result.stdout)
        finally:
            self._ssh("rm", "-f", remote_image, capture_output=True, check=False)

    def close(self):
        try:
            self._stop()
        finally:
            if self.key_dir is not None:
                self.key_dir.cleanup()
                self.key_dir = None
            if _worker_lock.locked():
                _worker_lock.release()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


class RemoteLayoutModel:
    """LayoutParser-compatible facade with configurable local fallback."""

    def __init__(self, local_model_factory):
        self.local_model_factory = local_model_factory
        self.local_model = None
        self.worker = None
        try:
            self.worker = RemoteMLWorker()
            self.worker.__enter__()
        except Exception:
            self.worker = None
            if not settings.ML_REMOTE_FALLBACK_LOCAL:
                raise
            logger.exception("Remote ML worker unavailable; using local layout model")

    def _get_local_model(self):
        if self.local_model is None:
            self.local_model = self.local_model_factory()
        return self.local_model

    def detect(self, image_path, local_image):
        if self.worker is not None:
            try:
                return [SimpleNamespace(coordinates=item["coordinates"], type=item["type"]) for item in self.worker.detect(image_path)]
            except Exception:
                if not settings.ML_REMOTE_FALLBACK_LOCAL:
                    raise
                logger.exception("Remote layout inference failed; using local layout model")
                self.close()
        return self._get_local_model().detect(local_image)

    def close(self):
        if self.worker is not None:
            self.worker.close()
            self.worker = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            logger.exception("Failed to close remote ML worker")
