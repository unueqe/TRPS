#!/usr/bin/env bash
# Check that forbidden terms from the ubiquitous language glossary
# do not appear in the source code.
#
# Forbidden terms (from docs/domain/ubiquitous-language.md):
# - "user" as a synonym for musician
# - "seat", "desk", "meeting_room" — coworking terms
# - "Manager", "Data", "Helper", "Util", "Processor" — anti-patterns

set -euo pipefail

FORBIDDEN_PATTERNS=(
    "class.*Manager"
    "class.*Data"
    "class.*Helper"
    "class.*Util"
    "class.*Processor"
    "SeatId"
    "UserId"
    "seat_id"
    "user_id"
    "meeting_room"
    "desk-"
)

FOUND=0
for pattern in "${FORBIDDEN_PATTERNS[@]}"; do
    if grep -rnE "$pattern" src/ tests/ --include="*.py" 2>/dev/null; then
        echo "::error::forbidden pattern '$pattern' found in source code"
        FOUND=1
    fi
done

if [ "$FOUND" -eq 1 ]; then
    echo "::error::Ubiquitous language check FAILED"
    exit 1
fi

echo "Ubiquitous language check PASSED"
exit 0
