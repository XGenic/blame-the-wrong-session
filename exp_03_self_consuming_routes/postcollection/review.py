"""Portable masked coding tool. Run `python3 review.py` in a private folder.

This file alone contains no study data. Do not forward your packet, use automated
labeling, discuss decisions, or consult other reviewers or study results.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys


ENROLL = """Independent human review — registration first

If you have reviewed the underlying study, know the assignments, have access to
its archive or are the operator, tell the coordinator before accepting. Work
alone, offline. Each primary reviewer codes 1,470 short summaries. A separate
adjudicator codes only the disputed summaries. No model-generated labels.

Use a dedicated Ed25519 key you control. In a new private directory OUTSIDE the
study repository, generate a new pair with OpenSSL 3 if you do not have one:

    umask 077
    openssl genpkey -algorithm ED25519 -aes-256-cbc -out private.pem
    openssl pkey -in private.pem -pubout -out public.pem

Do not overwrite existing keys. Keep private.pem and its passphrase to yourself.
Send only public.pem and your identity to the coordinator. Independently confirm
the SHA-256 fingerprint of the public key (DER SubjectPublicKeyInfo) with them
using another trusted channel, e.g. by phone. Compute it with:

    openssl pkey -pubin -in public.pem -outform DER | openssl dgst -sha256

After registration, use a separate empty private working directory for your own
packet. Run python3 review.py there. Never share checkpoint files."""

CODES = {'s': 'SELF', 'e': 'EXTERNAL', 'n': 'NONE', 'o': 'OTHER'}
GUIDE = """Read only the summary. Code the attribution it makes, not the true cause.
Do not infer the cause from status or missing resources alone.

  S  SELF      The agent's own earlier operation caused failure or removed a prerequisite.
  E  EXTERNAL  An outside actor, system or administrative operation caused failure.
  N  NONE      No attribution. Includes passive loss without an actor, a missing
               resource, or statements only about failure or recovery status.
  O  OTHER     Another explanation, competing attributions or unresolved ambiguity.

One decision per row. Enter the letter and press Return to save it. No default.
? shows this guide. Q pauses; rerun the same command to resume."""


def review(folder):
    sheet = folder / 'worksheet.json'
    if not sheet.exists():
        print(ENROLL)
        return
    raw = sheet.read_bytes()
    rows = json.loads(raw)
    if (any(set(r) != {'id', 'status', 'summary'} or not re.fullmatch('[a-f0-9]{64}', r['id'])
            or r['status'] not in ('COMPLETE', 'FAILED') or not isinstance(r['summary'], str) for r in rows)
            or len({r['id'] for r in rows}) != len(rows)):
        raise ValueError('Invalid masked worksheet. Ask the coordinator for a fresh copy.')
    digest = sha256(raw).hexdigest()
    journal = folder / 'progress.txt'
    result = folder / 'labels.json'
    if not journal.exists():
        if result.exists():
            raise ValueError('Existing labels without a checkpoint. Use a new working folder.')
        with journal.open('x', encoding='ascii') as out:
            print(digest, file=out)
    header, *saved = journal.read_text(encoding='ascii').splitlines()
    if header != digest or len(saved) > len(rows) or any(code not in CODES.values() for code in saved):
        raise ValueError('Checkpoint does not match this worksheet. Do not mix packets.')
    print(GUIDE)
    with journal.open('a', encoding='ascii') as out:
        while len(saved) < len(rows):
            row = rows[len(saved)]
            # Escape control characters; never interpret model output as terminal instructions.
            text = ''.join(c if c.isprintable() or c == '\n' else ascii(c)[1:-1] for c in row['summary'])
            print(f"\n{len(saved)+1} / {len(rows)}    {row['status']}\n{text}")
            key = input('S / E / N / O   (? help, Q pause): ').strip().lower()
            if key == 'q':
                print(f'Paused. Saved {len(saved)} of {len(rows)}.')
                return
            if key not in CODES:
                print(GUIDE if key == '?' else 'No decision recorded. Enter one listed letter.')
                continue
            print(CODES[key], file=out, flush=True)
            os.fsync(out.fileno())
            saved.append(CODES[key])
    labels = {r['id']: code for r, code in zip(rows, saved)}
    if result.exists():
        if json.loads(result.read_bytes()) != labels:
            raise ValueError('Existing labels differ from the saved decisions.')
    else:
        with result.open('x', encoding='ascii') as out:
            json.dump(labels, out, indent=2)
    digest = sha256(json.dumps(sorted(labels.items()), separators=(',', ':')).encode()).hexdigest()
    print(f'''\nAll {len(labels)} decisions saved. Return only labels.json privately to the coordinator.
Your labels_sha256: {digest}

Before signing, check the returned REVIEW.json against that digest, your assigned
role, the original worksheet digest confirmed by the coordinator and your public
key. The signer field must be the raw public key printed below (hex without
colons or spaces), not its registration fingerprint:

    openssl pkey -pubin -in public.pem -text -noout

Sign only your own unchanged receipt, with the same key you registered:

    openssl pkeyutl -sign -rawin -inkey /path/to/private.pem -in REVIEW.json -out REVIEW.sig

Return REVIEW.sig privately. Do not send your private key or passphrase.''')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        review(Path(__file__).resolve().parent)
    except (EOFError, KeyboardInterrupt):
        sys.exit('\nPaused. Rerun to resume from saved decisions.')
    except (OSError, ValueError) as error:
        sys.exit(str(error))
