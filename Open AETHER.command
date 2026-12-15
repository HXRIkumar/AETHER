#!/bin/zsh
set -eu
cd -- "$0:h"
exec /usr/bin/python3 -m aether dashboard --open
