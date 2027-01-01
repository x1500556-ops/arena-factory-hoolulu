# VAULT-INTEL — feeding your Obsidian graph to the Muse memory pillar

Your Obsidian graph (the screenshot with ~handreds of notes) is the memory
pillar of the system, but retrieval can only use what it can see. This
module answers two questions: **is the vault healthy**, and **can RAG cite
it**.

## 1. Get the vault to the machine running the factory

From the phone (Termux) to the VPS / this box, over Tailscale — never over
public ports:

```bash
# on the phone: the vault is a plain folder of .md notes
adb push /data/data/com.termux/files/home/vault /sdcard/vault   # or
tar -czf vault.tgz -C /sdcard vault && scp vault.tgz user@100.x.y.z:~/   # SFTP/scp over tailnet

# on the box running the factory
mkdir -p ~/vault && tar -xzf vault.tgz -C ~/vault
```

## 2. Scan the vault (meta intelligence)

```bash
python -m factory vault ~/vault --out .data/reports
```

Reports notes, words, wikilinks, **hub notes**, **orphans**, empty notes,
top terms, a 0–100 health score and the exact remediation list. Findings
worth acting on first:

- **Orphans** — unlinked notes are invisible to both you and the retriever.
  Link them or delete them.
- **Empty notes** — the graph lies about what it knows.
- **No Maps-of-Content hub** — one MOC note linking your major clusters
  becomes the anchor chunk for broad questions like "what have I built?".

## 3. Ask the vault cited questions (offline)

```bash
python -m factory rag --root ~/vault "what did I decide about the souper agent?"
```

Every answer returns `[n]`-cited chunks with source paths inside your vault
— same contract as the factory corpus. Spot-checks stay honest: open the
cited note; the receipt is one `wikilink` away.

## 4. Weekly loop

```bash
python -m factory vault ~/vault --out .data/reports   # diff the score
```

If the health score drops >10 points week-over-week, Aloha drafts a
cleanup list; you approve; the vault stays findable. Findings feed the same
HIGH/CRITICAL-only ping policy as everything else (no new ping paths).

## Notes & limits

- Vault files larger than 512 KB and dot-folders (`.obsidian/`) are skipped.
- Nothing is modified in the vault; reports land in `.data/reports/`.
- Full-vault RAG on very large vaults (thousands of notes) is capped at
  2000 files / 256 KB each; trim exports to your active clusters if needed.
