"""Claude Code's own commands that it names in a terminal alone.

Without one it does not report them (`initialize.py`), so what a name means to the person who types
it there is not to be learnt from it. From its documentation for 2.1.358, other names included;
those it does report are not repeated here.
"""

from __future__ import annotations

_NAMES = """
access add-dir allowed-tools android app artifact-capabilities artifact-diagramming artifacts
autofix-pr background bg branch btw buddy bug cd changelog checkpoint chrome claude-in-chrome
continue copy design desktop diff exit export feedback fork help hooks ide install-github-app
install-slack-app ios keybindings login logout memory mobile motion notifications passes plan
plugin powerup pr-comments privacy-settings project quit radio rate-limit-options rc
release-notes remote-control remote-env restart rewind sandbox scroll-speed setup-bedrock
setup-vertex share ship slides statusline steward stickers stop subtask tags tasks teleport
terminal-setup theme tui ultraplan undo update upgrade vim voice web-setup whiteboard workflows
"""
ONLY_IN_TERMINALS = frozenset(_NAMES.split())
