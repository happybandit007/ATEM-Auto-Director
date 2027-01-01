![Auto Director main screen](main.png)

## Settings

![Auto Director settings screen](settings.png)

# Auto Director

Switches your Blackmagic ATEM switchers automatically, based on who is talking. Uses your connected audio interface for audio to trigger transitions for your cameras. Free for Windows.

## What differentiates Auto-Director?

Intelligent group-shot selection

- When multiple people speak, it can select a configured group camera. It chooses the smallest group shot that includes everyone speaking, rather than automatically defaulting to a wide shot.


Rapid conversation detection

- It recognizes quick back-and-forth exchanges and can switch to a two-person shot even when both people aren't speaking simultaneously.


Microphone bleed rejection

- It compares each microphone against the loudest microphone and applies an adjustable bleed margin. This helps prevent someone else's voice bleeding into a nearby microphone from triggering the wrong camera.


Individual microphone priority

- You can give a microphone priority when multiple people are talking. This helps establish which camera wins when the conversation overlaps.


Configurable directing timing

- Separate controls for minimum shot duration, speech detection, release time, overlap duration, and silence before returning to a designated camera.


Manual operator override

- If someone changes the ATEM program output manually, automation pauses rather than immediately fighting the operator.

Feature	What the implementation does
Per-person microphone mapping	Assigns each person a name, audio channel, threshold, and ATEM input.
Per-person priority	Keeps a priority person's own camera when multiple people speak, except during rapid turn-taking.
Custom group shots	Lets you define which people appear in each group camera.
Smallest suitable group	Selects the smallest configured group that includes everyone currently speaking.
Quick conversation detection	Tracks recent speaker changes and can select a group shot for rapid exchanges.
Crosstalk handling	Uses a configurable level margin below the loudest mic to reject quieter microphone bleed.
Independent silence camera	Allows a separate camera to be selected when nobody is speaking.
Timing controls	Configures attack, release, overlap, minimum shot length, and silence delay.
Manual override	Detects an unexpected program-output change and pauses automation.
Configuration profiles	Saves and loads setups as JSON files.

## Get started

1. Run **Auto Director Setup.exe**.
2. Connect your audio device by USB. If it came with its own Windows driver, install that from the maker's website.
3. Put the computer and the ATEM on the same network.
4. Open **Auto Director** and click the gear:
   - Choose your sound device and ATEM.
   - Add each person, assign their mic channel and their camera.
   - Add any group shots.
5. Click **Done**, then **Paused** to start.

## If something isn't working

- **Only 1 or 2 mics move:** turn on multitrack USB on your audio device, and pick its multichannel or ASIO entry. You may need to consult the manual to see what USB channels line up with your physical channels.
- **ATEM not connected:** check it is on the same network, and allow the app through the firewall.
- **Wrong person triggers:** raise that mic's level setting (for example from -38 to -32).
- **Windows warns you or blocks it:** the app is not code-signed. Only run it if you downloaded it from this page.

## Tested with

Audio Interfaces
- RODECaster Pro

ATEM Models
- ATEM Mini Extreme ISO
- ATEM Mini Pro. 

Rehearse before a real show.

## License

Free and open source under GPLv3 (see LICENSE.txt). Not affiliated with Blackmagic Design or any audio equipment maker.

Find it helpful? https://buymeacoffee.com/happybandit
