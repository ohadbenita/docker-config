# Main-floor Tuya USB switches

Zigbee2MQTT 2.15.0 identifies the TS0003 fingerprint `_TZ3210_n0wbkysi` as a three-channel USB switch with endpoints named `l1`, `l2`, and `l3`. The cloak-room and terrarium switches use the previous `left`, `center`, and `right` names in Home Assistant.

On the Synology, install `tuya-ts0003-endpoints.mjs` under `main-floor-data/external_converters/` and set `advanced.enable_external_js: true` in that instance's private configuration before upgrading. The converter preserves endpoint numbers 1, 2, and 3 and restores the names referenced by Home Assistant. Keep a copy of the main-floor data directory before upgrading.
