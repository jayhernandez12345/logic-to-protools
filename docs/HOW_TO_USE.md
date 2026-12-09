# How to use Logic to Pro Tools

This app turns a song you made in **Logic Pro** into a session that opens in **Pro Tools**.
Your tracks, recordings, volume, pan and tempo come across. You don't need to know anything technical.

---

## The first time only: put the app on your Mac

1. Download **Logic to Pro Tools.zip**.
2. Double-click the zip file. The app appears next to it:
   **Logic to Pro Tools**.
3. Drag the app into your **Applications** folder.
4. Double-click the app to open it.

**If your Mac says the app "can't be opened" or "Apple could not verify it":**
this is normal for free apps that aren't from the App Store.

1. Click **Done** (or **OK**) to close the message.
2. Open **System Settings** (the grey gear in your Dock, or Apple menu  › System Settings).
3. Click **Privacy & Security** on the left.
4. Scroll down. You'll see a line about "Logic to Pro Tools". Click **Open Anyway**.
5. Type your Mac password if it asks, then click **Open**.

You only do this once.

**If the app says "One more thing is needed":**
click **Install the Helper** and follow Apple's window (click **Install**, then **Agree**).
It takes a few minutes. When it's finished, click **Check Again** in the app.
You only do this once too.

---

## Every time: convert a song

1. Open **Logic to Pro Tools**.
2. Find your song in Finder. It's the file that ends in **.logicx**.
   (Usually in your **Music › Logic** folder.)
3. **Drag the song onto the big box** in the app.
   *Or* click **Choose a Logic Song…** and pick it.
4. Wait. A bar shows the progress. It usually takes under a minute.
5. When you see the **green tick ✓**, it's done.

The app makes a new folder next to your song, called **"Your Song (Pro Tools)"**.
Click **Show My Pro Tools Files** to see it.

> Your Logic song is never changed. The app only reads it.
> You don't need Logic open.

---

## Then: open it in Pro Tools

1. Open Pro Tools and make a **new session**.
   Use the **sample rate** and **frame rate** the app showed you (for example 48 kHz and 25 fps).
2. Click **File › Import › Session Data…**
   Pick the file that ends in **.aaf** in the "(Pro Tools)" folder.
3. A window with options appears. If you see choices for **volume** and **pan automation**, tick them. Click **OK**.
   Your tracks appear.
4. Click **File › Import › MIDI…**
   Pick the file called **"… tempo map.mid"** and tick **Import tempo map from MIDI file**.
5. Press **Play**.

The app also shows these steps. Click **How to Open It in Pro Tools** on the green-tick screen.

---

## Good to know

**What comes across:** every audio track and recording, where each part starts and stops,
each track's volume and pan, volume and pan changes (automation), tempo and tempo changes,
and the song's start time.

**What you redo in Pro Tools:** plug-ins and effects, sends and buses, fades, markers and colours.

**MIDI and instrument tracks** (software instruments, drummer) don't come across.
In Logic, bounce them to audio first (select the track, then **File › Bounce › Regions in Place**), save, then convert again.

**Stereo tracks** arrive as two tracks named "L" and "R", panned left and right. That's normal.

**Keep the "Audio Files" folder** next to the .aaf file. Pro Tools needs it.

---

## If something goes wrong

| What you see | What to do |
|---|---|
| "isn't a Logic Pro song" | You picked the wrong file. Pick the one ending in **.logicx**. |
| "This Logic song couldn't be read" | Open the song in Logic, save it once (⌘S), close Logic, and try again. |
| "Some audio couldn't be found" | The recordings were moved or deleted. In Logic, use **File › Project Management › Consolidate**, save, and try again. |
| "wasn't allowed to save there" | On the first screen, click **Change…** and choose your **Desktop**. |
| Pro Tools says files are missing | Make sure the **Audio Files** folder is still next to the .aaf file. |
| Something else | Click **Technical details** at the bottom, then **Copy Details**, and send that to whoever is helping you. |
