VMware Guest Disk Capacity Add-on for Splunk

**Download:** [vmware-guest-disk-capacity-add-on-for-splunk_110.tgz](https://github.com/zmour/TA-vmware_guest_disk_for_splunk/releases/latest)
Version 1.1.0 - Author: Ali Zemour (ali.zemour@gmail.com)

The Splunk VMware add-ons collect datastore usage but not the disks inside the guest operating systems. This add-on reads `/api/vcenter/vm/{vm}/guest/local-filesystem` for every VM (VMware Tools must run in the guest), per cluster and host, and writes one event per partition (`sourcetype=vmware:guest:filesystem`, record=fs) and one status event per VM (record=vm: ok, no_guest_data, powered_off, forbidden). It retries 429 and 5xx errors, uses the add-on proxy and closes its vCenter session after each run.

INSTALLATION
Install on a heavy forwarder or the search head (Splunk Cloud: IDM or Victoria search head). Create a read-only vCenter user (the Read-only role on the vCenter root is enough), add it as an account, set the proxy if needed, then create a *Guest filesystems* input. Pair it with the *VMware Guest Disk Capacity for Splunk* app for dashboards and forecasts.

USAGE
- `sourcetype=vmware:guest:filesystem record=fs` : vcenter, cluster, esx_host, vm_name, disk_path, filesystem, capacity_bytes, free_bytes, used_pct.
- `sourcetype=vmware:guest:filesystem record=vm` : one row per VM with status (ok, no_guest_data, powered_off, forbidden) and partition count.
- Default interval: 1 hour (one API call per VM plus one per host and cluster).

CONFIGURATION
Configuration page (Splunk add-on standard): Account (secrets are stored encrypted in Splunk), Proxy (used by every outbound request), Logging (log level).

SUPPORT
Developer supported: ali.zemour@gmail.com

RELEASE NOTES
1.1.0
- Fixed: an expired vCenter session is renewed, and one failing VM no longer stops the whole collection.
- New icons.

## License

Apache-2.0. Bundled libraries keep their own license.
