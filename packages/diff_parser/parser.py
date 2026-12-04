from dataclasses import dataclass
import re


@dataclass(frozen=True)
class AddedLine:
    line_number: int
    content: str


HUNK_RE = re.compile(
    r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@"
)


def parse_added_lines(patch: str) -> list[AddedLine]:
    """
    Return added lines and their new-file line numbers from a unified diff.

    Context lines advance the new-file line number.
    Deleted lines do not.
    File headers (+++) and hunk headers (@@) are not source lines.
    """
    results: list[AddedLine] = []
    new_line_number: int | None = None

    for raw_line in patch.splitlines():
        match = HUNK_RE.match(raw_line)
        if match:
            new_line_number = int(match.group(1))
            continue

        if new_line_number is None:
            continue

        if raw_line.startswith("\\ No newline at end of file"):
            continue

        if raw_line.startswith("+++"):
            continue

        if raw_line.startswith("---"):
            continue

        if raw_line.startswith("+"):
            results.append(
                AddedLine(
                    line_number=new_line_number,
                    content=raw_line[1:],
                )
            )
            new_line_number += 1
        elif raw_line.startswith("-"):
            # Removed line: only the old-file position changes.
            continue
        else:
            # Context line (including a possible leading space).
            new_line_number += 1

    return results
