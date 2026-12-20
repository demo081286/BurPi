# BurPi Pro

BurPi is free and open source, and it stays that way: brewing, recipes, BeerXML import, the
simulator, safety and updates never need a license. **BurPi Pro** is a yearly subscription that
unlocks extras and helps pay for the project's server, domain and development.

| Pro feature | |
|---|---|
| [Brewfather](brewfather.md) | Recipes, batches, inventory, measurements, batch status and live temperature |

## Getting Pro

Buy a subscription (link coming soon) and you get a **license key** by email. It looks like
`BURPI1-eyJ2Ijox…` and is one long line.

On BurPi, open **Settings → BurPi Pro**, paste the key and tap **Activate**. That's it: the key is
checked on the BurPi itself, so it works without internet, and it covers every brewer profile on
that BurPi.

## Renewing

A key lasts one year (plus a week, so a renewal that is a little late changes nothing). After the
end date BurPi keeps Pro working for another **14 days** and shows a reminder in Settings. When
you renew you get a new key: paste it in the same place. If a subscription ends, the Pro features
switch off. Nothing else changes, and recipes you imported from Brewfather stay on BurPi.

## How it works

A license key is a small JSON record (who it's for, the plan, when it ends, which features it
unlocks) signed with the maintainer's Ed25519 key. BurPi carries the public half in
`burpi/license.py` and checks the signature on the device, so it never calls home. A Raspberry Pi
without a clock battery starts with the wrong date until it finds the time online; BurPi doesn't
lock anyone out for that.

The source is open, so Pro is not DRM: anyone can change the code. Pro is how people who use these
features support the project.

API: `GET /api/license` (status), `POST /api/license` with `{"key": "BURPI1-…"}`, and
`DELETE /api/license`. Pro API calls without a license answer `402` with `"pro_required": true`.

## Issuing keys (maintainers)

```sh
python3 tools/license.py keygen --out ~/burpi-pro-private-key.txt   # once; put the public key in burpi/license.py
python3 tools/license.py issue --key ~/burpi-pro-private-key.txt --to "Ola Nordmann"           # yearly
python3 tools/license.py issue --key ~/burpi-pro-private-key.txt --to "Kari" --plan lifetime   # never ends
python3 tools/license.py check BURPI1-…
```

Keep the private key out of git and somewhere safe. Anyone who has it can make keys, and if it is
lost, new keys need a new key pair (and a BurPi update, after which old keys stop working).
