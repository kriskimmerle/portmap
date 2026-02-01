#!/usr/bin/env python3
"""portmap — Friendly Local Port Listener Display

Show what's listening on your machine in a clean, readable format.
Replaces cryptic `lsof -i` / `ss -tlnp` / `netstat -tlnp` output.

Zero dependencies (stdlib only). Works on macOS and Linux.

Usage:
    portmap                          # Show all listening ports
    portmap --tcp                    # TCP only
    portmap --udp                    # UDP only
    portmap --port 8080              # Filter by port
    portmap --process python         # Filter by process name
    portmap --pid 1234               # Filter by PID
    portmap -o json                  # JSON output
    portmap --watch                  # Live refresh mode
"""

__version__ = "1.0.0"

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time

# ─── Platform ────────────────────────────────────────────────────────────────

PLATFORM = platform.system()
IS_LINUX = PLATFORM == "Linux"
IS_MACOS = PLATFORM == "Darwin"

# ─── Colors ──────────────────────────────────────────────────────────────────

USE_COLOR = sys.stdout.isatty()


def color(text, code):
    if not USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def red(t): return color(t, "31")
def green(t): return color(t, "32")
def yellow(t): return color(t, "33")
def blue(t): return color(t, "34")
def cyan(t): return color(t, "36")
def magenta(t): return color(t, "35")
def bold(t): return color(t, "1")
def dim(t): return color(t, "2")


# ─── Well-Known Services ────────────────────────────────────────────────────

SERVICES = {
    20: "FTP Data", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP",
    53: "DNS", 67: "DHCP", 68: "DHCP", 69: "TFTP", 80: "HTTP",
    88: "Kerberos", 110: "POP3", 111: "RPC", 119: "NNTP", 123: "NTP",
    135: "MSRPC", 137: "NetBIOS", 138: "NetBIOS", 139: "NetBIOS",
    143: "IMAP", 161: "SNMP", 162: "SNMP Trap", 179: "BGP",
    194: "IRC", 389: "LDAP", 443: "HTTPS", 445: "SMB",
    464: "Kpasswd", 465: "SMTPS", 514: "Syslog", 515: "LPD",
    543: "Klogin", 544: "Kshell", 548: "AFP", 554: "RTSP",
    587: "SMTP Submission", 631: "IPP/CUPS", 636: "LDAPS",
    873: "rsync", 993: "IMAPS", 995: "POP3S",
    1080: "SOCKS", 1194: "OpenVPN", 1433: "MSSQL", 1434: "MSSQL Browser",
    1521: "Oracle DB", 1723: "PPTP", 2049: "NFS", 2181: "ZooKeeper",
    2375: "Docker", 2376: "Docker TLS", 3000: "Dev Server",
    3306: "MySQL", 3389: "RDP", 3478: "STUN/TURN",
    4000: "Dev Server", 4200: "Angular Dev", 4243: "Docker",
    4369: "EPMD (Erlang)", 4443: "HTTPS Alt",
    5000: "Dev Server", 5001: "Dev Server", 5060: "SIP",
    5222: "XMPP", 5228: "Android Push", 5432: "PostgreSQL",
    5433: "PostgreSQL Alt", 5672: "AMQP", 5900: "VNC",
    5938: "TeamViewer", 5984: "CouchDB",
    6000: "X11", 6379: "Redis", 6443: "Kubernetes API",
    6666: "IRC Alt", 6667: "IRC", 6697: "IRC TLS",
    7000: "Cassandra", 7001: "Cassandra", 7070: "RTSP Alt",
    7474: "Neo4j", 8000: "HTTP Alt", 8008: "HTTP Alt",
    8080: "HTTP Proxy", 8081: "HTTP Alt", 8088: "HTTP Alt",
    8123: "Home Assistant", 8125: "StatsD", 8161: "ActiveMQ",
    8200: "Vault", 8300: "Consul", 8333: "Bitcoin",
    8443: "HTTPS Alt", 8500: "Consul", 8761: "Eureka",
    8888: "Jupyter", 8983: "Solr",
    9000: "PHP-FPM/SonarQube", 9042: "Cassandra CQL",
    9090: "Prometheus", 9092: "Kafka", 9100: "Node Exporter",
    9200: "Elasticsearch", 9300: "Elasticsearch Transport",
    9418: "Git", 9999: "Dev Server",
    10000: "Webmin", 10250: "Kubelet", 10255: "Kubelet RO",
    11211: "Memcached", 11214: "Memcached SSL",
    15672: "RabbitMQ Mgmt", 16379: "Redis Sentinel",
    25565: "Minecraft", 27017: "MongoDB", 27018: "MongoDB",
    28017: "MongoDB Web", 29015: "RethinkDB",
    33060: "MySQL X Protocol", 44818: "EtherNet/IP",
    50000: "Jenkins", 50070: "HDFS NameNode",
    61613: "STOMP", 61616: "ActiveMQ",
}

# ─── Port Discovery ─────────────────────────────────────────────────────────

class Listener:
    """A listening port entry."""

    __slots__ = ("protocol", "local_addr", "local_port", "pid", "process",
                 "user", "state", "service")

    def __init__(self, protocol="tcp", local_addr="", local_port=0, pid=0,
                 process="", user="", state="LISTEN", service=""):
        self.protocol = protocol
        self.local_addr = local_addr
        self.local_port = local_port
        self.pid = pid
        self.process = process
        self.user = user
        self.state = state
        self.service = service or SERVICES.get(local_port, "")

    @property
    def address_display(self):
        """Formatted address string."""
        addr = self.local_addr
        if addr in ("*", "0.0.0.0", "::", "[::]", ""):
            addr = "*"
        return f"{addr}:{self.local_port}"

    def to_dict(self):
        return {
            "protocol": self.protocol,
            "address": self.local_addr,
            "port": self.local_port,
            "pid": self.pid,
            "process": self.process,
            "user": self.user,
            "state": self.state,
            "service": self.service,
        }


def parse_lsof_output(output):
    """Parse lsof -i -P -n output into Listener objects."""
    listeners = []
    lines = output.strip().split("\n")

    if len(lines) < 2:
        return listeners

    for line in lines[1:]:  # Skip header
        parts = line.split()
        if len(parts) < 9:
            continue

        command = parts[0]
        pid = int(parts[1]) if parts[1].isdigit() else 0
        user = parts[2]
        # parts[3] = FD, parts[4] = TYPE
        node_type = parts[7] if len(parts) > 7 else ""  # TCP/UDP

        # Find the NAME column (last column, may contain ->)
        name_idx = 8
        name = " ".join(parts[name_idx:])

        # Determine protocol
        protocol = "tcp"
        if "UDP" in node_type.upper() or "udp" in line.lower():
            protocol = "udp"

        # Parse state
        state = "LISTEN"
        if "(LISTEN)" in name:
            state = "LISTEN"
        elif "(ESTABLISHED)" in name:
            continue  # Skip established connections
        elif "(CLOSE_WAIT)" in name or "(TIME_WAIT)" in name:
            continue  # Skip closing connections

        # Only keep listeners
        if state != "LISTEN" and protocol == "tcp":
            # For TCP, only keep LISTEN state
            if "(LISTEN)" not in name:
                continue

        # Parse address:port from name
        # Format: host:port or *:port or [::]:port
        name_clean = name.split("(")[0].strip()
        if "->" in name_clean:
            name_clean = name_clean.split("->")[0].strip()

        # Extract address and port
        addr = "*"
        port = 0

        if name_clean.startswith("["):
            # IPv6: [::1]:port or [::]:port
            bracket_end = name_clean.rfind("]")
            if bracket_end > 0:
                addr = name_clean[1:bracket_end]
                port_str = name_clean[bracket_end + 2:] if bracket_end + 2 < len(name_clean) else "0"
                port = int(port_str) if port_str.isdigit() else 0
        elif ":" in name_clean:
            last_colon = name_clean.rfind(":")
            addr = name_clean[:last_colon]
            port_str = name_clean[last_colon + 1:]
            port = int(port_str) if port_str.isdigit() else 0

        if port == 0:
            continue

        listeners.append(Listener(
            protocol=protocol,
            local_addr=addr,
            local_port=port,
            pid=pid,
            process=command,
            user=user,
            state=state,
        ))

    return listeners


def parse_ss_output(output):
    """Parse ss -tlnp / ss -ulnp output into Listener objects."""
    listeners = []
    lines = output.strip().split("\n")

    if len(lines) < 2:
        return listeners

    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 5:
            continue

        state = parts[0]
        # parts[1] = Recv-Q, parts[2] = Send-Q
        local = parts[3]
        # parts[4] = peer

        # Determine protocol from state/context
        protocol = "tcp"
        if state == "UNCONN":
            protocol = "udp"

        # Parse local address
        addr = "*"
        port = 0

        if local.startswith("["):
            # IPv6
            bracket_end = local.rfind("]")
            if bracket_end > 0:
                addr = local[1:bracket_end]
                port_str = local[bracket_end + 2:]
                port = int(port_str) if port_str.isdigit() else 0
        elif ":" in local:
            last_colon = local.rfind(":")
            addr = local[:last_colon]
            port_str = local[last_colon + 1:]
            port = int(port_str) if port_str.isdigit() else 0

        if port == 0 and local != "*:*":
            continue

        # Extract PID and process from users column
        pid = 0
        process = ""
        user = ""

        # Look for users:(...) in remaining parts
        rest = " ".join(parts[5:]) if len(parts) > 5 else ""
        pid_match = re.search(r'pid=(\d+)', rest)
        if pid_match:
            pid = int(pid_match.group(1))

        proc_match = re.search(r'"([^"]+)"', rest)
        if proc_match:
            process = proc_match.group(1)

        # Try to get process name from /proc if we have a PID
        if pid and not process:
            try:
                with open(f"/proc/{pid}/comm", "r") as f:
                    process = f.read().strip()
            except (IOError, PermissionError):
                pass

        listeners.append(Listener(
            protocol=protocol,
            local_addr=addr if addr != "0.0.0.0" and addr != "::" and addr != "*" else "*",
            local_port=port,
            pid=pid,
            process=process,
            user=user,
            state="LISTEN" if protocol == "tcp" else "UNCONN",
        ))

    return listeners


def parse_netstat_output(output):
    """Parse netstat -tlnp / netstat -ulnp output into Listener objects."""
    listeners = []
    lines = output.strip().split("\n")

    for line in lines:
        parts = line.split()
        if len(parts) < 4:
            continue

        proto = parts[0].lower()
        if proto not in ("tcp", "tcp6", "udp", "udp6"):
            continue

        protocol = "tcp" if "tcp" in proto else "udp"

        # parts[1] = Recv-Q, parts[2] = Send-Q (or local addr on some systems)
        local = parts[3]

        # Parse local address
        addr = "*"
        port = 0
        if ":" in local:
            last_colon = local.rfind(":")
            addr = local[:last_colon]
            port_str = local[last_colon + 1:]
            port = int(port_str) if port_str.isdigit() else 0

        if port == 0:
            continue

        # PID/Program
        pid = 0
        process = ""
        pid_prog = parts[-1] if len(parts) >= 7 else ""
        if "/" in pid_prog:
            pid_str, process = pid_prog.split("/", 1)
            pid = int(pid_str) if pid_str.isdigit() else 0

        listeners.append(Listener(
            protocol=protocol,
            local_addr=addr if addr not in ("0.0.0.0", "::", "[::]") else "*",
            local_port=port,
            pid=pid,
            process=process,
        ))

    return listeners


def get_listeners():
    """Get all listening ports using the best available method."""
    listeners = []

    if IS_MACOS:
        # Find lsof (may be in /usr/sbin which isn't always in PATH)
        lsof_cmd = "lsof"
        for path in ["/usr/sbin/lsof", "/usr/bin/lsof", "lsof"]:
            if os.path.isfile(path):
                lsof_cmd = path
                break

        # Use lsof on macOS
        try:
            result = subprocess.run(
                [lsof_cmd, "-i", "-P", "-n", "-sTCP:LISTEN"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                listeners.extend(parse_lsof_output(result.stdout))
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        # Also get UDP listeners
        try:
            result = subprocess.run(
                [lsof_cmd, "-i", "UDP", "-P", "-n"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                for l in parse_lsof_output(result.stdout):
                    l.protocol = "udp"
                    listeners.append(l)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    elif IS_LINUX:
        # Try ss first (modern)
        try:
            result = subprocess.run(
                ["ss", "-tlnp"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                listeners.extend(parse_ss_output(result.stdout))
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # Fall back to netstat
            try:
                result = subprocess.run(
                    ["netstat", "-tlnp"],
                    capture_output=True, text=True, timeout=10,
                )
                if result.returncode == 0:
                    listeners.extend(parse_netstat_output(result.stdout))
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

        # UDP
        try:
            result = subprocess.run(
                ["ss", "-ulnp"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                for l in parse_ss_output(result.stdout):
                    l.protocol = "udp"
                    listeners.append(l)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    # Deduplicate by (protocol, port, address)
    seen = set()
    unique = []
    for l in listeners:
        key = (l.protocol, l.local_port, l.local_addr)
        if key not in seen:
            seen.add(key)
            unique.append(l)

    # Sort by port
    unique.sort(key=lambda l: (l.local_port, l.protocol))

    return unique


# ─── Output ──────────────────────────────────────────────────────────────────

def port_color(port):
    """Color-code port numbers by category."""
    if port < 1024:
        return cyan(str(port))  # System/well-known
    elif port < 10000:
        return green(str(port))  # Common application
    else:
        return yellow(str(port))  # High/ephemeral


def proto_color(proto):
    """Color-code protocols."""
    if proto == "tcp":
        return blue("TCP")
    return magenta("UDP")


def print_table(listeners, show_all=False):
    """Print a formatted table of listeners."""
    if not listeners:
        print(dim("  No listening ports found."))
        print(dim("  (Try running with sudo for complete results)"))
        return

    # Header
    print()
    header = f"  {'PROTO':<7} {'PORT':>7}  {'ADDRESS':<20} {'PID':>7}  {'PROCESS':<20} {'SERVICE'}"
    print(bold(header))
    print(dim("  " + "─" * 80))

    for l in listeners:
        proto = proto_color(l.protocol)
        port = port_color(l.local_port)
        addr = l.local_addr if l.local_addr != "*" else dim("*")
        pid = str(l.pid) if l.pid else dim("-")
        proc = l.process if l.process else dim("-")
        service = dim(l.service) if l.service else ""

        # Truncate long process names
        if len(proc) > 20 and USE_COLOR:
            proc = proc[:18] + ".."

        print(f"  {proto:<7} {port:>7}  {addr:<20} {pid:>7}  {proc:<20} {service}")

    print()
    tcp_count = sum(1 for l in listeners if l.protocol == "tcp")
    udp_count = sum(1 for l in listeners if l.protocol == "udp")
    parts = [f"{len(listeners)} listening"]
    if tcp_count:
        parts.append(f"{tcp_count} TCP")
    if udp_count:
        parts.append(f"{udp_count} UDP")
    print(dim(f"  {' · '.join(parts)}"))
    print()


def print_compact(listeners):
    """Print compact one-line-per-port output."""
    for l in listeners:
        svc = f" ({l.service})" if l.service else ""
        proc = f" [{l.process}]" if l.process else ""
        pid = f" pid={l.pid}" if l.pid else ""
        print(f"{l.protocol:>3} {l.local_port:>5} {l.local_addr:<15}{proc}{pid}{svc}")


def print_grouped(listeners):
    """Print listeners grouped by process."""
    groups = {}
    for l in listeners:
        key = l.process or "(unknown)"
        if key not in groups:
            groups[key] = []
        groups[key].append(l)

    print()
    for proc_name, entries in sorted(groups.items()):
        pids = set(e.pid for e in entries if e.pid)
        pid_str = ", ".join(str(p) for p in sorted(pids)) if pids else "-"
        print(bold(f"  {proc_name}") + dim(f"  (PID {pid_str})"))

        for l in sorted(entries, key=lambda e: e.local_port):
            svc = dim(f"  {l.service}") if l.service else ""
            addr = l.local_addr if l.local_addr != "*" else "*"
            print(f"    {proto_color(l.protocol)} {port_color(l.local_port):>5}  {addr}{svc}")
        print()


def output_json(listeners):
    """Output JSON."""
    data = {
        "listeners": [l.to_dict() for l in listeners],
        "summary": {
            "total": len(listeners),
            "tcp": sum(1 for l in listeners if l.protocol == "tcp"),
            "udp": sum(1 for l in listeners if l.protocol == "udp"),
        }
    }
    print(json.dumps(data, indent=2))


# ─── CLI ─────────────────────────────────────────────────────────────────────

def build_parser():
    p = argparse.ArgumentParser(
        prog="portmap",
        description="Friendly Local Port Listener Display — see what's listening on your machine.",
        epilog="Examples:\n"
               "  portmap                          Show all listening ports\n"
               "  portmap --tcp                    TCP only\n"
               "  portmap --udp                    UDP only\n"
               "  portmap --port 8080              Filter by port\n"
               "  portmap --process python          Filter by process name\n"
               "  portmap --pid 1234               Filter by PID\n"
               "  portmap --group                  Group by process\n"
               "  portmap -o json                  JSON output\n"
               "  portmap --watch                  Live refresh\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    p.add_argument("-V", "--version", action="version", version=f"portmap {__version__}")

    # Filters
    filt = p.add_argument_group("filters")
    filt.add_argument("--tcp", action="store_true", help="Show TCP only")
    filt.add_argument("--udp", action="store_true", help="Show UDP only")
    filt.add_argument("--port", "-p", type=int, action="append", default=[],
                       help="Filter by port number (repeatable)")
    filt.add_argument("--process", type=str, default=None,
                       help="Filter by process name (substring match)")
    filt.add_argument("--pid", type=int, default=None,
                       help="Filter by PID")

    # Display
    disp = p.add_argument_group("display")
    disp.add_argument("-o", "--output", choices=["table", "compact", "group", "json"],
                       default="table", help="Output format (default: table)")
    disp.add_argument("--no-color", action="store_true", help="Disable colors")

    # Modes
    modes = p.add_argument_group("modes")
    modes.add_argument("--watch", "-w", action="store_true",
                        help="Live refresh mode (2s interval)")
    modes.add_argument("--interval", type=float, default=2.0,
                        help="Refresh interval for --watch (default: 2.0s)")
    modes.add_argument("--list-services", action="store_true",
                        help="List known service mappings and exit")

    return p


def run():
    parser = build_parser()
    args = parser.parse_args()

    global USE_COLOR
    if args.no_color:
        USE_COLOR = False

    # List services mode
    if args.list_services:
        print(bold("\nKnown Services:"))
        print()
        for port, name in sorted(SERVICES.items()):
            print(f"  {port:>5}  {name}")
        print(f"\n  {len(SERVICES)} services mapped\n")
        return 0

    # Watch mode
    if args.watch:
        try:
            while True:
                # Clear screen
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()

                print(bold(f"portmap v{__version__}") + dim(f"  (refreshing every {args.interval}s, Ctrl+C to stop)"))

                listeners = get_listeners()
                listeners = apply_filters(listeners, args)
                print_table(listeners)

                time.sleep(args.interval)
        except KeyboardInterrupt:
            print()
            return 0

    # Normal mode
    listeners = get_listeners()
    listeners = apply_filters(listeners, args)

    if args.output == "json":
        output_json(listeners)
    elif args.output == "compact":
        print_compact(listeners)
    elif args.output == "group":
        print_grouped(listeners)
    else:
        print_table(listeners)

    return 0


def apply_filters(listeners, args):
    """Apply CLI filters to listeners."""
    if args.tcp and not args.udp:
        listeners = [l for l in listeners if l.protocol == "tcp"]
    elif args.udp and not args.tcp:
        listeners = [l for l in listeners if l.protocol == "udp"]

    if args.port:
        listeners = [l for l in listeners if l.local_port in args.port]

    if args.process:
        pat = args.process.lower()
        listeners = [l for l in listeners if pat in l.process.lower()]

    if args.pid:
        listeners = [l for l in listeners if l.pid == args.pid]

    return listeners


if __name__ == "__main__":
    sys.exit(run())
