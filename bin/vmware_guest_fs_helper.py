"""Modular input: local filesystems seen by VMware Tools inside each VM (capacity, free space), per vCenter, cluster and host."""
import json
import time

import requests
from splunklib import modularinput as smi

import ta_common

RETRY = (429, 500, 502, 503, 504)
NO_GUEST = (400, 404, 503)  # VM powered off or VMware Tools not running: the API has no guest data


class Vcenter:
    def __init__(self, acc, proxies, session=requests, sleep=time.sleep, timeout=60, max_retries=3):
        self.base = "https://" + acc["vcenter_host"].strip().rstrip("/")
        self.acc, self.proxies, self.s, self.sleep = acc, proxies, session, sleep
        self.timeout, self.max_retries = timeout, max_retries
        self.verify = str(acc.get("verify_ssl", "1")).lower() in ("1", "true")
        self.sid = None

    def _call(self, method, path, retry_on=RETRY, **kw):
        for attempt in range(self.max_retries + 1):
            r = self.s.request(method, self.base + path, proxies=self.proxies, timeout=self.timeout, verify=self.verify, **kw)
            if r.status_code in retry_on and attempt < self.max_retries:
                self.sleep(min(2 ** attempt, 30))
                continue
            return r

    def login(self):
        r = self._call("POST", "/api/session", auth=(self.acc["username"], self.acc["password"]))
        if r.status_code >= 400:
            raise RuntimeError("vCenter login failed: HTTP %d" % r.status_code)
        self.sid = r.json()

    def get(self, path, params=None, retry_on=RETRY):
        r = self._call("GET", path, retry_on=retry_on, headers={"vmware-api-session-id": self.sid}, params=params)
        if r.status_code == 401:  # session expired during a long inventory
            self.login()
            r = self._call("GET", path, retry_on=retry_on, headers={"vmware-api-session-id": self.sid}, params=params)
        return r

    def get_json(self, path, params=None):
        r = self.get(path, params)
        r.raise_for_status()
        return r.json()

    def logout(self):
        if self.sid:
            try:
                self._call("DELETE", "/api/session", headers={"vmware-api-session-id": self.sid})
            except Exception:
                pass


def inventory(vc, powered_on_only):
    """(cluster, host, vm) for every VM; listing per host keeps each call under the 4000 results limit of the API."""
    in_cluster = {}
    for c in vc.get_json("/api/vcenter/cluster"):
        for h in vc.get_json("/api/vcenter/host", {"clusters": c["cluster"]}):
            in_cluster[h["host"]] = c.get("name", c["cluster"])
    for h in vc.get_json("/api/vcenter/host"):
        params = {"hosts": h["host"]}
        if powered_on_only:
            params["power_states"] = "POWERED_ON"
        for v in vc.get_json("/api/vcenter/vm", params):
            yield in_cluster.get(h["host"], "standalone"), h.get("name", h["host"]), v


def guest_fs(vc, vm):
    """{path: {capacity, free_space, filesystem}} or (None, reason). Handles the /api map and the legacy key/value list."""
    r = vc.get("/api/vcenter/vm/%s/guest/local-filesystem" % vm, retry_on=(429, 500, 502, 504))
    if r.status_code in NO_GUEST:
        return None, "no_guest_data"
    if r.status_code in (401, 403):
        return None, "forbidden"
    if r.status_code >= 400:  # one failing VM must not stop the inventory
        return None, "http_%d" % r.status_code
    body = r.json()
    if isinstance(body, dict) and isinstance(body.get("value"), list):
        body = body["value"]
    if isinstance(body, list):
        body = {x["key"]: x["value"] for x in body}
    return body, "ok"


def collect(acc, proxies, powered_on_only=True, session=requests, sleep=time.sleep, timeout=60, max_retries=3):
    vc = Vcenter(acc, proxies, session, sleep, timeout, max_retries)
    vc.login()
    try:
        for cluster, host, v in inventory(vc, powered_on_only):
            base = {"vcenter": acc["vcenter_host"], "cluster": cluster, "esx_host": host, "vm_id": v["vm"], "vm_name": v.get("name", v["vm"]),
                    "power_state": v.get("power_state", ""), "cpu_count": v.get("cpu_count"), "memory_mib": v.get("memory_size_MiB")}
            fs, status = guest_fs(vc, v["vm"]) if v.get("power_state", "POWERED_ON") == "POWERED_ON" else (None, "powered_off")
            yield dict(base, record="vm", status=status, partitions=len(fs or {}))
            for path, d in sorted((fs or {}).items()):
                cap, free = int(d.get("capacity") or 0), int(d.get("free_space") or 0)
                yield dict(base, record="fs", disk_path=path, filesystem=d.get("filesystem", ""), capacity_bytes=cap, free_bytes=free,
                           used_bytes=cap - free, used_pct=round(100.0 * (cap - free) / cap, 2) if cap else None)
    finally:
        vc.logout()


def validate_input(definition):
    return


def stream_events(inputs, ew):
    sk = inputs.metadata["session_key"]
    for name, item in inputs.inputs.items():
        logger = ta_common.logger_for(sk, "guest_fs")
        try:
            acc = ta_common.get_account(sk, item["account"])
            settings = ta_common.get_settings(sk)
            extra = settings.get("additional_parameters") or {}
            n = 0
            for ev in collect(acc, ta_common.proxies_from(settings), str(item.get("powered_on_only", "1")) in ("1", "true"),
                              timeout=int(extra.get("timeout") or 60), max_retries=int(extra.get("max_retries") or 3)):
                ew.write_event(smi.Event(data=json.dumps(ev), index=item.get("index", "default"), sourcetype="vmware:guest:filesystem", source=name, host=acc["vcenter_host"]))
                n += 1
            logger.info("input=%s account=%s events=%d", name, item["account"], n)
        except Exception as e:  # never log the password, only the error type and message
            logger.error("input=%s account=%s error=%s: %s", name, item.get("account"), type(e).__name__, str(e)[:300])
