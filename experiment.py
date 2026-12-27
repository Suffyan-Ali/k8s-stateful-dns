"""Prove stable network identity after replacement."""

RULE = "The governing Service is headless and matches the StatefulSet serviceName."


def contract(m):
    return (
        m["StatefulSet/cache"]["spec"]["serviceName"] == "members"
        and m["Service/members"]["spec"]["clusterIP"] == "None"
    )


def regress(m):
    m["StatefulSet/cache"]["spec"]["serviceName"] = "unknown"


def run(l, check):
    l.ready("statefulset/cache", "pod/client")

    def member():
        return l.inside(
            "client",
            "wget",
            "-T",
            "3",
            "-qO-",
            "http://cache-0.members.sa-stateful-dns.svc.cluster.local:8080/",
        )

    l.until("DNS resolves ordinal zero", lambda: member() == "cache-0")
    uid = l.obj("pod/cache-0")["metadata"]["uid"]
    l.k("delete", "pod/cache-0", "--wait=true")
    l.until(
        "A new Pod owns the same ordinal",
        lambda: l.obj("pod/cache-0")["metadata"]["uid"] != uid,
    )
    l.ready("pod/cache-0")
    l.until("The original DNS name works again", lambda: member() == "cache-0")
