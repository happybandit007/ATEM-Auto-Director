# Auto Director

ATEM Auto-Director is free, open-source software for automatically switching Blackmagic ATEM cameras based on who is speaking. Using individual microphone inputs from a multichannel audio interface, it detects active speakers and intelligently selects individual cameras, group shots, and wide shots.

Designed for podcasts, interviews, panel discussions, and live productions, it includes configurable microphone thresholds, speaker priority, rapid conversation detection, crosstalk rejection, and automatic silence switching.

Unlike basic audio-triggered switchers, ATEM Auto-Director uses configurable directing logic to determine which camera should be on air.

Free for Windows. Open source under GPLv3.

**[Download Auto Director 1.0](https://github.com/happybandit007/ATEM-Auto-Director/releases/tag/v1.0)**

![Auto Director main screen](main.png)

![Auto Director settings screen](settings.png)

## Download

**[Download Auto Director 1.0 for Windows](https://github.com/happybandit007/ATEM-Auto-Director/releases/tag/v1.0)**

Download the installer from the Assets section of the release.

## What differentiates Auto-Director?

| Feature | What the implementation does |
| ----------------------------- | ------------------------------------------------------------------------------------------------- |
| Per-person microphone mapping | Assigns each person a name, audio channel, threshold, and ATEM input. |
| Per-person priority | Keeps a priority person's own camera when multiple people speak, except during rapid turn-taking. |
| Custom group shots | Lets you define which people appear in each group camera. |
| Smallest suitable group | Selects the smallest configured group that includes everyone currently speaking. |
| Quick conversation detection | Tracks recent speaker changes and can select a group shot for rapid exchanges. |
| Crosstalk handling | Uses a configurable level margin below the loudest mic to reject quieter microphone bleed. |
| Independent silence camera | Allows a separate camera to be selected when nobody is speaking. |
| Timing controls | Configures attack, release, overlap, minimum shot length, and silence delay. |
| Manual override | Detects an unexpected program-output change and pauses automation. |
| Configuration profiles | Saves and loads settings so a production setup can be reused. |

## Settings Reference

Auto-Director includes hover-over information throughout the settings interface. The following guide explains what each setting controls and how changing it affects automatic camera switching.

### People and Their Cameras

Each person has an individual microphone and camera assignment.

- **Name:** Identifies the person in the interface.
- **Camera Input:** Selects the ATEM input assigned to that person's camera.
- **USB Channel:** Selects the audio interface channel connected to that person's microphone.
- **Microphone Threshold (dB):** Sets the minimum audio level required for a microphone to count as active. Raise the threshold if background noise or microphone bleed causes unwanted camera cuts. Lower it if normal speech is not detected reliably.
- **Priority:** When multiple people speak, a person with priority enabled can retain their own camera instead of automatically switching to a group shot. Rapid turn-taking can override this priority behavior.

### Group Shots

A group shot is a camera angle that shows more than one person.

- **Group Name:** Identifies the group shot in the interface.
- **Camera Input:** Selects the ATEM input assigned to the group camera.
- **Group Members:** Selects which people are visible in that camera angle.
- **Also on Quick Turns:** Enables the group shot when its members exchange lines rapidly, even if they are not speaking at exactly the same time.

When multiple people are speaking, Auto-Director selects the smallest configured group shot that includes everyone detected as speaking. If no suitable group shot exists, it uses the wide camera.

### Wide and Silence Cameras

- **Wide Camera:** The general fallback camera. It is also used when crosstalk is detected or no configured group shot can accommodate the active speakers.
- **Silence Camera:** A separately configurable camera used when nobody is speaking for longer than the Quiet Wait setting. This does not have to be the same camera as the wide shot.

### Timing and Audio Detection

These settings control how quickly Auto-Director recognizes speech, handles overlapping conversations, and decides when to switch cameras.

| Setting | What it does |
| ----------------------------- | ------------------------------------------------------------------------------------------------- |
| Shortest Shot | Minimum amount of time a camera stays on screen before another automatic cut is allowed. Increase this value to reduce frequent switching. |
| Talk to Count | How long someone must speak before their microphone is considered active. Increase this value to prevent coughs, clicks, and brief noises from triggering camera cuts. |
| Pause to Stop | How long a microphone must remain below its speaking threshold before the person is considered finished speaking. |
| Overlap | How long multiple people must speak simultaneously before Auto-Director considers a group shot or crosstalk behavior. |
| Quiet Wait | How long nobody must speak before the Silence Camera is selected. |
| Bleed Margin | The allowable difference, in dB, between a microphone and the loudest microphone. Microphones significantly quieter than the loudest active microphone are treated as possible crosstalk rather than independent speakers. |

### Manual Control and Automation

- **AUTO / PAUSED:** Starts or pauses automatic camera switching. The spacebar can also toggle automation.
- **Manual ATEM Override:** If the program output is changed manually while automation is running, Auto-Director pauses so it does not immediately fight the operator.
- **Camera Selection:** The operator can manually select a camera from the interface.
- **Reset to Defaults:** Restores the timing and bleed settings to their default values.

### Configuration and Saving

Auto-Director automatically saves changes to its local settings file.

- **Save setup as:** Exports the current microphone assignments, camera inputs, group shots, and directing settings to a JSON setup file.
- **Open setup:** Loads a previously saved JSON setup file.

This allows different production configurations to be saved and reused without rebuilding the setup each time.

## Get started

1. Run **Auto Director Setup.exe**.
2. Connect your audio device by USB. If it came with its own Windows driver, install that from the maker's website.
3. Put the computer and the ATEM on the same network.
4. Open **Auto Director** and click the gear:
   - Choose your sound device and ATEM.
   - Add each person, assign their mic channel and their camera.
   - Add any group shots.
5. Click **Done**, then click the **PAUSED** button to enable automatic camera switching. The button changes to **AUTO** when automation is running.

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

## Automatic Camera Switching for Blackmagic ATEM

ATEM Auto-Director provides video-follows-audio (VFA) functionality for Blackmagic ATEM switchers.

Instead of manually switching cameras during a podcast, interview, or panel discussion, the software monitors individual microphone channels and automatically selects the corresponding camera through the ATEM network connection.

Features include:

- Automatic camera switching based on active microphones.
- Individual microphone-to-camera assignments.
- Automatic group camera selection.
- Multi-speaker and overlapping conversation detection.
- Microphone bleed and crosstalk rejection.
- Configurable speaker priority and switching delays.
- Automatic wide or silence camera selection.

ATEM Auto-Director is designed for productions using a Blackmagic ATEM switcher and a multichannel USB audio interface.

google-site-verification: google66790fc0cd6d6dc1.html
