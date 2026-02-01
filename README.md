# portmap

**Friendly Local Port Listener Display** — see what's listening on your machine, without decoding cryptic `lsof` or `netstat` output.

Zero dependencies. Pure Python (stdlib only). Single file. Works on macOS and Linux.

## Why?

```bash
# What you get from lsof:
$ lsof -i -P -n
COMMAND   PID  USER  FD   TYPE  DEVICE SIZE/OFF NODE NAME
node    59110 molty  15u  IPv4 0x5abf  0t0     TCP  127.0.0.1:18789 (LISTEN)

# What you get from portmap:
$ portmap
  PROTO    PORT  ADDRESS              PID  PROCESS              SERVICE
  ──────────────────────────────────────────────────────────────────────
  TCP     18789  127.0.0.1          59110  node
  TCP      5432  *                   1234  postgres             PostgreSQL
  TCP      8080  *                   5678  java                 HTTP Proxy
```

Clean, readable, color-coded. Immediately useful.

## Install

```bash
curl -o portmap.py https://raw.githubusercontent.com/kriskimmerle/portmap/main/portmap.py
chmod +x portmap.py
```

Requires Python 3.7+.

## Quick Start

```bash
# Show all listening ports
portmap

# TCP only
portmap --tcp

# Filter by port
portmap --port 8080

# Filter by process
portmap --process postgres

# Group by process
portmap -o group

# JSON output
portmap -o json

# Live refresh (like watch)
portmap --watch

# Compact one-liner format
portmap -o compact
```

## Features

- **Auto-detection**: Uses `lsof` on macOS, `ss`/`netstat` on Linux
- **130+ service mappings**: Recognizes PostgreSQL, Redis, MySQL, Kafka, Docker, Kubernetes, and more
- **Color-coded**: Ports colored by range (system/application/high), protocols colored by type
- **4 output formats**: table (default), compact, grouped by process, JSON
- **Filtering**: By protocol, port, process name, or PID
- **Watch mode**: Live refresh with configurable interval
- **Cross-platform**: macOS and Linux

## Output Formats

### Table (default)

```
  PROTO    PORT  ADDRESS              PID  PROCESS              SERVICE
  ──────────────────────────────────────────────────────────────────────
  TCP        22  *                      1  sshd                 SSH
  TCP        80  *                    456  nginx                HTTP
  TCP      5432  127.0.0.1           1234  postgres             PostgreSQL
  TCP      6379  127.0.0.1           5678  redis-server         Redis
  UDP      5353  *                    789  mDNSResponder
```

### Grouped by Process

```
  nginx  (PID 456)
    TCP    80  *  HTTP
    TCP   443  *  HTTPS

  postgres  (PID 1234)
    TCP  5432  127.0.0.1  PostgreSQL
```

### Compact

```
tcp    22 *               [sshd] pid=1 (SSH)
tcp    80 *               [nginx] pid=456 (HTTP)
tcp  5432 127.0.0.1       [postgres] pid=1234 (PostgreSQL)
```

### JSON

```json
{
  "listeners": [
    {"protocol": "tcp", "port": 5432, "address": "127.0.0.1",
     "pid": 1234, "process": "postgres", "service": "PostgreSQL"}
  ],
  "summary": {"total": 1, "tcp": 1, "udp": 0}
}
```

## Usage

```
portmap [OPTIONS]

Filters:
  --tcp                 Show TCP only
  --udp                 Show UDP only
  -p, --port PORT       Filter by port (repeatable)
  --process NAME        Filter by process name (substring)
  --pid PID             Filter by PID

Display:
  -o, --output FORMAT   table (default), compact, group, json
  --no-color            Disable colors

Modes:
  -w, --watch           Live refresh mode
  --interval SECS       Refresh interval (default: 2.0)
  --list-services       Show all known service mappings
```

## Comparison

| Feature | portmap | lsof -i | ss -tlnp | netstat |
|---------|---------|---------|----------|---------|
| Readable output | ✅ | ❌ | ❌ | ❌ |
| Service names | ✅ (130+) | ❌ | ❌ | partial |
| Color-coded | ✅ | ❌ | ❌ | ❌ |
| Process grouping | ✅ | ❌ | ❌ | ❌ |
| JSON output | ✅ | ❌ | ❌ | ❌ |
| Watch mode | ✅ | ❌ | ❌ | ❌ |
| Cross-platform | ✅ | macOS/Linux | Linux | Linux |
| Zero deps | ✅ | ✅ | ✅ | ✅ |

## License

MIT
