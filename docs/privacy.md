# Privacy policy for the BurPi apps

Last updated: 23 December 2026

This policy covers the BurPi apps for Android (`io.github.demo081286.burpi`) and Sailfish OS
(`harbour-burpi`), published by the BurPi project.

**The BurPi project doesn't collect any data about you.** The apps have no account, no ads, no
analytics and no crash reporting, and nothing is sent to the people who make it.

## What the app connects to

The app connects to the BurPi you choose, normally on your own local network. To find it, the app
listens for BurPi's announcement (mDNS, Android only) and asks the addresses in your phone's own subnet whether
they are a BurPi. The connection uses plain HTTP, so use the app on a network you trust.

Links to other sites, such as GitHub, open in your browser, where that site's own privacy policy
applies.

## What is stored on your phone

- The address and name of the BurPi you used last.
- The choices you make in BurPi's screens, such as language and temperature unit.
- Brew logs you download, in the phone's Downloads folder.

If Android backup is turned on, Android may include the app's own settings in your personal backup.
Uninstall the app or clear its storage to delete them. Downloaded brew logs stay until you delete
them.

## What is stored on BurPi

Recipes, brew logs and settings are stored on your own BurPi, not by the app. BurPi can connect to
GitHub to look for updates, and to Brewfather if you set up that integration. Those services have
their own privacy policies.

## Permissions

On Android:

| Permission | Why |
|---|---|
| Network access and network state | Find BurPi and show its screens |
| Notifications | Brew alerts |
| Vibration | Buzz on alerts |
| Foreground service, keep the phone awake | Keep the connection open while BurPi heats, so alerts arrive |

On Sailfish OS:

| Permission | Why |
|---|---|
| Internet, web content | Find BurPi and show its screens |
| Audio | The alert chime |
| Downloads | Save brew logs |
| Documents, media index | Choose a BeerXML recipe to import |

The app doesn't ask for location, contacts, camera, microphone or files. When you import a recipe
or save a brew log, you choose the file yourself or start the download yourself.

## Changes and contact

Changes to this policy are made in this file, and its
[history](https://github.com/demo081286/BurPi/commits/main/docs/privacy.md) shows what changed.
Questions: open an [issue](https://github.com/demo081286/BurPi/issues) on GitHub.
