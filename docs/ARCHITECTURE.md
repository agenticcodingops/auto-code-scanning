# Architecture

How `auto-code-scanning` is put together, why it is shaped this way, and how the pieces fit.
If you are new to the project, read this top-to-bottom; the [README](../README.md) is the
2‑minute version.

---

## 1. Design goals

1. **One source of truth.** `scan-config.yaml` supplies language and policy settings. Local runner manifests
   select hooks; hosted workflows select their own jobs. Review both during adoption.
2. **Shift left, but trust CI.** Catch a finding at the earliest cheap point (a pre-commit
   hook), but treat **CI as the authoritative gate** — local hooks are an optimization, never
   the only line of defense.
3. **Friction-free for autonomous agents.** Native Windows, no Python/`cp1252` fragility in
   the hot path, actionable incomplete-scan errors, and an in-session feedback loop so an AI agent
   self-corrects before it ever opens a PR.
4. **Safe to share with write access.** The fix-loop can push to many repos, so its dangerous
   capabilities are split across jobs and gated by an allowlist, a label, and SHA-pinned actions.
5. **Versioned product, thin consumers.** Consumers keep one config file + thin pinned callers
   and a vendored copy of the hooks; upgrading is a pin bump + re-vendor.

---

## 2. Defense in depth — the same check, four times

The core idea: a misconfiguration or secret should be caught **as early as possible**, and if
it slips past one layer the next one can still catch it. The layers do not all run the same
checks. They share the project settings in `scan-config.yaml`; which hooks run and what each
one blocks on is set elsewhere (see [section 3](#3-the-seam-scan-configyaml)).

```mermaid
flowchart LR
    subgraph dev["On the developer / agent machine"]
        direction TB
        L1["①  pre-commit hook<br/>git commit"]
        L2["②  pre-push hook<br/>git push"]
        L3["③  in-session Claude hook<br/>each AI file edit"]
    end
    subgraph cloud["In CI (authoritative)"]
        L4["④  reusable scan workflows<br/>PR / push"]
    end
    seed(["a risky change"]) --> L3 --> L1 --> L2 --> L4 --> verdict{{"merge gate"}}

    classDef early fill:#eef,stroke:#88a;
    classDef auth fill:#efe,stroke:#3a3;
    class L1,L2,L3 early
    class L4 auth
```

| Layer | Trigger | Speed | If it misses |
|---|---|---|---|
| ③ in-session Claude | each AI edit | ms–s | the agent never even commits it |
| ① pre-commit | `git commit` | ~5s typical | caught at push |
| ② pre-push | `git push` | ~15–120s | caught in CI |
| ④ CI | PR / push | minutes | **blocks merge** (the backstop) |

---

## 3. The seam: `scan-config.yaml`

Project settings live in one file, validated against `schemas/scan-config.schema.json` by the
`validate-scan-config` hook. Which hooks run and what they block on is not set here: that is the
hook manifest, each hook's own threshold and the workflow inputs.

```mermaid
flowchart TD
    cfg["scan-config.yaml"]
    cfg --> g["global<br/>local_hooks_enabled"]
    cfg --> langs["languages.*<br/>enabled · build"]
    cfg --> ci["ci<br/>sarif.category_prefix"]
    cfg --> sup["suppressions<br/>file"]
    cfg --> fl["fix_loop<br/>enabled · allowlist_paths · gated_paths<br/>build_verify_cmd · claude_code_action_ref"]

    langs -. build read by .-> hooks["local hooks<br/>(hooks/dispatcher.sh)"]
    langs -. enabled read by .-> cireuse["reusable CI workflows"]
    ci -. read by .-> cireuse
    fl -. read by .-> fixloop["autonomous-fix.yml"]
    g  -. read by .-> hooks
    sup -. read by .-> cireuse
    schema["scan-config.schema.json"] -. validates .-> cfg
```

Key fields:

- **`global.local_hooks_enabled`** — the off-switch. `false` skips the local scanner hooks;
  configuration validation still runs, and a push reads the value from the pushed object
  (CI and the fix-loop are unaffected). See [LOCAL-HOOKS-TOGGLE](LOCAL-HOOKS-TOGGLE.md).
- **`languages.<lang>.enabled`** — selects hosted Semgrep languages (`csharp`, `typescript`)
  and the C# on-demand scan, and tells setup verification what to check. It does not switch
  local hooks on or off.
- **`languages.<lang>.build`** — e.g. the .NET `solution` + `working_dir` so the dotnet hooks
  know what to format/build. Resolved **relative to `working_dir`**.
- **`fix_loop.*`** — drives LAYER B (see §6).

---

## 4. LAYER A (local) — how a hook actually runs

Local enforcement is **runner-agnostic**: Lefthook (default) or pre-commit both invoke the
same `hooks/dispatcher.sh <hook-id>`. The dispatcher is the single brain.

```mermaid
flowchart TD
    ev["git commit / git push"] --> runner["Lefthook (default) / pre-commit (alt)"]
    runner --> disp["hooks/dispatcher.sh hook-id"]
    disp --> ks{"local_hooks_enabled: false<br/>in scan-config.yaml?"}
    ks -->|"yes"| skip["echo 'local scanning disabled' · exit 0"]
    ks -->|"no"| osd{"OS detection<br/>($OSTYPE)"}
    osd -->|"msys / cygwin / win32"| winp{"pwsh available?"}
    winp -->|"yes"| p1["exec pwsh … hook-id.ps1"]
    winp -->|"no"| p2["exec powershell … hook-id.ps1"]
    osd -->|"linux / darwin"| s1["exec hook-id.sh"]
    p1 --> impl
    p2 --> impl
    s1 --> impl["per-tool implementation<br/>(reads scan-config + STAGED files)"]
    impl --> outcome{"outcome"}
    outcome -->|"tool missing / tool error"| compat{"Supported local compatibility opt-in?"}
    compat -->|"no"| blocked["error · exit 1 · blocks"]
    compat -->|"yes"| open["WARN · exit 0"]
    outcome -->|"unsafe input / invalid selected report"| blocked
    outcome -->|"real finding ≥ blocking"| closed["exit 1  (FAIL-CLOSED → blocks)"]
    outcome -->|"clean"| ok["exit 0"]
```

Design notes:

- **Incomplete scans block.** Missing tools and infrastructure failures block by
  default. `SCAN_ALLOW_TOOL_ERRORS=1` is a limited local compatibility setting;
  snapshot setup, unsafe paths, invalid policy and malformed reports still block.
  CI scanner/report health is mandatory even in report-only runs. One exception: the local
  Semgrep hooks only warn for some parse and matching errors
  ([Semgrep warnings](HOOK-REFERENCE.md#semgrep-warnings)).
- **Staged-file discovery is NUL-safe.** Changed files are enumerated with `git … -z` and read
  into arrays (`mapfile -d ''` / NUL split), so paths with spaces or newlines are never merged
  or skipped. (Capturing `-z` output into a plain `$(...)` scalar silently drops the NUL
  delimiters — a bug the hooks deliberately avoid.)
- **`.sh` ↔ `.ps1` parity.** Every hook has both implementations; `hooks/lib/common.{sh,ps1}`
  holds the shared helpers (changed-dir detection, staged export, severity mapping, logging).

See [HOOK-REFERENCE](HOOK-REFERENCE.md) for every hook ID and [APP-CODE-SCANNING](APP-CODE-SCANNING.md)
for the language hooks.

---

## 5. LAYER A (CI) — reusable scan workflows

Two reusable `workflow_call` workflows do the authoritative scanning. Consumers add **thin
callers** that just `uses:` them at a pinned SHA.

### IaC — `reusable-scan.yml`

```mermaid
flowchart TD
    setup["setup<br/>checkout · fetch cloud configs · upload artifact"]
    setup --> trivy["Trivy IaC Scan"]
    setup --> checkov["Checkov Policy Scan"]
    setup --> tflint["TFLint Scan"]
    setup --> snyk["Snyk IaC (optional)"]
    trivy --> agg
    checkov --> agg
    tflint --> agg
    snyk --> agg
    agg["aggregate<br/>merge · apply suppressions + baseline · compute gate"]
    agg --> sarif["Upload SARIF<br/>(category per tool)"]
    agg --> prc["PR Comment<br/>(findings table)"]
    agg --> met["Upload Metrics<br/>(JSON for dashboards)"]
    agg --> gate{"CRITICAL + HIGH<br/>count > 0?"}
    gate -->|"yes"| red["check fails"]
    gate -->|"no"| green["check passes<br/>(lint / medium / low reported only)"]
```

### App code — `code-security-scan.yml`

```mermaid
flowchart TD
    det["detect languages<br/>(languages input, else trusted scan-config)"]
    det --> sem["Semgrep (matrix: csharp / typescript / …)<br/>p/&lt;lang&gt; rulesets"]
    det --> sec["Secret scan (Trivy secret)"]
    sem --> up["SARIF upload (scan-semgrep-&lt;lang&gt;)"]
    sec --> up2["SARIF upload (scan-trivy-secrets)"]
```

Why distinct SARIF **categories** (`category_prefix` for app code, e.g. `scan-trivy-secrets`,
`scan-semgrep-csharp`; fixed names for Terraform, e.g. `trivy-iac`):
since 2025-07 GitHub rejects multiple SARIF uploads that share a category — each tool must land in its own lane, or later uploads overwrite earlier ones.

**Suppressions & baseline** (`suppressions.file`, default `.scan-suppressions.yaml`): the
aggregate step filters known/accepted findings with an expiry, so the gate reflects *new*
risk. See [SUPPRESSION-GOVERNANCE](SUPPRESSION-GOVERNANCE.md) and [SEVERITY-MAPPING](SEVERITY-MAPPING.md).

---

## 6. LAYER B — the agentic fix-loop

The fix-loop runs on a **shared** workflow that holds write access to many repos. The threat
model is: *untrusted PR/review text must never reach a job that can push or exfiltrate.* The
classic "lethal trifecta" (untrusted input + secrets/write + egress) is broken by splitting it
across jobs.

A build runs only when the trusted base sets a nonempty `build_verify_cmd`.
The standard template leaves it empty, so a successful `verify` job alone does
not prove a build ran. Configure the reviewed command and inspect its step output
if build verification is required.

### Per-job capabilities

```mermaid
flowchart LR
    subgraph config["config"]
        c1["reads fix_loop from the<br/>BASE ref (trusted)"]
    end
    subgraph analyze["analyze"]
        a1["untrusted PR / review text: YES"]
        a2["write token: NO"]
        a3["network access: YES<br/>agent tools restricted"]
        a4["output: a patch artifact"]
    end
    subgraph verify["verify"]
        v1["base-sourced build command<br/>no secrets"]
    end
    subgraph apply["apply-and-push"]
        p1["vetted artifacts; no project execution"]
        p2["re-checkout exact SHA"]
        p3["gate fix paths + secret-scan changed files"]
        p4["AUTOFIX_TOKEN: only on the push URL"]
    end
    subgraph flag["flag-human-review"]
        f1["label needs-human-review<br/>on gate / cap / failure"]
    end
    config --> analyze --> verify --> apply
    analyze -. on cap / gate / failure .-> flag
    verify -. on failure .-> flag
    apply -. on failure .-> flag
```

### Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Maintainer
    participant PR as Pull Request
    participant Cfg as config
    participant An as analyze
    participant Ap as apply-and-push
    participant CI as CI checks

    Dev->>PR: `ai-autofix` label + trusted review (CodeRabbit/Sonar/owner)
    PR->>Cfg: workflow trigger
    Note over Cfg: reads fix_loop.enabled from BASE ref<br/>(the PR diff cannot change the gate)
    Cfg->>An: enabled == true
    Note over An: read-only token · confined tools<br/>reads untrusted review → scanned text patch
    An->>Ap: patch artifact (after isolated patch secret scan)
    Note over Ap: separate verify job builds without secrets<br/>publication gates fix paths + scans changed files; no project code<br/>counter is added after those checks
    alt every gate passes & under max_iterations
        Ap->>CI: git push (AUTOFIX_TOKEN) → re-triggers CI
        CI-->>PR: ✅
    else gated path / cap reached / verify fails
        Ap->>PR: label `needs-human-review` (no push)
    end
```

### The gates that make it safe

| Control | Mechanism |
|---|---|
| **Opt-in** | `fix_loop.enabled: true` **and** either the `ai-autofix` label (review-triggered runs) or a manual dispatch (no label needed) |
| **Base-ref activation** | `config` reads `fix_loop` from `base.sha`, never the PR head — a PR can't enable/widen the loop via its own diff |
| **Trust boundary** | non-fork + owner check + trusted reviewer list (CodeRabbit / SonarCloud / OWNER·MEMBER·COLLABORATOR) |
| **Path allowlist** | `scripts/check-fix-allowlist.py` — only `allowlist_paths`, never `gated_paths` (auth/payment/crypto/`.github`/…); fails **closed** on malformed config |
| **Re-verification** | `verify` builds without secrets; `apply-and-push` gates fix paths and secret-scans changed files from the candidate tree before pushing |
| **Iteration cap** | `max_iterations` via a `.fix-attempts` counter → then `needs-human-review` |
| **Pinned action** | `claude_code_action_ref` is a schema-required mirror, not read at run time; the workflow pins the action; CVE-2025-66032 is a CLI flaw fixed in CLI 1.0.93, unrelated to the action's version ([VERSION-PINNING](VERSION-PINNING.md#the-centralized-claude-code-action-pin-layer-b)) |
| **Token scope** | `AUTOFIX_TOKEN` is injected **only** into the final push URL, never written to disk in `analyze` |

Full write-up: [FIX-LOOP](FIX-LOOP.md) · [SECURITY-MODEL](SECURITY-MODEL.md).

### In-session layer (what makes it converge)

`templates/claude/` ships a `.claude` bundle:

- **`PostToolUse` hook** — after the agent edits a file, scan just that file; on a finding the
  hook **exits 2**, which feeds the error back to the agent so it **self-corrects in the same
  session** (before any commit).
- **`Stop` hook** — a final `scan-and-fix` pass before the agent declares "done".

This is why the loop is friction-free: most issues are fixed in-session and never reach CI.

---

## 7. Consumer integration & versioning

```mermaid
flowchart TD
    subgraph platform["auto-code-scanning @ vX.Y.Z (immutable SHA)"]
        rw["reusable workflows"]
        files["hooks/ · scripts/ · schemas/ · configs/ · templates/"]
        tag["git tag vX.Y.Z == commit SHA"]
    end
    subgraph consumer["Consumer repo"]
        cw["thin callers (uses: …@SHA # vX.Y.Z)"]
        vend["vendored hooks/ scripts/ schemas/"]
        owncfg["scan-config.yaml + lefthook.yml"]
    end
    rw -.->|"referenced by SHA"| cw
    files ==>|"vendored (byte-identical)"| vend
    owncfg --> cw
    owncfg --> vend

    legend["Upgrade = bump the pin SHA + re-vendor the 3 dirs.<br/>Never use @main; a tag is immutable only by convention —<br/>pin the SHA the tag points to."]
```

- **Referenced, not vendored:** the reusable workflows (`uses: …@<SHA>`). The permissions of the
  calling job are the **ceiling** for the reusable jobs, so they must cover what that workflow
  needs: `contents: read` and `actions: read` for all three, plus `security-events: write` for
  both scans, `pull-requests: write` for the Terraform scan and the fix-loop, and
  `issues: write` for the fix-loop. The caller templates already grant these. See
  [REUSABLE-WORKFLOWS](REUSABLE-WORKFLOWS.md).
- **Vendored, byte-identical:** `hooks/`, `scripts/`, `schemas/` (local hooks must work with no
  network). Re-vendor on every pin bump so the local code matches the referenced workflows.
- **Pin by SHA, comment the tag** (`@<sha> # vX.Y.Z`, naming the release the SHA belongs to). See [VERSION-PINNING](VERSION-PINNING.md).

---

## 8. Component map

```mermaid
flowchart LR
    cfg["scan-config.yaml"]:::seam
    schema["schemas/scan-config.schema.json"]
    disp["hooks/dispatcher.sh"]
    lib["hooks/lib/common.{sh,ps1}"]
    tools["hooks/&lt;tool&gt;.{sh,ps1}"]
    rs["reusable-scan.yml"]
    cs["code-security-scan.yml"]
    af["autonomous-fix.yml"]
    scripts["scripts/ (setup · scan-and-fix · check-fix-allowlist · validate-*)"]
    tmpl["templates/ (scan-config tiers · lefthook · claude · fix-loop · workflows)"]
    confs["configs/ (aws · azure · gcp · common)"]

    schema -.validates.-> cfg
    cfg --> disp --> lib
    disp --> tools --> lib
    cfg --> rs
    cfg --> cs
    cfg --> af
    confs --> rs
    scripts --> cfg
    tmpl --> cfg
    af --> scripts

    classDef seam fill:#ffd,stroke:#aa0,stroke-width:2px;
```

| Path | Role |
|---|---|
| `scan-config.yaml` | the seam — languages, build paths, the exceptions file, the local-hooks switch and the fix loop |
| `schemas/scan-config.schema.json` | config contract; validated by a hook and in CI |
| `hooks/dispatcher.sh` | off-switch + OS-detect + dispatch to per-tool impl |
| `hooks/lib/common.{sh,ps1}` | shared helpers (staged files, dirs, severity, logging) |
| `hooks/<tool>.{sh,ps1}` | one pair per tool (Trivy, Checkov, TFLint, Semgrep, dotnet, eslint, …) |
| `.github/workflows/reusable-scan.yml` | reusable IaC scan (`workflow_call`) |
| `.github/workflows/code-security-scan.yml` | reusable app-code scan (`workflow_call`) |
| `.github/workflows/autonomous-fix.yml` | separate analysis, verification and publication jobs (`workflow_call`) |
| `scripts/` | `setup-scan-fix`, `scan-and-fix`, `check-fix-allowlist`, `validate-scan-config`, … |
| `templates/` | tier configs, lefthook config, the `.claude` bundle, thin callers |
| `configs/` | cloud-specific IaC tool configs (`aws` / `azure` / `gcp` / `common`) |

---

## 9. Failure modes (fail-open vs fail-closed)

A quick reference for "what happens when X breaks":

| Situation | Behavior | Rationale |
|---|---|---|
| A selected scan tool is unavailable | block by default | the scan is incomplete; local compatibility is explicit and limited |
| A tool download 5xx / rate-limits in CI | retry with backoff (e.g. tflint `--init` + `GITHUB_TOKEN`) | transient, not a code problem |
| A *real* finding at or above that check's threshold | **exit 1 / fail the check** | that's the whole point |
| `snyk-iac` selected without authentication | warn and skip | Snyk needs a licence; a missing CLI still blocks |
| `scan-config.yaml` malformed or validation prerequisites missing | staged validation **blocks by default** | validate the exact staged root blob; only prerequisite errors have a limited local compatibility option |
| Fix-loop fed a malformed/over-broad patch | path gate **fails closed** → `needs-human-review` | never auto-push outside the allowlist |
| `local_hooks_enabled: false` | scanner hooks skip; staged config validation still runs | push reads the switch from the pushed tree; CI still enforces |

---

## See also

- [SECURITY-MODEL](SECURITY-MODEL.md) — the fix-loop threat model in full
- [FIX-LOOP](FIX-LOOP.md) — operating the loop
- [HOOK-REFERENCE](HOOK-REFERENCE.md) — every hook ID
- [APP-CODE-SCANNING](APP-CODE-SCANNING.md) · [MULTI-CLOUD](MULTI-CLOUD.md)
- [VERSION-PINNING](VERSION-PINNING.md) · [CONSUMER-MIGRATION](CONSUMER-MIGRATION.md)
- [CHANGELOG](../CHANGELOG.md)
