#!/usr/bin/env bash
# One-time system setup for real mode. Run once per machine (needs root):
#
#     sudo ./scripts/setup_cgroups.sh
#
# Idempotent -- safe to re-run. The governor daemon also creates its own
# child groups on startup; this script only needs to prepare the parent
# slice and confirm the environment actually supports cgroups v2.
set -euo pipefail

CGROUP_ROOT="/sys/fs/cgroup"
PARENT="os-guardian"

if [ "$(stat -fc %T "$CGROUP_ROOT" 2>/dev/null || true)" != "cgroup2fs" ]; then
  echo "ERROR: $CGROUP_ROOT is not a cgroups v2 (unified) mount." >&2
  echo "        Run: stat -fc %T $CGROUP_ROOT   -- it should print 'cgroup2fs'." >&2
  echo "        cgroups v2 is the default on Ubuntu 21.10+ / most systemd distros." >&2
  exit 1
fi

if [ "$EUID" -ne 0 ]; then
  echo "ERROR: run this as root: sudo $0" >&2
  exit 1
fi

mkdir -p "$CGROUP_ROOT/$PARENT"
echo "+cpu +memory +io" > "$CGROUP_ROOT/cgroup.subtree_control" 2>/dev/null || true
echo "+cpu +memory +io" > "$CGROUP_ROOT/$PARENT/cgroup.subtree_control" 2>/dev/null || true

echo "cgroups v2 ready. Parent slice: $CGROUP_ROOT/$PARENT"
echo "You can now run the daemon in real mode, e.g.:"
echo "    sudo python3 -m governor.daemon --mode real --config config/groups.example.yaml"
