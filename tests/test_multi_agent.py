from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from assistant.multi_agent.agents import EvidenceAgent, PerceptionAgent, VisualAgent
from assistant.multi_agent.contracts import Artifact, Attachment, EvidenceItem, OutputMode, RequestContext
from assistant.multi_agent.providers import OpenMAICAdapter, TTSProvider
from assistant.multi_agent.security import resolve_chat_attachments


class MultiAgentContractTests(unittest.TestCase):
    def test_attachment_does_not_trust_missing_fields(self) -> None:
        attachment = Attachment.from_dict({"id": "abc", "path": "x.png", "mime": "image/png"})
        self.assertEqual(attachment.attachment_id, "abc")
        self.assertEqual(attachment.mime_type, "image/png")

    def test_video_implies_image_and_audio(self) -> None:
        ctx = RequestContext(
            request_id="r1",
            user_id="u1",
            session_id=None,
            query="生成一个演示视频",
            output_modes={OutputMode.TEXT, OutputMode.VIDEO},
        )
        result = PerceptionAgent().perceive(ctx)
        self.assertIn(OutputMode.IMAGE, result.output_modes)
        self.assertIn(OutputMode.AUDIO, result.output_modes)

    def test_forged_client_path_is_rejected(self) -> None:
        resolved = resolve_chat_attachments(
            [{"attachment_id": "a" * 32, "path": str(config.ROOT / ".env"), "mime_type": "image/png"}]
        )
        self.assertEqual(resolved, [])


class ProviderFallbackTests(unittest.TestCase):
    def test_tts_without_provider_is_explicit(self) -> None:
        with patch.object(config, "TTS_API_ENDPOINT", ""), patch.object(config, "TTS_API_KEY", ""):
            with tempfile.TemporaryDirectory() as tmp:
                result = TTSProvider().synthesize("测试", Path(tmp))
        self.assertFalse(result["ok"])
        self.assertIn("未配置", result["reason"])

    def test_openmaic_without_provider_is_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "spec.json"
            spec.write_text("{}", encoding="utf-8")
            with patch.object(config, "OPENMAIC_API_BASE", ""), patch.object(config, "OPENMAIC_COMMAND", ""):
                result = OpenMAICAdapter().render(spec, Path(tmp) / "out.mp4")
        self.assertFalse(result["ok"])
        self.assertIn("OPENMAIC", result["reason"])


class VisualAgentTests(unittest.TestCase):
    def test_chart_uses_only_comparable_evidence_values(self) -> None:
        ctx = RequestContext(
            request_id="chart-test",
            user_id="u1",
            session_id=None,
            query="生成续航图表",
            output_modes={OutputMode.TEXT, OutputMode.CHART},
            answer="已根据证据整理。",
            evidence=[
                EvidenceItem("e1", "text", "kb", "manual", "标准续航 8 小时"),
                EvidenceItem("e2", "text", "kb", "manual", "省电模式续航 12 小时"),
            ],
        )
        config.ensure_dirs()
        with tempfile.TemporaryDirectory(dir=config.ASSETS_DIR) as tmp:
            artifact = VisualAgent()._create_chart(ctx, Path(tmp))
            self.assertIsNotNone(artifact)
            self.assertEqual(artifact.type, "chart")
            self.assertEqual(artifact.metadata.get("unit"), "小时")


class EvidenceReviewTests(unittest.TestCase):
    def test_queued_artifact_is_pending_not_ready(self) -> None:
        ctx = RequestContext(
            request_id="review-test",
            user_id="u1",
            session_id=None,
            query="生成演示视频",
            artifacts=[
                Artifact(
                    artifact_id="video-1",
                    type="video",
                    status="queued",
                    title="OpenMAIC 演示视频",
                )
            ],
        )

        review = EvidenceAgent().final_review(ctx)

        self.assertEqual(review["ready_artifact_count"], 0)
        self.assertEqual(review["pending_artifact_count"], 1)


if __name__ == "__main__":
    unittest.main()
