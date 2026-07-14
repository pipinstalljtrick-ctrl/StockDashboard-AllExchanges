#!/usr/bin/env python3
"""
netdiag.py — Windows WiFi / network bottleneck diagnostic
=========================================================
Usage (from Claude Code or any terminal):

    python netdiag.py                 # full diagnostic
    python netdiag.py --plan 500      # also grade speed test vs. your plan (Mbps)
    python netdiag.py --quick         # skip tracert + speed test (fast pass)

NOTES FOR CLAUDE CODE
---------------------
- Read-only: runs standard Windows commands (netsh, ping, ipconfig,
  tracert, nslookup, netstat, tasklist). Changes NOTHING. No admin needed.
- Speed test uses the Ookla CLI (`speedtest`) if it's on PATH, else the
  `speedtest-cli` pip module, else skips that section.
- Run it on the machine that feels slow, over WiFi, with big downloads
  paused. Then return the full output for analysis.
"""

import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
import time

DIV = "=" * 62
VERDICTS = []  # (severity, message) — severity: FIX / CHECK / OK


def run(cmd, timeout=60):
    """Run a command, return stdout text ('' on failure)."""
    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        return (p.stdout or "") + (p.stderr or "")
    except Exception:
        return ""


def header(title):
    print(f"\n{DIV}\n{title}\n{DIV}")


def verdict(sev, msg):
    VERDICTS.append((sev, msg))


# ----------------------------------------------------------------------
# 1. WiFi radio: signal, band, negotiated link rate
# ----------------------------------------------------------------------
def wifi_check():
    header("1) WiFi RADIO (netsh wlan show interfaces)")
    out = run(["netsh", "wlan", "show", "interfaces"])
    if "SSID" not in out:
        print("  No WLAN data — wired connection, or WLAN service unavailable.")
        return

    fields = {}
    for line in out.splitlines():
        m = re.match(r"\s*(.+?)\s{2,}:\s*(.+)", line)
        if m:
            fields[m.group(1).strip().lower()] = m.group(2).strip()

    ssid = fields.get("ssid", "?")
    radio = fields.get("radio type", "?")
    channel = fields.get("channel", "?")
    band = fields.get("band", "")
    rx = fields.get("receive rate (mbps)", "?")
    tx = fields.get("transmit rate (mbps)", "?")
    sig_raw = fields.get("signal", "0%")

    # Infer band from channel if Windows didn't report it
    if not band:
        try:
            band = "2.4 GHz" if int(channel) <= 14 else "5 GHz"
        except ValueError:
            band = "?"

    try:
        signal = int(sig_raw.rstrip("%"))
    except ValueError:
        signal = None

    print(f"  SSID          : {ssid}")
    print(f"  Radio type    : {radio}")
    print(f"  Band          : {band}   Channel: {channel}")
    print(f"  Link rate     : {rx} Mbps down / {tx} Mbps up (negotiated)")
    print(f"  Signal        : {sig_raw}")

    if signal is not None:
        if signal < 50:
            verdict("FIX", f"Weak WiFi signal ({signal}%). Move closer to the "
                           "router or relocate/elevate the router.")
        elif signal < 70:
            verdict("CHECK", f"Mediocre WiFi signal ({signal}%). Distance/walls "
                             "are costing you throughput.")
        else:
            verdict("OK", f"WiFi signal strong ({signal}%).")

    if "2.4" in band:
        verdict("FIX", "Connected on the 2.4 GHz band — congested and slow. "
                       "Join the 5 GHz SSID (or enable band steering on the router).")

    try:
        if float(rx) < 300 and any(x in radio for x in ("ac", "ax")):
            verdict("CHECK", f"Negotiated link rate is only {rx} Mbps on {radio} — "
                             "signal quality or channel congestion is limiting the link. "
                             "This caps real-world speed near what you're seeing.")
    except ValueError:
        pass


# ----------------------------------------------------------------------
# 2. Gateway discovery
# ----------------------------------------------------------------------
def get_gateway():
    out = run(["powershell", "-NoProfile", "-Command",
               "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
               "Sort-Object RouteMetric | Select-Object -First 1).NextHop"])
    for line in out.strip().splitlines()[::-1]:
        line = line.strip()
        if re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}", line):
            return line
    out = run(["ipconfig"])
    m = re.search(r"Default Gateway[^\n]*\n?[^\d]*((?:\d{1,3}\.){3}\d{1,3})", out)
    return m.group(1) if m else None


# ----------------------------------------------------------------------
# 3. Latency & packet loss: router vs. internet
# ----------------------------------------------------------------------
def ping(host, count=15):
    out = run(["ping", "-n", str(count), host], timeout=count * 2 + 20)
    loss = re.search(r"\((\d+)% loss\)", out)
    avg = re.search(r"Average = (\d+)ms", out)
    return (int(loss.group(1)) if loss else None,
            int(avg.group(1)) if avg else None)


def latency_check(gateway):
    header("2) LATENCY & PACKET LOSS (15 pings each)")
    results = {}
    targets = ([("Router (gateway)", gateway)] if gateway else []) + [
        ("Cloudflare 1.1.1.1", "1.1.1.1"),
        ("Google 8.8.8.8", "8.8.8.8"),
    ]
    for label, host in targets:
        loss, avg = ping(host)
        results[label] = (loss, avg)
        l = f"{loss}%" if loss is not None else "?"
        a = f"{avg} ms" if avg is not None else "?"
        print(f"  {label:<22} loss: {l:<6} avg: {a}")

    gw = results.get("Router (gateway)", (None, None))
    ext = results.get("Cloudflare 1.1.1.1", (None, None))

    if gw[0] is not None:
        if gw[0] > 0 or (gw[1] is not None and gw[1] > 10):
            verdict("FIX", f"Problem on the WiFi hop itself (router ping: "
                           f"{gw[0]}% loss, {gw[1]} ms avg). Reboot the router; "
                           "if it persists, it's signal/interference/router hardware.")
        else:
            verdict("OK", "WiFi hop to router is clean (low latency, no loss).")

    if ext[0] is not None and ext[0] > 2 and (gw[0] in (0, None)):
        verdict("FIX", f"Packet loss ({ext[0]}%) appears BEYOND your router — "
                       "that's an ISP/line issue. Call your ISP with this output.")
    if (ext[1] is not None and gw[1] is not None and ext[1] - gw[1] > 60):
        verdict("CHECK", f"High upstream latency (+{ext[1]-gw[1]} ms past the router) — "
                         "possible ISP congestion or bufferbloat.")


# ----------------------------------------------------------------------
# 4. DNS resolver speed
# ----------------------------------------------------------------------
def dns_time(server=None, domains=("google.com", "github.com", "mbta.com")):
    times = []
    for d in domains:
        cmd = ["nslookup", d] + ([server] if server else [])
        t0 = time.perf_counter()
        out = run(cmd, timeout=6)
        dt = (time.perf_counter() - t0) * 1000
        if "address" in out.lower():
            times.append(dt)
    return round(statistics.median(times)) if times else None


def dns_check():
    header("3) DNS RESOLVER SPEED (median of 3 lookups, ms)")
    current = dns_time()
    cf = dns_time("1.1.1.1")
    gg = dns_time("8.8.8.8")
    print(f"  Current resolver : {current if current is not None else 'fail'} ms")
    print(f"  Cloudflare 1.1.1.1: {cf if cf is not None else 'fail'} ms")
    print(f"  Google 8.8.8.8    : {gg if gg is not None else 'fail'} ms")

    alts = [x for x in (cf, gg) if x is not None]
    if current is None:
        verdict("FIX", "Current DNS resolver failing lookups — set DNS to 1.1.1.1.")
    elif alts and current > 80 and min(alts) < current * 0.6:
        best = "1.1.1.1" if cf == min(alts) else "8.8.8.8"
        verdict("FIX", f"Your DNS is slow ({current} ms). Switching to {best} "
                       f"({min(alts)} ms) will make browsing feel much faster.")
    else:
        verdict("OK", "DNS resolution speed is fine.")


# ----------------------------------------------------------------------
# 5. Route trace
# ----------------------------------------------------------------------
def trace_check():
    header("4) ROUTE TO 1.1.1.1 (tracert, max 12 hops)")
    out = run(["tracert", "-d", "-h", "12", "-w", "1500", "1.1.1.1"], timeout=120)
    print(out.strip() or "  tracert failed.")


# ----------------------------------------------------------------------
# 6. Speed test (Ookla CLI -> speedtest-cli module -> skip)
# ----------------------------------------------------------------------
def speed_check(plan):
    header("5) SPEED TEST")
    down = up = pingms = None
    exe = shutil.which("speedtest")
    if exe:
        out = run([exe, "--format=json", "--accept-license", "--accept-gdpr"],
                  timeout=180)
        for line in out.strip().splitlines()[::-1]:
            try:
                j = json.loads(line)
                down = j["download"]["bandwidth"] * 8 / 1e6
                up = j["upload"]["bandwidth"] * 8 / 1e6
                pingms = j["ping"]["latency"]
                break
            except (json.JSONDecodeError, KeyError):
                continue
    if down is None:
        try:
            import speedtest  # type: ignore
            st = speedtest.Speedtest()
            st.get_best_server()
            down = st.download() / 1e6
            up = st.upload() / 1e6
            pingms = st.results.ping
        except Exception:
            print("  Skipped — no Ookla CLI or speedtest-cli module found.")
            print("  Install: winget install Ookla.Speedtest.CLI")
            return

    print(f"  Download : {down:7.1f} Mbps")
    print(f"  Upload   : {up:7.1f} Mbps")
    print(f"  Ping     : {pingms:7.1f} ms")

    if plan:
        pct = down / plan * 100
        print(f"  Plan     : {plan} Mbps  ->  delivering {pct:.0f}%")
        if pct < 60:
            verdict("FIX", f"Getting only {pct:.0f}% of your {plan} Mbps plan. "
                           "If WiFi checks above are clean, test once on ethernet: "
                           "still slow = ISP problem; fast = WiFi is the bottleneck.")
        elif pct < 80:
            verdict("CHECK", f"Delivering {pct:.0f}% of plan — marginal, likely WiFi overhead.")
        else:
            verdict("OK", f"Speed test at {pct:.0f}% of plan — ISP is delivering.")


# ----------------------------------------------------------------------
# 7. Connection-heavy processes (bandwidth suspects)
# ----------------------------------------------------------------------
def process_check():
    header("6) CONNECTION-HEAVY PROCESSES (established TCP)")
    ns = run(["netstat", "-ano"], timeout=60)
    pid_counts = {}
    for line in ns.splitlines():
        if "ESTABLISHED" in line:
            parts = line.split()
            if parts:
                pid = parts[-1]
                pid_counts[pid] = pid_counts.get(pid, 0) + 1

    names = {}
    tl = run(["tasklist", "/fo", "csv"], timeout=60)
    for row in tl.splitlines()[1:]:
        parts = [p.strip('"') for p in row.split('","')]
        if len(parts) >= 2:
            names[parts[1]] = parts[0]

    top = sorted(pid_counts.items(), key=lambda x: -x[1])[:8]
    if not top:
        print("  No established connections found.")
        return
    for pid, n in top:
        print(f"  {names.get(pid, 'PID ' + pid):<32} {n:>3} connections")
    print("\n  (Connection count != bandwidth. For live per-process throughput,")
    print("   open Resource Monitor: resmon -> Network tab.)")


# ----------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Windows WiFi/network diagnostic")
    ap.add_argument("--plan", type=float, default=None,
                    help="Your internet plan speed in Mbps (grades the speed test)")
    ap.add_argument("--quick", action="store_true",
                    help="Skip tracert and speed test")
    args = ap.parse_args()

    if not sys.platform.startswith("win"):
        print("This script targets Windows (netsh/ipconfig/tracert).")

    print(DIV)
    print("NETWORK DIAGNOSTIC — read-only, changes nothing")
    print(DIV)

    wifi_check()
    gateway = get_gateway()
    print(f"\n  Default gateway: {gateway or 'NOT FOUND'}")
    latency_check(gateway)
    dns_check()
    if not args.quick:
        trace_check()
        speed_check(args.plan)
    process_check()

    header("VERDICT — what's actually slowing you down")
    order = {"FIX": 0, "CHECK": 1, "OK": 2}
    for sev, msg in sorted(VERDICTS, key=lambda v: order[v[0]]):
        print(f"  [{sev:<5}] {msg}")
    if not any(s == "FIX" for s, _ in VERDICTS):
        print("\n  No smoking gun. Next step: run once on ethernet to isolate")
        print("  WiFi vs. ISP, and re-run this during a slow period.")


if __name__ == "__main__":
    main()
