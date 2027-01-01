import { fingerprint, modernExtend } from 'zigbee-herdsman-converters/lib/tuya';

export default {
    fingerprint: fingerprint('TS0003', ['_TZ3210_n0wbkysi']),
    model: '_TZ3000_mw1pqqqt',
    vendor: 'Tuya',
    description: '3 channel USB switch',
    extend: [
        modernExtend.tuyaBase(),
        modernExtend.tuyaOnOff({
            switchType: false,
            indicatorMode: false,
            onOffCountdown: true,
            endpoints: ['left', 'center', 'right'],
        }),
    ],
    endpoint: () => ({left: 1, center: 2, right: 3}),
    meta: {multiEndpoint: true},
};
