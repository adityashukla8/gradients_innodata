"""Keep total machine CPU use <= 75% while sharing it with other workloads.

Every INTERVAL seconds: measure total CPU use, subtract this project's own use,
and give this project's processes and containers the cores left after
capping the whole machine at 75%. When fewer than one core is left,
our processes are paused (SIGSTOP) and running containers throttled to 0.5 core
until other work finishes. Our processes = descendants of any process whose
command line contains 'taskforge' or 'finish_zod'; our containers = names
starting with 'tf-grade-' or containing 'zod-' / 'click-'.
"""
import os, re, signal, subprocess, time

NCPU = os.cpu_count()
INTERVAL, MAX_CORES, BUDGET = 20, 6, 0.75


def cpu_times():
    v = list(map(int, open("/proc/stat").readline().split()[1:]))
    idle = v[3] + v[4]
    return sum(v), idle


def proc_tree():
    kids, cmd = {}, {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            st = open(f"/proc/{d}/stat").read()
            ppid = int(st.rsplit(")", 1)[1].split()[1])
            cmd[int(d)] = open(f"/proc/{d}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace")
            kids.setdefault(ppid, []).append(int(d))
        except OSError:
            pass
    roots = [p for p, c in cmd.items() if ("taskforge" in c or "finish_zod" in c) and "cpu_governor" not in c
             and "/bin/bash -c source" not in c]
    ours, stack = set(), list(roots)
    while stack:
        p = stack.pop()
        if p in ours:
            continue
        ours.add(p)
        stack.extend(kids.get(p, []))
    return ours


def proc_jiffies(pids):
    total = 0
    for p in pids:
        try:
            f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()
            total += int(f[11]) + int(f[12])
        except (OSError, IndexError):
            pass
    return total


def our_containers():
    out = subprocess.run(["docker", "ps", "--format", "{{.ID}} {{.Names}}"], capture_output=True, text=True).stdout
    return [l.split()[0] for l in out.splitlines()
            if re.search(r"^\S+ (tf-grade-|.*zod-|.*click-)", l)]


def container_cpu_pct(ids):
    if not ids:
        return 0.0
    out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}", *ids],
                         capture_output=True, text=True).stdout
    return sum(float(x.strip("%")) for x in out.split() if x.strip("%").replace(".", "").isdigit())


def set_paused(pids, cids, paused):
    sig = signal.SIGSTOP if paused else signal.SIGCONT
    for p in pids:
        try:
            os.kill(p, sig)
        except OSError:
            pass
    # Never freeze running containers: Harbor execs into them (artifact collection) and frozen
    # tests overrun their per-test timeouts. Throttle them to half a core instead.
    for c in cids:
        subprocess.run(["docker", "update", "--cpus", "0.5" if paused else "0", c], capture_output=True)


def main():
    current, paused = None, False
    t0, i0 = cpu_times()
    ours = proc_tree(); j0 = proc_jiffies(ours)
    while True:
        time.sleep(INTERVAL)
        t1, i1 = cpu_times()
        ours = proc_tree(); j1 = proc_jiffies(ours)
        busy_cores = NCPU * (1 - (i1 - i0) / max(1, t1 - t0))
        mine = max(0, j1 - j0) / max(1, (t1 - t0) / NCPU)          # cores used by our processes
        cids = our_containers()
        if not paused:
            mine += container_cpu_pct(cids) / 100.0                 # containers are not our descendants
        other = max(0.0, busy_cores - mine)
        room = NCPU * BUDGET - other
        stamp = time.strftime("%H:%M:%S")
        if room < 1:
            if not paused:
                set_paused(ours, cids, True); paused = True
                print(stamp, f"busy={busy_cores:.1f} other={other:.1f} -> PAUSED (75% budget used by others)", flush=True)
            else:
                set_paused(ours, cids, True)                        # newly started children too
            t0, i0, j0 = t1, i1, j1
            continue
        if paused:
            set_paused(ours, cids, False); paused = False
            print(stamp, f"busy={busy_cores:.1f} other={other:.1f} -> RESUMED", flush=True)
        allowed = int(max(1, min(MAX_CORES, room)))
        cset = f"{NCPU - allowed}-{NCPU - 1}" if allowed > 1 else str(NCPU - 1)
        for p in ours:
            subprocess.run(["taskset", "-a", "-cp", cset, str(p)], capture_output=True)
        for c in cids:
            subprocess.run(["docker", "update", "--cpuset-cpus", cset, c], capture_output=True)
        if allowed != current:
            current = allowed
            print(stamp, f"busy={busy_cores:.1f} mine={mine:.1f} other={other:.1f} -> {cset}", flush=True)
        t0, i0, j0 = t1, i1, j1


if __name__ == "__main__":
    main()
