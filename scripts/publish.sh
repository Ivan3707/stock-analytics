#!/bin/sh
. scripts/registry.sh
login build-engine
sh scripts/engine.sh build-engine push "$image"
