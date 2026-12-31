#!/bin/sh
# mutmut 2.x treats any exit code other than 1 as a surviving mutant.
# pytest uses exit code 2 for collection/import errors, so normalise all
# non-zero outcomes to 1; otherwise a mutant that breaks imports looks alive.
python -m pytest -x --assert=plain tests/unit -q -p no:randomly
status=$?
if [ "$status" -eq 0 ]; then
    exit 0
fi
exit 1
