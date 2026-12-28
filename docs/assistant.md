# Investigate an incident with the AI Assistant

Open [AI Assistant](http://127.0.0.1:3000/#assistant) after [starting CloudPulse](../README.md). The default report runs locally with SQLite. No language model download or paid API key is required.

## Try a known incident

Choose **Example** to open **SIM-0001** and ask **How long did it take to detect the outage?** Follow the numbered citations to check the report against the incident record and event logs.

| Time on January 15, 2026 (UTC) | What the example records |
| --- | --- |
| 09:00:00 | The first availability reading for `worker-sandbox` breaches its rule. |
| 09:00:02 | The second consecutive zero reading opens a critical alert. |
| 09:00:06 | CloudPulse records an acknowledgment. |
| 09:00:15 | The simulation expires, restores its baseline and closes the incident. |

Detection took **2 seconds**. The alert stayed open for **13 seconds**. The complete simulation lasted **15 seconds**. Detection starts at the first breach. Time to resolution starts when the alert opens. The acknowledgment itself did not restore availability.

Now ask **What could have caused this?** The example deliberately simulates an outage. A stalled worker or a network interruption could produce a similar symptom in a real system. The runbook supports investigating those possibilities. The replay cannot establish either cause or a count of affected users.

## Choose the evidence

| Source | Evidence available |
| --- | --- |
| **Example** | A repeatable replay generated in memory by the incident engine. Opening it leaves your saved incidents untouched. |
| **Sandbox** | Saved incidents from [Failure Simulator](../README.md#try-a-15-second-outage). Run a scenario first if this list is empty. |
| **Local host** | Incidents the alert rules recorded on the computer running FastAPI. An unusual model score alone does not create an incident. |

The source and incident ID together identify the case. A sandbox incident can share an ID with the example. Retrieval keeps them separate. Each report describes one snapshot. Request a new report to check later events.

## Optional local AI drafting on a Mac

CloudPulse can ask Ollama to select a summary, one possible explanation and a next check. CloudPulse never downloads model weights automatically. The following commands download software and model files, so allow space on your Mac.

1. In a separate Terminal window, install Ollama with Homebrew and start its local server. Skip the first command if installed. If Ollama is already running, continue to step 2.

   ```sh
   brew install ollama
   ollama serve
   ```

2. Leave the server running. In another Terminal window, download the default model once.

   ```sh
   ollama pull qwen2.5:3b
   ```

3. Return to **AI Assistant**, select an incident and choose **Draft with local AI**. Inspect the citations and compare the draft with the default report.

The backend calls the OpenAI-compatible chat API at `http://127.0.0.1:11434/v1/chat/completions` on the machine running FastAPI. Keep the Ollama server local. If the model is unavailable, busy, times out or submits an invalid draft, CloudPulse displays a fallback notice and the evidence report.

To change models, stop CloudPulse with **Ctrl+C**. Supported tags are `qwen2.5:3b`, `qwen2.5:0.5b`, `llama3.2:1b` and `smollm2:135m`. Pull the model and set its tag when restarting from the project root.

```sh
ollama pull qwen2.5:0.5b
CLOUDPULSE_ASSISTANT_MODEL=qwen2.5:0.5b python3 scripts/dev.py
```

## How retrieval and drafting work

1. **Select a topic.** The [assistant service](../apps/api/app/assistant.py) maps a short question to a supported topic such as timing, impact or checks. Only this topic and approved case fields enter retrieval. Free-form questions stay out of the index and the model prompt. Ask one question at a time. Unrecognized wording can require a rephrase.
2. **Approve the evidence.** The [evidence builder](../apps/api/app/evidence.py) reads structured incident fields and reconstructs possible engine messages. A linked event must match the case, service, timestamp, level and exact expected text. Missing, conflicting or altered messages cannot supply a closure reason. The only indexed documentation comes from [six reviewed runbooks](../apps/api/app/runbooks.py).
3. **Rank passages.** The [vector index](../apps/api/app/vector_index.py) hashes individual words and adjacent word pairs into 1,024 dimensions, normalizes the vectors and compares them by cosine similarity. This lexical approach works offline and can miss synonyms. Candidate passages must share a term with the query. The service retains the selected incident, its matching events and guidance for its metric.
4. **Build a cited report.** CloudPulse computes the timeline and impact from the record. Optional [local drafting](../apps/api/app/local_draft.py) sends approved passages and candidate sentences to the model. The backend requires exact selections in a strict JSON structure and attaches the original citations itself. A model can still choose a weak explanation. Check the evidence before drawing conclusions.

With SQLite, vectors live in memory and rebuild on demand. With [PostgreSQL](database.md), the [migration](../apps/api/migrations/versions/0003_assistant_vectors.py) enables pgvector. The backend refreshes derived vectors, passage IDs and fingerprints for the requested source. It ranks the eligible rows by cosine distance using `<=>`. The vector table holds no duplicate passage text. Protect the database because vectors still reflect local evidence.

## Safety and missing information

- The assistant cannot acknowledge or resolve incidents, edit rules, restart processes or execute commands. Its model has no tools. Deliberate incident actions remain available through the Incidents page.
- Do not paste credentials or sensitive information into a question. The local API receives the question to classify it. Its evidence excludes process lists, environment variables, email previews and arbitrary files. Use a trusted computer because other programs on it can reach local services.
- If an event has expired from retained history, the incident record can still supply timestamps. A missing reason for closure stays unknown. A disabled rule can close an incident without demonstrating recovery.
- If the selected case is unavailable, refresh the list and verify the source. If evidence storage is unavailable, retry after the database recovers. The assistant never substitutes a different case.
