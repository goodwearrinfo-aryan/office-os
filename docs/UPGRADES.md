# Upgrades the company controls

Office OS keeps each office on a known release and moves it forward on its
own, but only as far and as fast as the company's policy allows. Every step is
in the audit log, and any step can be undone.

| What a company decides | How |
|---|---|
| **Which version runs** | `pin` holds an office on a version (`1.4.2`) or a line (`1.4`, which still takes 1.4.x patches). |
| **Who goes first** | `ring`: canary offices take a release first. General offices wait until it has run healthy on a canary office of the same install for `soak_hours` (default 24), or until the vendor marks it general. |
| **Who says yes** | `mode`: `approve` (default) waits for someone with the approve scope; `auto` approves on its own once the release has passed the ring; `off` does nothing. `two_person` stops the person who asked for an upgrade from approving it too. |
| **When it happens** | `window`: approved upgrades apply only inside a UTC window, like `02:00-05:00`. |
| **That it works before it goes live** | `health_cmd` runs inside the new release first. If it fails, nothing changes. |
| **Going back** | `rollback` returns to the previous release in one step. If `restart_cmd` fails after a switch, Office OS goes back on its own. A rollback on any canary holds that release for every office of the install. |
| **Proof** | Every check, offer, approval, refusal, apply, failure and rollback is written to the hash-chained audit log, with who and when. |

## How it works

Releases live under `<state>/upgrades/releases/<version>/`. The `current` link
points at the live one, and going live is one atomic switch of that link, so a
service started from `<state>/upgrades/current` always sees a whole release.
Office OS keeps the live release, the previous one and a few more.

Before anything is unpacked, the archive's SHA-256 must match the feed (or the
one recorded when an admin staged it), and an archive that would write outside
its own folder, or holds device files, is refused.

Each tenant has its own policy, releases and audit log, so one customer can be
pinned while another runs ahead. The staged-rollout record is shared across
the install, which is what lets canary tenants clear a release for the rest.

## The release feed

```json
{"component": "office",
 "releases": [
   {"version": "1.4.2", "url": "https://releases.example.com/office-1.4.2.tar.gz",
    "sha256": "<64 hex digits>", "ring": "canary", "notes": "Faster reports"}]}
```

The feed is an `https://` address or a local file. Releases download over
https only. A site with no internet stages archives by hand instead:

    office-os upgrade stage office-1.4.2.tar.gz --version 1.4.2

## Setting it up

    office-os upgrade policy --feed https://releases.example.com/office.json \
        --ring general --mode approve --window 02:00-05:00 --two-person on \
        --health-cmd "python3 -m pytest -q brain/tests" \
        --restart-cmd "sudo systemctl restart office-brain"
    office-os upgrade status

Run `office-os upgrade run` on a timer (`deploy/systemd/office-os-upgrade.timer`
does it hourly). Each run reads the feed, offers what the policy allows,
auto-approves only in `auto` mode, and applies approved upgrades inside the
window. For one tenant, add `--tenant ID` to any of these commands.

Point the service you are upgrading at the `current` link, for example the
office brain's unit:

    WorkingDirectory=/var/lib/office-os/upgrades/current
    ExecStart=/usr/bin/python3 brain/office_brain.py

## Day to day

    office-os upgrade status              what's live, what's waiting
    office-os upgrade check               read the feed now
    office-os upgrade approve u-1a2b3c4d  (approver or admin)
    office-os upgrade refuse u-1a2b3c4d --note "after quarter close"
    office-os upgrade apply [--now]       apply what's approved (--now ignores the window)
    office-os upgrade rollback --reason "report totals wrong"

Over HTTP: `GET /api/upgrades` (read), `POST /api/upgrades/<id>/approve` and
`/refuse` (approve scope), and `POST /api/upgrades/check`, `/policy`, `/apply`
and `/rollback` (admin). With tenants, put `/t/<id>` in front.

## Containers

In Docker the image is the release. Keep the same policy and approvals, and
set `restart_cmd` to the command your platform uses to move the service to a
new image tag, or let your orchestrator roll out images and use Office OS for
the approval and the audit trail.

## Not yet

* Release archives are checked against the SHA-256 in the feed, and the feed
  comes over https. Signing releases with a vendor key is the next step.
* The dashboard doesn't show upgrades yet; use the CLI or the API.
