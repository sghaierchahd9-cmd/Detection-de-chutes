#!/bin/bash
# Arrête et supprime le labo :  sudo ./destroy.sh
cd "$(dirname "$0")"
containerlab destroy -t gl3.clab.yml --cleanup
