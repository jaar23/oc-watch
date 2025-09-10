# OpenShift Resource Monitoring Operator (oc-watch)

A comprehensive monitoring operator for OpenShift/Kubernetes clusters that provides real-time insights into resource utilization, pod scheduling issues, and cluster health.

## Features

- **Resource Monitoring**: Track pending pods due to resource constraints
- **Crash Loop Detection**: Identify pods in CrashLoopBackOff with error logs and owner references
- **Custom Resource Health**: Monitor stuck CRDs/CRs in non-success states
- **High Resource Usage**: Detect pods consuming excessive resources (configurable thresholds)
- **Node Optimization**: Recommendations for pod rescheduling and resource balancing
- **REST API**: Full HTTP API for integration and automation
- **OpenShift Integration**: Native OpenShift support with proper RBAC

## Quick Start

### Prerequisites

- OpenShift 4.x or Kubernetes 1.23+
- `kubectl` or `oc` CLI configured
- Cluster admin permissions for deployment

### Deployment

1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd openshift-resource-monitor
   ```

2. **Deploy RBAC and operator**:
   ```bash
   # Create namespace
   kubectl create namespace resource-monitoring
   
   # Apply RBAC permissions
   kubectl apply -f rbac.yaml -n resource-monitoring
   
   # Deploy the operator
   kubectl apply -f operator-deployment.yaml -n resource-monitoring
   
   # Expose the API
   kubectl apply -f service.yaml -n resource-monitoring
   kubectl apply -f route.yaml -n resource-monitoring
   ```

3. **Verify deployment**:
   ```bash
   kubectl get pods -n resource-monitoring
   kubectl get route -n resource-monitoring
   ```

### API Usage

Once deployed, access the API through the OpenShift route:

```bash
# Get cluster information
curl https://monitoring-route-url/api/v1/cluster-info

# Get all monitoring data
curl https://monitoring-route-url/api/v1/monitoring

# Get crash loopback pods
curl https://monitoring-route-url/api/v1/crash-loopback-pods

# Get high resource usage pods
curl https://monitoring-route-url/api/v1/high-resource-pods

# Get stuck custom resources
curl https://monitoring-route-url/api/v1/stuck-resources
```

## API Endpoints

### Monitoring Data
- `GET /api/v1/monitoring` - Complete monitoring data
- `GET /api/v1/cluster-info` - Cluster version and connection status
- `GET /api/v1/auth-mode` - Authentication method information

### Resource Monitoring
- `GET /api/v1/pending-pods` - Pods pending due to resource constraints
- `GET /api/v1/nodes` - Node resource utilization
- `GET /api/v1/cluster-resources` - Total cluster capacity

### Issue Detection
- `GET /api/v1/crash-loopback-pods` - Pods in CrashLoopBackOff state
- `GET /api/v1/stuck-resources` - Stuck custom resources
- `GET /api/v1/high-resource-pods` - Pods exceeding resource thresholds

### Management Operations
- `POST /api/v1/taint` - Add temporary taint to a node
- `DELETE /api/v1/taint` - Remove taint from a node
- `POST /api/v1/refresh` - Force data refresh

### Health
- `GET /api/v1/health` - Health check endpoint

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `PRODUCTION` | Run in production mode (uses service account) | `True` |
| `INSECURE_SKIP_TLS_VERIFY` | Disable SSL verification | `False` |
| `CPU_THRESHOLD` | Absolute CPU threshold (vCPU) | `4.0` |
| `MEMORY_THRESHOLD` | Absolute memory threshold (MiB) | `16384` |
| `CPU_PERCENTAGE_THRESHOLD` | CPU percentage threshold | `5.0` |
| `MEMORY_PERCENTAGE_THRESHOLD` | Memory percentage threshold | `5.0` |
| `OPENSHIFT_API_URL` | OpenShift API endpoint (dev only) | - |
| `OPENSHIFT_TOKEN` | OpenShift token (dev only) | - |

### Resource Thresholds

The operator monitors pods that exceed:
- **Absolute thresholds**: 4 vCPU or 16GB RAM
- **Percentage thresholds**: 5% of total cluster resources

Adjust these values by setting environment variables in the deployment.

## Development

### Local Development Setup

1. **Build the development image**:
   ```bash
   ./build.sh
   ```

2. **Set up development environment**:
   ```bash
   # Export development variables
   export OPENSHIFT_API_URL=https://api.your-cluster:6443
   export OPENSHIFT_TOKEN=your-token-here
   export PRODUCTION=False
   export INSECURE_SKIP_TLS_VERIFY=True
   ```

3. **Run with Docker Compose**:
   ```bash
   docker-compose -f docker-compose.dev.yml up
   ```

4. **Or run directly**:
   ```bash
   python api_operator.py
   ```

### Building the Image

```bash
# Build production image
docker build -t resource-monitoring-operator:latest .

# Build development image
docker build -t resource-monitoring-operator:dev .

# Push to registry
docker tag resource-monitoring-operator:latest quay.io/your-username/resource-monitoring-operator:latest
docker push quay.io/your-username/resource-monitoring-operator:latest
```

### Testing

```bash
# Run basic health check
curl http://localhost:8080/api/v1/health

# Test API endpoints
curl http://localhost:8080/api/v1/monitoring

# Test taint operations
curl -X POST http://localhost:8080/api/v1/taint \
  -H "Content-Type: application/json" \
  -d '{"node_name": "worker-1", "key": "maintenance", "value": "true", "duration": 300}'
```

## Customization

### Adding Custom Resource Monitoring

To add monitoring for additional CRDs, modify the `get_stuck_custom_resources` method:

```python
def get_stuck_custom_resources(self):
    crd_patterns = [
        # Add your custom CRD patterns here
        {"group": "your.group.com", "version": "v1", "plural": "yourresources"},
        # ... existing patterns
    ]
    # ... rest of the method
```

### Modifying Resource Thresholds

Update the threshold calculations in the deployment:

```yaml
env:
- name: CPU_THRESHOLD
  value: "8.0"  # 8 vCPU threshold
- name: MEMORY_THRESHOLD
  value: "32768"  # 32GB threshold
- name: CPU_PERCENTAGE_THRESHOLD
  value: "10.0"  # 10% of cluster
- name: MEMORY_PERCENTAGE_THRESHOLD
  value: "10.0"  # 10% of cluster
```

## Troubleshooting

### Common Issues

1. **Permission Denied Errors**:
   ```bash
   # Check RBAC permissions
   kubectl auth can-i get pods --as=system:serviceaccount:resource-monitoring:monitoring-operator-sa
   
   # Update RBAC rules if needed
   kubectl apply -f enhanced-rbac.yaml
   ```

2. **API Connection Issues**:
   ```bash
   # Check operator logs
   kubectl logs -f deployment/resource-monitoring-operator -n resource-monitoring
   
   # Verify service account token
   kubectl describe secret monitoring-operator-sa-token -n resource-monitoring
   ```

3. **High Resource Usage**:
   ```bash
   # Adjust operator resource limits
   kubectl patch deployment resource-monitoring-operator -n resource-monitoring \
     -p '{"spec":{"template":{"spec":{"containers":[{"name":"operator","resources":{"limits":{"cpu":"1000m","memory":"512Mi"}}}]}}}}'
   ```

### Logging

The operator provides detailed logging. Check logs with:

```bash
kubectl logs -f deployment/resource-monitoring-operator -n resource-monitoring
```

## API Response Examples

### Crash Loopback Pod
```json
{
  "name": "default/webapp-1",
  "container": "webapp",
  "restart_count": 15,
  "reason": "CrashLoopBackOff",
  "message": "Back-off 5m0s restarting failed container",
  "logs": [
    "2024-01-15T10:30:45Z ERROR: Database connection failed",
    "2024-01-15T10:30:45Z ERROR: Connection refused"
  ],
  "owners": [
    {
      "kind": "Deployment",
      "name": "webapp-deployment",
      "api_version": "apps/v1"
    }
  ]
}
```

### High Resource Pod
```json
{
  "name": "ai-training/tensorflow-job-1",
  "cpu": 8.5,
  "memory": 32768,
  "cpu_percentage": 12.5,
  "memory_percentage": 15.2,
  "node": "worker-gpu-1",
  "exceeds_absolute": true,
  "exceeds_percentage": true
}
```

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/new-feature`
3. Commit changes: `git commit -am 'Add new feature'`
4. Push to branch: `git push origin feature/new-feature`
5. Submit a pull request

## License

This project is licensed under the Apache License 2.0 - see the LICENSE file for details.

## Support

For support and questions:
- Open an issue on GitHub
- Check the troubleshooting section
- Review OpenShift documentation for RBAC and API access

## Roadmap

- [ ] Web UI dashboard
- [ ] Alerting integration (Slack, PagerDuty, etc.)
- [ ] Historical data storage
- [ ] Automated remediation actions
- [ ] Multi-cluster support
- [ ] Custom metric exporters
- [ ] Grafana dashboards integration

---

**Note**: This operator is designed for OpenShift but works with any Kubernetes cluster. Some OpenShift-specific features require running on an OpenShift platform.