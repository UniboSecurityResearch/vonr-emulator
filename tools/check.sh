#!/usr/bin/env bash
# check.sh: development checks of the repository (make check runs it in the devtools image; .github/workflows/ci.yml on GitHub).
#   tools/check.sh [shell] [python] [tests] [lab]     default: all
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
checks=("$@")
((${#checks[@]})) || checks=(shell python tests lab)
rc=0
run() { # run <name> <command...>
	echo "==> $1"
	if "${@:2}"; then echo "  [OK] $1"; else echo "  [KO] $1"; rc=1; fi
}

for c in "${checks[@]}"; do
	case $c in
		shell) run shell bash -c 'shell_files() { ls vonr scripts/*.sh tools/*.sh roles/*.sh images/*.sh lab/shared.startup; }; shell_files | xargs shellcheck -s bash -S warning -x' ;;
		python) run python ruff check --no-cache . ;;
		tests) run tests env PYTHONDONTWRITEBYTECODE=1 pytest -p no:cacheprovider ;;
		lab) run lab python3 scripts/genlab.py --check
			tmp=$(mktemp -d)
			run diagrams bash -c "python3 docs/diagrams.py $tmp >/dev/null && diff -r $tmp docs/img"
			rm -rf "$tmp" ;;
		*) echo "unknown check $c" >&2; rc=2 ;;
	esac
done
exit $rc
