#!/bin/bash
# File: build.sh
#!/bin/bash

# Set variables
IMAGE_NAME="oc-watch-operator"
IMAGE_TAG="latest"
REGISTRY="quay.io/jaar23"  # Change to your registry

# Build the image
echo "Building Docker image..."
docker build -t ${IMAGE_NAME}:${IMAGE_TAG} .

# Tag for registry (optional)
# docker tag ${IMAGE_NAME}:${IMAGE_TAG} ${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}

echo "Build complete!"
echo "Image: ${IMAGE_NAME}:${IMAGE_TAG}"
# echo "Registry: ${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"
