# File: api_operator.py
import kubernetes.client
from kubernetes.client.rest import ApiException
from kubernetes.config import load_incluster_config, load_kube_config, ConfigException
import time
import json
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any
from flask import Flask, jsonify, request
import threading
import logging
import os
import ssl
import urllib3
from urllib3.exceptions import InsecureRequestWarning

# Disable SSL warnings
urllib3.disable_warnings(InsecureRequestWarning)
ssl._create_default_https_context = ssl._create_unverified_context

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

class EnhancedResourceMonitoringOperator:
    def __init__(self):
        self.api_client = None
        self.core_v1 = None
        self.apps_v1 = None
        self.custom_objects_api = None
        self.batch_v1 = None
        
        # Resource thresholds (configurable via env vars)
        self.cpu_threshold = float(os.getenv('CPU_THRESHOLD', '4.0'))  # 4 vCPU
        self.memory_threshold = float(os.getenv('MEMORY_THRESHOLD', '16384'))  # 16GB in MiB
        self.cpu_percentage_threshold = float(os.getenv('CPU_PERCENTAGE_THRESHOLD', '5.0'))  # 5% of cluster
        self.memory_percentage_threshold = float(os.getenv('MEMORY_PERCENTAGE_THRESHOLD', '5.0'))  # 5% of cluster
        
        self.monitoring_data = {
            "last_updated": None,
            "pending_pods": [],
            "crash_loopback_pods": [],
            "stuck_custom_resources": [],
            "high_resource_pods": [],
            "node_usage": {},
            "cluster_resources": {},
            "recommendations": [],
            "active_taints": {},
            "cluster_info": {},
            "auth_mode": "unknown"
        }
        
        # Configuration
        self.is_production = os.getenv('PRODUCTION', 'False').lower() == 'true'
        self.insecure_skip_tls_verify = os.getenv('INSECURE_SKIP_TLS_VERIFY', 'False').lower() == 'true'
        
        # Initialize Kubernetes client
        self._init_kubernetes_client()
        
    def _init_kubernetes_client(self):
        """Initialize Kubernetes client with appropriate authentication"""
        try:
            if self.is_production:
                logger.info("Running in PRODUCTION mode - using in-cluster service account")
                load_incluster_config()
                self.monitoring_data['auth_mode'] = 'service-account'
            else:
                logger.info("Running in DEVELOPMENT mode")
                try:
                    load_kube_config()
                    self.monitoring_data['auth_mode'] = 'kubeconfig'
                    logger.info("Using kubeconfig for authentication")
                except ConfigException:
                    openshift_api_url = os.getenv('OPENSHIFT_API_URL')
                    openshift_token = os.getenv('OPENSHIFT_TOKEN')
                    
                    if openshift_api_url and openshift_token:
                        logger.info("Using explicit OpenShift credentials")
                        configuration = kubernetes.client.Configuration()
                        configuration.host = openshift_api_url
                        configuration.api_key['authorization'] = openshift_token
                        configuration.api_key_prefix['authorization'] = 'Bearer'
                        
                        if self.insecure_skip_tls_verify:
                            configuration.verify_ssl = False
                            configuration.ssl_ca_cert = None
                            logger.info("SSL verification disabled")
                        
                        self.api_client = kubernetes.client.ApiClient(configuration)
                        self.monitoring_data['auth_mode'] = 'explicit-token'
                    else:
                        try:
                            load_incluster_config()
                            self.monitoring_data['auth_mode'] = 'service-account-fallback'
                            logger.info("Fell back to in-cluster service account")
                        except:
                            raise Exception("No valid Kubernetes configuration found")
            
            if not self.api_client:
                self.api_client = kubernetes.client.ApiClient()
                
            self.core_v1 = kubernetes.client.CoreV1Api(self.api_client)
            self.apps_v1 = kubernetes.client.AppsV1Api(self.api_client)
            self.custom_objects_api = kubernetes.client.CustomObjectsApi(self.api_client)
            self.batch_v1 = kubernetes.client.BatchV1Api(self.api_client)
            
            logger.info(f"Kubernetes client initialized with auth mode: {self.monitoring_data['auth_mode']}")
            
        except Exception as e:
            logger.error(f"Failed to initialize Kubernetes client: {e}")
            raise
    
    def test_connection(self):
        """Test connection to Kubernetes API"""
        try:
            api_instance = kubernetes.client.VersionApi(self.api_client)
            version_info = api_instance.get_code()
            
            cluster_version = "Unknown"
            try:
                openshift_version = self.custom_objects_api.list_cluster_custom_object(
                    group="config.openshift.io",
                    version="v1",
                    plural="clusterversions"
                )
                if openshift_version.get('items'):
                    cluster_version = openshift_version['items'][0]['status']['desired']['version']
            except:
                pass
            
            self.monitoring_data['cluster_info'] = {
                'kubernetes_version': version_info.git_version,
                'platform': 'OpenShift' if cluster_version != "Unknown" else 'Kubernetes',
                'cluster_version': cluster_version,
                'connection_status': 'Connected',
                'auth_mode': self.monitoring_data['auth_mode']
            }
            
            return True
            
        except ApiException as e:
            logger.error(f"API connection failed: {e}")
            self.monitoring_data['cluster_info'] = {
                'connection_status': f'Error: {e}',
                'auth_mode': self.monitoring_data['auth_mode']
            }
            return False
    
    def get_crash_loopback_pods(self):
        """Get pods in CrashLoopBackOff state with error logs and owners"""
        crash_loop_pods = []
        
        try:
            pods = self.core_v1.list_pod_for_all_namespaces()
            
            for pod in pods.items:
                if pod.status.container_statuses:
                    for container_status in pod.status.container_statuses:
                        if (container_status.state and 
                            container_status.state.waiting and 
                            container_status.state.waiting.reason == "CrashLoopBackOff"):
                            
                            # Get pod logs (last 10 lines)
                            logs = self._get_pod_logs(pod.metadata.name, pod.metadata.namespace, 
                                                    container_status.name, tail_lines=10)
                            
                            # Get owner references
                            owners = self._get_pod_owners(pod)
                            
                            crash_loop_pods.append({
                                "name": f"{pod.metadata.namespace}/{pod.metadata.name}",
                                "container": container_status.name,
                                "restart_count": container_status.restart_count,
                                "reason": container_status.state.waiting.reason,
                                "message": container_status.state.waiting.message,
                                "logs": logs,
                                "owners": owners,
                                "creation_timestamp": pod.metadata.creation_timestamp.isoformat() if pod.metadata.creation_timestamp else None
                            })
                            break
            
            return crash_loop_pods
            
        except ApiException as e:
            logger.error(f"Error getting crash loopback pods: {e}")
            return []
    
    def _get_pod_logs(self, pod_name, namespace, container_name, tail_lines=10):
        """Get logs from a pod container"""
        try:
            logs = self.core_v1.read_namespaced_pod_log(
                name=pod_name,
                namespace=namespace,
                container=container_name,
                tail_lines=tail_lines,
                timestamps=True
            )
            return logs.split('\n')[-tail_lines:]  # Return last few lines
        except ApiException as e:
            return [f"Error getting logs: {e}"]
    
    def _get_pod_owners(self, pod):
        """Get owner references for a pod"""
        owners = []
        if pod.metadata.owner_references:
            for owner_ref in pod.metadata.owner_references:
                owners.append({
                    "kind": owner_ref.kind,
                    "name": owner_ref.name,
                    "api_version": owner_ref.api_version
                })
        return owners
    
    def get_stuck_custom_resources(self):
        """Get CRDs/CRs that are stuck in progress or not successful"""
        stuck_resources = []
        
        # Common CRD patterns that might get stuck
        crd_patterns = [
            {"group": "operators.coreos.com", "version": "v1alpha1", "plural": "subscriptions"},
            {"group": "operators.coreos.com", "version": "v1alpha1", "plural": "installplans"},
            {"group": "operators.coreos.com", "version": "v1", "plural": "operatorgroups"},
            {"group": "argoproj.io", "version": "v1alpha1", "plural": "applications"},
            {"group": "batch", "version": "v1", "plural": "jobs"},
        ]
        
        for pattern in crd_patterns:
            try:
                resources = self.custom_objects_api.list_cluster_custom_object(
                    group=pattern["group"],
                    version=pattern["version"],
                    plural=pattern["plural"]
                )
                
                for resource in resources.get('items', []):
                    if self._is_resource_stuck(resource, pattern["plural"]):
                        stuck_resources.append({
                            "kind": resource.get('kind', 'Unknown'),
                            "name": resource['metadata']['name'],
                            "namespace": resource['metadata'].get('namespace', 'cluster-scoped'),
                            "api_version": f"{pattern['group']}/{pattern['version']}",
                            "status": resource.get('status', {}),
                            "conditions": resource.get('status', {}).get('conditions', []),
                            "age": self._get_resource_age(resource['metadata'].get('creationTimestamp'))
                        })
                        
            except ApiException as e:
                if e.status != 404:  # Ignore 404 (CRD not installed)
                    logger.warning(f"Error checking {pattern['plural']}: {e}")
        
        return stuck_resources
    
    def _is_resource_stuck(self, resource, resource_type):
        """Check if a custom resource is stuck"""
        status = resource.get('status', {})
        conditions = status.get('conditions', [])
        creation_time = resource['metadata'].get('creationTimestamp')
        
        if resource_type == "jobs":
            # Check for failed jobs that are not completing
            if status.get('failed', 0) > 3 and not status.get('succeeded', 0):
                return True
        
        # Check for conditions indicating stuck state
        for condition in conditions:
            if (condition.get('status') == 'False' and 
                condition.get('type') in ['Ready', 'Available', 'Progressing']):
                # Check if condition has been false for a long time
                if self._is_condition_old(condition.get('lastTransitionTime')):
                    return True
        
        # Check for resources that have been in progress too long
        if creation_time:
            resource_age = self._get_resource_age(creation_time)
            if resource_age > timedelta(hours=2):  # 2 hours threshold
                return True
        
        return False
    
    def _get_resource_age(self, creation_timestamp):
        """Calculate resource age from creation timestamp"""
        if not creation_timestamp:
            return timedelta()
        
        try:
            creation_time = datetime.fromisoformat(creation_timestamp.replace('Z', '+00:00'))
            return datetime.now(creation_time.tzinfo) - creation_time
        except:
            return timedelta()
    
    def _is_condition_old(self, transition_time):
        """Check if a condition is old (more than 30 minutes)"""
        if not transition_time:
            return False
        
        try:
            transition_dt = datetime.fromisoformat(transition_time.replace('Z', '+00:00'))
            return datetime.now(transition_dt.tzinfo) - transition_dt > timedelta(minutes=30)
        except:
            return False
    
    def get_high_resource_pods(self, total_cluster_cpu, total_cluster_memory):
        """Get pods using significant amount of resources"""
        high_resource_pods = []
        
        try:
            pods = self.core_v1.list_pod_for_all_namespaces()
            
            for pod in pods.items:
                if pod.status.phase == "Running" and pod.spec.containers:
                    pod_cpu, pod_memory = self.calculate_pod_resources(pod)
                    
                    # Check absolute thresholds
                    exceeds_absolute = (pod_cpu >= self.cpu_threshold or 
                                      pod_memory >= self.memory_threshold)
                    
                    # Check percentage thresholds
                    cpu_percentage = (pod_cpu / total_cluster_cpu * 100) if total_cluster_cpu > 0 else 0
                    memory_percentage = (pod_memory / total_cluster_memory * 100) if total_cluster_memory > 0 else 0
                    
                    exceeds_percentage = (cpu_percentage >= self.cpu_percentage_threshold or 
                                        memory_percentage >= self.memory_percentage_threshold)
                    
                    if exceeds_absolute or exceeds_percentage:
                        owners = self._get_pod_owners(pod)
                        
                        high_resource_pods.append({
                            "name": f"{pod.metadata.namespace}/{pod.metadata.name}",
                            "cpu": pod_cpu,
                            "memory": pod_memory,
                            "cpu_percentage": round(cpu_percentage, 2),
                            "memory_percentage": round(memory_percentage, 2),
                            "node": pod.spec.node_name,
                            "owners": owners,
                            "exceeds_absolute": exceeds_absolute,
                            "exceeds_percentage": exceeds_percentage
                        })
            
            return high_resource_pods
            
        except ApiException as e:
            logger.error(f"Error getting high resource pods: {e}")
            return []
    
    def calculate_total_cluster_resources(self):
        """Calculate total cluster resources"""
        total_cpu = 0
        total_memory = 0
        
        try:
            nodes = self.core_v1.list_node()
            for node in nodes.items:
                # Skip not ready nodes
                node_ready = any(cond.type == "Ready" and cond.status == "True" 
                               for cond in node.status.conditions or [])
                if not node_ready:
                    continue
                
                allocatable = node.status.allocatable
                total_cpu += self.parse_resource(allocatable.get('cpu', '0'))
                total_memory += self.parse_resource(allocatable.get('memory', '0'))
            
            return total_cpu, total_memory
            
        except ApiException as e:
            logger.error(f"Error calculating cluster resources: {e}")
            return 0, 0
    
    def parse_resource(self, resource_str):
        """Parse Kubernetes resource strings"""
        if not resource_str:
            return 0
            
        if isinstance(resource_str, (int, float)):
            return float(resource_str)
            
        resource_str = str(resource_str)
        
        if resource_str.endswith('m'):
            return float(resource_str[:-1]) / 1000
        elif resource_str.endswith('Gi'):
            return float(resource_str[:-2]) * 1024
        elif resource_str.endswith('Mi'):
            return float(resource_str[:-2])
        elif resource_str.endswith('Ki'):
            return float(resource_str[:-2]) / 1024
        else:
            try:
                return float(resource_str)
            except ValueError:
                return 0
    
    def calculate_pod_resources(self, pod):
        """Calculate total CPU and memory requests for a pod"""
        total_cpu = 0
        total_memory = 0
        
        for container in pod.spec.containers:
            requests = container.resources.requests or {}
            limits = container.resources.limits or {}
            
            # Use requests if available, otherwise use limits
            cpu_request = requests.get('cpu') or limits.get('cpu') or '0'
            memory_request = requests.get('memory') or limits.get('memory') or '0'
            
            total_cpu += self.parse_resource(cpu_request)
            total_memory += self.parse_resource(memory_request)
        
        return total_cpu, total_memory
    
    def update_monitoring_data(self):
        """Update the monitoring data cache with all metrics"""
        try:
            self.test_connection()
            
            # Get cluster total resources
            total_cpu, total_memory = self.calculate_total_cluster_resources()
            
            # Get all monitoring data
            pending_pods = self.get_pending_pods()
            crash_loopback_pods = self.get_crash_loopback_pods()
            stuck_custom_resources = self.get_stuck_custom_resources()
            high_resource_pods = self.get_high_resource_pods(total_cpu, total_memory)
            node_usage = self.analyze_cluster_resources()
            recommendations = self.generate_recommendations(pending_pods, node_usage)
            
            self.monitoring_data.update({
                "last_updated": datetime.now().isoformat(),
                "pending_pods": pending_pods,
                "crash_loopback_pods": crash_loopback_pods,
                "stuck_custom_resources": stuck_custom_resources,
                "high_resource_pods": high_resource_pods,
                "node_usage": node_usage,
                "cluster_resources": {
                    "total_cpu": total_cpu,
                    "total_memory": total_memory,
                    "cpu_threshold": self.cpu_threshold,
                    "memory_threshold": self.memory_threshold,
                    "cpu_percentage_threshold": self.cpu_percentage_threshold,
                    "memory_percentage_threshold": self.memory_percentage_threshold
                },
                "recommendations": recommendations,
                "active_taints": self.monitoring_data.get("active_taints", {})
            })
            
            logger.info(f"Updated monitoring data at {self.monitoring_data['last_updated']}")
            
        except Exception as e:
            logger.error(f"Error updating monitoring data: {e}")
            self.monitoring_data['cluster_info']['connection_status'] = f'Error: {e}'

# Initialize the operator
operator = EnhancedResourceMonitoringOperator()

# Start monitoring in background thread
monitor_thread = threading.Thread(target=operator.run_monitoring_loop, daemon=True)
monitor_thread.start()

# Flask API Routes
@app.route('/api/v1/monitoring', methods=['GET'])
def get_monitoring_data():
    """Get current monitoring data"""
    return jsonify(operator.monitoring_data)

@app.route('/api/v1/crash-loopback-pods', methods=['GET'])
def get_crash_loopback_pods():
    """Get crash loopback pods"""
    return jsonify(operator.monitoring_data.get("crash_loopback_pods", []))

@app.route('/api/v1/stuck-resources', methods=['GET'])
def get_stuck_resources():
    """Get stuck custom resources"""
    return jsonify(operator.monitoring_data.get("stuck_custom_resources", []))

@app.route('/api/v1/high-resource-pods', methods=['GET'])
def get_high_resource_pods():
    """Get high resource usage pods"""
    return jsonify(operator.monitoring_data.get("high_resource_pods", []))

@app.route('/api/v1/cluster-resources', methods=['GET'])
def get_cluster_resources():
    """Get cluster resource information"""
    return jsonify(operator.monitoring_data.get("cluster_resources", {}))


@app.route('/api/v1/auth-mode', methods=['GET'])
def get_auth_mode():
    """Get authentication mode information"""
    return jsonify({
        "auth_mode": operator.monitoring_data.get("auth_mode", "unknown"),
        "is_production": operator.is_production,
        "cluster_connection": operator.monitoring_data.get("cluster_info", {}).get("connection_status", "unknown")
    })


@app.route('/api/v1/cluster-info', methods=['GET'])
def get_cluster_info():
    """Get cluster information"""
    return jsonify(operator.monitoring_data.get("cluster_info", {}))

@app.route('/api/v1/nodes', methods=['GET'])
def get_nodes():
    """Get node information"""
    return jsonify(operator.monitoring_data.get("node_usage", {}))

@app.route('/api/v1/pending-pods', methods=['GET'])
def get_pending_pods():
    """Get pending pods information"""
    return jsonify(operator.monitoring_data.get("pending_pods", []))

@app.route('/api/v1/recommendations', methods=['GET'])
def get_recommendations():
    """Get optimization recommendations"""
    return jsonify(operator.monitoring_data.get("recommendations", []))

@app.route('/api/v1/taints', methods=['GET'])
def get_taints():
    """Get active taints information"""
    return jsonify(operator.monitoring_data.get("active_taints", {}))

@app.route('/api/v1/taint', methods=['POST'])
def add_taint():
    """Add a temporary taint to a node"""
    data = request.get_json()
    
    node_name = data.get('node_name')
    key = data.get('key', 'reschedule')
    value = data.get('value', 'true')
    effect = data.get('effect', 'NoSchedule')
    duration = data.get('duration', 300)
    
    if not node_name:
        return jsonify({"error": "node_name is required"}), 400
    
    result = operator.add_temp_taint(node_name, key, value, effect, duration)
    return jsonify({"message": result})

@app.route('/api/v1/taint', methods=['DELETE'])
def remove_taint():
    """Remove a taint from a node"""
    data = request.get_json()
    
    node_name = data.get('node_name')
    key = data.get('key')
    value = data.get('value')
    
    if not all([node_name, key, value]):
        return jsonify({"error": "node_name, key, and value are required"}), 400
    
    result = operator.remove_taint(node_name, key, value)
    return jsonify({"message": result})

@app.route('/api/v1/refresh', methods=['POST'])
def refresh_data():
    """Force refresh of monitoring data"""
    operator.update_monitoring_data()
    return jsonify({"message": "Monitoring data refreshed successfully"})

@app.route('/api/v1/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    cluster_status = operator.monitoring_data.get("cluster_info", {}).get("connection_status", "Unknown")
    return jsonify({
        "status": "healthy" if "Connected" in cluster_status else "degraded",
        "last_updated": operator.monitoring_data.get("last_updated"),
        "cluster_connection": cluster_status
    })

@app.route('/api/v1/config', methods=['GET'])
def get_config():
    """Get current configuration (without exposing sensitive data)"""
    return jsonify({
        "api_endpoint": operator.openshift_config['api_endpoint'],
        "insecure_skip_tls_verify": operator.openshift_config['insecure_skip_tls_verify'],
        "username_set": bool(operator.openshift_config['username']),
        "token_set": bool(operator.openshift_config['token'])
    })

if __name__ == "__main__":
    # Initial data update
    operator.update_monitoring_data()
    
    # Start Flask server
    app.run(host='0.0.0.0', port=8080, debug=False, ssl_context='adhoc')