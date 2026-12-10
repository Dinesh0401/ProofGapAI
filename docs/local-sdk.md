# Connect an existing Python workflow

Prepare the contract in trusted application code before invoking the worker.
The worker must not control expected digests or the verifier's filesystem permissions.

```python
from pathlib import Path
from proofgap.integration import FileContract, FileRequirement

contract = FileContract.prepare(
    Path("outputs"),
    (FileRequirement.from_bytes("report.txt", b"approved report"),),
)
# Invoke your existing agent here, with its own restricted permissions.
result = contract.verify()
print(result["assessment"].decision.value)
```

The SDK reads actual existing files without writing or deleting them. A mismatch
disproves the specified content condition; unavailable files remain unknown.
A match confirms content at inspection time, not who created it or when.
Use a trusted, isolated directory; this is not a hostile-filesystem sandbox.
The existing adapter limits reads to 1 MiB per file. No external API or LLM
integration is implied. Do not expose arbitrary filesystem paths in the web API.
