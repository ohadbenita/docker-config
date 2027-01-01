# Basement Zigbee2MQTT

Deploy this as a separate Synology stack named `zigbee2mqtt-basement` on the existing Home Assistant MQTT network. The frontend listens on port 8092. Keep it on the LAN.

Create the bind-mounted data directory and place a private `configuration.yaml` there before starting the container. Use the HamGeek's reserved **Wi-Fi** address and serial port. The example below assumes TCP port 6638 and Zigbee channel 25. Check channel use before pairing devices.

```yaml
version: 5
mqtt:
  server: mqtt://hass-mosquitto:1883
  base_topic: zigbee2mqtt_basement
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

Keep the data directory private. Following first startup it holds the generated Zigbee network key and coordinator backup. Back up this directory separately from the Compose repository.
