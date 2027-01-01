# Basement Zigbee2MQTT

Deploy this as a separate Synology stack named `zigbee2mqtt-basement` on the existing Home Assistant MQTT network. The frontend listens on port 8092. The home Cloudflare Tunnel routes the basement hostname to that port. Cloudflare Access uses the same Allow Ohad Google policy as the other floor dashboards. [Basement dashboard](https://z2m-basement.benita.click/)

Create the bind-mounted data directory and place a private `configuration.yaml` there before starting the container. Use the HamGeek's reserved **Wi-Fi** address and serial port. The example below assumes TCP port 6638 and Zigbee channel 25. Check channel use before pairing devices.

```yaml
version: 5
mqtt:
  server: mqtt://hass-mosquitto:1883
  base_topic: z2m-basement
  client_id: zigbee2mqtt_basement
  user: REPLACE_ME
  password: REPLACE_ME
serial:
  port: tcp://HAMGEEK_WIFI_IP:6638
  adapter: zstack
advanced:
  channel: 25
  network_key: GENERATE
  pan_id: GENERATE
  ext_pan_id: GENERATE
frontend:
  enabled: true
  port: 8080
homeassistant:
  enabled: true
```

Confirm that the logs report the coordinator firmware version, an MQTT connection, and a successful startup. After moving the adapter, check the same signals again with PoE disconnected and USB-C supplying power in the basement. Pair a single device to verify the mesh before pairing the rest.

The admin dashboard links to the protected hostname and uses the LAN frontend for its availability indicator. The Synology WUD watcher discovers the container through its `wud.watch` label.

Keep the data directory private. Following first startup it holds the generated Zigbee network key and coordinator backup. Back up this directory separately from the Compose repository.
