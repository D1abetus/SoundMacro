SOUNDMACRO

SoundMacro listens to your computer's sound. When it hears a sound you
have recorded, it runs a macro: clicks, keys, waits, mouse moves.


HOW TO USE

1. Extract the whole folder from the zip and open SoundMacro.exe. Nothing
   needs to be installed. Keep the exe in its folder. To start it from the
   desktop, right-click it and make a shortcut. The exe is not signed, so
   Windows may warn about an unknown publisher.
2. Choose the audio source:
   - Whole device: everything playing on an output, or a microphone.
   - One window only: just one program, for example the game. This works
     best, because music and Discord then can't trigger a macro.
   Play recordings on sets where you hear a clip when you press Play.
3. Press Record and play the sound once when the countdown ends.
   Press Play to check the result. You can also add a ready-made file
   (wav, mp3, ogg, flac).
4. Build the macro on the right. The step "Bring window to front" makes a
   window active, so that the next keys and clicks go to it. Try it runs it after three seconds.
5. Start listening with the button or F8. F8 also stops listening and
   cancels a macro that is running.

Each sound has its own threshold, cooldown and macro. Click the Active
column to turn one sound off.

To give several sounds the same macro, select the sound that has it, tick
the boxes of the others and press Apply. Click the box in the header to
tick them all.


PROFILES

The Profile menu at the top keeps games and apps apart. Each profile has
its own sounds, macros and audio source. Choose a profile from the menu to
switch to it, or make a new one, duplicate, rename or delete there. Stop
listening before you switch. The playback output, test mode and other
options are shared by all profiles.


TUNING

The macro triggers on the wrong sound   Raise the threshold.
The sound is not recognised             Lower the threshold or record again.
The macro starts too late               Shorten the match length, e.g. 0.3 s.
One sound triggers twice                Lengthen the cooldown.

In test mode the app only logs hits, so you can get the threshold right
before the macro does anything. Select a sound to see its track in the
monitor:
- Before listening: the recording, when it would trigger, and how close the
  most similar other sound comes. Keep the threshold above that sound.
- While listening: how well what is heard matches the selected sound.
Drag the orange line to change the threshold.


UPDATES

SoundMacro looks for a new version on GitHub when it starts and once an
hour, and downloads it. It is installed when you are not listening and have
not used the window for 30 seconds, or at the next start. The Update button
installs it at once. Sounds, macros and settings stay. If a new version does
not start, the version before it is put back. Nothing about your sounds,
macros or settings is sent.


GOOD TO KNOW

- One macro runs at a time. Hits during a macro are skipped.
- If the game ignores the keys and runs as administrator, run SoundMacro
  as administrator too.
- Listening to one window needs Windows 10 version 2004 or newer.
- Some online games forbid macros. Check the rules of your game.
- Sounds and settings are in the data folder. No audio is sent anywhere.

The detection and the one-window capture are based on SoundClicker
(remon2208, MIT licence, LICENSE-SoundClicker.txt).
