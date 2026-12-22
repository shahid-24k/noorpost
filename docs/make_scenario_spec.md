# Make.com Scenario Architecture & Specification
**Project:** NoorPost v2.3  
**Target Instagram Account:** `@strive_for_jannah7` (`17841463111853515`)  
**Production Scenario ID:** `4329862`  
**Role:** Exclusive Live Instagram Publisher  

---

## 1. Scenario 4329862 — Production Instagram Publisher

### Architectural Principles
1. **Ready Marker Trigger:** Never watch media files directly. Watch only verified publication manifests in `/NoorPost_Outbox/*.ready.json`.
2. **Strict Idempotency Claim Check:** Before invoking the Meta/Instagram API, claim the video hash in a dedicated Make Data Store. Duplicate events are silently discarded.
3. **Immediate State Commit:** As soon as Instagram returns an ID, record it in the Data Store and emit an outcome manifest to `/NoorPost_Results/` so Python can ingest it on the next cycle.
4. **No Auto-Retry / Fail-Closed Error Policy:** Never use `Break` or store incomplete executions. If an Instagram call fails or times out, mark status as `UNKNOWN` and alert. Never replay or blindly re-submit.

---

### Step-by-Step Module Configuration

```text
[1. Dropbox Watch Files] (/NoorPost_Outbox/*.ready.json)
          │
          ▼
[2. Dropbox Download a File] (Download manifest)
          │
          ▼
[3. JSON Parse JSON] (Extract manifest payload)
          │
          ▼
[4. Data Store: Get a Record] (Key = content_hash)
          │
          ├─► [Filter: Record Exists] ──► [Stop / Ignore (Duplicate Skip)]
          │
          ▼ [Filter: Record Does NOT Exist]
[5. Data Store: Add a Record] (Key = content_hash, Status = "CLAIMED")
          │
          ▼
[6. Instagram for Business: Create a Reel Post]
          │ (Error Directive: Ignore -> Error Branch)
          │
          ▼ (Success Branch)
[7. Data Store: Update a Record] (Key = content_hash, Status = "PUBLISHED", Media ID = {{6.id}})
          │
          ▼
[8. Dropbox Upload a File] (Upload outcome manifest to /NoorPost_Results/{{content_hash}}.result.json)
          │
          ▼
[9. Dropbox Move a File] (Move {{1.path_display}} -> /NoorPost_Outbox/processed/{{1.name}})
```

#### Module Details

1. **Module 1: Dropbox — Watch Files**
   - **Connection:** Dropbox account connection (`12254506`)
   - **Folder:** `/NoorPost_Outbox`
   - **File Types:** Files ending with `.ready.json`
   - **Limit:** `1` (process one Reel per run to maintain sequential posting order)
   - **CRITICAL SETTING:** Right click module -> **"Choose where to start"** -> Select **"From now on"**.  
     *(Do NOT select "All files" or "From a specific date" - this ensures historical files are never picked up).*

2. **Module 2: Dropbox — Download a File**
   - **Path:** `{{1.path_display}}`

3. **Module 3: JSON — Parse JSON**
   - **JSON String:** `{{2.data}}`
   - **Expected Attributes:**
     - `content_hash` (string, canonical Dropbox 4MB chunked hash)
     - `publish_id` (string)
     - `video_filename` (string)
     - `video_path` (string, e.g. `/NoorPost/noorpost_...mp4`)
     - `direct_video_url` (string, direct downloadable URL with `raw=1` or `dl=1`)
     - `caption_text` (string)

4. **Module 4: Data Store — Get a Record**
   - **Data Store:** `NoorPost_Publish_Ledger`
   - **Key:** `{{3.content_hash}}`

5. **Filter between 4 and 5: "Is New Video"**
   - **Condition:** `{{4.Key}}` Does not exist

6. **Module 5: Data Store — Add a Record**
   - **Data Store:** `NoorPost_Publish_Ledger`
   - **Key:** `{{3.content_hash}}`
   - **Fields:**
     - `status`: `CLAIMED`
     - `publish_id`: `{{3.publish_id}}`
     - `video_filename`: `{{3.video_filename}}`
     - `claimed_at`: `{{formatDate(now; "YYYY-MM-DDTHH:mm:ssZ")}}`

7. **Module 6: Instagram for Business — Create a Reel Post**
   - **Connection:** Instagram connection (`12431534`)
   - **Account ID:** `17841463111853515`
   - **Video URL:** `{{3.direct_video_url}}`
   - **Caption:** `{{3.caption_text}}`
   - **Cover Frame (`thumb_offset`):** `0` (uses embedded opening branded cover frame at `t = 0.0s`)
   - **Share to Feed:** `Yes`
   - **Error Handling Directive:** Right-click Module 6 -> **Add error handler** -> select **Ignore**.

8. **Module 7: Data Store — Update a Record**
   - **Data Store:** `NoorPost_Publish_Ledger`
   - **Key:** `{{3.content_hash}}`
   - **Fields:**
     - `status`: `PUBLISHED`
     - `instagram_media_id`: `{{6.id}}`
     - `published_at`: `{{formatDate(now; "YYYY-MM-DDTHH:mm:ssZ")}}`

9. **Module 8: Dropbox — Upload a File**
   - **Folder:** `/NoorPost_Results`
   - **File Name:** `{{3.content_hash}}.result.json`
   - **Overwrite:** `Yes`
   - **Content:**
     ```json
     {
       "publish_id": "{{3.publish_id}}",
       "content_hash": "{{3.content_hash}}",
       "video_filename": "{{3.video_filename}}",
       "status": "PUBLISHED",
       "instagram_media_id": "{{6.id}}",
       "permalink": "{{6.permalink}}",
       "published_at": "{{formatDate(now; \"YYYY-MM-DDTHH:mm:ssZ\")}}"
     }
     ```

10. **Module 9: Dropbox — Move a File**
    - **From:** `{{1.path_display}}`
    - **To:** `/NoorPost_Outbox/processed/{{1.name}}`

---

### Error Handler Branch on Module 6 (Instagram)
When Instagram API raises an error or times out:
1. **Module 6.E1: Data Store — Update a Record**
   - **Key:** `{{3.content_hash}}`
   - **Fields:**
     - `status`: `UNKNOWN`
     - `error_message`: `{{6.error.message}}`
     - `failed_at`: `{{formatDate(now; "YYYY-MM-DDTHH:mm:ssZ")}}`
2. **Module 6.E2: Dropbox — Upload a File**
   - **Folder:** `/NoorPost_Results`
   - **File Name:** `{{3.content_hash}}.result.json`
   - **Content:**
     ```json
     {
       "publish_id": "{{3.publish_id}}",
       "content_hash": "{{3.content_hash}}",
       "video_filename": "{{3.video_filename}}",
       "status": "UNKNOWN",
       "error": "{{6.error.message}}",
       "failed_at": "{{formatDate(now; \"YYYY-MM-DDTHH:mm:ssZ\")}}"
     }
     ```
3. **Module 6.E3: Notification / Alert (Email/Webhook)**
   - Sends immediate alert: *"Instagram Reel Creation returned UNKNOWN for {{3.video_filename}}. Manual verification required before retry."*

---

### Critical Make.com Settings Checklist
Open Scenario `4329862` -> click the gear icon (Settings):
- [ ] **Store incomplete executions:** MUST BE **OFF (False)**. *(If ON, network timeouts are cached and re-executed with the same video, triggering duplicate posts).*
- [ ] **Auto-commit:** **ON (True)**.
- [ ] **Sequential processing:** **ON (True)** (Max active executions = 1).
- [ ] **Max consecutive errors:** Set to `3`.
- [ ] **Folder watched:** `/NoorPost_Outbox` (NOT `/NoorPost`).
- [ ] **Watcher cursor:** Set to **"From now on"**.

---

## 2. Scenario — Daily Read-Only Instagram Snapshot

**Goal:** Fetch complete Instagram publication history once daily, check against account `media_count`, and write `/NoorPost_State/ig_snapshot.json` so Python can detect discrepancies and reconcile state.

### Schedule
- Every day at **00:00 UTC** (05:30 AM IST).

### Flow
```text
[1. HTTP / Graph API: Get Account Info]
          │ (GET https://graph.facebook.com/v21.0/17841463111853515?fields=media_count)
          ▼
[2. Instagram for Business / HTTP: Get Media List]
          │ (GET https://graph.facebook.com/v21.0/17841463111853515/media?fields=id,caption,media_type,timestamp,permalink&limit=100)
          ▼
[3. Repeater / Pagination Loop] (Follow paging.next until null)
          │
          ▼
[4. Array Aggregator] (Compile all media items)
          │
          ▼
[5. Filter / Validation Check] (Verify length(array) == 1.media_count)
          │
          ▼
[6. Dropbox: Upload a File]
   - Path: /NoorPost_State/ig_snapshot.json
   - Content: JSON array with full history and sync timestamp
```
