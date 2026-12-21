"""관리자 실시간 현황의 인프라 묶음.

Grafana가 읽는 Prometheus에 정해 둔 질의만 서버가 보낸다. 화면에서 질의를 받지 않는다.
dev와 prod가 같은 Prometheus를 쓰므로, 파드에 마운트된 네임스페이스로 자기 환경만 고른다.
클러스터 밖(로컬 개발)에서는 네임스페이스 파일이 없어 묻지 않는다.
"""
import logging
import re
import threading
import time
from collections import defaultdict

import requests

from utils.cache import cache
from utils.shortcuts import get_env

logger = logging.getLogger(__name__)

PROMETHEUS_URL = get_env("PROMETHEUS_URL", "http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090")
GRAFANA_URL = get_env("GRAFANA_URL", "https://monitoring.code-place-dev.kr")
NAMESPACE_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/namespace"
CACHE_KEY = "admin:realtime_infra"
CACHE_SECONDS = 30
TIMEOUT_SECONDS = 2
# Prometheus가 죽지 않고 느리기만 할 때 질의마다 제한 시간을 다 쓰면 요청 하나가 오래 붙잡힌다
TOTAL_SECONDS = 5
_local = threading.local()


def _namespace():
    ns = get_env("PROMETHEUS_NAMESPACE")
    if ns:
        return ns
    try:
        with open(NAMESPACE_FILE, encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def _get(path, **params):
    remaining = getattr(_local, "deadline", float("inf")) - time.monotonic()
    if remaining <= 0:
        raise requests.Timeout("realtime infra total time exceeded")
    resp = requests.get(PROMETHEUS_URL + path, params=params, timeout=min(TIMEOUT_SECONDS, remaining))
    resp.raise_for_status()
    body = resp.json()
    if body.get("status") != "success":
        raise ValueError(body.get("error") or "prometheus query failed")
    return body["data"]


def _vector(query):
    """instant query 결과를 [(labels, float), ...]로"""
    return [(r["metric"], float(r["value"][1])) for r in _get("/api/v1/query", query=query)["result"]]


def _by(query, label):
    return {labels.get(label, ""): value for labels, value in _vector(query)}


def _workload_of(pod):
    # backend-7c9d8f6b5-x2k4p -> backend, postgres-1 -> postgres, redis-sentinel-0 -> redis-sentinel
    return re.sub(r"(-[a-z0-9]{8,10})?-[a-z0-9]{5}$|-\d+$", "", pod)


def _workloads(ns):
    rows = {}
    desired = _by(f'kube_deployment_spec_replicas{{namespace="{ns}"}}', "deployment")
    ready = _by(f'kube_deployment_status_replicas_available{{namespace="{ns}"}}', "deployment")
    for name, want in desired.items():
        rows[name] = {"name": name, "ready": int(ready.get(name, 0)), "desired": int(want)}
    desired = _by(f'kube_statefulset_replicas{{namespace="{ns}"}}', "statefulset")
    ready = _by(f'kube_statefulset_status_replicas_ready{{namespace="{ns}"}}', "statefulset")
    for name, want in desired.items():
        rows[name] = {"name": name, "ready": int(ready.get(name, 0)), "desired": int(want)}
    # CNPG는 StatefulSet 없이 파드를 직접 만든다
    pg = _by(f'kube_pod_status_ready{{namespace="{ns}", condition="true", pod=~"postgres-[0-9]+"}}', "pod")
    if pg:
        rows["postgres"] = {"name": "postgres", "ready": int(sum(pg.values())), "desired": len(pg)}

    restarts = defaultdict(int)
    query = f'sum by (pod) (increase(kube_pod_container_status_restarts_total{{namespace="{ns}"}}[1h]))'
    for pod, count in _by(query, "pod").items():
        restarts[_workload_of(pod)] += round(count)
    for row in rows.values():
        row["restarts_1h"] = restarts.get(row["name"], 0)
        row["ok"] = row["ready"] >= row["desired"]
    return sorted(rows.values(), key=lambda r: (r["ok"], r["name"]))


def _nodes():
    cpu = _by('1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m]))', "instance")
    memory = _by("1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes", "instance")
    disk = _by('1 - node_filesystem_avail_bytes{mountpoint="/", fstype!~"tmpfs|overlay"}'
               ' / node_filesystem_size_bytes{mountpoint="/", fstype!~"tmpfs|overlay"}', "instance")
    return [{
        "name": instance.split(":")[0],
        "cpu": round(cpu[instance] * 100),
        "memory": round(memory.get(instance, 0) * 100),
        "disk": round(disk.get(instance, 0) * 100),
    } for instance in sorted(cpu)]


def _storage(ns):
    used = _by(f'max by (persistentvolumeclaim) (kubelet_volume_stats_used_bytes{{namespace="{ns}"}})',
               "persistentvolumeclaim")
    capacity = _by(f'max by (persistentvolumeclaim) (kubelet_volume_stats_capacity_bytes{{namespace="{ns}"}})',
                   "persistentvolumeclaim")
    volumes = sorted(({
        "name": name,
        "used_bytes": int(used[name]),
        "capacity_bytes": int(capacity[name]),
        "percent": round(100 * used[name] / capacity[name]),
    } for name in used if capacity.get(name)), key=lambda v: -v["percent"])
    db = _vector(f'max(cnpg_pg_database_size_bytes{{namespace="{ns}", datname="code-place"}})')
    redis_used = _vector(f'max(redis_memory_used_bytes{{namespace="{ns}"}})')
    redis_max = _vector(f'max(redis_memory_max_bytes{{namespace="{ns}"}})')
    return {
        "volumes": volumes,
        "db_bytes": int(db[0][1]) if db else None,
        "redis_used_bytes": int(redis_used[0][1]) if redis_used else None,
        # 0이면 메모리 제한이 없다
        "redis_max_bytes": int(redis_max[0][1]) if redis_max else None,
    }


def _alerts(ns):
    """지금 울리는 경보. 다른 code-place 환경(dev/prod)의 경보는 뺀다"""
    firing = []
    for alert in _get("/api/v1/alerts")["alerts"]:
        labels = alert.get("labels", {})
        alert_ns = labels.get("namespace", "")
        if alert.get("state") != "firing" or (alert_ns.startswith("code-place-") and alert_ns != ns):
            continue
        firing.append({
            "name": labels.get("alertname", ""),
            "severity": labels.get("severity", ""),
            "summary": alert.get("annotations", {}).get("summary", ""),
            "since": alert.get("activeAt"),
        })
    return firing


def collect():
    ns = _namespace()
    if not ns:
        return {"available": False, "reason": "not_in_cluster", "grafana_url": GRAFANA_URL}
    _local.deadline = time.monotonic() + TOTAL_SECONDS
    try:
        return {
            "available": True,
            "namespace": ns,
            "grafana_url": GRAFANA_URL,
            "alerts": _alerts(ns),
            "workloads": _workloads(ns),
            "nodes": _nodes(),
            "storage": _storage(ns),
        }
    except (requests.RequestException, ValueError, KeyError) as exc:
        # 모니터링이 죽어도 실시간 현황의 나머지는 보여야 한다
        logger.warning("realtime infra query failed: %s", exc)
        return {"available": False, "reason": "prometheus_unreachable", "grafana_url": GRAFANA_URL}


def collect_cached():
    data = cache.get(CACHE_KEY)
    if data is None:
        data = collect()
        cache.set(CACHE_KEY, data, CACHE_SECONDS)
    return data
