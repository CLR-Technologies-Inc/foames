The computer FoaMES needs depends on what you run it for. This page gives the minimum and recommended hardware for a development bench and for a small single-server site, and the figures behind them.

## At a glance

| Setup | CPU | Memory | Free disk | Operating system |
| --- | --- | --- | --- | --- |
| Development bench ([Tutorial 1](Tutorial-1-Install-FoaMES) or the [Docker dev bench](https://github.com/CLR-Technologies-Inc/foames/blob/main/docs/dev-bench.md)) | Any recent 64-bit processor | 4 GB free | 5 GB (about 10 GB with ERPNext) | Linux, macOS, or Windows with WSL2 |
| Single-server site, minimum | 2 cores (2 vCPUs) | 4 GB | 20 GB | 64-bit Linux on x86-64 or Arm (Ubuntu 24.04 is tested) |
| Single-server site, recommended | 2 cores or more | 8 GB or more | 20 GB or more | 64-bit Linux on x86-64 or Arm (Ubuntu 24.04 is tested) |

Both processor families work: CI builds and runs the single-server stack on x86-64 and on 64-bit Arm.

## Single-server site

A single-server site runs every part of FoaMES on one machine: the Frappe web server, a background worker, the scheduler, MariaDB, two Redis instances (cache and queue) and nginx in front. The figures below were measured in CI on the single-server demo stack ([pull request #274](https://github.com/CLR-Technologies-Inc/foames/pull/274)), with the coffee example's records loaded and the site idle after a reset.

| Service | Memory at idle | Memory limit |
| --- | --- | --- |
| Web (Frappe) | 180 to 210 MiB | 1,500 MiB |
| MariaDB | about 175 MiB | 1,024 MiB |
| Worker | about 44 MiB | 768 MiB |
| Scheduler | about 44 MiB | 384 MiB |
| Redis cache | about 10 MiB | 320 MiB |
| Redis queue | about 6 MiB | 256 MiB |
| nginx | about 3 MiB | 128 MiB |
| **Total** | **about 0.5 GB** | **about 4.3 GB** |

The demo adds a reset service (512 MiB limit) and a tunnel connector (128 MiB limit), which bring its limits to about 4.9 GB.

What the figures mean for a purchase or a cloud instance:

- **Memory.** 4 GB holds the site at idle with room for normal use. Under load each service can grow to its limit, and the limits add up to more than 4 GB, so 8 GB gives every service its full allowance with memory to spare for the operating system and the disk cache. Add swap on a 4 GB machine.
- **CPU.** Two cores serve the web server, worker and database together. Report generation, OEE roll-ups and image builds run faster with more.
- **Disk.** 20 GB covers the operating system, the container images, the database and uploaded files. A solid-state disk keeps MariaDB responsive. Plan more for long machine-event histories and large attachments.
- **Network.** Outbound internet access during installation, to fetch the code and images. A reverse proxy or tunnel in front of nginx publishes the site.

## Growing past one server

These figures size a demo, an evaluation or a small pilot. Size a plant installation from its number of users, its number of machines and the rate at which they send events.

1. **Scale up first.** Add memory, CPU cores and Frappe web workers to the single server as load grows. This is the simplest step and covers most growth.
2. **Scale out for capacity or failover.** Run two or more web servers behind a load balancer, all sharing one MariaDB database, one Redis pair and one file store.
3. **Protect the database separately.** Give MariaDB its own standby or replica, because a load balancer spreads web traffic and leaves the single database as the part that must stay up.

For machine gateways on the plant floor, see [Run the gateways in production](How-to-Run-the-gateways-in-production).
