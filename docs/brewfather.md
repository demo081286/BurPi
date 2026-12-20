# Brewfather

BurPi talks to [Brewfather](https://brewfather.app) directly. Plan the beer in Brewfather, brew it
on BurPi, and the numbers end up back in Brewfather.

> **BurPi Pro.** The Brewfather integration is part of [BurPi Pro](pro.md), the yearly
> subscription that helps pay for the project. Without a license BurPi doesn't contact Brewfather
> at all. Recipes you already imported stay on BurPi and keep working, and BeerXML import is free.

| What | How |
|---|---|
| **Recipes** | Browse all your Brewfather recipes on the touch screen and import one, or tap **Sync all** to import and refresh every recipe at once. |
| **Batches** | Batches that are *Planning* or *Brewing* show up too. A batch imported to BurPi is linked to its Brewfather batch. |
| **Step program** | Mash steps, boil, first wort / boil / flameout hops, boil miscs (Irish moss, yeast nutrient …), sugars added to the boil and whirlpool / hop stand additions become BurPi steps and alerts (see below). |
| **Details** | OG, FG, ABV, IBU, colour, water volumes, the full grain bill, hops, miscs, yeast and the fermentation plan are kept with the recipe and shown under **Details**. |
| **Batch status** | When you start brewing a linked batch it is set to *Brewing* in Brewfather, and to *Fermenting* when the brew is done (can be switched off). |
| **Measurements** | The finish screen lets you send mash pH, pre-boil gravity and volume, OG, post-boil volume and the volume into the fermenter to the batch, and pick its new status. |
| **Brew log** | A brewed batch's [brew log](brew-log.md) goes to Brewfather too: the measurements saved in the log and the new batch status, sent when the brew finishes, when you save measurements with **Save and send to Brewfather**, and tried again on its own if BurPi was offline. Brewfather's API takes no notes or files, so the full temperature curve stays in BurPi's log (the live curve reaches Brewfather through the Custom Stream). |
| **Inventory** | See your stock, check a recipe against it ("do I have enough?"), and take the ingredients from the inventory with one tap. |
| **Live temperature** | The kettle temperature, target and current step go to a Brewfather Custom Stream every 15 minutes while brewing, so the brew day shows up in the batch's graph. |

## Set up

0. Add your BurPi Pro license key under **Settings → BurPi Pro** (see [pro.md](pro.md)).
1. In Brewfather, open **Settings → API** and create an API key. Give it read and write access to
   **recipes**, **batches** and **inventory**. Copy the **user ID** and the **key**.
2. On BurPi, open **Settings → Brewfather**, paste both and tap **Connect**.
3. Optional, for live temperature: in Brewfather open **Settings → Power-ups**, turn on **Custom
   Stream** and copy the ID (or the whole URL). Paste it into **Custom Stream ID** on BurPi, save and
   turn on **Send the temperature while brewing**. After the first reading the device appears in
   Brewfather; link it to your batch there.

The key is stored in `settings.json` in BurPi's data folder (readable only by the BurPi user) and is
never sent back to the browser. BurPi only calls `api.brewfather.app` and `log.brewfather.net`.

## How a recipe becomes steps

For a single-vessel brewer with a grain basket or malt pipe:

1. **Heat to mash-in** at the first mash step's temperature.
2. **Mash in** (waits for you): shows the grain weight, the mash water and anything to add to the mash
   (mash hops, salts).
3. One **rest** per mash step. Decoction steps get a reminder first.
4. **Lift the grain basket** (waits for you): shows the sparge water and anything for the sparge water.
5. **Boil** with an alert for every addition: first wort hops at the start, boil hops and boil miscs at
   their time, sugars at the start (or 15 minutes before the end for late additions), and aroma hops
   without a temperature at flameout.
6. **Whirlpool / hop stand**, for aroma hops that have a temperature in Brewfather (for example 80 °C):
   cool to that temperature, add the hops, and hold it for the hop stand time.
7. **Cool** to the first fermentation step's temperature (or 20 °C).

Dry hops and fermentation additions aren't part of the brew day; they are listed under **Details**.

Change anything you like in the recipe editor afterwards. Importing the recipe again (or **Sync all**)
replaces BurPi's copy with the current version from Brewfather.

## Limits

- Brewfather allows about 500 API calls per hour per key. BurPi caches the lists for five minutes and
  fetches 50 items per call, so normal use stays far below that.
- Brewfather ignores Custom Stream readings sent more often than every 15 minutes.
- Brewfather can deduct inventory by itself when a batch changes status. Use BurPi's **Take from
  inventory** only if you don't use that, or the stock is taken twice. BurPi remembers that it has
  deducted a recipe and won't do it again.
- In the simulator BurPi sends no temperature and changes no batch status, so testing never touches
  real batches. Imports and the buttons you press yourself still work.

## API

| | |
|---|---|
| `GET /api/brewfather` | connection settings (the key is masked) |
| `POST /api/brewfather/settings` | `user_id`, `api_key`, `stream_id`, `stream_name`, `stream_enabled`, `auto_status`, `forget` |
| `POST /api/brewfather/test` | check the user ID and key |
| `GET /api/brewfather/recipes` | Brewfather recipes (`?refresh=1` skips the cache) |
| `GET /api/brewfather/batches[/<id>]` | active batches (`?all=1` for every status), or one batch with its measurements and last reading |
| `POST /api/brewfather/batches/<id>` | `status` and any of `measuredMashPh`, `measuredPreBoilGravity`, `measuredOg`, … |
| `GET /api/brewfather/inventory/<kind>` | `fermentables`, `hops`, `miscs` or `yeasts` |
| `POST /api/brewfather/import` | `{"recipe_id": "..."}` or `{"batch_id": "..."}` |
| `POST /api/brewfather/sync` | import or refresh every recipe and planned batch |
| `GET /api/brewfather/check/<recipe>` | a BurPi recipe's ingredients against the inventory |
| `POST /api/brewfather/deduct/<recipe>` | take a BurPi recipe's ingredients from the inventory |
