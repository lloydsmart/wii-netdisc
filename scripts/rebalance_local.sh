#!/usr/bin/env bash
# Invoke the copy at the independently reviewed merged revision as documented in the runbook.
set -euo pipefail
set -C
umask 077

mode=$1
rev=$2
shift 2
[[ $rev =~ ^[0-9a-f]{40}$ ]]
test "$(git --no-replace-objects rev-parse "$rev^{commit}")" = "$rev"
git --no-replace-objects rev-list --first-parent refs/remotes/origin/develop |
  awk -v rev="$rev" '$0 == rev { found = 1 } END { exit !found }'
measured=e4e47eba2468d4fc9657c1122475fa0e4e04b580
git --no-replace-objects diff --quiet "$measured" "$rev" -- research/experimental_selector/integration.patch tests/native_selector/fixture.c
root="$HOME/.local/state/wii-netdisc/adr0013-pair-001"
ev="$root/evidence"
inputs="$ev/dip-sizing-inputs"
temp=/home/runner/work/_temp
image=sha256:e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167

check_host() {
  git --no-replace-objects show "$rev:scripts/local_attribution_scratch.py" |
    python3 -I - "$1" "$measured" "$root" "$ev" "$inputs"
}

run=(docker run --rm --pull=never --platform linux/amd64 --read-only
  --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges
  --hostname adr0013 --log-driver=none --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777
  -e HOME=/tmp -e PATH=/usr/bin:/bin -e TZ=UTC -e LC_ALL=C)

record() (
  local dest=$1
  shift
  check_host layout
  exec >"$dest" 2>&1
  chmod 400 "$dest"
  local result=0
  "$@" || result=$?
  echo "local exit $result"
  exit "$result"
)

export_project() {
  git --no-replace-objects archive --format=tar "$rev" -- \
    scripts/attribution_{archive,elf,map,publication,reproduction}.py \
    scripts/experimental_{adapter,selector,dip_build,dip_evidence,dip_flow,dip_inspect}.py \
    scripts/{dip_footprint,stock_dip_build,local_attribution_diagnostics,local_attribution_scratch,selector_footprint_attribution}.py \
    scripts/rebalance_{layout.py,pair.py,local.py,local.sh} research/dip-rebalance-sizing.md \
    research/selector-footprint-inventory.json research/experimental_selector/integration.patch tests/native_selector/fixture.c
}

if [[ $mode == prepare ]]; then
  [[ ( $# == 2 || $# == 4 ) && -n $1 && -n $2 && $1 != "$2" ]]
  ca_mount=()
  bundle_pin=default
  if [[ $# == 4 ]]; then
    [[ $4 =~ ^[0-9a-f]{64}$ && -f $3 && -r $3 ]]
    IFS= read -r -d '' bundle < <(realpath -ez -- "$3")
    # Reject characters that can change Docker's CSV mount specification.
    [[ $bundle != *','* && $bundle != *'"'* && ! $bundle =~ [[:cntrl:]] ]]
    bundle_pin=$4
    test "$(sha256sum < "$bundle")" = "$bundle_pin  -"
    ca_mount=(--mount "type=bind,src=$bundle,dst=/run/retrieval-ca.pem,readonly,bind-recursive=disabled")
  fi
  test "$(id -u)" != 0
  test "$(realpath -m "$root")" = "$root"
  mkdir -p "$(dirname "$root")"
  mkdir -m 700 "$root"
  mkdir -m 700 "$ev" "$inputs" "$root/replays" "$root/project"
  check_host layout
  export_project >"$root/project.tar"
  test "$(git get-tar-commit-id <"$root/project.tar")" = "$rev"
  tar -xf "$root/project.tar" -C "$root/project"

  # Image reuse only. A different image or an install requires an amended preparation plan.
  docker version >"$inputs/docker-version.txt"
  docker image inspect "$image" >"$inputs/image-inspect.json"
  record "$inputs/provision.log" python3 - "$inputs/image-inspect.json" "$image" <<'IMAGE'
import json, sys
with open(sys.argv[1]) as stream:
    item, = json.load(stream)
if (item['Id'], item['Os'], item['Architecture']) != (sys.argv[2], 'linux', 'amd64'):
    sys.exit(1)
IMAGE
  echo "$image" >"$inputs/image.id"
  record "$inputs/retrieve.log" "${run[@]}" --network=bridge --mount "type=bind,src=$inputs,dst=/inputs" \
    "${ca_mount[@]}" -w /inputs -i "$image" bash -seuC -- "$bundle_pin" <<'RETRIEVE'
umask 077
rev=33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7
git init -q d2x
git -C d2x fetch --depth=1 --no-tags https://github.com/wiidev/d2x-cios.git "$rev"
test "$(git --no-replace-objects -C d2x show -s --format='%H %T %ct' "$rev")" = \
  "$rev b8e661b6535beb1d777ac21d25d25623bb5f0668 1742677801"
git --no-replace-objects -C d2x archive --format=tar -o /inputs/selected.tar "$rev" source/cios-lib source/dip-plugin stripios_src
ca_args=()
if [[ $1 == default ]]; then
  echo 'release download trust: default'
else
  # Use one private snapshot for verification and curl, even if the host file changes.
  cp /run/retrieval-ca.pem /tmp/retrieval-ca.pem
  printf '%s  /tmp/retrieval-ca.pem\n' "$1" | sha256sum -c -
  python3 - "$1" <<'TRUST'
import hashlib, re, ssl, sys
from pathlib import Path

standard = Path("/etc/ssl/certs/ca-certificates.crt").read_bytes()
bundle = Path("/tmp/retrieval-ca.pem").read_bytes()
if not standard or not bundle.startswith(standard):
    sys.exit("bundle differs from image roots")
pem = bundle[len(standard):].strip()
if not re.fullmatch(rb"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----", pem):
    sys.exit("expected one additional PEM certificate")
root = ssl.PEM_cert_to_DER_cert(pem.decode("ascii"))
context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
context.load_verify_locations(cadata=pem.decode("ascii"))
if context.get_ca_certs(binary_form=True) != [root]:
    sys.exit("expected an additional CA certificate")
image_trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
image_trust.load_verify_locations(cadata=standard.decode("ascii"))
if root in image_trust.get_ca_certs(binary_form=True):
    sys.exit("additional CA is already in image trust")
print("release download trust: supplemental", "bundle-sha256", sys.argv[1],
      "root-der-sha256", hashlib.sha256(root).hexdigest())
TRUST
  ca_args=(--cacert /tmp/retrieval-ca.pem)
fi
url=https://github.com/Leseratte10/compile-devkitARM-r32/releases/download/2020-02-20
curl -q -fLsS --proto =https --proto-redir =https "${ca_args[@]}" --retry 2 --connect-timeout 15 --max-time 90 "$url/devkitARM-r32-linux_debian-buster.tar.gz" -o r32.tar.gz
sha256sum -c <<'PINS'
b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c  selected.tar
7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6  r32.tar.gz
PINS
uname -a >uname.txt
uname -r >kernel.txt
cat /etc/os-release >os-release.txt
dpkg-query -W >packages.txt
for program in git g++ make python3 ldd; do "$program" --version; done >tools.txt
RETRIEVE
  check_host layout
  git --no-replace-objects show "$rev:scripts/local_attribution_scratch.py" |
    python3 -I - export "$rev" "$root/project" "$root/project.tar"
  PYTHONPATH="$root/project" python3 -BsP -m scripts.rebalance_local freeze "$root" "$rev" "$1" "$2"
  sha256sum "$root/plan.json"
  exit
fi

[[ $# == 2 && ( $mode == build || $mode == review ) ]]
check_host layout
# Re-derive the export from the actual commit, including the host launcher.
export_project | cmp - "$root/project.tar"
git --no-replace-objects show "$rev:scripts/local_attribution_scratch.py" |
  python3 -I - export "$rev" "$root/project" "$root/project.tar"
PYTHONPATH="$root/project" python3 -BsP -m scripts.rebalance_local preflight "$root" "$rev" "$mode" "$1" "$2"
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}} {{.Id}}' "$image")" = "linux/amd64 $image"
mounts=(--network=none -e "NETDISC_SCRATCH=$root"
  --mount "type=bind,src=$root/project,dst=/project,readonly,bind-recursive=disabled"
  --mount "type=bind,src=$root/project.tar,dst=/contract/project.tar,readonly"
  --mount "type=bind,src=$root/plan.json,dst=/contract/plan.json,readonly" -w /project)
if [[ $mode == build ]]; then
  log=$(mktemp "$root/build-invocation.XXXXXXXX")
  "${run[@]}" "${mounts[@]}" --mount "type=bind,src=$ev,dst=$temp,bind-recursive=disabled" \
    --mount "type=bind,src=$inputs,dst=$temp/dip-sizing-inputs,readonly,bind-recursive=disabled" \
    --mount "type=bind,src=$root/replays,dst=/diagnostics,readonly,bind-recursive=disabled" \
    "$image" python3 -B -m scripts.rebalance_local build "$1" "$2" >|"$log" 2>&1
else
  "${run[@]}" "${mounts[@]}" --mount "type=bind,src=$ev,dst=$temp,readonly,bind-recursive=disabled" \
    --mount "type=bind,src=$root/replays,dst=/diagnostics,bind-recursive=disabled" \
    -it "$image" python3 -B -m scripts.rebalance_local review "$1" "$2"
fi
