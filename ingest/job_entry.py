"""Cloud Run Job entrypoint: sync raw files from GCS, run the loader, upload a report."""
import datetime, json, pathlib, sys
from google.cloud import storage
from exammitra_ingest import config

BUCKET = "ge-standard-trail-exammitra"

def main():
    client = storage.Client(project=config.PROJECT_ID)
    bucket = client.bucket(BUCKET)
    config.RAW.mkdir(parents=True, exist_ok=True)
    config.CLEAN.mkdir(parents=True, exist_ok=True)
    pulled = []
    for blob in bucket.list_blobs(prefix="raw/"):
        name = pathlib.Path(blob.name).name
        if not name:
            continue
        dest = (config.CLEAN if name.endswith(".csv") else config.RAW) / name
        blob.download_to_filename(dest)
        pulled.append(name)
    print("pulled:", pulled)

    from exammitra_ingest import main as ingest_main
    rc = 0
    try:
        ingest_main.main()
        status = "ok"
    except Exception as e:  # noqa: BLE001
        status, rc = f"error: {e}", 1
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
    report = {"status": status, "pulled": pulled, "at": stamp}
    bucket.blob(f"reports/load-{stamp}.json").upload_from_string(json.dumps(report, indent=1))
    print("report uploaded:", f"reports/load-{stamp}.json")
    sys.exit(rc)

if __name__ == "__main__":
    main()
