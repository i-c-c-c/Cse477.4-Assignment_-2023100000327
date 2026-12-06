# Deploy steps (run in ~/cse477-project, after copying k8s/ there)

Set your real ID once per terminal:
    export NS=cse477-<YOUR_STUDENT_ID>

## 0. Images must be on Docker Hub (K3s uses containerd, not Docker's local images)
    docker login
    docker push redvex1/cse477-api:v1
    docker push redvex1/cse477-web:v1
(Docker Hub repos must be Public, per the PDF.)

## 1. Namespace + config + secret
    sudo kubectl create namespace $NS
    sudo kubectl apply -n $NS -f k8s/configmap.yaml
    sudo kubectl create secret generic cse477-secret -n $NS \
      --from-literal=DB_PASSWORD='choose-a-password' \
      --from-literal=MINIO_ROOT_USER='minioadmin1' \
      --from-literal=MINIO_ROOT_PASSWORD='choose-another-password'
    # never apply secret.example.yaml; never commit real passwords

## 2. Database first (wait until 1/1 Ready; first start can take 1-2 min)
    sudo kubectl apply -n $NS -f k8s/postgres.yaml
    sudo kubectl get pods -n $NS -w          # Ctrl+C when postgres-0 is 1/1

If postgres-0 is NOT ready after 3 min, collect evidence (read-only):
    sudo kubectl logs postgres-0 -n $NS
    sudo kubectl logs postgres-0 -n $NS --previous
    sudo kubectl describe pod postgres-0 -n $NS | tail -30

## 3. MinIO, API, Web, Ingress
    sudo kubectl apply -n $NS -f k8s/minio.yaml
    sudo kubectl apply -n $NS -f k8s/api.yaml -f k8s/web.yaml -f k8s/ingress.yaml
    sudo kubectl get all,pvc,ingress -n $NS      # evidence 1.5 #1

## 4. Browser: http://<VM-IP>/   (VMware: use the VM's bridged/host-reachable IP,
##    not 10.0.2.15 if you are on NAT - check `ip a` and your VMware network mode)

## 5. Tests for the report
Persistence:
    sudo kubectl delete pod postgres-0 -n $NS && sudo kubectl get pods -n $NS -w
    (refresh browser: record still there)
Self-healing:
    sudo kubectl delete pod -n $NS $(sudo kubectl get pod -n $NS -l app=api -o name | head -1)
Scaling:
    sudo kubectl scale deployment api -n $NS --replicas=3
    sudo kubectl get pods -n $NS
    sudo kubectl scale deployment api -n $NS --replicas=2
MinIO object (Part 1b evidence):
    sudo kubectl run mc --rm -it --restart=Never -n $NS --image=pgsty/mc -- sh
    # inside:  mc alias set local http://minio:9000 <USER> <PASSWORD> && mc ls local/uploads
