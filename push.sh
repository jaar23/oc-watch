# Build the image
docker build -t oc-watch-operator:latest .

# Tag for your registry
docker tag oc-watch-operator:latest quay.io/jaar23/oc-watch-operator:latest

# Push to registry
docker push quay.io/jaar23/oc-watch-operator:latest

# For OpenShift internal registry
docker tag oc-watch-operator:latest image-registry.openshift-image-registry.svc:5000/oc-watch/oc-watch-operator:latest
docker push image-registry.openshift-image-registry.svc:5000/oc-watch/oc-watch-operator:latest