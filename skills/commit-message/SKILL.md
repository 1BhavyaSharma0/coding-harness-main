---
name: commit-message
description: Write a clear git commit message for the current changes in the project.
---
# Commit message

Write a commit message for the current changes. Extra context from the user: $ARGUMENTS

1. Run `git status --short` and `git diff` with run_command to see what changed. If this is not a git repository, say so and stop.
2. Write a subject line of at most 50 characters, in the imperative mood ("Add login check", not "Added").
3. Leave one blank line, then a short body (max 3 lines) explaining WHAT changed and WHY.
4. Show the message to the user. Do not run `git commit` unless they ask you to.
