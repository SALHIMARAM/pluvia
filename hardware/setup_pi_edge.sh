#!/usr/bin/env bash
set -e

echo "=== 1. Installing Mosquitto ==="
sudo apt-get update -y
sudo apt-get install -y mosquitto mosquitto-clients curl

sudo tee /etc/mosquitto/conf.d/pluvia.conf > /dev/null <<'EOF'
listener 1883 0.0.0.0
allow_anonymous true
EOF
sudo systemctl enable mosquitto
sudo systemctl restart mosquitto

echo "=== 2. Installing Node-RED & node-red-dashboard ==="
if ! command -v node-red >/dev/null 2>&1; then
  bash <(curl -sL https://raw.githubusercontent.com/node-red/linux-installers/master/deb/update-nodejs-and-nodered) --confirm-install --confirm-pi
fi

mkdir -p "$HOME/.node-red"
npm --prefix "$HOME/.node-red" install node-red-dashboard --no-audit --no-fund

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cp "$SCRIPT_DIR/nodered_flow_pi.json" "$HOME/.node-red/flows.json"

sudo systemctl enable nodered.service
sudo systemctl restart nodered.service

echo "=== 3. Starting PluviaGateway 2.4 GHz Hotspot (10.42.0.1) ==="
if command -v nmcli >/dev/null 2>&1; then
  sudo nmcli device wifi hotspot ifname wlan0 band bg ssid PluviaGateway password pluviasense || true
  echo "Pi Hotspot IP: $(hostname -I)"
else
  echo "nmcli not found; connect Pi and ESP32 to the same Wi-Fi/phone hotspot."
fi

echo "=== DONE! Open http://10.42.0.1:1880/ui (or http://<pi-ip>:1880/ui) ==="
