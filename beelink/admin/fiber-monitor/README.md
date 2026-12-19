# Primary fiber monitor

Beelink sends one signed CloudWatch metric per minute. The independent
`HomeFiberMonitor` stack alarms after three empty one-minute periods.
UptimeRobot polls every five minutes, so a short outage can pass between
checks. Allow several minutes for polling, retries and alarm evaluation.

On a down notification, check the UDR and enable Personal Hotspot on the
iPhone if fiber is down. Leave Allow Others to Join open for discovery.
Check that the primary WAN is back before turning off the hotspot.
A down alert can also mean Beelink, cron, the backup VM, DNS, AWS or
the monitoring path has failed.

## What counts as fiber

The wired Beelink uses the UDR for both paths. This assumes the only
alternate path is the hotspot VM's gre1 tunnel. Before sending, the job
pins one CloudWatch IPv4 address and blocks TCP 443 to that address on
gre1 inside the VM. This covers other clients using that same destination
over backup during the probe. The rule is cleared immediately afterwards
and the set entry expires after 30 seconds even if cleanup fails.
The job skips publishing if it cannot install the guard. Revisit this
design if adding another WAN, changing the tunnel, or flushing guest
firewall rules during failover. No UDR policy or primary route is changed.

## Deploy

Requires AWS CLI v2, an existing regional IPv4 API Gateway custom domain
in us-east-1, SSH alias beelink, a user crontab, Linux curl with SigV4,
Python 3, flock, and the existing /opt/stacks/uhg-vm/vmssh wrapper with
guest sudo. Run from this folder with the personal AWS profile selected.

```sh
export AWS_PROFILE=ohad
export EXPECTED_ACCOUNT='<personal AWS account number>'
cfn-lint stack.yaml
./deploy.sh --no-execute-changeset
# Inspect the change set for HomeFiberMonitor before applying.
./deploy.sh
./install.sh
```

The installer pipes the publisher key directly to a private file on the
host. Keep it out of Git and public backups. It only grants PutMetricData
in HomeNetwork/Fiber in us-east-1. A stolen key could still publish many
metrics in that namespace. Revoke it immediately if exposed.
The installer tests the filter in two disposable namespaces, verifies a
live signed publish, then appends monitor.cron once.

## UptimeRobot

After the alarm reaches OK, create an HTTPS monitor named **Home – Primary Fiber**
at the stack's MonitorUrl output, https://status.benita.click/fiber/status.
Use five-minute checks, Push for the owner, no delay or repeat, and no email,
SMS, calls or integrations. Sign into the iPhone app and enable notifications.
Use Test Notification to check delivery. This account setting is managed
in UptimeRobot separately from CloudFormation.

Only GET and HEAD from [UptimeRobot checkers](https://api.uptimerobot.com/meta/ips)
are allowed. Run deploy.sh again when checker ranges change. The default
execute-api endpoint is disabled and the handler validates the mapped
domain before reading the alarm. The domain identifies the destination.
Checker addresses are shared across UptimeRobot customers. The stage
targets 0.05 requests per second per method with a burst of five.
[AWS throttling is best effort](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-request-throttling.html).
It cannot guarantee a spending cap. There is no public heartbeat write route.

## Verify and remove

Check CloudWatch FiberHeartbeat Sum by minute and the alarm history.
Only OK returns HTTP 200. Other states return 503. Direct browser calls
outside the checker ranges should return 403. Check UptimeRobot for Up.
On Beelink inspect `journalctl -t fiber-heartbeat` and run
`bash test_guard.sh` from /opt/stacks/admin/fiber-monitor for a simulated
pass/drop/pass check. This does not switch WANs.

To retire, pause or remove the UptimeRobot monitor, remove only the
monitor.cron line with crontab -e and wait for the job to exit.
Delete the publisher access key in IAM using the stack Publisher output,
remove the private host file and job directory, and delete only the
HomeFiberMonitor stack. Remove the empty ip fiber_guard table via vmssh
with `sudo nft delete table ip fiber_guard`. Keep the shared domain.

## Quiet hours

Only this monitor follows the 09:00–23:00 Asia/Jerusalem window.
CloudWatch evaluates continuously. The status function stores the last
daytime result in a single SSM parameter (initially OK) and returns that
result overnight. Run `python3 -m unittest test_status` for winter and
summer boundary tests. If an outage starts and ends overnight, only
CloudWatch records it. If the state is still different at 09:00, the next
daytime poll picks it up. Use CloudWatch history for actual outage times.
This is not a phone-level mute. Delayed notifications, retries around
23:00 or failures of the HTTPS endpoint itself can still cause overnight
push alerts. A monitor already down at bedtime remains down until a
daytime poll sees recovery.
