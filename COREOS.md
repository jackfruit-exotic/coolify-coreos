# Coolify on immutable Linux

This fork is based on upstream stable **v4.6.0**, commit
`0becfba9113063336b09860579627fd218cb3fc4`. It retains configurable
host storage and uses the fork's scripts and image for installation and upgrades.

## Build the patched image

Once this workflow is present on the repository default branch (or this branch
is selected as the default), run **Build CoreOS fork** manually on
`feat/coreos-latest`, using
`4.6.0-coreos.1` as the image tag. Make the resulting GHCR package public before
installing, or configure Docker credentials on the host. The workflow builds
amd64 and arm64 images. Creating this workflow does not publish an image.

For a local build instead:

```sh
docker build -f docker/production/Dockerfile --build-arg COOLIFY_VERSION=4.6.0-coreos.1 \
  -t ghcr.io/jackfruit-exotic/coolify-coreos:4.6.0-coreos.1 .
```

## Provision the host

Provision Docker Engine, Docker Compose v2 or newer, an enabled OpenSSH server,
and `curl`, `wget`, `git`, `jq`, and `openssl` using your OS provisioning process
(for example Ignition). The installer refuses to invoke a package manager on
Fedora CoreOS or Flatcar when prerequisites are missing. Docker must be usable
through `/var/run/docker.sock`; Podman is not a substitute for this installation.

Choose an absolute writable host directory, such as `/var/lib/coolify`. Paths
with whitespace, shell syntax, traversal components, or system directories such
as `/etc` are rejected. The setting is instance-wide and also applies to
managed servers; provision the same base path on those hosts.

## Install and maintain

After publishing or building the image:

```sh
curl -fsSL https://raw.githubusercontent.com/jackfruit-exotic/coolify-coreos/feat/coreos-latest/scripts/install.sh -o install.sh
sudo env BASE_CONFIG_PATH=/var/lib/coolify bash install.sh 4.6.0-coreos.1
```

`BASE_CONFIG_PATH`, `COOLIFY_IMAGE` (repository without tag), and
`COOLIFY_SOURCE_URL` (repository asset root containing scripts under `scripts/`)
are retained in the installation's `source/.env`. Script downloads come from
the fork; version discovery and helper images still use upstream. Override the
image/source settings for another fork. Automatic application updates default
to disabled: publish and select each patched image explicitly.

For a manual update, keep the same base path and pass an already-published tag:

```sh
sudo env BASE_CONFIG_PATH=/var/lib/coolify bash /var/lib/coolify/source/upgrade.sh 4.6.0-coreos.2
```

Back up the database and storage before upgrading an existing installation.
Changing the base path does not migrate existing files or remote resources.
The PostgreSQL major-version maintenance script accepts the same environment
setting and remains a separately invoked operation.

## Verification

Run `python3 tests/Scripts/coreos-portability-test.py` for isolated PHP helper,
Compose rendering, and mocked upgrade checks. These checks make no host Docker
or package-manager changes. Run the normal PHP suite and a disposable CoreOS
installation before deploying to production.
