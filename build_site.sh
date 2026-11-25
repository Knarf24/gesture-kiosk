#!/bin/sh
# Puts the web page, the Python code, the menu and the hand model together in _site/ (what GitHub Pages serves).
set -e
rm -rf _site
mkdir -p _site/models
cp -r web/. _site/
cp kiosk.py kiosk.json _site/
cp models/hand_landmarker.task _site/models/
touch _site/.nojekyll
