"""Developer-owned task contracts; never expose local paths to untrusted agents."""
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
from uuid import uuid4
from proofgap.engine import assess
from proofgap.file_adapter import verify_digest

@dataclass(frozen=True)
class FileRequirement:
    relative_path: str
    expected_sha256: str

    @classmethod
    def from_bytes(cls, relative_path: str, expected: bytes):
        return cls(relative_path, sha256(expected).hexdigest())

@dataclass(frozen=True)
class FileContract:
    task_id: str
    root: Path
    requirements: tuple[FileRequirement, ...]

    @classmethod
    def prepare(cls, root: Path, requirements: tuple[FileRequirement, ...]):
        root = root.resolve(strict=True)
        if not root.is_dir() or not requirements:
            raise ValueError("Existing directory and requirements required")
        names = set()
        for item in requirements:
            path = Path(item.relative_path)
            if path.is_absolute() or '..' in path.parts or not path.parts:
                raise ValueError("Only relative contained paths allowed")
            if path in names or len(item.expected_sha256)!=64 or any(c not in '0123456789abcdef' for c in item.expected_sha256):
                raise ValueError("Duplicate path or invalid digest")
            names.add(path)
        return cls(str(uuid4()), root, tuple(requirements))

    def verify(self):
        conditions = [f"file:{item.relative_path}" for item in self.requirements]
        evidence = [verify_digest(self.root, item.relative_path, item.expected_sha256, self.task_id, condition)
                    for item, condition in zip(self.requirements, conditions)]
        return {"task_id": self.task_id, "assessment": assess(conditions, evidence), "evidence": evidence}
