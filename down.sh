#!/bin/bash
# Stop and remove every container on this host.
mapfile -t ids < <(docker ps -aq)
((${#ids[@]})) && docker stop "${ids[@]}" && docker rm "${ids[@]}"
