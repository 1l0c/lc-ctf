#!/bin/sh
# Writes the data file from CTF_FLAGS, then drops CTF_FLAGS before starting the server,
# so the serving process never has the flag in its environment.
set -eu
python /srv/service.py seed
unset CTF_FLAGS
exec python /srv/service.py serve
