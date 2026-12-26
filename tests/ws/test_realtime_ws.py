from __future__ import annotations

import base64

import cv2
import numpy as np
import pytest
import soundfile as sf
from starlette.websockets import WebSocketDisconnect

from conftest import FIXTURE_AUDIO_LONG, FIXTURE_IMAGE, register_user
from ml.shared.inference.common import classify_provisional

WS_VIDEO = "/api/v1/realtime/video"
WS_AUDIO = "/api/v1/realtime/audio"


def _jpeg_base64() -> str:
    frame = cv2.imread(str(FIXTURE_IMAGE))
    assert frame is not None
    frame = cv2.resize(frame, (320, 320))
    ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    assert ok
    return base64.b64encode(buffer.tobytes()).decode("ascii")


def _pcm_base64(seconds: float = 2.0) -> str:
    samples, sample_rate = sf.read(str(FIXTURE_AUDIO_LONG), dtype="float32")
    assert sample_rate == 16000
    chunk = samples[: int(sample_rate * seconds)]
    pcm = (np.clip(chunk, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    return base64.b64encode(pcm).decode("ascii")


def _expect_error_close(websocket, expected_code: int, error_code: str) -> None:
    message = websocket.receive_json()
    assert message["type"] == "error"
    assert message["code"] == error_code
    with pytest.raises(WebSocketDisconnect) as exc_info:
        websocket.receive_json()
    assert exc_info.value.code == expected_code


def test_provisional_margin_widens_the_neutral_band():
    assert classify_provisional(0.60, 0.40, 0.596, 0.05) == "INCONCLUSIVE"
    assert classify_provisional(0.66, 0.40, 0.596, 0.05) == "SUSPICIOUS"
    assert classify_provisional(0.35, 0.40, 0.596, 0.05) == "GENUINE"
    assert classify_provisional(0.67, 0.668, 0.668, 0.05) == "INCONCLUSIVE"
    assert classify_provisional(0.72, 0.668, 0.668, 0.05) == "SUSPICIOUS"
    assert classify_provisional(0.60, 0.668, 0.668, 0.05) == "GENUINE"
    assert classify_provisional(None, 0.668, 0.668, 0.05) == "INCONCLUSIVE"


def test_websocket_requires_consent_token_and_writable_role(client):
    analyst = register_user(client, prefix="wsanalyst")
    viewer = register_user(client, role="VIEWER", prefix="wsviewer")

    with client.websocket_connect(WS_VIDEO) as websocket:
        websocket.send_json({"type": "start", "token": analyst["token"], "consent": False, "mode": "video"})
        _expect_error_close(websocket, 4403, "CONSENT_REQUIRED")

    with client.websocket_connect(WS_VIDEO) as websocket:
        websocket.send_json({"type": "start", "token": analyst["token"], "mode": "video"})
        _expect_error_close(websocket, 4403, "CONSENT_REQUIRED")

    with client.websocket_connect(WS_AUDIO) as websocket:
        websocket.send_json({"type": "start", "token": "invalid-token", "consent": True, "mode": "audio"})
        _expect_error_close(websocket, 4401, "AUTH_FAILED")

    with client.websocket_connect(WS_AUDIO) as websocket:
        websocket.send_json({"type": "start", "consent": True, "mode": "audio"})
        _expect_error_close(websocket, 4401, "AUTH_REQUIRED")

    with client.websocket_connect(WS_AUDIO) as websocket:
        websocket.send_json({"type": "start", "token": viewer["token"], "consent": True, "mode": "audio"})
        _expect_error_close(websocket, 4403, "FORBIDDEN_ROLE")

    with client.websocket_connect(WS_VIDEO) as websocket:
        websocket.send_json({"type": "start", "token": analyst["token"], "consent": True, "mode": "audio"})
        _expect_error_close(websocket, 4400, "MODE_MISMATCH")

    with client.websocket_connect(WS_VIDEO) as websocket:
        websocket.send_json({"type": "audio_frame"})
        _expect_error_close(websocket, 4400, "BAD_HANDSHAKE")


def test_video_websocket_provisional_results_and_graceful_stop(client):
    analyst = register_user(client, prefix="wsvideo")
    image = _jpeg_base64()

    with client.websocket_connect(WS_VIDEO) as websocket:
        websocket.send_json({"type": "start", "token": analyst["token"], "consent": True, "mode": "video"})
        ready = websocket.receive_json()
        assert ready["type"] == "ready"
        assert ready["provisional"] is True
        assert ready["mode"] == "video"
        assert ready["min_face_frames_for_stream_result"] >= 1
        assert ready["provisional_margin"] > 0
        assert ready["storage"].lower().startswith("live video frames are not recorded")
        assert ready["model"]["architecture"] == "xception"

        results = []
        for index in range(5):
            websocket.send_json({"type": "video_frame", "timestamp_ms": index * 500, "image_base64": image})
            result = websocket.receive_json()
            assert result["type"] == "video_result"
            assert result["provisional"] is True
            assert result["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
            assert 0.0 <= result["score"] <= 1.0
            assert result["timestamp_ms"] == index * 500
            assert "input" not in result and "image_base64" not in result
            results.append(result)

        # After fewer than the minimum face frames the stream label stays INCONCLUSIVE.
        min_frames = int(ready["min_face_frames_for_stream_result"])
        if min_frames > 1:
            assert results[0]["stream"]["sufficient_evidence"] is False
            assert results[0]["stream"]["classification"] == "INCONCLUSIVE"
        # The fifth frame meets the default 5-frame requirement.
        last = results[-1]["stream"]
        assert last["sufficient_evidence"] is True
        assert last["face_frames_in_window"] >= 5
        assert last["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
        assert last["provisional"] is True
        # Stream classification matches the median rule with the reported
        # thresholds and the live grey zone.
        margin = float(results[-1]["provisional_margin"])
        if last["median_score"] is not None:
            if last["median_score"] >= results[-1]["threshold_high"] + margin:
                assert last["classification"] == "SUSPICIOUS"
            elif last["median_score"] <= results[-1]["threshold_low"] - margin:
                assert last["classification"] == "GENUINE"
            else:
                assert last["classification"] == "INCONCLUSIVE"
        assert "latency_ms" in results[-1]

        websocket.send_json({"type": "stop"})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            while True:
                message = websocket.receive_json()
                assert message.get("type") != "video_result"
        assert exc_info.value.code == 1000


def test_audio_websocket_processes_a_window_provisional(client):
    analyst = register_user(client, prefix="wsaudio")
    audio_b64 = _pcm_base64(2.0)

    with client.websocket_connect(WS_AUDIO) as websocket:
        websocket.send_json({"type": "start", "token": analyst["token"], "consent": True, "mode": "audio"})
        ready = websocket.receive_json()
        assert ready["type"] == "ready"
        assert ready["provisional"] is True
        assert ready["mode"] == "audio"
        assert ready["provisional_margin"] > 0
        assert "not recorded" in ready["storage"].lower()
        assert ready["model"]["architecture"] == "aasist"

        websocket.send_json({"type": "audio", "timestamp_ms": 4000, "sample_rate": 16000, "pcm16_base64": audio_b64})
        result = websocket.receive_json()
        assert result["type"] == "audio_result"
        assert result["provisional"] is True
        assert result["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
        assert result["alert_state"] in ("PROVISIONAL_SUSPICIOUS", "PROVISIONAL_GENUINE", "INCONCLUSIVE")
        assert result["timestamp_ms"] == 4000
        assert abs(result["window_seconds"] - 2.0) < 0.01
        assert result["window_start_ms"] == 2000
        assert result["provisional_margin"] > 0
        assert result["classification"] == classify_provisional(
            result["score"], result["threshold_low"], result["threshold_high"], result["provisional_margin"]
        )
        assert 0.0 <= result["score"] <= 1.0
        assert result["model_status"] == "PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION"
        assert "pcm16_base64" not in result
        assert "provisional" in result["note"].lower() or "not stored" in result["note"].lower()

        websocket.send_json({"type": "stop"})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            while True:
                websocket.receive_json()
        assert exc_info.value.code == 1000
