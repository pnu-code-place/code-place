# 클러스터 내부 DNS 보정 (coredns-custom)

## 왜 필요한가

노드와 파드는 학교 내부망에 있어서, 공인 주소로 나갔다가 같은 망으로 다시 들어오는 경로(헤어핀)가 막혀 있습니다.
그래서 클러스터 안에서 `*.code-place-dev.kr` 공인 도메인으로 요청하면 시간 초과가 납니다.
대표적인 예가 blackbox probe(`PublicEndpointDown`)입니다. 서비스가 정상이어도 이 경보가 계속 울렸습니다.

`coredns-custom.yaml.tpl`은 이 클러스터 Traefik이 서비스하는 이름을 클러스터 안에서만 kube-vip 내부 주소로 알려 줍니다.
목록에 없는 이름은 원래 DNS로 넘어갑니다. 노드 자체 DNS(이미지 pull 등)는 바뀌지 않습니다.

`code.pusan.ac.kr`은 학교 DNS에 내부 주소 레코드가 있어서 이 설정이 필요 없습니다.

## 적용

`VIP`는 kube-vip 가상 IP입니다(`kubernetes/setup/kube-vip` 참고).

```bash
VIP=<kube-vip 가상 IP>
sed "s/##VIP_ADDRESS##/$VIP/" kubernetes/setup/coredns/coredns-custom.yaml.tpl | kubectl diff -f -
sed "s/##VIP_ADDRESS##/$VIP/" kubernetes/setup/coredns/coredns-custom.yaml.tpl | kubectl apply -f -
```

1~2분 안에 CoreDNS가 새 설정을 읽습니다. 반영되지 않으면 재시작합니다.

```bash
kubectl -n kube-system rollout restart deploy/coredns
```

## 확인

```bash
kubectl run dns-check --rm -i --restart=Never --image=busybox:1.36 -- nslookup k3s.code-place-dev.kr
```

kube-vip 가상 IP가 나오면 정상입니다.

## 이름을 추가할 때

Traefik에 `*.code-place-dev.kr` 호스트를 새로 추가하면 `hosts` 목록에도 넣고 다시 적용합니다.

## 되돌리기

```bash
kubectl -n kube-system delete configmap coredns-custom
kubectl -n kube-system rollout restart deploy/coredns
```
