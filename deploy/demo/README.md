# Public demo

This folder runs the public FoaMES demo at [demo.foames.ai](https://demo.foames.ai): a working
FoaMES site that anyone can open with one shared login, loaded with the records of the
[coffee example](../../examples/coffee/README.md). The coffee replay tells the story of one
fictional lot from land to cup; the demo lets a visitor open the same plot, crop seasons, dairy
group, machines, work instructions and new-product program in FoaMES itself, change them, and
record their own runs.

| | |
| --- | --- |
| Address | https://demo.foames.ai |
| Username | `demo` |
| Password | `demo` |

Every page shows this notice:

> Do not upload sensitive data. Uploads and changes are deleted periodically. This server has
> limited resources and is not representative of real-world performance.

## What is in it

- **FoaMES on Frappe v16** with the `foames_demo` app beside it ([foames_demo/](foames_demo/)).
- **The coffee records.** `foames_demo.coffee.seed` inserts the documents the coffee explorer
  defines (`examples/coffee/explorer.py`): the teaching plot and animal shed (Facility Zone),
  the propagation bench, trellis and irrigation manifold (Facility Asset), 13 machines from the
  harvest to the cafe, 17 draft
  work instructions, the coffee and Napier grass crop plans and seasons, the dairy group and its
  feed and manure transfers, and the Arabica introduction with its requirements, transfer package
  and IQ protocol. The packaging line's 90-minute window from the replay is recorded as Machine
  Events that end when the demo was last reset, so the floor view, downtime and OEE pages show
  data. Every record is fictional.
- **A landing page.** The **Coffee Demo** workspace links each record type.
- **FoaMES's own defaults.** Connectors are read only and every write waits for a person's
  sign-off, as on any new FoaMES site.

## Guard rails

| Concern | How the demo handles it |
| --- | --- |
| Shared account | `demo` holds the Engineer, Operator, Supervisor, Maintenance, Quality and Safety roles. System Manager, Policy Administrator and Integration stay off. |
| Password and accounts | Password change, password reset and sign-up are refused. Only the server changes user accounts. |
| Administrator | Random password, kept nowhere, and sign-in limited to the server itself (`restrict_ip`). Operators use `bench` on the server. |
| Reset | Every 6 hours (00:00, 06:00, 12:00 and 18:00 UTC) the database, uploaded files, caches, queued jobs and sessions return to the seed. |
| Outgoing connections | The application containers sit on an internal Docker network with no route out. Email is muted as well (`mute_emails`). |
| Uploads | 2 MB per file; PDF, PNG, JPEG, GIF, WebP, CSV, TXT, JSON and XML only; links to outside files refused; public files served as downloads. |
| Load | Per-address limits on requests (10 per second, burst 40), sign-in and upload attempts (10 per minute) and open connections (30), plus Frappe's own request-time limit. |
| Search engines | `X-Robots-Tag: noindex, nofollow` and a `robots.txt` that disallows everything. |
| Data | Only the fictional coffee records. The image holds no site, password or key. |
| Host | The server carries only this demo. It holds no credentials for any other system, and the tunnel connector reaches only the frontend container. |

Live updates (Socket.IO) are left out to keep the server small; a page shows new data when it is
opened or refreshed.

## Run it on your own machine

Docker with Compose v2 is enough. From this folder:

```sh
cp .env.example .env
sed -i "s|^DB_ROOT_PASSWORD=.*|DB_ROOT_PASSWORD=$(openssl rand -hex 24)|" .env
docker compose up -d --build
./wait-ready.sh
```

Open http://127.0.0.1:8080 and sign in as `demo` / `demo`. The first start builds the image and
the site, which takes a while; later starts reuse both. `docker compose down -v` removes the
stack and its data.

## Publish it on a server

The server needs Ubuntu 24.04 on x86-64 or Arm, 2 vCPUs and at least 4 GB of memory (8 GB or more
is comfortable), and outbound internet access. It needs no open inbound port: visitors arrive
through a Cloudflare Tunnel that the server dials out to.

1. **Create the tunnel.** In Cloudflare Zero Trust, under Networks, Tunnels, create a tunnel of
   type Cloudflared. Add a public hostname `demo` in the `foames.ai` zone whose service is
   `http://frontend:8080`. Cloudflare adds the DNS record. Copy the tunnel's token.
2. **Create the server** with [host/cloud-init.cfg](host/cloud-init.cfg) as its user data, after
   replacing `PASTE_TUNNEL_TOKEN_HERE` with the token. On first boot it clones this repository,
   installs Docker from the Ubuntu archive, adds swap, writes `.env` with a new database password
   and starts the stack with the tunnel. On a server that already runs, see the next section.
3. **Watch the first start** over SSH with `cd /opt/foames/deploy/demo && sudo docker compose logs -f init`.
   The site answers at https://demo.foames.ai when the init service finishes.

### On a server that already runs

Check the server first: `lsb_release -ds` shows Ubuntu 24.04, `uname -m` shows `x86_64` or
`aarch64`, `nproc` shows 2 or more, `free -h` shows at least 4 GB, and `df -h /` shows at least
20 GB free. Then, over SSH:

```sh
sudo apt-get update && sudo apt-get install -y git
sudo git clone --depth 1 --branch main https://github.com/CLR-Technologies-Inc/foames.git /opt/foames
sudo install -d -m 700 /etc/foames-demo
sudo sh -c 'umask 077; cat > /etc/foames-demo/tunnel-token'   # paste the token, Enter, then Ctrl-D
sudo bash /opt/foames/deploy/demo/host/setup-host.sh
```

Reading the token from a file keeps it out of the shell history and the process list. When the
init service has finished, these show the demo working from the server itself:

```sh
cd /opt/foames/deploy/demo
sudo docker compose --profile tunnel ps                  # every service up; init exited 0
sudo ./wait-ready.sh 60                                  # frontend and web answer
sudo python3 smoke_test.py visit http://127.0.0.1:8080   # the visitor checks from CI
sudo docker compose logs cloudflared | grep -i registered   # the tunnel is connected
```

`smoke_test.py visit` leaves a record and an upload behind, which the next reset removes.

A Cloudflare rate-limiting rule on `demo.foames.ai` adds a second limit in front of the server's own.

## Operate it

All commands run in `deploy/demo` on the server as root (the install keeps `.env` readable by root only), so prefix them with `sudo` from a normal SSH user.

| Task | Command |
| --- | --- |
| Reset now | `docker compose exec reset /usr/local/share/foames-demo/entrypoint.sh reset` |
| Logs | `docker compose logs -f web` (or `worker`, `scheduler`, `reset`, `frontend`, `cloudflared`) |
| Update to the latest `main` | `sudo FOAMES_REF=main bash host/setup-host.sh`, which rebuilds the image; the init service then rebuilds the site and seed for the new revision |
| Change the reset interval | set `DEMO_RESET_HOURS` in `.env`, then `docker compose --profile tunnel up -d` |
| Administrator access | `docker compose exec web bench --site demo.foames.ai console` (the Administrator account signs in only from the server itself) |
| Take it offline | `docker compose --profile tunnel down` |

## How it is tested

[.github/workflows/demo.yml](../../.github/workflows/demo.yml) runs the pure checks of the demo app,
then builds and starts the whole stack on x86-64 and on Arm. [smoke_test.py](smoke_test.py) visits
it as the demo account: it reads every kind of seeded record, checks each guard rail above, leaves
a record and an upload behind, and after a reset checks that both are gone and the seed is back.
The workflow also checks that the application containers have no route out and that a restart
keeps the site.
