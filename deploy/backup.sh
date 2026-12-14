#!/bin/bash
# Nightly copy of service state to the NAS dataset Main/appdata (the NAS takes the snapshots).
# Usage: backup.sh <services|network>   (as root)
#
# Per stack: stop its containers, copy the stack folder (configs, databases, .env), its named
# volumes and its extra host paths, start it again. Then copy host_paths (SSH host keys, shell
# config) without a stop. Media and personal data are not copied.
#
# Layout of /mnt/appdata/<profile>/:
#   stacks/<base>/<Stack>/   copy of each stack folder
#   volumes/<volume>/        named Docker volumes
#   host/<path>/             extra host paths (rsync -R tree)
#   LAST_BACKUP              "<ISO time> OK" or "<ISO time> FAILED <items>"
set -uo pipefail

profile=${1:-}
declare -A extra_paths
case "$profile" in
services)
	stack_dirs=(/home/jackdaw/Homelab_Services/*/)
	extra_paths=([Zerotier]=/var/lib/zerotier-one [Portainer]=/mnt/lab_data/portainer-data)
	host_paths=(/etc/ssh /home/jackdaw/.config/fish)
	;;
network)
	stack_dirs=(/home/jackdaw/Homelab_Network/*/)
	extra_paths=([Zerotier]=/var/lib/zerotier-one)
	host_paths=(/etc/ssh /home/jackdaw/.config/fish)
	;;
*)
	echo "usage: $0 <services|network>" >&2
	exit 2
	;;
esac

dest=/mnt/appdata/$profile
copy=(rsync -aHAX --numeric-ids --inplace --no-whole-file --delete --delete-excluded)
stack_excludes=(--exclude=/config/cache/ --exclude=/config/log/ --exclude=/config/logs/
	--exclude=.git/)
failed=()

[[ $EUID -eq 0 ]] || { echo "run as root" >&2; exit 2; }
ls /mnt/appdata/ >/dev/null 2>&1 # triggers the automount
mountpoint -q /mnt/appdata || { echo "/mnt/appdata is not mounted" >&2; exit 1; }
mkdir -p "$dest/stacks" "$dest/volumes" "$dest/host"

backup_stack() {
	local dir=${1%/} base name project vols="" ids=()
	base=$(basename "$(dirname "$dir")")
	name=$(basename "$dir")
	compgen -G "$dir/*compose*.y*ml" >/dev/null || return 0

	# Containers of this stack, newest first; dependencies (databases) come last.
	mapfile -t ids < <(docker ps -q --filter "label=com.docker.compose.project.working_dir=$dir")
	project=$(docker ps -aq --filter "label=com.docker.compose.project.working_dir=$dir" |
		head -1 | xargs -r docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}')
	[[ -n $project ]] && vols=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")

	((${#ids[@]})) && docker stop -t 60 "${ids[@]}" >/dev/null
	mkdir -p "$dest/stacks/$base"
	"${copy[@]}" "${stack_excludes[@]}" "$dir/" "$dest/stacks/$base/$name/" || failed+=("$base/$name")
	for v in $vols; do
		"${copy[@]}" "/var/lib/docker/volumes/$v/_data/" "$dest/volumes/$v/" || failed+=("volume:$v")
	done
	local extra=${extra_paths[$name]:-}
	if [[ -n $extra && -e $extra ]]; then
		"${copy[@]}" -R "$extra/" "$dest/host/" || failed+=("host:$extra")
	fi
	# Start in reverse order: databases first.
	local i
	for ((i = ${#ids[@]} - 1; i >= 0; i--)); do
		docker start "${ids[i]}" >/dev/null || failed+=("start:$base/$name")
	done
	echo "$base/$name: ${#ids[@]} running containers, volumes: ${vols:-none}${extra:+, host: $extra}"
}

for d in "${stack_dirs[@]}"; do
	[[ -d $d ]] && backup_stack "$d"
done

for p in "${host_paths[@]}"; do
	[[ -e $p ]] && { "${copy[@]}" -R "$p/" "$dest/host/" || failed+=("host:$p"); }
done

stamp=$(date --iso-8601=seconds)
if ((${#failed[@]})); then
	echo "$stamp FAILED ${failed[*]}" | tee "$dest/LAST_BACKUP"
	exit 1
fi
echo "$stamp OK" | tee "$dest/LAST_BACKUP"
