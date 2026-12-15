#!/usr/bin/env python3
"""Index release prefixes, or sync the archive and report only uploaded files."""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

ARCHIVE = "s3://mycard/koishipro/archive"


def sync_archive():
    # Keep paths of successful uploads, including updates, in the same job.
    # Let aws decide which files need transferring. Do not parse progress lines.
    command = ["aws", "s3", "--endpoint=https://minio.moenext.com:9000",
               "sync", "--no-progress", "dist/", ARCHIVE]
    files = set()
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            print(line, end="", flush=True)
            if not line.startswith("upload: "):
                continue
            _, marker, name = line.rstrip("\r\n").rpartition(" to " + ARCHIVE + "/")
            if not marker or not name:
                raise RuntimeError("Unrecognized archive upload receipt")
            files.add(name)
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, command)
    return [{"resource": "cdntx", "mode": "Full",
             "path": "/koishipro/archive/" + urllib.parse.quote(name, safe="/")}
            for name in sorted(files)]


def publish(tasks):
    job = ":".join(os.environ[name] for name in ("CI_PROJECT_ID", "CI_PIPELINE_ID", "CI_JOB_NAME"))
    request = urllib.request.Request(
        "https://cdn-manager.moenext.com/api/purge",
        data=json.dumps({"tasks": tasks}).encode(),
        headers={"Content-Type": "application/json", "Idempotency-Key": job,
                 "Authorization": "Bearer " + os.environ["CDN_MANAGER_KEY"]},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)["data"]["result"]
    print("CDN batch", result["id"], result["status"])
    if result["status"] in ("Failed", "Partial"):
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sync-archive"]:
        tasks = sync_archive()
        if not tasks:
            print("No archives uploaded")
    elif len(sys.argv) > 1:
        tasks = [{"resource": "cdntx", "pathPrefix": "/" + value.strip("/") + "/", "mode": "Full"}
                 for value in sys.argv[1:]]
    else:
        raise SystemExit("Missing upload prefix")
    if tasks:
        publish(tasks)
