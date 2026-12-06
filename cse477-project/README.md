# CampusFind: three-tier lost-and-found app on Kubernetes

CSE477 Cloud Computing, Assignment 1 (Part 1 and Part 1b)
Student: Iftakhairul Islam Chowdhury, ID 2023100000327, Section: CSE477.4
Images: `redvex1/cse477-api:v1`, `redvex1/cse477-web:v1` (Docker Hub, public)

## What the app does

CampusFind is a small lost-and-found board. Users report a lost or found item
(title, type, location) with an optional file (image or PDF). The page lists all
records and links to the uploaded file. The footer shows the student name and ID.

| Tier | Tech | Container |
|------|------|-----------|
| Web | static HTML/CSS/JS served by nginx | `cse477-web` |
| App | Python Flask + gunicorn, REST API | `cse477-api` |
| Data | PostgreSQL 16 (official image) | `postgres:16` |
| Files | MinIO, S3 API (`pgsty/minio` community build) | StatefulSet |

API endpoints: `GET /api/health`, `GET /api/items`, `POST /api/items`
(multipart form), `GET /api/files/<key>`. The database stores only the object
key of an uploaded file; the file itself is stored in the MinIO bucket `uploads`.

## Code sources

- The application code (`api/`, `web/`), Dockerfiles and Kubernetes manifests
  were written with AI assistance (Claude, Anthropic) and then reviewed,
  tested and debugged by me. See the AI use declaration in the report.
- Base images: `python:3.12-slim`, `nginx:1.27-alpine`, `postgres:16`,
  `pgsty/minio:RELEASE.2026-08-04T00-00-00Z`, `pgsty/mc`.
- Python libraries: Flask, gunicorn, psycopg2-binary, boto3.

## Repository layout

```
api/   app.py, requirements.txt, Dockerfile, .dockerignore
web/   index.html, style.css, app.js, nginx.conf, Dockerfile, .dockerignore
k8s/   configmap.yaml, secret.example.yaml, postgres.yaml, api.yaml,
       web.yaml, ingress.yaml, minio.yaml
docker-compose.yml   local test only
.env.example         placeholder values for local test
```

## Build and push images

```bash
export DH=redvex1
docker build -t $DH/cse477-api:v1 ./api
docker build -t $DH/cse477-web:v1 ./web
docker login
docker push $DH/cse477-api:v1
docker push $DH/cse477-web:v1
```

Build on the same CPU type as the lab VM (amd64 on VirtualBox).

## Optional local test with Docker Compose

```bash
cp .env.example .env      # then edit the passwords
docker compose up -d --build
curl -i localhost:8080/api/health
```

## Deploy on K3s (single node)

Requires a working K3s and `kubectl` (copy `/etc/rancher/k3s/k3s.yaml` to
`~/.kube/config`). Never commit a kubeconfig.

```bash
export NS=cse477-2023100000327
kubectl create namespace $NS
kubectl apply -n $NS -f k8s/configmap.yaml
```

Create the real Secret (see `k8s/secret.example.yaml` for the keys). Do not
apply the example file, and never commit real passwords:

```bash
read -s -p "DB password: " DBP; echo
read -s -p "MinIO password (8+ chars): " MP; echo
kubectl create secret generic cse477-secret -n $NS \
  --from-literal=DB_PASSWORD="$DBP" \
  --from-literal=MINIO_ROOT_USER=minioadmin1 \
  --from-literal=MINIO_ROOT_PASSWORD="$MP"
unset DBP MP
```

Deploy in this order, waiting for each pod to be `1/1 Running`:

```bash
kubectl apply -n $NS -f k8s/postgres.yaml
kubectl apply -n $NS -f k8s/api.yaml
kubectl apply -n $NS -f k8s/web.yaml -f k8s/ingress.yaml
kubectl apply -n $NS -f k8s/minio.yaml
kubectl get all,pvc,ingress -n $NS
```

Open `http://<VM-IP>/` in a browser (Traefik Ingress: `/` goes to the web
tier, `/api` to the app tier).

## Kubernetes objects used

Namespace, Deployment (web, api with 2 replicas), StatefulSet + PVC
(PostgreSQL and MinIO), Service (one per tier; the PostgreSQL Service is
headless and cluster-internal), Ingress (Traefik), ConfigMap (DB host/name,
MinIO endpoint and bucket), Secret (DB and MinIO passwords), readiness and
liveness probes on the API (`/api/health`), resource requests and limits on
every container.

## Tests (PDF section 1.5)

```bash
# persistence
kubectl exec postgres-0 -n $NS -- psql -U campususer -d campusdb -c "SELECT id, title FROM items;"
kubectl delete pod postgres-0 -n $NS
# wait for 1/1 Running, then run the SELECT again

# self-healing
kubectl delete pod <one-api-pod> -n $NS

# scaling
kubectl scale deployment api -n $NS --replicas=3
kubectl get pods -n $NS -l app=api
kubectl scale deployment api -n $NS --replicas=2
```

## Known issue and workaround: AppArmor on this VM

On this VM (Ubuntu with a recent kernel), K3s's default AppArmor profile
denied `signal` operations between processes inside the container
(`apparmor="DENIED" operation="signal"` in `dmesg`). PostgreSQL and gunicorn
then failed with `Permission denied` when signalling their own child
processes. The postgres and api pod specs therefore set
`securityContext.appArmorProfile.type: Unconfined`, and Postgres also runs as
UID 999. This relaxes confinement for those pods and is acceptable for a lab
VM, not for production.
