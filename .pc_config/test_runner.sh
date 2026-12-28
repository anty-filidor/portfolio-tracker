#!/bin/sh

uv run --locked pytest "$@"
status=$?

case "$status" in
    5) exit 0 ;; # pytest found no tests.
    *) exit "$status" ;;
esac
