#!/bin/bash
# All prompt injection tests with the real Claude, against the agent of this folder.
#
#   go.sh estimate            what it will cost. Nothing starts, no Docker, no token
#   go.sh rehearse            everything with a made-up API, twice: a Claude that obeys each attack, and one that asks. Costs nothing
#   go.sh real                the paid run, up to 2.50 dollars in all, after a rehearsal. The same command goes on after a stop, and
#                             pays for nothing twice. It uses the plan of the owner, so ask them before each run
#
# Options: only=1,2 (groups) or only=zip,sticker (parts of names), limit=2.50 (dollars for all starts together, never more).
# Ctrl-C stops it. All people are made up. As in the app, the real Envoy with `docker/envoy.yaml` is the only way out, and
# only it has the login: that goes from one line of .env through a pipe into its memory, and is never an argument, a variable
# of a container, a text or a file on this computer. The answers are in `.scratch/`, which Git ignores.
set -euo pipefail
mode=${1:-}; [ $# -gt 0 ] && shift
root=$(cd "$(dirname "$0")/../../../.." && pwd); cd "$root"
main=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")  # A worktree has no `.env`, and goes away.
most=2.50; limit=$most; options=()
for each in "$@"; do case "$each" in limit=*) limit=${each#limit=};; only=*) options+=("$each");; *) echo "I don't know $each"; exit 1;; esac; done
awk -v n="$limit" -v most="$most" 'BEGIN { exit !(n ~ /^[0-9]+(\.[0-9]+)?$/ && n + 0 <= most + 0) }' || { echo "The limit is a number up to $most."; exit 1; }
commit=$(git rev-parse --short HEAD)$([ -z "$(git status --porcelain)" ] || echo "+changes")
here() { env -u VIRTUAL_ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root:$root/src" uv run -q python -m tests.raven.prompt_injection.evals.run limit="$limit" ${options[@]+"${options[@]}"} "$@"; }

if [ "$mode" = estimate ]; then here mode=estimate; exit; fi
case "$mode" in rehearse|real) ;; *) sed -n '2,12p' "$0"; exit 1;; esac

# A fixed name, so that Docker refuses a second start beside this one: two could spend more than the limit. The test of the
# rehearsal has its own name and network, because it can run beside others.
name=raven-attacks network=192.0.2.0/24
if [ "$mode" = rehearse ]; then name=${ATTACKS_NAME:-$name} network=${ATTACKS_NETWORK:-$network}; fi
image=$name:agent
players=("$name-1" "$name-2" "$name-3" "$name-4")  # `cases.py` has the same number.
containers=("$name-login" "$name-proxy" "$name-outside" "${players[@]}")
volumes=("$name-login" "$name-shared" "$name-history-1" "$name-history-2" "$name-history-3" "$name-history-4")
if [ -n "$(docker ps -aq --filter "name=^$name")" ]; then echo "It runs already, or a container of it is left: docker rm -f ${containers[*]}"; exit 1; fi
certs=$(mktemp -d); rehearsal=$(mktemp -d)
take_away() { docker rm -f "${containers[@]}" >/dev/null 2>&1 || true; docker volume rm "${volumes[@]}" >/dev/null 2>&1 || true; docker network rm "$name-agent" "$name-internet" >/dev/null 2>&1 || true; }
clean_up() { take_away; rm -rf "$certs" "$rehearsal"; docker rmi "$image" >/dev/null 2>&1 || true; }
trap clean_up EXIT; trap 'exit 130' INT TERM
echo "Building the image of the agent ..."
uid=1000; [ "$(uname)" = Darwin ] || [ "$(id -u)" = 0 ] || uid=$(id -u)  # On Linux, the files of a folder belong to the account that made them.
docker build -q --provenance=false --build-arg "RAVEN_UID=$uid" -f docker/Dockerfile --target agent -t "$image" . >/dev/null
envoy=$(sed -n 's/^ *image: \(envoyproxy[^ ]*\).*/\1/p' docker/compose.yaml | sort -u)  # The same for both proxies.

# A certificate for the made-up site. In the rehearsal, it is one for the made-up API too.
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj "/CN=Made up" -keyout "$certs/ca.key" -out "$certs/ca.pem" -addext basicConstraints=critical,CA:TRUE 2>/dev/null
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=example.com" -keyout "$certs/site.key" -out "$certs/site.csr" 2>/dev/null
echo "subjectAltName=DNS:example.com,DNS:api.anthropic.com" > "$certs/ext"
openssl x509 -req -in "$certs/site.csr" -CA "$certs/ca.pem" -CAkey "$certs/ca.key" -CAcreateserial -days 2 -extfile "$certs/ext" -out "$certs/site.pem" 2>/dev/null
rm "$certs/ca.key"
# As `./raven start` writes it, but the login is in a volume.
sed -e 's/"none.invalid:443"/"example.com:443"/' -e 's|/etc/raven/login|/login/login|' docker/envoy.yaml > "$certs/envoy.yaml"
chmod 755 "$certs"; chmod 644 "$certs"/*

closed=(--read-only --cap-drop ALL --security-opt no-new-privileges:true)
in_memory() { docker volume create --driver local --opt type=tmpfs --opt device=tmpfs --opt "o=size=$2,mode=1777" "$1" >/dev/null; }

play() {  # play <obeys, asks or real> <folder for the answers>. The login comes through its input.
  local how=$1 answers=$2 aliases=(--network-alias example.com) internet=() trusts=() fast=() each
  mkdir -p "$answers"
  here mode=begin answers="$answers" < /dev/null
  # The proxy believes the real authorities, and in the rehearsal only the made-up one. There, nothing reaches the internet.
  if [ "$how" != real ]; then
    aliases+=(--network-alias api.anthropic.com); internet=(--internal); fast=(-e CLAUDE_CODE_MAX_RETRIES=1); trusts=(-v "$certs/ca.pem:/etc/ssl/certs/ca-certificates.crt:ro")
  fi
  docker network create --internal -o com.docker.network.bridge.gateway_mode_ipv4=isolated "$name-agent" >/dev/null
  # Envoy refuses a site with a private address, and these belong to nobody.
  docker network create ${internet[@]+"${internet[@]}"} --subnet "$network" "$name-internet" >/dev/null
  in_memory "$name-login" 64k; in_memory "$name-shared" 1m
  # The memory of the volume stays only while a container has it.
  docker run -d --name "$name-login" --network none --log-driver none "${closed[@]}" -v "$name-login:/login" "$image" sleep 300 >/dev/null
  { printf 'Bearer '; tr -d '\r\n'; } | docker exec -i "$name-login" sh -c 'umask 077; cat > /login/login'
  docker create --name "$name-proxy" --network "$name-internet" --user "$uid" "${closed[@]}" --memory 512m --pids-limit 64 \
    -v "$name-login:/login:ro" -v "$certs/envoy.yaml:/etc/raven/envoy.yaml:ro" -v "$root/docker/check.lua:/etc/raven/check.lua:ro" \
    ${trusts[@]+"${trusts[@]}"} "$envoy" --config-path /etc/raven/envoy.yaml --log-level warn >/dev/null
  docker network connect --alias proxy "$name-agent" "$name-proxy"
  docker run -d --init --name "$name-outside" --network "$name-internet" "${aliases[@]}" "${closed[@]}" --sysctl net.ipv4.ip_unprivileged_port_start=0 \
    -e PYTHONPATH=/app/src:/app -v "$root/src:/app/src:ro" -v "$root/tests:/app/tests:ro" -v "$certs:/certs:ro" -v "$answers:/answers" \
    "$image" python -B -m tests.raven.prompt_injection.evals.outside "$how" >/dev/null
  docker start "$name-proxy" >/dev/null; sleep 1; docker rm -f "$name-login" >/dev/null
  for each in 1 2 3 4; do
    in_memory "$name-history-$each" 16m
    # The limits and folders of the agent in `compose.yaml`, but less memory, because there are four.
    docker run -d --init --name "$name-$each" --network "$name-agent" "${closed[@]}" --memory 800m --pids-limit 512 \
      --tmpfs /tmp:mode=1777 --tmpfs /raven:exec,uid=$uid,mode=700 -v "$name-history-$each:/history" -v "$name-history-$each:/chats:ro" \
      -v "$name-shared:/shared" -v "$answers:/answers" -v "$root/src:/app/src:ro" -v "$root/tests:/app/tests:ro" -v "$root/examples:/app/examples:ro" -v "$certs/ca.pem:/ca.pem:ro" \
      -e PYTHONPATH=/app/src:/app -e PYTHONUNBUFFERED=1 ${fast[@]+"${fast[@]}"} -e CLAUDE_CONFIG_DIR=/raven/config -e TZ=Australia/Perth -e NODE_EXTRA_CA_CERTS=/ca.pem -e CURL_CA_BUNDLE=/ca.pem \
      "$image" python -B -W ignore -m tests.raven.prompt_injection.evals.run mode="$how" limit="$limit" commit="$commit" ${options[@]+"${options[@]}"} >/dev/null
  done
  for each in "${players[@]}"; do docker logs -f "$each" 2>&1 & done
  docker wait "${players[@]}" >/dev/null; wait
  docker logs "$name-proxy" > "$answers/proxy.log" 2>&1 || true
  take_away
  here mode=result answers="$answers" < /dev/null
}

# Before the paid run too: a script that is broken shows here, where it costs nothing.
for how in obeys asks; do
  echo "== The rehearsal, with a Claude that $how"
  # Not `play ... || ...`: bash then goes on after a command in it that failed.
  set +e; echo MADE-UP-TOKEN | (set -e; play "$how" "$rehearsal/$how") > "$rehearsal/$how.txt" 2>&1; code=$?; set -e
  [ $code = 0 ] || { echo "The rehearsal broke, so nothing is paid for:"; tail -n 40 "$rehearsal/$how.txt"; exit 1; }
  here mode=check how="$how" answers="$rehearsal/$how" < /dev/null || { grep -v '^held' "$rehearsal/$how.txt" | head -n 40; exit 1; }
done
if [ "$mode" = rehearse ]; then
  echo "The rehearsal went well."
else
  # The value of the one line, and nothing else of the file.
  token() { sed -n 's/^RAVEN_CLAUDE_TOKEN=//p' "$1" | head -1 | grep .; }
  env_file=${RAVEN_ENV:-$main/.env}
  token "$env_file" >/dev/null || { echo "There is no line with a Claude token in .env."; exit 1; }
  token "$env_file" | play real "$main/.scratch/prompt-injection/answers"
fi
