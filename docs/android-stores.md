# App stores (maintainers)

Where the Android app can be published, and what is left to do for each place. For Obtainium and
the signing key, which come first, see [android.md](android.md).

The store texts, icon, feature graphic and phone screenshots are in
[`fastlane/metadata/android/`](../fastlane/metadata/android), in English and Norwegian. F-Droid
reads them from there by itself. For Google Play, upload them in Play Console.

## Google Play

Each release run with the signing key also builds `BurPi-vX.Y.Z-play.aab`. Download it from
**Actions > Release > (the run) > Artifacts > burpi-google-play**. To build it yourself:

```bash
cd android && ./gradlew bundleRelease -Pburpi.store=play
```

Google Play [restricts links to payments outside Play](https://support.google.com/googleplay/android-developer/answer/10281818),
so that build hides **Support BurPi** and **Get BurPi Pro**. A license key bought elsewhere can still
be activated. The page comes from the BurPi itself, so this needs BurPi 0.4.0-beta.9 or newer.

1. Create a [developer account](https://support.google.com/googleplay/android-developer/answer/6112435)
   and the app in Play Console: free, type App, category Tools.
2. **Before the first upload**, choose under Play App Signing to use your own key and give it
   `burpi-release.jks`. Then phones can move between the Play version and the GitHub version
   without uninstalling. This can't be changed later.
3. Fill in **App content** with the answers below.
4. Upload the `.aab` to a closed test. New personal accounts need
   [at least 12 testers for 14 days in a row](https://support.google.com/googleplay/android-developer/answer/14151465)
   before they can apply for production.

| App content | Answer |
|---|---|
| Privacy policy | `https://github.com/demo081286/BurPi/blob/main/docs/privacy.md` |
| Ads | No |
| App access | Some features are restricted: the app needs a BurPi on the same network. Give the instructions below. |
| Target audience | 18 and over (the app is about brewing beer) |
| Data safety | No data collected, no data shared |
| Foreground service, special use | "While the user's brewing controller heats, the app keeps its connection to it open so hop additions, steps and safety faults reach the phone. If the service is interrupted, the user can miss a safety alert. It starts when the user starts a brew and stops when the controller is idle." Google also asks for a video: start a brew in the simulator, leave the app and show the notification. |

Instructions for the reviewer:

> The app is a remote control for BurPi, an open source brewing controller on the user's own
> network. To try it without the hardware, run the simulator on a computer on the same WiFi as
> the phone (Python 3.11 or newer): `git clone https://github.com/demo081286/BurPi && cd BurPi &&
> python3 -m burpi --sim --speed 30`. Open the app and pick the BurPi it finds, or type the
> computer's address.

A reviewer may not do that, and can then reject the app because they only see the search screen. If
that happens, the fix is a demo mode inside the app.

Google raises the [required Android version](https://developer.android.com/google/play/requirements/target-sdk)
every August. From Android 17 (`targetSdk = 37`) the app must also ask for the
[local network permission](https://developer.android.com/privacy-and-security/local-network-permission),
or it can't reach BurPi.

## F-Droid

The app meets the technical part of the
[inclusion policy](https://f-droid.org/docs/Inclusion_Policy/): MIT license, no libraries, no
trackers, and it builds from source with one Gradle command. What remains:

- F-Droid asks for at least six months of public development. BurPi went public on 11 December
  2026, so apply from June 2027.
- It needs a stable release with the app.
- F-Droid has not settled how it treats apps written with AI help
  ([discussion](https://gitlab.com/fdroid/admin/-/issues/641)). Say in the application that BurPi is.

The recipe is ready in [`android/fdroid/`](../android/fdroid). To apply, fill in the version and the
full commit id, and send it as a merge request to
[fdroiddata](https://gitlab.com/fdroid/fdroiddata) as `metadata/io.github.demo081286.burpi.yml`.
The version code is computed from `__version__` (see `android/app/build.gradle.kts`), so F-Droid can't
find new versions by itself: each stable release needs a new entry under `Builds`. F-Droid's
update check also [doesn't work yet](https://gitlab.com/fdroid/fdroidserver/-/work_items/1374) with
repositories that use SHA-256 commit ids, like this one. Building from them does.

F-Droid signs the app with its own key unless its build is
[identical to ours](https://f-droid.org/docs/Reproducible_Builds/). Until that is set up, changing
between the F-Droid version and the GitHub or Play version means uninstalling first.

## Other places

- **IzzyOnDroid** [doesn't accept apps with AI-generated code](https://izzyondroid.org/docs/general/AppInclusionPolicy/).
- From 2027 Android asks for
  [developer verification](https://support.google.com/android-developer-console/answer/16561738) for
  apps outside Play too, so register the package name and signing key when it opens.
