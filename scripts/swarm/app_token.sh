#!/usr/bin/env bash
# Mint a GitHub App installation token for one swarm role (engineering-ready PRD PL-16).
#
#   scripts/swarm/app_token.sh builder      -> mandate-builder    (push, open PRs, merge into develop)
#   scripts/swarm/app_token.sh challenger   -> mandate-challenger (Approve or findings on a head)
#   scripts/swarm/app_token.sh lab          -> mandate-lab (App 5832212), the one bypass actor of
#                                              the sandbox rulesets, for the one journey that plays
#                                              the admin override the sweep exists to catch
#
# Each role reads only its own folder, ~/.mandate/secrets/build/<app>/ (app-id,
# installation-id, private-key.pem). The runner's folder is never read here: only the
# runner posts mandate/build-verified.
#
# The token is scoped to the repos the swarm builds (mandate, mandate-control-tower), so
# a swarm role cannot write to mandate-verify or mandate-meta even though the App is
# installed org-wide. It goes to stdout only, for one process (git or gh); it is never
# written to disk or logged. Tokens last one hour; callers mint a fresh one per use.
set -euo pipefail

role="${1:-}"
lab_app_id="5832212"
lab_org="drivestream-lab"
lab_repos='["mandate-sandbox-meta","mandate-sandbox-svc"]'

b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

app_jwt() { # app id, key path
  local now header payload signature
  now="$(date +%s)"
  header="$(printf '{"alg":"RS256","typ":"JWT"}' | b64url)"
  payload="$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' "$((now - 60))" "$((now + 540))" "$1" | b64url)"
  signature="$(printf '%s.%s' "$header" "$payload" | openssl dgst -sha256 -sign "$2" -binary | b64url)"
  printf '%s.%s.%s' "$header" "$payload" "$signature"
}

case "$role" in
  builder | challenger)
    app="mandate-$role"
    secrets_root="${MANDATE_BUILD_SECRETS_DIR:-$HOME/.mandate/secrets/build}"
    dir="$secrets_root/$app"
    for f in app-id installation-id private-key.pem; do
      if [[ ! -r "$dir/$f" ]]; then
        echo "app_token.sh: $dir/$f is missing or unreadable" >&2
        exit 1
      fi
    done
    app_id="$(tr -d '[:space:]' <"$dir/app-id")"
    installation_id="$(tr -d '[:space:]' <"$dir/installation-id")"
    key_path="$dir/private-key.pem"
    repos_json="${MANDATE_SWARM_REPOS_JSON:-[\"mandate\",\"mandate-control-tower\"]}"
    ;;
  lab)
    # Only ~/.mandate/secrets/lab/ is read, never build/. The repositories are fixed.
    app="mandate-lab"
    dir="${MANDATE_LAB_SECRETS_DIR:-$HOME/.mandate/secrets/lab}"
    keys=("$dir"/mandate-lab.*.private-key.pem)
    if [[ ${#keys[@]} -ne 1 || ! -r "${keys[0]}" ]]; then
      echo "app_token.sh: expected exactly one readable mandate-lab key in $dir" >&2
      exit 1
    fi
    app_id="$lab_app_id"
    key_path="${keys[0]}"
    repos_json="$lab_repos"
    installations="$(
      curl -fsS \
        -H "Authorization: Bearer $(app_jwt "$app_id" "$key_path")" \
        -H "Accept: application/vnd.github+json" \
        -H "X-GitHub-Api-Version: 2022-11-28" \
        "https://api.github.com/app/installations?per_page=100"
    )" || {
      echo "app_token.sh: GitHub refused to list the installations of $app" >&2
      exit 1
    }
    installation_id="$(
      printf '%s' "$installations" | LAB_ORG="$lab_org" python3 -I -c '
import json, os, sys
found = [i["id"] for i in json.load(sys.stdin) if i["account"]["login"] == os.environ["LAB_ORG"]]
if len(found) != 1:
    sys.exit(1)
print(found[0])'
    )" || {
      echo "app_token.sh: $app is not installed exactly once on $lab_org" >&2
      exit 1
    }
    ;;
  *)
    echo "usage: app_token.sh builder|challenger|lab" >&2
    exit 2
    ;;
esac

response="$(
  curl -fsS -X POST \
    -H "Authorization: Bearer $(app_jwt "$app_id" "$key_path")" \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    -d "{\"repositories\":$repos_json}" \
    "https://api.github.com/app/installations/$installation_id/access_tokens"
)" || {
  echo "app_token.sh: GitHub refused a token for $app" >&2
  exit 1
}

printf '%s' "$response" | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["token"])'
