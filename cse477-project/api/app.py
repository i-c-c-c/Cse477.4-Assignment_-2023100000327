import os
import time
import uuid

import boto3
import psycopg2
import psycopg2.extras
from botocore.client import Config
from botocore.exceptions import ClientError
from flask import Flask, Response, jsonify, request
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB upload limit

ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "pdf"}
BUCKET = os.environ.get("MINIO_BUCKET", "uploads")


def get_connection():
    return psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=os.environ.get("DB_PORT", "5432"),
        dbname=os.environ.get("DB_NAME", "campusdb"),
        user=os.environ.get("DB_USER", "campususer"),
        password=os.environ["DB_PASSWORD"],
        connect_timeout=5,
    )


def get_s3():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ACCESS_KEY"],
        aws_secret_access_key=os.environ["MINIO_SECRET_KEY"],
        config=Config(signature_version="s3v4"),
        region_name="us-east-1",
    )


def initialize_database(retries=30, delay=3):
    """Create the table. Retries because the DB may still be starting.
    An advisory lock stops 2 replicas x 2 workers racing each other."""
    for attempt in range(retries):
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute("SELECT pg_advisory_lock(477)")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS items (
                       id SERIAL PRIMARY KEY,
                       title TEXT NOT NULL,
                       item_type TEXT NOT NULL,
                       location TEXT NOT NULL,
                       file_key TEXT,
                       created_at TIMESTAMPTZ DEFAULT now()
                   )"""
            )
            cur.execute("SELECT pg_advisory_unlock(477)")
            conn.commit()
            conn.close()
            print("Database initialized successfully", flush=True)
            return
        except Exception as exc:  # noqa: BLE001
            print(f"DB not ready ({attempt + 1}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    print("WARNING: database initialization failed", flush=True)


def ensure_bucket():
    try:
        s3 = get_s3()
        try:
            s3.head_bucket(Bucket=BUCKET)
        except ClientError:
            s3.create_bucket(Bucket=BUCKET)
    except Exception as exc:  # noqa: BLE001
        print(f"MinIO not ready yet: {exc}", flush=True)


initialize_database()
ensure_bucket()


@app.route("/api/health")
def health():
    # Always HTTP 200 (assignment requirement); DB state is in the body.
    try:
        conn = get_connection()
        conn.close()
        db = "connected"
    except Exception:  # noqa: BLE001
        db = "unavailable"
    return jsonify(status="healthy", database=db), 200


@app.route("/api/items", methods=["GET"])
def list_items():
    conn = get_connection()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(
        "SELECT id, title, item_type, location, file_key, created_at "
        "FROM items ORDER BY id DESC"
    )
    rows = cur.fetchall()
    conn.close()
    for r in rows:
        r["created_at"] = r["created_at"].isoformat()
    return jsonify(rows)


@app.route("/api/items", methods=["POST"])
def add_item():
    title = (request.form.get("title") or "").strip()
    item_type = (request.form.get("item_type") or "").strip()
    location = (request.form.get("location") or "").strip()
    if not title or item_type not in ("lost", "found") or not location:
        return jsonify(error="title, item_type (lost/found) and location required"), 400

    file_key = None
    f = request.files.get("file")
    if f and f.filename:
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_EXT:
            return jsonify(error="file type not allowed"), 400
        file_key = f"{uuid.uuid4().hex}-{secure_filename(f.filename)}"
        ensure_bucket()
        get_s3().upload_fileobj(
            f, BUCKET, file_key, ExtraArgs={"ContentType": f.mimetype}
        )

    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO items (title, item_type, location, file_key) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (title, item_type, location, file_key),
    )
    new_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return jsonify(id=new_id, file_key=file_key), 201


@app.route("/api/files/<path:key>")
def get_file(key):
    try:
        obj = get_s3().get_object(Bucket=BUCKET, Key=key)
    except ClientError:
        return jsonify(error="not found"), 404
    return Response(obj["Body"].read(), mimetype=obj["ContentType"])
