#!/bin/bash
# Put the nightly copy from the NAS (Main/appdata) back on a freshly installed VM, then start
# the stacks. Counterpart of backup.sh; run once after install.py and the first boot.
#
# Usage: homelab-restore <services|network> [--no-start] [--only "Stack1 Stack2"]   (as root)
#   --no-start   restore files only
#   --only       start only these stack folders (restore drill)
set -euo pipefail

usage() {
	echo "usage: $0 <services|network> [--no-start] [--only \"Stack1 Stack2\"]" >&2
	exit 2
}

profile=${1:-}
[[ $profile == services || $profile == network ]] || usage
shift
start=1
only=""
while (($#)); do
	case "$1" in
	--no-start) start=0 ;;
	--only) only=${2:?}; shift ;;
	*) usage ;;
	esac
	shift
done

[[ $EUID -eq 0 ]] || { echo "run as root" >&2; exit 2; }
user=jackdaw
src=/mnt/appdata/$profile
copy=(rsync -aHAX --numeric-ids)

ls /mnt/appdata/ >/dev/null 2>&1 # triggers the automount
mountpoint -q /mnt/appdata || { echo "/mnt/appdata is not mounted: check the NAS" >&2; exit 1; }
last=$(cat "$src/LAST_BACKUP" 2>/dev/null || true)
[[ $last == *" OK" ]] || { echo "no good backup in $src (LAST_BACKUP: '${last:-missing}')" >&2; exit 1; }
age_h=$((($(date +%s) - $(date -d "${last% OK}" +%s)) / 3600))
echo "Backup from ${last% OK} (${age_h} h old)"

if [[ $profile == services ]]; then
	for m in /mnt/lab_data /mnt/personal; do
		mountpoint -q "$m" || { echo "$m is not mounted: check the NAS" >&2; exit 1; }
	done
fi

# 1. Stack folders: configs, databases, .env files.
for base in "$src"/stacks/*/; do
	name=$(basename "$base")
	echo "== stacks: $name"
	"${copy[@]}" "$base" "/home/$user/$name/"
	chown "$user:$user" "/home/$user/$name"
done

# 2. Named Docker volumes, with the labels Docker Compose expects (<project>_<volume>).
for vol in "$src"/volumes/*/; do
	[[ -d $vol ]] || continue
	v=$(basename "$vol")
	docker volume inspect "$v" >/dev/null 2>&1 ||
		docker volume create --label "com.docker.compose.project=${v%%_*}" \
			--label "com.docker.compose.volume=${v#*_}" "$v" >/dev/null
	echo "== volume: $v"
	"${copy[@]}" "$vol" "/var/lib/docker/volumes/$v/_data/"
done

# 3. Host paths (ZeroTier identity, SSH host keys, fish config). Data on the NAS stays live.
echo "== host paths"
"${copy[@]}" --exclude=/mnt/ "$src/host/" /
systemctl try-restart sshd

# Both hosts use the external network main_net (same subnet on both).
if ! docker network inspect main_net >/dev/null 2>&1; then
	docker network create --subnet=172.18.0.0/16 main_net >/dev/null
fi

((start)) || { echo "Files restored. Stacks not started (--no-start)."; exit 0; }

# 4. Start the stacks. A folder with compose.prod.yaml uses that file.
for dir in /home/"$user"/*/*/; do
	dir=${dir%/}
	stack=$(basename "$dir")
	[[ -z $only || " $only " == *" $stack "* ]] || continue
	if [[ -f $dir/compose.prod.yaml ]]; then
		files=(-f "$dir/compose.prod.yaml")
	elif compgen -G "$dir/*compose.y*ml" >/dev/null; then
		files=()
	else
		continue
	fi
	echo "== up: $stack"
	(cd "$dir" && docker compose "${files[@]}" up -d --quiet-pull) || echo "!! $stack failed to start"
done

# 5. Health table: wait up to 3 min for health checks to settle.
for _ in $(seq 36); do
	docker ps --format '{{.Status}}' | grep -q 'health: starting' || break
	sleep 5
done
docker ps -a --format 'table {{.Names}}\t{{.State}}\t{{.Status}}' | sort
