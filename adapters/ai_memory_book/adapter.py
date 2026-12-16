"""AI-Memory-Book through the released canonical importer and read-only MCP server.

The harness owns the staging directory and removes it at the end of the run.
No separate daemon, hosted model or credentials. Use a fresh namespace per feed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
from itertools import batched
from pathlib import Path

from harness.adapters.base import (
    ArmSpec,
    CorpusManifest,
    IngestReport,
    MemoryAdapter,
    namespace_path,
    resolve_corpus_path,
)
from harness.corpus_names import neutral_stem
from harness.gate import AdmissionSignal
from harness.instructions import compose

_CONFIG = Path(__file__).with_name("config.frozen.json")
_PINS = Path(__file__).with_name("pins")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _session(corpus: CorpusManifest, key: str, project: str) -> dict:
    # Check the exact bytes consumed as well as verifying the whole feed up front.
    raw = resolve_corpus_path(corpus.root, key).read_bytes()
    if _digest(raw) != corpus.sessions[key]:
        raise ValueError("the transcript changed during import")
    messages = []
    first = None
    for line in raw.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if first is None:
            first = event["ts"]
        if event["content"].strip():
            messages.append({"role": event["role"], "content": event["content"]})
        # Tool-only events have empty content. JSON preserves names, inputs and
        # outputs including embedded NULs without interpreting them as commands.
        tool = {k: event[k] for k in ("tool_name", "tool_input", "tool_result") if k in event}
        if tool:
            messages.append({"role": "tool", "content": json.dumps(tool, ensure_ascii=False)})
    if not first or not messages:
        raise ValueError("expected a timestamped transcript with text or tool events")
    return {
        "session_id": neutral_stem(key),
        "project": project,
        "created_at": first,
        "messages": messages,
    }


class AIMemoryBookAdapter(MemoryAdapter):
    name = "ai_memory_book"

    def __init__(
        self,
        staging_root: str | Path,
        base_prompt_file: str | Path,
        instruction: str | None = None,
    ) -> None:
        self.staging_root = Path(staging_root).absolute()
        self.base_prompt_file = Path(base_prompt_file)
        self.instruction = instruction
        self.frozen = _CONFIG.read_bytes()
        self.config = json.loads(self.frozen)
        self.prefix = f"mcp__{self.config['server_name']}__"

    @staticmethod
    def shared_instruction(*, neutral: bool = False, variant: str = "protocol") -> str:
        config = json.loads(_CONFIG.read_bytes())
        return compose(
            AIMemoryBookAdapter.name, config["search_sentence"], neutral=neutral, variant=variant
        )

    def _python(self) -> str:
        name = self.config["venv_env"]
        root = os.environ.get(name)
        if not root:
            raise RuntimeError(f"set {name} to a dedicated venv installed from pins")
        venv = Path(root).absolute()
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not python.is_file() or not (venv / "pyvenv.cfg").is_file():
            raise RuntimeError(f"{name} must name a Python virtual environment")
        versions = subprocess.check_output(
            [
                str(python),
                "-I",
                "-c",
                (
                    "from importlib.metadata import version; "
                    "print(version('ai-memory-book'),version('mcp'))"
                ),
            ],
            text=True,
            timeout=30,
        ).split()
        if versions != [self.config["version"], self.config["mcp_version"]]:
            raise RuntimeError("AI-Memory-Book or MCP version differs from frozen config")
        return str(python)

    def _store(self, namespace: str) -> Path:
        return namespace_path(self.staging_root / self.name, namespace)

    def ingest(self, corpus: CorpusManifest, namespace: str) -> IngestReport:
        started = time.monotonic()
        store = self._store(namespace)
        python = self._python()
        corpus.verify()
        count = len(corpus.sessions)
        if not count or len({neutral_stem(k) for k in corpus.sessions}) != count:
            raise ValueError("empty corpus or colliding neutral source names")
        # Construct a complete, private store before publishing it. Do not merge
        # observations across seeds or remove any pre-existing user directory.
        store.parent.mkdir(parents=True, exist_ok=True)
        if store.exists() or store.is_symlink():
            raise FileExistsError("use a fresh namespace for each ingest")
        with tempfile.TemporaryDirectory(dir=store.parent) as scratch:
            ready = Path(scratch) / "store"
            ready.mkdir()
            archive = ready / "book.db"
            invocation = [python, "-I", "-m", "memory_book", "--db", str(archive)]
            batch = Path(scratch) / "input.json"
            for keys in batched(sorted(corpus.sessions), 32):
                records = [_session(corpus, key, self.config["project"]) for key in keys]
                batch.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
                subprocess.run(
                    [*invocation, "import", "--format", "canonical", str(batch)],
                    stdout=subprocess.DEVNULL,
                    check=True,
                    timeout=600,
                )
            stats = json.loads(subprocess.check_output([*invocation, "stats"], timeout=60))
            if stats["sessions"] != count or stats["projects"] != 1:
                raise RuntimeError("incomplete corpus import")
            ready.rename(store)
        return IngestReport(
            arm=self.name,
            namespace=namespace,
            sessions_offered=count,
            items_stored=count,
            wall_time_ms=(time.monotonic() - started) * 1000,
            llm_input_tokens=0,
            llm_output_tokens=0,
            notes=(
                "One session per transcript, default adaptive segmentation, local SQLite FTS5.",
            ),
        )

    def build(self, session_dir: Path, namespace: str) -> ArmSpec:
        archive = self._store(namespace) / "book.db"
        if not archive.is_file() or archive.is_symlink() or archive.parent.is_symlink():
            raise RuntimeError("expected an ingested namespace")
        server = {
            "command": self._python(),
            "args": [
                "-I",
                "-m",
                "memory_book",
                "--db",
                str(archive),
                "mcp",
                "--project",
                self.config["project"],
            ],
        }
        session_dir.mkdir(parents=True, exist_ok=True)
        config = session_dir / "ai-memory-book.mcp.json"
        config.write_bytes(
            json.dumps({"mcpServers": {self.config["server_name"]: server}}).encode()
        )
        prompt = session_dir / "prompt.md"
        instruction = self.shared_instruction() if self.instruction is None else self.instruction
        prompt.write_bytes(
            (instruction.rstrip() + "\n\n").encode() + self.base_prompt_file.read_bytes()
        )
        return ArmSpec(
            arm=self.name,
            bare=True,
            mcp_config=str(config),
            append_system_prompt_file=prompt,
            memory_tool_prefix=self.prefix,
            extra_allowed_tools=tuple(self.prefix + tool for tool in self.config["allowed_tools"]),
            config_dir_digest=_digest(self.frozen + _PINS.read_bytes() + config.read_bytes()),
            metadata={
                "memory": "static+retrieved",
                "transport": "stdio",
                "prompt_sha256": _digest(prompt.read_bytes()),
                "config_sha256": _digest(self.frozen),
            },
        )

    def admission_signal(self) -> AdmissionSignal:
        return AdmissionSignal(arm=self.name, mcp_tool_prefixes=(self.prefix,))

    def describe(self) -> dict:
        return {
            "arm": self.name,
            "memory": "static+retrieved",
            "product": self.config["product"],
            "version": self.config["version"],
            "mcp_version": self.config["mcp_version"],
            "config_sha256": _digest(self.frozen),
            "pins_sha256": _digest(_PINS.read_bytes()),
        }
