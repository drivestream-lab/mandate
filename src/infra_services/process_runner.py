"""Runs a command as an argument list (never a shell), with a time limit, a capped output and the
environment it is given, nothing inherited. A timed-out run is killed with its process group."""

import asyncio
import contextlib
import os
import signal
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class ProcessResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    exit_code: int
    stdout: str
    stderr: str
    truncated: bool


class ProcessTimeoutError(RuntimeError):
    """The command ran past its time limit and was killed."""


async def _drain(stream: asyncio.StreamReader | None, limit: int) -> tuple[bytes, bool]:
    kept = bytearray()
    truncated = False
    while stream is not None:
        chunk = await stream.read(65536)
        if not chunk:
            break
        room = limit - len(kept)
        kept += chunk[: max(room, 0)]
        truncated = truncated or len(chunk) > room
    return bytes(kept), truncated


async def run_process(
    argv: list[str], cwd: Path, env: dict[str, str], timeout_seconds: float, max_output_bytes: int
) -> ProcessResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        async with asyncio.timeout(timeout_seconds):
            (out, out_cut), (err, err_cut), _ = await asyncio.gather(
                _drain(process.stdout, max_output_bytes),
                _drain(process.stderr, max_output_bytes),
                process.wait(),
            )
    except TimeoutError as error:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
        raise ProcessTimeoutError(f"{argv[0]} timed out after {timeout_seconds}s") from error
    return ProcessResult(
        exit_code=process.returncode if process.returncode is not None else -1,
        stdout=out.decode("utf-8", errors="replace"),
        stderr=err.decode("utf-8", errors="replace"),
        truncated=out_cut or err_cut,
    )
