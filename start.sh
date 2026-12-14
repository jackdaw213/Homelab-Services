#!/bin/bash
# Remove every container, then start each stack folder of this repo.
cd "$(dirname "$0")" || exit 1
./down.sh

for folder in */; do
    [[ -f $folder/docker-compose.yml ]] || continue
    echo "Starting docker-compose in $folder"
    (cd "$folder" && docker compose up -d)
done
