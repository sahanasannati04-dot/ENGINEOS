
import re
from pathlib import Path

from app.services.sandbox.snapshot_service import (
    RepositorySnapshotService,
)


class RepositorySecurityScanner:

    MAX_FINDINGS = 500
    MAX_SOURCE_SIZE = 1024 * 1024

    SUPPORTED_EXTENSIONS = {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
    }

    RULES = (
        (
            "SEC001",
            "high",
            "Potential hardcoded credential",
            r"""(?i)\b(?:password|api_key|secret_key|access_token|client_secret)\s*[:=]\s*["'][^"'\r\n]{8,}["']""",
            "Use environment variables or a secret manager.",
        ),
        (
            "SEC002",
            "high",
            "Dynamic code evaluation",
            r"\b(?:eval|exec)\s*\(",
            "Avoid evaluating untrusted input as code.",
        ),
        (
            "SEC003",
            "high",
            "Shell execution enabled",
            r"\bshell\s*=\s*True\b",
            "Use explicit subprocess arguments without a shell.",
        ),
        (
            "SEC004",
            "medium",
            "TLS verification disabled",
            r"\bverify\s*=\s*False\b",
            "Enable TLS certificate verification.",
        ),
        (
            "SEC005",
            "medium",
            "Potential weak hashing algorithm",
            r"\b(?:hashlib\.)?(?:md5|sha1)\s*\(",
            "Use an appropriate modern cryptographic algorithm.",
        ),
        (
            "SEC006",
            "high",
            "Potential unsafe deserialization",
            r"\bpickle\.(?:load|loads)\s*\(",
            "Do not deserialize untrusted pickle data.",
        ),
        (
            "SEC007",
            "medium",
            "Potential insecure HTML insertion",
            r"\.innerHTML\s*=",
            "Use safe DOM APIs or sanitize untrusted HTML.",
        ),
        (
            "SEC008",
            "medium",
            "Debug mode enabled",
            r"\b(?:DEBUG|debug)\s*=\s*True\b",
            "Disable debug mode in production.",
        ),
    )

    def __init__(self):

        self.snapshot_service = (
            RepositorySnapshotService()
        )

        self.compiled_rules = [
            (
                rule_id,
                severity,
                title,
                re.compile(pattern),
                recommendation,
            )
            for (
                rule_id,
                severity,
                title,
                pattern,
                recommendation,
            ) in self.RULES
        ]

    def scan(self, workspace_path: str) -> dict:

        findings = []
        scanned_files = 0
        skipped_files = 0
        truncated = False

        with self.snapshot_service.create_snapshot(
            workspace_path
        ) as snapshot:

            for path in sorted(snapshot.rglob("*")):

                if not path.is_file():
                    continue

                if (
                    path.suffix.lower()
                    not in self.SUPPORTED_EXTENSIONS
                ):
                    continue

                if path.stat().st_size > self.MAX_SOURCE_SIZE:

                    skipped_files += 1
                    continue

                try:

                    source = path.read_text(
                        encoding="utf-8",
                        errors="strict",
                    )

                except (OSError, UnicodeError):

                    skipped_files += 1
                    continue

                scanned_files += 1

                relative_path = (
                    path.relative_to(snapshot)
                    .as_posix()
                )

                for line_number, line in enumerate(
                    source.splitlines(),
                    start=1,
                ):

                    for (
                        rule_id,
                        severity,
                        title,
                        pattern,
                        recommendation,
                    ) in self.compiled_rules:

                        if not pattern.search(line):
                            continue

                        if (
                            len(findings)
                            >= self.MAX_FINDINGS
                        ):

                            truncated = True
                            break

                        findings.append({
                            "rule_id": rule_id,
                            "severity": severity,
                            "title": title,
                            "file_path": relative_path,
                            "line_number": line_number,
                            "recommendation": recommendation,
                        })

                    if truncated:
                        break

                if truncated:
                    break

        severity_counts = {
            "high": 0,
            "medium": 0,
            "low": 0,
        }

        for finding in findings:

            severity_counts[
                finding["severity"]
            ] += 1

        return {
            "status": (
                "partial"
                if truncated or skipped_files
                else "completed"
            ),
            "scanner": "engineos_static_patterns",
            "scanned_files": scanned_files,
            "skipped_files": skipped_files,
            "total_findings": len(findings),
            "severity_counts": severity_counts,
            "findings": findings,
            "truncated": truncated,
            "requires_review": (
                bool(findings)
                or truncated
                or skipped_files > 0
                or scanned_files == 0
            ),
            "limitations": [
                "Pattern-based static analysis only.",
                "Findings require human verification.",
                "Excluded snapshot files are not scanned.",
                "Dependency vulnerabilities are not checked.",
                "A clean scan does not guarantee security.",
            ],
        }
