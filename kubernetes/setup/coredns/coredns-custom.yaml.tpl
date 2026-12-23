# 클러스터 안에서 이 클러스터가 서비스하는 공인 도메인을 kube-vip 내부 주소로 알려 준다.
# 노드와 파드는 학교 내부망에 있어서, 공인 주소로 나갔다가 다시 들어오는 경로(헤어핀)가 막혀 있다.
# 그래서 blackbox probe와 클러스터 안의 호출이 공인 도메인으로 가면 시간 초과가 난다.
# 영향 범위: 클러스터 안 파드의 DNS 조회만. 노드 자체 DNS(이미지 pull 등)는 바뀌지 않는다.
# k3s CoreDNS의 Corefile이 `import /etc/coredns/custom/*.server`로 이 ConfigMap을 읽는다.
# 적용 방법은 같은 폴더의 README.md 참고.
apiVersion: v1
kind: ConfigMap
metadata:
  name: coredns-custom
  namespace: kube-system
data:
  code-place-dev.server: |
    code-place-dev.kr:53 {
        errors
        cache 30
        hosts {
            ##VIP_ADDRESS## k3s.code-place-dev.kr hub-auth.code-place-dev.kr hub-auth-dev.code-place-dev.kr monitoring.code-place-dev.kr harbor.code-place-dev.kr
            ttl 60
            fallthrough
        }
        forward . /etc/resolv.conf
    }
