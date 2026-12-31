"""Transport-independent training planning and dispatch service."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from .models import NormalizedPlanResult, TrainingDomainError, TrainingPlanRequest
from .validation import (
    extract_family_allowed_keys,
    normalize_plan_response,
    validate_family_field_allowlist,
    validate_training_draft,
)


class TrainingGatewayPort(Protocol):
    async def fetch_schema(self) -> dict[str, Any]: ...

    async def fetch_run(self) -> dict[str, Any]: ...

    async def request_plan(self, payload: dict[str, Any]) -> Any: ...

    async def dispatch_start(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def dispatch_queue_add(self, payload: dict[str, Any]) -> dict[str, Any]: ...


class TrainingDomainService:
    """Coordinates training preflight validation, queue checks, and dispatch."""

    def __init__(self, port: TrainingGatewayPort) -> None:
        self.port = port

    async def prepare_plan(
        self,
        request: TrainingPlanRequest,
        *,
        datasets_root: Path,
        output_root: Path,
        secret: str = "",
    ) -> tuple[NormalizedPlanResult, Path]:
        folder = validate_training_draft(
            request,
            datasets_root=datasets_root,
            output_root=output_root,
            secret=secret,
        )
        schema = await self.port.fetch_schema()
        allowed = extract_family_allowed_keys(schema, request.family)
        validate_family_field_allowlist(request.values, allowed)
        payload: dict[str, Any] = {
            "family": request.family,
            "values": request.values,
            "image_folder": str(folder),
        }
        result = await self.port.request_plan(payload)
        return normalize_plan_response(result), folder

    async def list_queue(self) -> dict[str, Any]:
        return (await self.port.fetch_run())["web_queue"]

    async def start_training(
        self,
        request: TrainingPlanRequest,
        *,
        datasets_root: Path,
        output_root: Path,
        secret: str = "",
        allow_warning_override: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> dict[str, Any]:
        plan, folder = await self.prepare_plan(
            request,
            datasets_root=datasets_root,
            output_root=output_root,
            secret=secret,
        )
        override = allow_warning_override
        if (
            not plan.has_problems
            and plan.has_warnings
            and not override
            and confirm_warnings_fn is not None
            and await confirm_warnings_fn(plan.warnings)
        ):
            override = True
        if plan.has_problems or (plan.has_warnings and not override):
            return plan.to_mcp_dict(
                request, resolved_folder=str(folder), submitted=False
            )
        payload: dict[str, Any] = {
            "family": request.family,
            "values": request.values,
            "image_folder": str(folder),
        }
        if request.cuda_device is not None:
            payload["cuda_device"] = request.cuda_device
        return await self.port.dispatch_start(payload)

    async def queue_training(
        self,
        request: TrainingPlanRequest,
        *,
        datasets_root: Path,
        output_root: Path,
        secret: str = "",
        allow_dispatch: bool = False,
        allow_warning_override: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> dict[str, Any]:
        """Queue a validated run, rechecking queue hold when ``allow_dispatch`` is False.

        Note: In-process callers may serialize mutations with a lock, but closing the
        residual TOCTOU race between the final queue read and upstream ``queue/add``
        across browser and external clients requires an atomic conditional add protocol
        in upstream Fizgig.
        """
        queue = await self.list_queue()
        if queue.get("held") is not True and not allow_dispatch:
            raise TrainingDomainError(
                "Queue dispatch is enabled; adding could start training. Explicit allow_dispatch is required."
            )
        plan, folder = await self.prepare_plan(
            request,
            datasets_root=datasets_root,
            output_root=output_root,
            secret=secret,
        )
        override = allow_warning_override
        if (
            not plan.has_problems
            and plan.has_warnings
            and not override
            and confirm_warnings_fn is not None
            and await confirm_warnings_fn(plan.warnings)
        ):
            override = True
        if plan.has_problems or (plan.has_warnings and not override):
            return plan.to_mcp_dict(
                request, resolved_folder=str(folder), submitted=False
            )
        # The shared queue can be released by another client during preflight.
        if not allow_dispatch and (await self.list_queue()).get("held") is not True:
            raise TrainingDomainError(
                "Queue was released during validation. Explicit allow_dispatch is required."
            )
        payload: dict[str, Any] = {
            "family": request.family,
            "values": request.values,
            "image_folder": str(folder),
        }
        if request.cuda_device is not None:
            payload["cuda_device"] = request.cuda_device
        return await self.port.dispatch_queue_add(payload)
