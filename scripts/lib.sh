# Functions shared by the scripts in scripts/ (included with `source`)
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # repository root
LAB_DIR="$ROOT_DIR/lab"                                         # Kathara lab: lab.conf and device files

# lab_hash: hash with which Kathara labels the containers of this lab
# (md5 of LAB_NAME, or of the path if it is missing, in url-safe base64 without "-" and "_")
lab_hash() {
	local name hex
	name=$(sed -nE 's/^LAB_NAME="?([^"]*)"?[[:space:]]*$/\1/p' "$LAB_DIR/lab.conf" | head -n1)
	[[ -n "$name" ]] || name=$LAB_DIR
	hex=$(printf '%s' "$name" | md5sum | cut -c1-32)
	printf "$(sed 's/../\\x&/g' <<< "$hex")" | base64 | tr -d '=\n+/'
}
LAB_HASH=$(lab_hash)

# kcontainer <device>: id of the Docker container of a device of this lab
kcontainer() {
	docker ps -q --filter label=app=kathara --filter "label=lab_hash=$LAB_HASH" --filter "label=name=$1" | head -n1
}

# kexec <device> <command...>: a command in a device (docker exec on the container of Kathara: reliable exit code
# and binary output)
kexec() {
	local dev=$1 id; shift
	id=$(kcontainer "$dev")
	[[ -n "$id" ]] || { echo "Device '$dev' is not running (is the lab started?)" >&2; return 1; }
	docker exec "$id" "$@"
}

# ksh <device> '<bash script>'
ksh() { local dev=$1; shift; kexec "$dev" bash -c "$*"; }

# running_devices: names of the running devices of this lab
running_devices() {
	docker ps --filter label=app=kathara --filter "label=lab_hash=$LAB_HASH" --format '{{.Label "name"}}' | sort
}

info() { echo -e "\e[1;34m==>\e[0m $*"; }
ok() { echo -e "  \e[32m[OK]\e[0m $*"; }
ko() { echo -e "  \e[31m[KO]\e[0m $*"; }
warn() { echo -e "  \e[33m[!]\e[0m $*"; }
die() { echo -e "\e[31m[x]\e[0m $*" >&2; exit 1; }
