#!/usr/bin/env node
'use strict';

const API_ROOT = process.env.WUD_CLOUDFLARED_ROLLOUT_API || 'http://127.0.0.1:3000';
const PRIMARY = 'network-cloudflare-tunnel-hass';
const REPLICA = 'network-cloudflare-tunnel-hass-replica';
const TUNNEL_NAMES = [PRIMARY, REPLICA];
const API_TIMEOUT_MS = 14 * 60 * 1000;
const SETTLE_TIMEOUT_MS = 60 * 1000;
const POLL_INTERVAL_MS = 2000;

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

function digestValue(value) {
    return typeof value === 'string' ? value.trim().toLowerCase() : '';
}

function sameDigest(left, right) {
    const a = digestValue(left).replace(/^sha256:/, '');
    const b = digestValue(right).replace(/^sha256:/, '');
    if (!a || !b) return false;
    return a === b || (Math.min(a.length, b.length) >= 12 && (a.startsWith(b) || b.startsWith(a)));
}

function currentDigest(container) {
    return container.image?.digest?.value || container.image?.digest?.repo || '';
}

function updateDigest(container) {
    return container.result?.digest || container.updateKind?.remoteValue || '';
}

function validateTunnel(container, name) {
    if (!container) throw new Error(`WUD did not return ${name}`);
    if (container.name !== name || container.watcher !== 'synology') {
        throw new Error(`Unexpected WUD record for ${name}`);
    }
    if (container.image?.name !== 'cloudflare/cloudflared' || container.image?.tag?.value !== 'latest') {
        throw new Error(`Unexpected image for ${name}`);
    }
    if (container.status !== 'running') {
        throw new Error(`${name} is not running; refusing the rollout`);
    }
}

async function main() {
    const user = process.env.WUD_AUTH_ADMIN_USER;
    const password = process.env.WUD_AUTH_ADMIN_PASSWORD;
    if (!user || !password) throw new Error('WUD API credentials are unavailable to the command trigger');

    let eventContainers;
    try {
        eventContainers = JSON.parse(process.env.containers_json || '[]');
    } catch {
        throw new Error('WUD did not provide a valid batch of updated containers');
    }
    if (!Array.isArray(eventContainers) || !eventContainers.some((c) => TUNNEL_NAMES.includes(c.name))) {
        throw new Error('The update batch did not include either Synology tunnel');
    }

    const authorization = `Basic ${Buffer.from(`${user}:${password}`).toString('base64')}`;
    const apiRequest = async (path, options = {}) => {
        const response = await fetch(new URL(path, API_ROOT), {
            ...options,
            headers: { authorization, ...(options.headers || {}) },
        });
        if (!response.ok) throw new Error(`WUD API returned HTTP ${response.status}`);
        return response;
    };

    const getTunnels = async () => {
        const response = await apiRequest('/api/containers', { signal: AbortSignal.timeout(30_000) });
        const containers = await response.json();
        if (!Array.isArray(containers)) throw new Error('WUD returned an invalid container list');
        const byName = new Map(containers.filter((c) => TUNNEL_NAMES.includes(c.name)).map((c) => [c.name, c]));
        const primary = byName.get(PRIMARY);
        const replica = byName.get(REPLICA);
        validateTunnel(primary, PRIMARY);
        validateTunnel(replica, REPLICA);
        return { primary, replica };
    };

    const tunnels = await getTunnels();
    const pending = [tunnels.primary, tunnels.replica].filter((c) => c.updateAvailable);
    if (pending.length === 0) {
        console.log('No Synology cloudflared updates are pending');
        return;
    }

    const candidates = pending.map(updateDigest);
    if (candidates.some((digest) => !digest) || candidates.some((digest) => !sameDigest(digest, candidates[0]))) {
        throw new Error('The two tunnels do not have the same identifiable update digest');
    }
    const targetDigest = candidates[0];

    const alreadyAtTarget = (container) => !container.updateAvailable && sameDigest(currentDigest(container), targetDigest);
    if (!tunnels.primary.updateAvailable && !alreadyAtTarget(tunnels.primary)) {
        throw new Error('The primary tunnel is not confirmed at the replica update digest; refusing to update the replica first');
    }
    if (!tunnels.replica.updateAvailable && !alreadyAtTarget(tunnels.replica)) {
        throw new Error('The replica is not pending the same update as the primary');
    }

    const waitUntilUpdated = async (name) => {
        const deadline = Date.now() + SETTLE_TIMEOUT_MS;
        while (Date.now() < deadline) {
            const latest = await getTunnels();
            const container = latest[name === PRIMARY ? 'primary' : 'replica'];
            if (container.status === 'running' && !container.updateAvailable) return;
            await sleep(POLL_INTERVAL_MS);
        }
        throw new Error(`WUD did not confirm ${name} running on the update`);
    };

    const updateOne = async (container) => {
        console.log(`Starting ${container.name}`);
        await apiRequest(`/api/containers/${encodeURIComponent(container.id)}/triggers/docker/synology`, {
            method: 'POST',
            signal: AbortSignal.timeout(API_TIMEOUT_MS),
        });
        await waitUntilUpdated(container.name);
        console.log(`Completed ${container.name}`);
    };

    if (tunnels.primary.updateAvailable) await updateOne(tunnels.primary);
    else console.log(`${PRIMARY} is already running the update`);

    const afterPrimary = await getTunnels();
    if (afterPrimary.replica.updateAvailable) {
        if (!sameDigest(updateDigest(afterPrimary.replica), targetDigest)) {
            throw new Error('The replica update changed during the primary rollout');
        }
        await updateOne(afterPrimary.replica);
    } else if (!alreadyAtTarget(afterPrimary.replica)) {
        throw new Error('The replica is not confirmed at the primary update digest');
    }
}

main().catch((error) => {
    console.error(`Cloudflared rollout stopped: ${error.message}`);
    process.exitCode = 1;
});
