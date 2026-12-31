#!/bin/sh
# Writes the secrets file from CTF_FLAGS, then drops CTF_FLAGS before starting the server,
# so the serving process never has the flags in its environment.
set -eu
python /srv/service.py seed
unset CTF_FLAGS
exec python /srv/service.py serve
