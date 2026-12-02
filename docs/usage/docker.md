# Docker

:::{note} Beta version
LODE 2 is under development and in beta: anything described in this documentation may change.
:::

The image listens on port `8080`.

## Quick start

```bash
docker build -t lode .
docker run -p 8080:8080 lode
```

Open `http://localhost:8080`.

## From Docker Hub

```bash
docker run -p 8080:8080 opencitations/lode:latest
```

Replace `latest` with the desired version tag.

## With persistent storage

Uploads and fetched URLs are kept on disk in the spool, `/spool` in the image, which is a
volume. Mount a named volume on it to keep uploads when the container is recreated, so an
`upload_id` keeps working after an update:

```bash
docker run -p 8080:8080 \
  -v lode-spool:/spool \
  -e LODE_SPOOL_TTL=86400 \
  opencitations/lode:latest
```

The container runs as a non-root user (uid `10001`). A new named volume takes the owner of
`/spool` from the image, so it is writable. A host folder mounted on `/spool`
(`-v ./spool:/spool`) must be writable by uid `10001`.

## Production (read-only filesystem)

```bash
docker run -p 8080:8080 \
  --read-only \
  --tmpfs /tmp \
  -v lode-spool:/spool \
  opencitations/lode:latest
```

The static site builds go to `LODE_BUILD_DIR`, under `/tmp`: they are removed once the ZIP is
sent, so they need no volume.

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LODE_SPOOL_DIR` | `/spool` in the image (`<system temp>/lode-spool` outside Docker) | Where uploads and fetched URLs are kept |
| `LODE_SPOOL_TTL` | `14400` (4 hours) | Seconds an upload or a fetched URL is kept; after that an `upload_id` answers "Upload expired" |
| `LODE_SPOOL_MAX_BYTES` | `1073741824` (1 GB) | Size of the spool; beyond it the oldest entries are removed first |
| `LODE_BUILD_DIR` | `/tmp/lode-builds` | Build workspace |
| `LODE_DEBUG` | `false` | Enable debug tracebacks |

An invalid or non-positive value of `LODE_SPOOL_TTL` or `LODE_SPOOL_MAX_BYTES` is ignored
with a warning in the log, and the default is used.
