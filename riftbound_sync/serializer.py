from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any


def write_json_bundle(
    documents: dict[Path, Any], *, pretty: bool = True
) -> None:
    temporary_files: dict[Path, Path] = {}
    try:
        for destination, document in documents.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix=f".{destination.name}-",
                suffix=".tmp",
                dir=destination.parent,
                delete=False,
            ) as temporary:
                json.dump(
                    document,
                    temporary,
                    ensure_ascii=False,
                    indent=2 if pretty else None,
                    separators=None if pretty else (",", ":"),
                )
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_files[destination] = Path(temporary.name)

        for destination, temporary_path in temporary_files.items():
            temporary_path.replace(destination)
    except BaseException:
        for temporary_path in temporary_files.values():
            temporary_path.unlink(missing_ok=True)
        raise
