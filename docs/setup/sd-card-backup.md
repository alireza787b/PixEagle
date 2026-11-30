# Raspberry Pi SD-card backup and clone

PixEagle includes a Linux-only, offline SD workflow for making a private board
snapshot and cloning it to another card. It creates a raw image, verifies its
checksum, makes a separate PiShrink copy, compresses that copy, and verifies a
restore by reading the written bytes back. It never overwrites the raw image.

The entry point is:

```bash
cd ~/PixEagle
tools/pixeagle-sd.sh list
```

Install the host tools once on Ubuntu/Debian:

```bash
sudo apt update
sudo apt install -y parted gzip pigz xz-utils udev e2fsprogs util-linux
```

## Back up a card

Shut down the Pi cleanly and remove its SD card. Insert it into the reader,
close file-manager windows that opened its partitions, and use a different
filesystem for the output. Keep at least three times the card capacity free:

```bash
tools/pixeagle-sd.sh backup ~/Pi-images/pixeagle-$(date +%Y%m%d-%H%M%S)
```

The command lists whole disks and marks internal disks as protected. Type the
complete removable device path, review the model and serial, then type
`BACKUP`. It unmounts only the selected card, refuses protected mounts and
device identity changes, and preserves the raw image if a later compression
step fails. The first run downloads the pinned PiShrink commit and verifies its
SHA-256 before executing it. The output contains `MANIFEST.json`, raw and
shrunk `.img` files, `.sha256` sidecars and an `.img.xz` archive.

Verify an archive without writing a card:

```bash
tools/pixeagle-sd.sh verify ~/Pi-images/pixeagle-*/pixeagle-full-shrunk.img.xz
sha256sum -c ~/Pi-images/pixeagle-*/pixeagle-full-shrunk.img.xz.sha256
```

The image contains credentials, keys, logs, model state and network settings.
Store it encrypted and keep it out of public repositories. It is a private
installation snapshot, not a factory image or a release artifact.

## Clone a card

Insert a destination card and confirm it is the intended removable device:

```bash
tools/pixeagle-sd.sh restore \
  ~/Pi-images/pixeagle-*/pixeagle-full-shrunk.img.xz
```

The command checks the archive checksum and decompressed size before listing the
destination. It refuses a card that is too small, asks for the exact
`ERASE /dev/sdX` confirmation, unmounts it, writes the image, and verifies the
bytes read back. Eject the reader before booting the clone. Do not boot the
original and clone together until hostname, SSH host identity, credentials and
any fixed network identity have been changed.

To resume a raw image that was created but not shrunk:

```bash
tools/pixeagle-sd.sh shrink ~/Pi-images/pending/pixeagle-full.img
```

The wrapper uses only the Python standard library and the pinned PiShrink
script. Raspberry Pi Imager can also restore the verified `.img` file; select
the image, select the destination card, and verify the destination before
writing. The workflow does not claim that a cloned board is safe for flight;
repeat the board-specific service, network, camera, Pixhawk and command-blocked
acceptance checks.

## Standalone desktop cloner

The auxiliary graphical cloner lives in `tools/sd_clone/` and launches through
`tools/pixeagle_sd_clone.py`. It is a separate portable tool, not a PixEagle
runtime dependency, PX4 command path, or source of public SD images. It provides
the Create Image, Prepare Image, and Write Image workflow with progress, speed,
elapsed time, and estimated remaining time. The Ubuntu build uses UDisks2 to
unmount and open the selected card. Windows and macOS builds reuse the
cross-platform inventory and safety checks in `tools/sd_cloner/`; Windows
includes single-disk PowerShell results and USB-attached card readers.

From a checkout with Tkinter installed, start it with:

```bash
PYTHONPATH=. python3 tools/pixeagle_sd_clone.py
```

On Linux the Prepare Image tab can fit Raspberry Pi images to smaller cards with
the pinned PiShrink script, or compress them to `.img.xz`. Windows and macOS
support compression only. The app checks image size before writing, requires an
explicit confirmation before erasing a spare card, rechecks card identity, and
verifies written bytes by reading them back. Raw images and `.sha256` sidecars
are retained. The app remembers recent paths in
`~/.config/pixeagle-sd-clone/recent.json`.

GitHub Actions builds native bundles from the source tree: a Linux `tar.gz`
with an ELF launcher, a Windows `zip` containing an admin-prompt `exe`, and
macOS `.app` zips for Intel and Apple Silicon. Builds run on the `sd-cloner-v*`
tag namespace only. The release assets use the `pixeagle-sd-cloner-` prefix and
include a combined `pixeagle-sd-cloner-<tag>-SHA256SUMS.txt`; ordinary `v*`
PixEagle releases do not receive these assets. Pull requests and manual runs
produce CI artifacts without publishing a release.

CI proves only that each bundle builds and passes focused software checks. It
does not prove a real card write, bootability, target-OS compatibility, hardware
qualification, or that a cloned board is safe for flight. Windows binaries are
unsigned and may trigger SmartScreen. macOS binaries are unsigned and Gatekeeper
handling remains an operator responsibility. Never attach a captured image,
`MANIFEST.json`, credential file, or private snapshot to a release; the release
helper fails the build if those files appear in the package tree.
