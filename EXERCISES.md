# Practice investigations

Try each exercise before opening the code panel or reading the checks below. State an observation, an interpretation, one competing explanation and the next record you would request.

## 1. An unfamiliar case | 15 minutes

Create a case named Harbor. Link the bundled **practice** folder and import activity.csv. Leave the follow_up folder alone for now.

1. Which identity appears automated? Pivot on actor and then on IP. What supports that assessment?
2. Isolate activity that deviates from the baseline. Inspect the outcomes. Save the query and commit the relevant events as one finding. What can you say about successful reads?
3. Write a GROUP BY query in VS Code before revealing SQL. Compare counts. Run the downloaded Python and explain why agreement cannot validate the original logging system.
4. Copy change.jsonl from **follow_up** into **practice**, scan and import the new file. Reset filters to review the new record. What changed about your assessment?
5. Commit the new record separately. Reference its evidence ID when revising your first judgment. Verify the initial judgment survives in history. Export the registry and back up the case.

## 2. Rowan | 20 minutes

Open or create **Rowan**, scan its linked exercise folder and import the seven numbered files. Identify the source schemas from the original headers. Follow an application request across the worker, network flow, DNS and proxy logs. The [exercise and debrief](examples/rowan/README.md) include the VS Code pass.

## Checks | read after trying

**Harbor.** report-service has seven events. Four are hourly reads from 192.0.2.8. Three involve contracts from 198.51.100.20, with one denial and two successes. The follow-up ticket makes an authorized migration plausible. Confirm actual execution and read scope with the owner. A ticket alone cannot identify the person behind the requests.
