const { chromium } = require("playwright-core");
const { spawn } = require("node:child_process");
const readline = require("node:readline");
const host = "192.168.1.77";
const now = () => performance.timeOrigin + performance.now();
// Use the lowest RTT of 30 SSH echoes to estimate NUC time minus browser host time.
async function sync() {
  const p = spawn("ssh", [
    "-T",
    "-oBatchMode=yes",
    "ohadbenita@" + host,
    'python3 -u -c "import time,sys; [print(time.time_ns()) for line in sys.stdin]"',
  ]);
  const rows = [];
  let t = now();
  p.stdin.write("x\n");
  for await (const line of readline.createInterface({ input: p.stdout })) {
    let end = now();
    rows.push({ rtt: end - t, offset: Number(line) / 1e6 - (end + t) / 2 });
    if (rows.length === 30) break;
    t = now();
    p.stdin.write("x\n");
  }
  p.stdin.end();
  p.kill();
  if (rows.length < 30) throw Error("Clock sync failed");
  return rows.sort((a, b) => a.rtt - b.rtt)[0];
}
(async () => {
  const clock = await sync();
  console.log(clock);
  const browser = await chromium.launch({
    channel: "chrome",
    args: ["--autoplay-policy=no-user-gesture-required"],
  });
  try {
    await Promise.all(
      Array.from({ length: +process.argv[2] || 1 }, async () => {
        const page = await browser.newPage();
        page.on("pageerror", (e) => console.log(e.message));
        await page.goto("http://" + host + ":1984/");
        const result = await page.evaluate(async (seconds) => {
          const el = document.querySelector("video-stream"),
            v = el.video;
          return new Promise((resolve, reject) => {
            const frames = [];
            const timer = setTimeout(
              () =>
                reject(
                  Error(
                    "timeout " + el.textContent + " " + el.pc?.connectionState,
                  ),
                ),
              (seconds + 12) * 1000,
            );
            async function frame(t, m) {
              frames.push([
                performance.timeOrigin + m.expectedDisplayTime,
                m.rtpTimestamp,
                m.presentedFrames,
              ]);
              if (frames.at(-1)[0] - frames[0][0] < seconds * 1000)
                return v.requestVideoFrameCallback(frame);
              clearTimeout(timer);
              const stats = [...(await el.pc.getStats())]
                .map(([, x]) => x)
                .find((x) => x.type === "inbound-rtp" && x.kind === "video");
              const {
                framesDecoded,
                framesDropped,
                packetsLost,
                freezeCount,
                frameWidth,
                frameHeight,
              } = stats;
              resolve({
                frames,
                start: frames[0][0] - performance.timeOrigin,
                framesDecoded,
                framesDropped,
                packetsLost,
                freezeCount,
                frameWidth,
                frameHeight,
              });
            }
            v.requestVideoFrameCallback(frame);
          });
        }, +process.argv[3] || 10);
        const { frames, ...info } = result;
        const lag = frames
          .map(([ms, ts]) => {
            // Mirror go2rtc v1.11.0 pkg/core.Now90000, including signed int64
            // multiplication overflow, then take the signed 32-bit RTP difference.
            if (!Number.isFinite(ts))
              throw Error("Missing WebRTC RTP timestamp");
            const tick = Number(
              BigInt.asIntN(
                64,
                BigInt(Math.round((ms + clock.offset) * 1e6)) * 90000n,
              ) / 1000000000n,
            );
            return ((tick - ts) | 0) / 90;
          })
          .sort((a, b) => a - b);
        console.log(
          info,
          frames.length,
          "ms min/p50/p95/max",
          [0, 0.5, 0.95, 1].map((q) => lag[Math.floor(q * (lag.length - 1))]),
        );
      }),
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
