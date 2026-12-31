"""Unit tests for the llama completion client and owned local daemon lifecycle."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import httpx2 as httpx

from podling.integrations.llama.client import check_llama_health, generate_completion
from podling.integrations.llama.daemon import open_llama_session

_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mock_client_factory(handler: Any):
    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return _REAL_ASYNC_CLIENT(
            base_url=kwargs["base_url"],
            timeout=kwargs.get("timeout"),
            trust_env=kwargs.get("trust_env", False),
            transport=httpx.MockTransport(handler),
        )

    return factory


class LlamaClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_and_completion_payload_and_error_cases(self) -> None:
        captured: list[dict[str, Any]] = []
        mode = "ok"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                if mode == "down":
                    raise httpx.ConnectError("refused")
                if mode == "503":
                    return httpx.Response(503)
                return httpx.Response(200, json={"status": "ok"})
            captured.append(json.loads(request.content))
            if mode == "500":
                return httpx.Response(500)
            if mode == "timeout":
                raise httpx.ReadTimeout("slow")
            if mode == "not_dict":
                return httpx.Response(200, json=["bad"])
            if mode == "no_message":
                return httpx.Response(200, json={"choices": [{}]})
            if mode == "length":
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"finish_reason": "length", "message": {"content": "half"}}
                        ]
                    },
                )
            if mode == "empty":
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"finish_reason": "stop", "message": {"content": "   "}}
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"finish_reason": "stop", "message": {"content": "  done  "}}
                    ]
                },
            )

        async with httpx.AsyncClient(
            base_url="http://llama.invalid", transport=httpx.MockTransport(respond)
        ) as client:
            await check_llama_health(client)
            mode = "down"
            with self.assertRaisesRegex(RuntimeError, "Caption service is unavailable"):
                await check_llama_health(client)
            mode = "503"
            with self.assertRaisesRegex(RuntimeError, "Caption service is unavailable"):
                await check_llama_health(client)

            mode = "ok"
            result = await generate_completion(
                client,
                model="vlm-1",
                prompt="Describe",
                context="\n\n{}",
                image_data_url="data:image/jpeg;base64,AA==",
                max_tokens=128,
                temperature=0.25,
            )
            self.assertEqual(result, "done")
            self.assertEqual(
                captured[0],
                {
                    "model": "vlm-1",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "Describe\n\n{}"},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": "data:image/jpeg;base64,AA=="},
                                },
                            ],
                        }
                    ],
                    "stream": False,
                    "max_tokens": 128,
                    "temperature": 0.25,
                },
            )

            for bad_mode, exc_type in (
                ("500", httpx.HTTPStatusError),
                ("timeout", httpx.ReadTimeout),
                ("not_dict", TypeError),
                ("no_message", TypeError),
                ("length", ValueError),
                ("empty", ValueError),
            ):
                mode = bad_mode
                with self.subTest(mode=bad_mode), self.assertRaises(exc_type):
                    await generate_completion(client, model="vlm-1", prompt="Describe")


class LlamaDaemonTests(unittest.IsolatedAsyncioTestCase):
    async def test_remote_mode_checks_health_without_spawning_process(self) -> None:
        health_code = 200

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/health")
            return httpx.Response(health_code)

        with (
            patch(
                "podling.integrations.llama.daemon.httpx.AsyncClient",
                side_effect=_mock_client_factory(handler),
            ),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn,
        ):
            async with open_llama_session(
                url="http://remote-llama:8094", registry=None
            ) as client:
                self.assertEqual(str(client.base_url), "http://remote-llama:8094")
            spawn.assert_not_awaited()

            health_code = 503
            with self.assertRaisesRegex(RuntimeError, "Caption service is unavailable"):
                async with open_llama_session(
                    url="http://remote-llama:8094", registry=None
                ):
                    pass
            spawn.assert_not_awaited()

    async def test_local_daemon_refuses_port_already_in_use(self) -> None:
        def busy_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "daemon.yaml"
            reg.write_text("listen: 127.0.0.1:8094\n", encoding="utf-8")
            with (
                patch(
                    "podling.integrations.llama.daemon.httpx.AsyncClient",
                    side_effect=_mock_client_factory(busy_handler),
                ),
                patch(
                    "asyncio.create_subprocess_exec", new_callable=AsyncMock
                ) as spawn,
                self.assertRaisesRegex(RuntimeError, "already in use"),
            ):
                async with open_llama_session(
                    url="http://127.0.0.1:8094",
                    registry=reg,
                    log_path=Path(tmp) / "job.log",
                ):
                    pass
            spawn.assert_not_awaited()

    async def test_local_daemon_early_exit_and_startup_timeout(self) -> None:
        def down_handler(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("starting")

        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "daemon.yaml"
            reg.write_text("listen: 127.0.0.1:8094\n", encoding="utf-8")
            log_path = Path(tmp) / "job.log"

            exited = Mock(returncode=1, terminate=Mock(), kill=Mock())
            exited.wait = AsyncMock(return_value=1)
            with (
                patch(
                    "podling.integrations.llama.daemon.httpx.AsyncClient",
                    side_effect=_mock_client_factory(down_handler),
                ),
                patch(
                    "asyncio.create_subprocess_exec",
                    new_callable=AsyncMock,
                    return_value=exited,
                ),
                self.assertRaisesRegex(RuntimeError, "exited during startup"),
            ):
                async with open_llama_session(
                    url="http://127.0.0.1:8094",
                    registry=reg,
                    log_path=log_path,
                ):
                    pass
            exited.terminate.assert_called_once()
            exited.wait.assert_awaited()

            hanging = Mock(returncode=None, terminate=Mock(), kill=Mock())
            hanging.wait = AsyncMock(return_value=-15)
            with (
                patch(
                    "podling.integrations.llama.daemon.httpx.AsyncClient",
                    side_effect=_mock_client_factory(down_handler),
                ),
                patch(
                    "asyncio.create_subprocess_exec",
                    new_callable=AsyncMock,
                    return_value=hanging,
                ),
                self.assertRaises(TimeoutError),
            ):
                async with open_llama_session(
                    url="http://127.0.0.1:8094",
                    registry=reg,
                    log_path=log_path,
                    startup_timeout=0.05,
                ):
                    pass
            hanging.terminate.assert_called_once()
            hanging.wait.assert_awaited()

    async def test_local_daemon_cancel_and_kill_escalation(self) -> None:
        calls = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise httpx.ConnectError("port free")
            return httpx.Response(200)

        wait_calls = 0

        async def stubborn_wait() -> int:
            nonlocal wait_calls
            wait_calls += 1
            if wait_calls == 1:
                await asyncio.sleep(1.0)
            return -9

        stubborn = Mock(returncode=None, terminate=Mock(), kill=Mock())
        stubborn.wait = AsyncMock(side_effect=stubborn_wait)

        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "daemon.yaml"
            reg.write_text("listen: 127.0.0.1:8094\n", encoding="utf-8")
            with (
                patch(
                    "podling.integrations.llama.daemon.httpx.AsyncClient",
                    side_effect=_mock_client_factory(handler),
                ),
                patch(
                    "asyncio.create_subprocess_exec",
                    new_callable=AsyncMock,
                    return_value=stubborn,
                ),
                self.assertRaises(asyncio.CancelledError),
            ):
                async with open_llama_session(
                    url="http://127.0.0.1:8094",
                    registry=reg,
                    log_path=Path(tmp) / "job.log",
                    shutdown_timeout=0.02,
                ):
                    raise asyncio.CancelledError()
        stubborn.terminate.assert_called_once()
        stubborn.kill.assert_called_once()
        self.assertEqual(stubborn.wait.await_count, 2)
