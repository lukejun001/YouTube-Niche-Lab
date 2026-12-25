# YouTube Niche Lab repository policy

## Commit, push and merge verified improvements

For every completed improvement in this repository, automatically commit and
push the change and merge it into main without waiting for another request, unless the user gives
different instructions for the task.

1. Treat a coherent, working improvement as one change. Review its diff, run
   the relevant checks, and fix regressions before publishing. For Python
   changes on Windows, run .venv\Scripts\python.exe -m unittest discover -s tests.
   Use fixtures for routine YouTube search checks. Run live searches only
   when explicitly requested.
2. Stage only the files or hunks that belong to the change. Preserve unrelated
   work. Keep credentials, local databases and collected evidence out of Git.
   Check the staged diff with git diff --cached --check.
3. Commit with a descriptive message and push the current working branch to
   its upstream. For a new branch, set its upstream on origin. If starting
   from the default branch, create a descriptive working branch first.
   After the branch checks pass, merge into main by default. Prefer a
   fast-forward. If main has advanced, integrate it on the working branch
   and rerun checks before merging. Respect required reviews and CI gates.
4. Verify the commit on origin/main and report the branch, commit and check results.
   If checks or a push fail, investigate and resolve what you safely can.
   Never force-push, bypass branch protections or discard other people's work.
   Report any remaining blocker and any unpushed changes.
