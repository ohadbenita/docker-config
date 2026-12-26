#!/bin/sh
set -eu
case "${SSH_ORIGINAL_COMMAND:-}" in
  complete:*|sent:*) exec /usr/bin/python3 -I /home/ohadbenita/stacks/study-nuc-power/completion.py "$SSH_ORIGINAL_COMMAND" ;;
  check) exec /usr/bin/python3 -I /home/ohadbenita/stacks/study-nuc-power/guard.py check ;;
  idle|outlet-off) exec /usr/bin/sudo -n /usr/local/sbin/study-nuc-guard "$SSH_ORIGINAL_COMMAND" ;;
  *) exit 2 ;;
esac
