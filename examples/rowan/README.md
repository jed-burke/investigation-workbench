# Rowan Records Portal

An export job at Rowan coincided with an unusual sign-in and outbound traffic. Review the logs to establish what happened and what evidence you would need before deciding whether data left the organization.

## Start the case

1. Launch the Workbench and open or create **Rowan**. Under **Sources**, use the linked `examples/rowan/logs` folder. If Rowan already has a custom folder, link the exercise folder in a fresh case.
2. Select **Scan folder**, then **Import selected**. Expect seven files and 31 records.
3. In **Explore**, select files one at a time. The numbered filenames keep the source type out of the name. Use field names and values to identify where each record was produced. Open **Log field guide** when you want a hint.

## Investigate

1. Identify the log family for each source. Describe the difference between a web server response and an application job outcome.
2. Find the activity that merits investigation. Follow it into the application and find the corresponding job and process on the worker host. Pin one record from each source and explain the strength of each link.
3. Follow the worker's connection through the network. Match addresses, ports, and time. Identify the external hostname and explain whether the DNS answer or flow destination alone can distinguish it from other traffic.
4. Save a query and commit your evidence. State what the records establish, what remains open, and which telemetry or owner could resolve it. For the VS Code pass, group one source by an original field, export the SQL, and compare the query result with the Workbench.

<details>
<summary>Source key and investigation checks</summary>

| File | Format and family |
| --- | --- |
| `01.jsonl` | Microsoft Entra sign-in fields, exported as JSON Lines. Authentication and identity. |
| `02.log` | IIS W3C with custom `x-request-id` logging. Web server. |
| `03.jsonl` | Rowan's synthetic application audit schema. Application. |
| `04.jsonl` | Selected Sysmon Event 1 and 3 fields in a flat JSON Lines export. Endpoint. |
| `05.csv` | CSV export with AWS VPC Flow Logs field names. Network flow and firewall. |
| `06.jsonl` | Zeek DNS JSON Lines. DNS. |
| `07.csv` | Configured Squid-style CSV export. Column names are specific to this exercise's export. Web proxy. |

The account `maya.chen@rowan.example` had a failed sign-in followed by success from `203.0.113.25`. A matching user and client IP submitted IIS request `req-204`, which returned HTTP 202. The account, IP, and time support the sign-in association. A shared session ID would establish a stronger link.

The application links `req-204` to job `J-736` and worker process 6912 on `worker01.rowan.example`. The Sysmon process-create event matches the host, PID, job and time. Follow its `ProcessGuid` to Event 3. That connection used `10.24.2.17:55234` to reach the proxy at `10.24.1.9:3128`.

The same client and source port appear in the proxy record for `delivery-sync.example:443`. A successful CONNECT establishes a tunnel. Zeek resolves the hostname to `198.51.100.82`, which is also the answer for the separate `health.hosting.example` lookup. A flow from the proxy to that IP corroborates the connection. The rejected direct flow from `10.24.2.31` concerns another host.

The final app record shows the job still running. The available records establish job initiation and a proxy tunnel. To assess authorization and data exposure, check the export job's final status, object-level audit records, the destination's upload records, and whether the account owner expected the request.

</details>

The activity, identities, addresses, and artifacts are synthetic. The native field names are drawn from [Entra sign-in](https://learn.microsoft.com/en-us/graph/api/resources/signin), [IIS enhanced logging](https://learn.microsoft.com/en-us/iis/get-started/whats-new-in-iis-85/enhanced-logging-for-iis85), [Sysmon](https://learn.microsoft.com/en-us/sysinternals/downloads/sysmon), [VPC Flow Logs](https://docs.aws.amazon.com/vpc/latest/userguide/flow-log-records.html), [Zeek DNS](https://docs.zeek.org/en/current/reference/logs/dns.html), and [Squid log formatting](https://www.squid-cache.org/Doc/config/logformat/).
