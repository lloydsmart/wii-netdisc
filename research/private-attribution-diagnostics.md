# Private selector attribution diagnostics

[Accepted ADR 0012](../docs/decisions/0012-private-attribution-diagnostics.md)
permits the owner and the authorised Codex session to diagnose **one separately
approved pair**. These are proposed Bash commands for a later execution on
the local Linux Docker host. Review the tooling revision, these commands,
the environment and scratch location first. Provisioning and retrieval need
authorisation before the preparation blocks. The measured build needs a
subsequent explicit approval of the populated plan.

## Environment and private scratch

Read-only Docker inspection on 30 November 2026 returned the requested repo
digest, image ID `sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b`
and platform `linux/amd64`. The plan uses a derivative by its actual image ID.
Its package inventory, host kernel, user namespace, mounts and scratch paths
can differ from Actions. The toolchain retains the historical
`/home/runner/work/_temp/dip-sizing/devkitARM` spelling.

Use one Bash session in the repository. Supply the full independently reviewed
tooling commit to the prompt. The owner on this host is UID/GID 1000:1000.
Use local, persistent, executable storage with ordinary Linux bind-mount
ownership and inode identity. The exclusive directory creation reserves this
pair's location. Keep the plan, both input archives and all evidence there.

```bash
set -euo pipefail
set -C
umask 077
read -rp 'Reviewed tooling commit: ' diag_rev
[[ $diag_rev =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse "$diag_rev^{commit}")" = "$diag_rev"
diag_measured=e4e47eba2468d4fc9657c1122475fa0e4e04b580
git diff --exit-code "$diag_measured" "$diag_rev" -- \
  research/experimental_selector/integration.patch tests/native_selector/fixture.c
diag_base=ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
diag_root="$HOME/.local/state/wii-netdisc/adr0012-pair-001"
diag_ev="$diag_root/evidence"
diag_inputs="$diag_ev/dip-sizing-inputs"
diag_temp=/home/runner/work/_temp
test "$(id -u):$(id -g)" = 1000:1000
mkdir -p "$(dirname "$diag_root")"
mkdir -m 700 "$diag_root"
mkdir -m 700 "$diag_ev" "$diag_inputs" "$diag_root/replays"
check_scratch() {
  git --no-replace-objects show "$diag_rev:scripts/local_attribution_scratch.py" |
    python3 -I - "$1" "$diag_measured" "$diag_root" "$diag_ev" "$diag_inputs"
}
check_scratch layout
docker image inspect "$diag_base" >"$diag_root/base-inspect.json"
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}} {{.Id}}' "$diag_base")" = \
  "linux/amd64 sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"
docker version >"$diag_root/docker-version.txt"

export_project() {
  git --no-replace-objects archive --format=tar "$1" -- \
    scripts/attribution_{archive,elf,map,publication,reproduction}.py \
    scripts/experimental_{adapter,selector,dip_build,dip_evidence,dip_flow,dip_inspect}.py \
    scripts/{dip_footprint,stock_dip_build,local_attribution_diagnostics,local_attribution_scratch,selector_footprint_attribution}.py \
    research/{selector-footprint-inventory.json,private-attribution-diagnostics.md} \
    research/experimental_selector/integration.patch tests/native_selector/fixture.c >"$2"
  test "$(git get-tar-commit-id <"$2")" = "$1"
}
export_project "$diag_rev" "$diag_root/build-project.tar"
```

## Provision and retrieve after preparation approval

Only the disposable image build installs packages. It uses an empty build
context and the pinned cached base. The retrieval container gets a single
writable directory and network access to the two pinned public sources.
Both preparation exits are written to private logs. Docker writes its image ID
in a fresh 0700 directory under the scratch root. After verifying the ID and
platform, the host hard-links the sealed file to its final name. A failed
command leaves the candidate and any logs in scratch for inspection.

```bash
set -euo pipefail
set -C
umask 077
record_step() (
  local step_log=$1 step_rc=0
  shift
  check_scratch layout || exit 1
  [[ ! -e "$diag_root/plan.json" && ! -L "$step_log" && ! -e "$step_log" ]] || exit 1
  set -C
  exec >"$step_log" 2>&1 || exit 1
  chmod 400 -- "$step_log" || exit 1
  "$@" || step_rc=$?
  echo "local exit $step_rc"
  exit "$step_rc"
)
check_scratch layout
[[ ! -e "$diag_inputs/image.id" && ! -L "$diag_inputs/image.id" ]]
diag_iid_dir=$(mktemp -d "$diag_root/image-id.XXXXXXXX")
diag_candidate="$diag_iid_dir/image.id"
record_step "$diag_inputs/provision.log" docker build --platform linux/amd64 \
  --pull=false --iidfile "$diag_candidate" - <<'DOCKERFILE'
FROM ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
RUN apt-get -o Acquire::Retries=2 update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates curl git python3 g++ make binutils libfl2 libelf1t64 libmpc3 libmpfr6 libgmp10 zlib1g
DOCKERFILE
diag_image=$(python3 - "$diag_candidate" <<'IDENTITY'
from pathlib import Path
import re
import sys

identity = Path(sys.argv[1]).read_bytes()
if not re.fullmatch(rb"sha256:[0-9a-f]{64}\n?", identity):
    sys.exit("Invalid image ID from Docker")
print(identity.decode("ascii").rstrip())
IDENTITY
)
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}} {{.Id}}' "$diag_image")" = "linux/amd64 $diag_image"
chmod 400 "$diag_candidate"
ln -T -- "$diag_candidate" "$diag_inputs/image.id"
docker image inspect "$diag_image" >"$diag_root/provisioned-inspect.json"

diag_run=(docker run --rm --pull=never --platform linux/amd64 --read-only
  --user 1000:1000 --cap-drop=ALL --security-opt=no-new-privileges
  --log-driver=none --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777
  -e HOME=/tmp -e PATH=/usr/bin:/bin -e TZ=UTC -e LC_ALL=C)
record_step "$diag_inputs/retrieve.log" "${diag_run[@]}" --network=bridge \
  --mount "type=bind,src=$diag_inputs,dst=/inputs" -w /inputs -i "$diag_image" bash -seuC <<'RETRIEVE'
umask 077
src=33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7
git init -q d2x
git -C d2x fetch --depth=1 --no-tags https://github.com/wiidev/d2x-cios.git "$src"
test "$(git --no-replace-objects -C d2x show -s --format='%H %T %ct' "$src")" = \
  "$src b8e661b6535beb1d777ac21d25d25623bb5f0668 1742677801"
git --no-replace-objects -C d2x archive --format=tar -o /inputs/selected.tar "$src" \
  source/cios-lib source/dip-plugin stripios_src
release=https://github.com/Leseratte10/compile-devkitARM-r32/releases/download/2020-02-20
curl -fLsS --retry 2 --connect-timeout 15 --max-time 90 \
  "$release/devkitARM-r32-linux_debian-buster.tar.gz" -o r32.tar.gz
sha256sum -c <<'PINS'
b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c  selected.tar
7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6  r32.tar.gz
PINS
uname -a >uname.txt
uname -r >kernel.txt
dpkg-query -W >packages.txt
cat /etc/os-release >os-release.txt
chmod 400 uname.txt kernel.txt packages.txt os-release.txt
RETRIEVE
```

## Freeze the plan and obtain one-build approval

The snapshot covers these execution commands as well as the imported
project code. Record the actual derived image, package list, kernel, step
logs and both directory identities. The host checks the canonical 0700 scratch
root and its two sibling directories before it opens invocation logs or launches
a container. Preparation creates each log exclusively and writes the exit
status through the same open descriptor. The sealed preparation records have mode 0400. Retain these bytes for every replay.

```bash
set -euo pipefail
set -C
umask 077
check_scratch layout
python3 - "$diag_root" "$diag_rev" "$diag_measured" "$diag_base" <<'PLAN'
import hashlib, json, os, sys
from pathlib import Path
root, rev, measured, base = sys.argv[1:]
root = Path(root)
evidence = root / "evidence"
inputs = evidence / "dip-sizing-inputs"
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
info = evidence.stat()
output = (root/"replays").stat()
plan = dict(tooling=rev, measured=measured, base=base, platform="linux/amd64",
            image=(inputs/"image.id").read_text().strip(), uid=os.getuid(), gid=os.getgid(),
            scratch=str(root), evidence_identity=[info.st_dev, info.st_ino],
            output_identity=[output.st_dev, output.st_ino],
            kernel=(inputs/"kernel.txt").read_text().strip(), packages=digest(inputs/"packages.txt"),
            snapshot=digest(root/"build-project.tar"))
for name in ("provision.log", "retrieve.log"):
    if (inputs/name).read_bytes().splitlines()[-1] != b"local exit 0":
        raise ValueError("unsuccessful preparation")
for name in ("provision.log", "retrieve.log", "uname.txt", "os-release.txt", "image.id"):
    plan[name] = digest(inputs/name)
with (root/"plan.json").open("x") as output:
    print(json.dumps(plan, sort_keys=True), file=output)
PLAN
sha256sum "$diag_root/plan.json"
```

The owner reviews the populated plan, ID, digests and private preparation
outcomes. The approval must explicitly name **one local matched build**,
its tooling SHA and the SHA-256 of the exact plan bytes. Enter the owner's
`approve-one-local-pair/<tooling-sha>/<plan-sha256>` only after that decision.
The program exclusively creates and fsyncs `evidence/consumed.json` and
fsyncs its parent before preparation or either recipe. A crash, overflow,
failed check or lost completion record leaves the approval spent.

## Execute the approved pair

The host selects the image by the ID in the plan. Each invocation mounts a
fresh export of the reviewed files and its archive read-only. Only the named
mounts enter the container. The host home, repository metadata, credentials,
signing keys, agent sockets and Docker socket stay on the host.

```bash
set -euo pipefail
set -C
umask 077
plan_image() {
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$diag_root/plan.json"
}
mount_snapshot() {
  diag_export=$(mktemp -d "$diag_root/project.XXXXXXXX")
  tar -xf "$1" -C "$diag_export"
  diag_mounts=(--network=none -e "NETDISC_SCRATCH=$diag_root" --mount "type=bind,src=$diag_export,dst=/project,readonly"
    --mount "type=bind,src=$1,dst=/contract/project.tar,readonly"
    --mount "type=bind,src=$diag_root/plan.json,dst=/contract/plan.json,readonly" -w /project)
}
check_scratch planned
read -rp 'Explicit one-pair approval: ' diag_approval
diag_plan_hash=$(sha256sum "$diag_root/plan.json" | cut -d' ' -f1)
test "$diag_approval" = "approve-one-local-pair/$diag_rev/$diag_plan_hash"
diag_snap_hash=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["snapshot"])' "$diag_root/plan.json")
echo "$diag_snap_hash  $diag_root/build-project.tar" | sha256sum -c
mount_snapshot "$diag_root/build-project.tar"
check_scratch planned
diag_log=$(mktemp "$diag_root/build-invocation.XXXXXXXX")
diag_rc=0
"${diag_run[@]}" "${diag_mounts[@]}" --mount "type=bind,src=$diag_ev,dst=$diag_temp" \
  --mount "type=bind,src=$diag_inputs,dst=$diag_temp/dip-sizing-inputs,readonly" \
  --mount "type=bind,src=$diag_root/replays,dst=/diagnostics,readonly,bind-recursive=disabled" \
  "$(plan_image)" python3 -B -m scripts.local_attribution_diagnostics build "$diag_approval" \
  >|"$diag_log" 2>&1 || diag_rc=$?
echo "Local build process exit $diag_rc"
```

Inside the 0700 evidence boundary, the paired builder uses the historical
creation mask for its compiler outputs. Its preparation log records the
actual tool and package versions, and its journals and logs distinguish
input verification, stock and selector stages. The completed driver records
its exit and journal digest. Exit 1 can accompany an expected link overflow.
The build sees the replay directory through a read-only bind solely to verify
its identity. Both operations check the backing mount roots. Replay rejects a
writable child mount anywhere in the evidence tree. Inspect the retained
journal to establish what happened. Keep partial files
and the consumption record after an interruption.

## Replay without compilation

Use the reviewed collector commit, which can differ from the build commit.
Reuse the Bash variables and functions above. In a later shell restore those
definitions and paths from this runbook and the retained plan, from the repository root. Start replay
after the build process has stopped. A shared directory lock excludes an active build. Both the original evidence and its inputs
are mounted read-only. The sole writable persistent mount is the sibling
0700 replay directory. The collector can query the pinned inspection tools.
Each call creates a new private directory with collector and build identities,
a chained traceback on failure, or a private comparison on success. Before
comparison it rechecks both preparation logs, their success footers, the
package list, kernel, image ID, OS release and uname records against the
original plan. A changed record is identified in that replay's private log.

```bash
set -euo pipefail
set -C
umask 077
check_scratch planned
read -rp 'Reviewed collector commit: ' diag_collector
[[ $diag_collector =~ ^[0-9a-f]{40}$ ]]
diag_collector_dir=$(mktemp -d "$diag_root/collector.XXXXXXXX")
diag_tar="$diag_collector_dir/project.tar"
export_project "$diag_collector" "$diag_tar"
diag_digest=$(sha256sum "$diag_tar" | cut -d' ' -f1)
mount_snapshot "$diag_tar"
check_scratch planned
diag_log=$(mktemp "$diag_root/replay-invocation.XXXXXXXX")
diag_rc=0
"${diag_run[@]}" "${diag_mounts[@]}" \
  --mount "type=bind,src=$diag_ev,dst=$diag_temp,readonly,bind-recursive=disabled" \
  --mount "type=bind,src=$diag_root/replays,dst=/diagnostics,bind-recursive=disabled" \
  "$(plan_image)" python3 -B -m scripts.local_attribution_diagnostics replay "$diag_collector" "$diag_digest" \
  >|"$diag_log" 2>&1 || diag_rc=$?
echo "Local replay process exit $diag_rc"
```

The local journal begins with `local-build`. Comparisons begin with
`local-replay`. Neither is eligible for hosted publication. Keep raw logs,
maps, binaries, journals, comparison details and diagnoses within the owner
and authorised session boundary. Retain the private tree and the derived
image through investigation. Agree cleanup separately. An additional pair
needs fresh approval.
