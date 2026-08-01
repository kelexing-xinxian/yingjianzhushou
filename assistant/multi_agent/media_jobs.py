from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config
from .providers import OpenMAICAdapter
from .providers import get_json


class MediaJobManager:
    def __init__(self) -> None:
        self.root = Path(getattr(config, "MEDIA_JOBS_DIR", config.ROOT / "data" / "media" / "jobs"))
        self.root.mkdir(parents=True, exist_ok=True)
        self._pool = ThreadPoolExecutor(max_workers=max(1, int(getattr(config, "MEDIA_WORKERS", 1))))
        self._lock = threading.Lock()
        self._adapter = OpenMAICAdapter()

    def _path(self, job_id: str) -> Path:
        return self.root / job_id / "job.json"

    def _write(self, data: dict[str, Any]) -> None:
        path = self._path(str(data["job_id"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def get(self, job_id: str) -> dict[str, Any] | None:
        path = self._path(job_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if data.get("status") in {"completed", "ready"} and not data.get("output_url"):
            output_path = path.parent / "result.mp4"
            if output_path.is_file():
                rel = output_path.relative_to(config.ROOT / "data").as_posix()
                data["output_url"] = f"/api/media/files/{rel}"
                self._write(data)
        if data.get("status") == "remote" and data.get("status_url"):
            try:
                remote = get_json(str(data["status_url"]), getattr(config, "OPENMAIC_API_KEY", ""))
                status = str(remote.get("status") or "remote").lower()
                data.update(
                    {
                        "status": status,
                        "progress": int(remote.get("progress") or data.get("progress") or 20),
                        "message": str(remote.get("message") or data.get("message") or ""),
                        "output_url": str(remote.get("output_url") or remote.get("url") or data.get("output_url") or ""),
                    }
                )
                if status in ("completed", "ready", "failed"):
                    self._write(data)
            except Exception:
                pass
        return data

    def submit_video(self, spec: dict[str, Any]) -> dict[str, Any]:
        job_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        data = {
            "job_id": job_id,
            "type": "video",
            "status": "queued",
            "progress": 0,
            "message": "OpenMAIC 视频任务已排队",
            "created_at": now,
            "updated_at": now,
            "output_url": "",
        }
        self._write(data)
        self._pool.submit(self._run_video, job_id, spec)
        return data

    def _update(self, job_id: str, **patch: Any) -> dict[str, Any]:
        with self._lock:
            data = self.get(job_id) or {"job_id": job_id, "type": "video"}
            data.update(patch)
            data["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._write(data)
            return data

    def _run_video(self, job_id: str, spec: dict[str, Any]) -> None:
        job_dir = self._path(job_id).parent
        spec_path = job_dir / "openmaic_spec.json"
        output_path = job_dir / "result.mp4"
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        self._update(job_id, status="running", progress=10, message="OpenMAIC 正在生成演示视频")
        try:
            result = self._adapter.render(spec_path, output_path)
            if result.get("remote"):
                self._update(
                    job_id,
                    status="remote",
                    progress=20,
                    message="OpenMAIC 远程任务已提交",
                    remote_job_id=result.get("remote_job_id"),
                    status_url=result.get("status_url"),
                    output_url=result.get("output_url") or "",
                )
            elif result.get("ok") and output_path.is_file():
                rel = output_path.relative_to(config.ROOT / "data").as_posix()
                self._update(
                    job_id,
                    status="completed",
                    progress=100,
                    message="演示视频生成完成",
                    output_url=f"/api/media/files/{rel}",
                )
            else:
                self._update(job_id, status="failed", progress=100, message=str(result.get("reason") or "OpenMAIC 未生成视频"))
        except Exception as exc:  # noqa: BLE001
            self._update(job_id, status="failed", progress=100, message=f"OpenMAIC 执行失败：{exc}")


media_jobs = MediaJobManager()
