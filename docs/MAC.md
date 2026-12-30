# Office on a Mac: the owner's own setup

Nothing here is needed to try Office.

## Run it as a service on the Mac

```
deploy/install.sh          # LaunchAgent com.aryan.office-os on 127.0.0.1:4748
deploy/install-notify.sh   # optional: desktop notices, checking every 300 seconds
deploy/uninstall.sh        # stop both and remove their plists
```

Writes and `/mcp` need a token: `python3 -m office_os token add NAME`. The
older single token still works: put a 32+ character token in a file only you
can read and set `OFFICE_OS_TOKEN_FILE` to it before running `install.sh`; the
token itself never goes into the plist.

## services/

Read-only manifest helpers carried over from the OpenAlice fleet office API
(git status and parity, provider health probes, the Polymarket paper-only
manifest). They are the owner's own tooling: they are not part of the
installed package or the container image. `services/init_polymarket.py` needs
the fleet's `entity` registry and only runs inside that repo.
