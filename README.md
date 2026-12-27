# Prove stable network identity after replacement

**Kubernetes fieldwork · 06 / 25 · Networking and access**  
[Suffyan Ali](https://github.com/Suffyan-Ali) · [All 25 projects](https://github.com/Suffyan-Ali/Suffyan-Ali/blob/main/KUBERNETES.md) · [Technical reference](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/)

Replace a StatefulSet member and resolve the same ordinal through headless Service DNS.

## The engineering problem

A cache ring uses stable names for peer discovery. A headless Service publishes member addresses, and the StatefulSet preserves the ordinal across replacement. The client requests the member directly on its container port. Comparing UIDs proves a new object actually took over.

~~~mermaid
flowchart TD
  A[Client] --> B[Member DNS]
  B --> C[cache-0]
  B --> D[cache-1]
  C --> E[New UID at ordinal zero]
~~~

## Read the implementation

- [lab.yaml](lab.yaml) defines `Service/members`, `StatefulSet/cache`, `Pod/client`.
- [experiment.py](experiment.py) contains the live assertions and a deliberately broken in-memory example. **The headless Service matches the StatefulSet and every mounted volume has a source.**
- [lab.py](lab.py) manages the isolated namespace, limits the wait time and stops on errors.

## 1. Run the offline test

On Ubuntu, use Python 3.10 or newer with venv and Git. Each repository stands alone.

~~~bash
git clone https://github.com/Suffyan-Ali/k8s-stateful-dns.git
cd k8s-stateful-dns
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install PyYAML==6.0.3
python3 lab.py test
~~~

Expect a passing rule and a rejected mutation. Open `regress()` to see which field changed. This test checks a specific design assumption without contacting a cluster.

## 2. Reproduce the experiment

Use Docker, [kind v0.33.0](https://kind.sigs.k8s.io/docs/user/quick-start/) and [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/) 1.36. Run the following once for the series if you do not already have a dedicated `suffyan-labs` cluster. Cluster creation can change your active context. The runner always targets `kind-suffyan-labs`.

~~~bash
kind create cluster --name suffyan-labs --image kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed --wait 180s --config=- <<'EOF'
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
- role: control-plane
- role: worker
- role: worker
EOF
~~~

From the repository directory, run the experiment once in a fresh namespace. Internet access is needed for the initial image pulls.

~~~bash
python3 lab.py run
~~~

## 3. Inspect the evidence

~~~bash
kubectl --context kind-suffyan-labs -n sa-stateful-dns get statefulset,po -o wide
kubectl --context kind-suffyan-labs -n sa-stateful-dns get endpointslices -o yaml
kubectl --context kind-suffyan-labs -n sa-stateful-dns exec client -- nslookup cache-0.members.sa-stateful-dns.svc.cluster.local
~~~

The reconstructed Pod returns cache-0 under the original name. The IP may change or be reused. The headless Service does not translate port 80 for these direct requests.

**If the result differs.** Check the namespace, cluster.local suffix and member readiness. DNS may cache a temporary negative response. Run `python3 lab.py inspect` for workload status and recent events. Keep the failing namespace until you have captured the relevant observations.

## A failure to reproduce offline

A StatefulSet can pass a structural schema check but fail API validation when a container references a volume that the Pod template does not define. The web server writes its hostname into `/work/index.html`, so the template supplies a writable `emptyDir` named `work` under `spec.template.spec.volumes`. The offline test removes that volume in memory and checks that the manifest is rejected. Each replacement regenerates the file. The ordinal supplies the stable name.

## Design review

Stable identity does not preserve data on emptyDir. A cache or replicated database needs an independent recovery strategy.

**Try a change.** Repeat the request against ordinal one and record whether its UID changes during replacement of zero.

## 4. Clean up

~~~bash
python3 lab.py clean
~~~

This removes the labeled `sa-stateful-dns` namespace and its lab data. Clean before repeating. After the last project, `kind delete cluster --name suffyan-labs` removes the entire disposable cluster. Use it only when you no longer need anything on that cluster.
