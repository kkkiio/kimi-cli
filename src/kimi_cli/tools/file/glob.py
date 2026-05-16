"""Glob tool implementation."""

import asyncio
import os
from pathlib import Path
from typing import override

from kaos.path import KaosPath
from kosong.tooling import CallableTool2, ToolError, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.soul.agent import Runtime
from kimi_cli.tools.file.grep_local import (
    RG_MAX_BUFFER,
    RG_TIMEOUT,
    ensure_rg_path,
    kill_rg_process,
    read_rg_stream,
    rg_subprocess_env,
)
from kimi_cli.tools.utils import load_desc
from kimi_cli.utils.logging import logger
from kimi_cli.utils.path import (
    is_within_directory,
    is_within_workspace,
    kaos_path_from_user_input,
)

MAX_MATCHES = 1000


class Params(BaseModel):
    pattern: str = Field(description="Glob pattern to match files.")
    directory: str | None = Field(
        description=(
            "Absolute path to the directory to search in (defaults to working directory)."
        ),
        default=None,
    )


GLOB_DESC_PATH = Path(__file__).parent / "glob.md"
WINDOWS_PATH_HINT = (
    "On Windows, the `directory` parameter accepts both Windows native paths "
    "(`C:\\Users\\foo`) and POSIX-style paths (`/c/Users/foo`, "
    "`/cygdrive/c/Users/foo`). Returned paths are in Windows native form with "
    "backslashes (NOT POSIX) — convert to forward slashes before using them "
    "in Shell commands."
)


class Glob(CallableTool2[Params]):
    name: str = "Glob"
    description: str = ""
    params: type[Params] = Params

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(
            description=load_desc(
                GLOB_DESC_PATH,
                {
                    "MAX_MATCHES": str(MAX_MATCHES),
                    "WINDOWS_PATH_HINT": (
                        WINDOWS_PATH_HINT if runtime.environment.os_kind == "Windows" else ""
                    ),
                },
            )
        )
        self._work_dir = runtime.builtin_args.KIMI_WORK_DIR
        self._additional_dirs = runtime.additional_dirs
        self._skills_dirs = runtime.skills_dirs

    async def _validate_directory(self, directory: KaosPath) -> ToolError | None:
        """Validate that the directory is safe to search."""
        resolved_dir = directory.canonical()

        if is_within_workspace(resolved_dir, self._work_dir, self._additional_dirs):
            return None

        if any(is_within_directory(resolved_dir, d) for d in self._skills_dirs):
            return None

        return ToolError(
            message=(
                f"`{directory}` is outside the workspace. "
                "You can only search within the working directory, "
                "additional directories, and skills directories."
            ),
            brief="Directory outside workspace",
        )

    @override
    async def __call__(self, params: Params) -> ToolReturnValue:
        try:
            dir_path = (
                self._work_dir
                if params.directory is None
                else kaos_path_from_user_input(params.directory)
            )

            if not dir_path.is_absolute():
                return ToolError(
                    message=(
                        f"`{params.directory}` is not an absolute path. "
                        "You must provide an absolute path to search."
                    ),
                    brief="Invalid directory",
                )

            # Validate directory safety
            dir_error = await self._validate_directory(dir_path)
            if dir_error:
                return dir_error

            if not await dir_path.exists():
                return ToolError(
                    message=f"`{params.directory}` does not exist.",
                    brief="Directory not found",
                )
            if not await dir_path.is_dir():
                return ToolError(
                    message=f"`{params.directory}` is not a directory.",
                    brief="Invalid directory",
                )

            # Ensure ripgrep binary is available
            rg_path = await ensure_rg_path()

            # Run rg from the search directory so that --glob patterns are relative to it.
            # Use '.' as the search path and set cwd to the directory.
            search_dir = str(dir_path)
            args: list[str] = [
                rg_path,
                "--no-config",
                "--files",
                "--hidden",
                "--glob=!.git/*",
                f"--glob={params.pattern}",
                ".",
            ]

            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=search_dir,
                env=rg_subprocess_env(),
            )

            stdout_buf = bytearray()
            stderr_buf = bytearray()
            timed_out = False
            stdout_truncated_flag: list[bool] = [False]

            try:
                assert process.stdout is not None
                assert process.stderr is not None
                await asyncio.wait_for(
                    asyncio.gather(
                        read_rg_stream(
                            process.stdout, stdout_buf, RG_MAX_BUFFER, stdout_truncated_flag
                        ),
                        read_rg_stream(process.stderr, stderr_buf, RG_MAX_BUFFER),
                    ),
                    timeout=RG_TIMEOUT,
                )
                await process.wait()
            except asyncio.CancelledError:
                await kill_rg_process(process)
                raise
            except TimeoutError:
                await kill_rg_process(process)
                timed_out = True

            output = stdout_buf.decode("utf-8", errors="replace")
            stderr_str = stderr_buf.decode("utf-8", errors="replace")

            # rg exit codes: 0=matches found, 1=no matches, 2+=error
            if not timed_out and process.returncode not in (0, 1):
                return ToolError(
                    message=f"Failed to glob. Error: {stderr_str}",
                    brief="Glob failed",
                )

            message_prefix = ""
            if stdout_truncated_flag[0]:
                last_nl = output.rfind("\n")
                output = output[:last_nl] if last_nl >= 0 else ""
                message_prefix = "Output exceeded buffer limit. Some results omitted. "

            if timed_out:
                if not output.strip():
                    return ToolError(
                        message=(
                            f"Glob timed out after {RG_TIMEOUT}s. "
                            "Try a more specific path or pattern."
                        ),
                        brief="Glob timed out",
                    )
                message_prefix += f"Glob timed out after {RG_TIMEOUT}s. Partial results returned. "

            # rg exit code 1 means no matches — return empty result
            if not timed_out and (process.returncode == 1 or not output.strip()):
                return ToolOk(
                    output="",
                    message=f"No matches found for pattern `{params.pattern}`.",
                )

            # Strip the './' prefix from ripgrep output lines to get relative paths
            lines = [
                os.path.normpath(line[2:] if line.startswith(("./", ".\\")) else line)
                for line in output.splitlines()
                if line
            ]

            # Sort by mtime descending (like OpenCode)
            lines.sort(
                key=lambda p: os.path.getmtime(os.path.join(search_dir, p))
                if os.path.exists(os.path.join(search_dir, p))
                else 0,
                reverse=True,
            )

            # Apply MAX_MATCHES limit
            message = f"{message_prefix}Found {len(lines)} matches for pattern `{params.pattern}`."
            if len(lines) > MAX_MATCHES:
                lines = lines[:MAX_MATCHES]
                message += (
                    f" Only the first {MAX_MATCHES} matches are returned. "
                    "You may want to use a more specific pattern."
                )

            return ToolOk(
                output="\n".join(lines),
                message=message,
            )

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(
                "Glob failed: pattern={pattern}: {error}", pattern=params.pattern, error=e
            )
            return ToolError(
                message=f"Failed to search for pattern {params.pattern}. Error: {e}",
                brief="Glob failed",
            )
