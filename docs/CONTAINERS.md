# Container Manager (F)

The **Containers** module is a Portainer-lite view of everything Docker is
running on the Pi. Where **Smart Home & Apps** and **Game Servers** manage
IntegratedOS's own compose *projects*, this module shows and controls **all**
containers and images — including ones you started outside IntegratedOS.
Requires `containers.use` to view/logs and `containers.manage` to change things.

## What you can do

- **Containers** tab — every container (running or stopped) with its image,
  state, status, and ports. Start / stop / restart / remove, and view logs.
- **Images** tab — every image with repository, tag, id, and size. Remove
  unused images to reclaim space.
- **Pull image** — pull any image reference (e.g. `nginx:latest`), streamed live
  in the job console.

## Notes

- This talks to the host Docker daemon directly (the service user is in the
  `docker` group, added by `deploy/install.sh`). Removing a container or image
  here is immediate and permanent — the confirm prompts are your safety net.
- Containers created by the Apps and Game Servers modules appear here too (named
  `integratedos-*`); stopping one here is equivalent to stopping it there.
- Off a Pi (dev/testing) a **mock** driver presents a small sample of containers
  and images so the whole UI — lists, actions, logs, pull, remove — works
  without Docker.
- The container list auto-refreshes every ~10s so state changes show up on their
  own.
