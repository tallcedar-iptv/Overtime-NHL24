# Changelog

## 0.2.2

Mostly tested by script and on copies; the emulator was played for one 24-minute session.

- **Scan photos** on Roster reads the player photos in the game, those of a mod too, and gives them to players who have none. The Suite tab is not
  needed for it. It is one edit: Undo takes it back, Save keeps it. A running Franchise keeps its own players; a new one started from the roster has
  the photos.
- **A mod's new pictures show in Overtime.** Player faces, and jerseys and other textures in the Suite, still showed the original picture when a mod
  such as Center Ice changed only the copy the game draws. Now Overtime reads that same copy.
- **Loading photo...** shows on the player card while the first photo is read.
- **Mod packages install again with Rosters and Other unticked.** Overtime refused to put the original files back for some packages, such as
  Center Ice, so the whole install stopped.
- **After a failed install, your scorebug and Utah colours come back by themselves.** If one cannot be made again, the message says so.
- **Settings:** on a 4K screen with a graphics card of 8 GB or less, a 1080p window is now the recommended size, because a full 4K picture
  slows busy scenes. 1440p render resolution is offered from 10 GB.
- **Emulator 1.1.9:** large textures are copied with several threads, a third faster in the test game. The freeze at camera cuts and the puck drop
  should be a little shorter; it is not gone.
  The log now says which textures load in a freeze and which thread runs wild.

## 0.2.1

Tested by script and on copies. Not yet tested in the game.

- **Patch is one button.** Four cards, Roster, Ratings, Ages and Prospects, run in the right order and save once, with a backup first. Every card shows
  what it changed. If one fails, nothing is saved.
- **Player faces** on Roster, from your own game files. No face: the back of the jersey. The boxes open when you press **Edit**.
- **Mods from a link.** Download a package with pause and resume; a known one is checked piece by piece. The newer, smaller package format works too.
- **Keep your own scorebug and tuning** when a mod brings its own. **Revert** can put your earlier tuning back.
- **Simpler pages.** Scorebug, Jerseys, Teams, Center Ice, Textures, Tuner, Strategy and Mods show one thing at a time, with one main button. The Suite has
  three headings: Create, Gameplay, Manage.
- **Controller:** Share checks for updates and L3+R3 starts the game from any page. Every button and window can be reached.
- **Two new app colours,** Slate and Plum.
- **Scorebug:** the newest one is always written, so FACEOFFS should fit again. The preview is larger.
- **Emulator 1.1.8:** a third choice for cutscenes and menus, **Automatic**: menus at 60, heavy cutscenes at 30. Off until you pick it.
- **TallCedar Terminal:** drop, paste or link a picture and the AI sees it. It shows tokens and cost. Open it from Tools, Textures or Jerseys.
- **Every emulator build is inside `emulator\`.** The included one is `emulator\Tallcedar-native` (was `emulator\dist`);
  downloads go to `emulator\Hilals-v...` and `emulator\Hajdeo-v...`. Folders you already have keep working where they are.
  Unpacked over 0.2.0, the app keeps using `emulator\dist` until your saves and settings are copied over; nothing is moved
  or deleted.

## 0.2.0

### The new look
- **One calm look, three colours.** Every page has the same header with **Play NHL 24**, its own dropdowns and one **Tools** menu. Choose **App
  colour** Purple, Blue or Teal in Settings.
- **Home** opens first: a large Play button, the build and roster in use, and a short list of things worth doing now. First start shows at most three steps.
- **Settings** (the old Setup tab) is five short groups: Game, Picture, Performance, Controllers, App. Rows say **Recommended** where there is a best value for this PC.
- **Window size and frame rate limit are lists to pick from.** A value you set by hand stays in the list.
- **Frame generation can no longer be switched on.** Where it is on, its row stays in Settings until you switch it off.
- **A weaker PC no longer means a blurrier game:** 720p is gone, and the button switches PS4 Pro mode off, takes the frame rate limit back to 60 and runs
  cutscenes and menus at the game's own 30 FPS, which the new **Cutscenes and menus** row does too. Not yet seen in the game.
- **Shorter sentences.** Warnings about a save, a game file or a build stay on the page.
- **A setting's notes are behind its "?"** in Settings: point at it, or press Options on a controller while you are on the setting. A "!" marks one with a problem.

### Play with a controller
- **The whole app works with an Xbox or PlayStation controller.** A clear ring shows where you are; the bottom line shows the buttons. Overtime stops reading the
  controller while NHL 24 runs. Typing and Windows' file windows still need a keyboard, a mouse or touch.

### Roster, Lines, Strategy and Patch
- **One team workspace.** Pick a team once and move between Roster, Lines, Strategy and Franchise for it.
- **Unsaved changes in one place,** with **Save** and **Undo**. Leaving a page keeps what you typed.
- **One Update button** for today's NHL rosters and prospects, with one list of every change before **Apply**.

### Mods and Suite
- **Prime scorebug:** the power play words should no longer sit too high when a penalty is called, and the "prime" smile no longer runs into
  the opening badge. The power play now appears without the circle turning. Write the scorebug to the game again to get it. Not yet seen in the game.
- **Mods:** see what a package changes as a ticked list, then **Install**.
- **Mods on a folder a mod was in before:** new files the mod left there no longer stop **Install**, and **Revert to stock** takes them out. Files still changed are
  explained in two sentences with what to do, the list opens with **Show files**, and the buttons no longer lie on the text.
- **Mods: less waiting.** Checking and installing read several game files at once and do not read the same file again for nothing. Every check and backup stays.
- **Suite:** one block for each picture: the one in the game, **Replace**, before and after, **Apply**.
- **Tuner:** opens on Presets and plain names. The search also finds words such as "first stride".

### Less waiting
- **Roster update is faster:** working out and making the changes takes about half the time, and the download spends far less time on each page.
- **Kit swaps and a second scorebug write no longer read the whole game again** after each step.

### Design your own kit
- **Jersey Studio** (Suite, Jerseys, **Design your own...**): stripes, parts of the cloth, side panels, crest and patches, name and numbers, and pants, socks and helmet with it.
  The player in the middle changes with every click. Home, away and third can come from one design.
- **It works with** jerseys that have a sheet without logos: 165 of the 279 Adidas jerseys of NHL teams, and some older ones.
- **Design it yourself:** a folder opens with a picture at the right size and a faint guide, to paint on with any program.
- **Drafts,** in Tools: new pictures beside the ones in the game, and the whole kit on the player in 3D. The game changes only when you say so.
- **Put it in the game...:** swap a kit onto an outfit a team already has, or add it as a new jersey so that no team loses one. **Gloves and helmet** and **Place of name and
  numbers** go in with it. **Restore** in **Your changes** takes all of it off again.
- **Names are capitals only.** The game has no small letters for jerseys, so "McDavid" is written "MCDAVID".

### An AI helper (only if you connect one)
- **It drafts, you apply.** A helper can look at your builds, logs without your name, gameplay settings and the game's pictures, and leave drafts of gameplay changes or whole
  kits, also from photos of a real jersey. It cannot change a save, a roster, a setting or a game file.
- **TallCedar terminal** (Tools, Assistant, **Download**): Overtime's own helper in its own window. It needs pi, a free program, and an AI account of yours, which may cost money.
- **Ask why, Help me tune, Design with AI:** buttons that open the terminal with the question filled in. They show only after you have set it up.
- What you ask goes to the maker of the AI you chose. Overtime itself sends nothing.

This ZIP holds emulator 1.1.7 from 0.1.43. The update button in the app does not replace the emulator, so use the whole ZIP if you come from 0.1.42 or older.
Nothing new in this version has been checked in the game yet.

## 0.1.43

### Setup
- **Render resolution.** The Boost performance card has a new row for the Tallcedar-native build: 720p, 1080p, and 1440p
  or 4K when the card has the memory for it. **Automatic** picks 720p for a card with 4 GB or less and 1080p for the
  rest. The emulator changes the size in memory; no game file is touched. Experimental: not seen in the game yet.
- **Settings for a weaker PC.** One button sets 720p and switches PS4 Pro mode and frame generation off. It shows what
  will change first, and **Put my settings back** undoes it.
- **A word about overlays.** When MSI Afterburner or RivaTuner, OBS, Overwolf, Fraps or Bandicam runs, Play says once
  for each program that it can make the game stutter or close. Play still starts the game.
- **Frame generation says what it needs:** 12 GB or more of graphics memory. On an RTX 5050 laptop with 8 GB it pushed the card to 99%.

### Emulator
- **Meant for cards with little memory.** When graphics memory is full, the new emulator (1.1.7) puts game data in the
  PC's own memory, which is slower, instead of closing the game.
- **Says why it stops.** When the graphics card does nothing for 30 seconds, the game closes with the reason in its log
  instead of hanging, and after a fatal error it no longer stays open. The game is told when a sound cannot come.
- Ideas and parts of the code come from NHL24PC V3.2 by LEVASTAK.

This ZIP holds the new emulator 1.1.7. The update button in the app does not replace the emulator, so use the whole ZIP.
The new things in this version have not been checked in the game yet.

## 0.1.42

### Setup
- **Experimental frame generation.** On the new 1.1.6 emulator, an RTX 40 or 50 card and with NVIDIA's six frame
  generation files beside `nhl24.exe`, Setup's Boost performance card shows an **Experimental frame generation** switch.
  Nobody has seen a generated frame in NHL 24 yet, and NVIDIA's six files do not come with Overtime. If the files are
  missing, one line names what is missing. Turning it on tells you V-Sync goes off and puts V-Sync back as it was when you
  turn it off; Game settings refuses V-Sync while it is on and remembers a Present mode picked there.

### Emulator
- **Fewer crashes.** The new emulator (1.1.6) leaves patches it cannot read one way alone, meant to stop a crash at
  the start of some matches; not checked in the game yet. A missing patch signature no longer crashes, and a signature
  found twice changes nothing.
- **Experimental generated frames.** With NVIDIA's six frame generation files beside `nhl24.exe`, a supported RTX 40 or
  50 card and hardware GPU scheduling, the 1.1.6 emulator adds frames between the game's own. Nobody has seen a generated
  frame in NHL 24 yet, and NVIDIA's six files do not come with Overtime. It does not speed up the game or lower memory use;
  with the switch off, the files missing or a card it cannot use, it logs one `OVERTIME_FG:` line and runs as before.

This ZIP holds the new emulator 1.1.6. The update button in the app does not replace the emulator, so use the whole ZIP.
Not checked in the game yet: anything in 0.1.41, the crash fix, Experimental frame generation and its generated frames, the frame-rate gain
and V-Sync with frame generation on.

## 0.1.41

### Franchise page
- **Look at any Franchise.** In the Roster tab, switch to **Franchise** and Overtime opens your newest Franchise save
  from a copy, never changing it. Pick a club to see its players, **Prospects** (drafted by the club, not on its
  roster) and **Rights**, or search the whole league by name; **Export CSV...** writes every player to a CSV file.
  While NHL 24 is running, a note says the view may be old. Values the game only hints at carry a quiet **?** saying
  why they are likely.

### Change a copy
- **Change a player in a new Franchise copy.** In Roster, switch to **Franchise**, select a player and press
  **Change...** to change his contract years, contract amount (in $5,000 steps) or the club that holds his rights.
  Changes wait in a list with **Undo** until you press **Save as a copy...**, which writes them into a new
  Franchise save in a free place and says "This is new. Your own Franchise stays as it is." Your own Franchise
  is never changed. Whether NHL 24 lists or opens the new save is not proven yet.
- **Backups stay backups.** Your own saves come first in the list, then the game's automatic backups. A copy never goes
  into the places NHL 24 uses for its backups, and is refused if you played the Franchise after opening it.

### Mods, Suite and Tuner
- **Utah only when you ask.** Utah's textures and colours are written only when you press **Apply Utah update to all builds**.
- **The Mods tab starts empty.** It no longer fills in a package from another Overtime folder or one that is gone.
- **Prime power play.** The label and time are drawn again when the power play shows without a turn, such as after a goal.
  This is not proven in the game yet.
- **More Tuner settings.** The Tuner reads about 670 more settings of the game, including **Computer's effort when guarding
  you**, which is now part of The Ice House's preset. Settings you changed before stay where they are.

## 0.1.40

### Setup
- **Overtime hides while you play.** Press Play and Overtime steps aside once NHL 24's window is there, then comes back when
  the game closes or crashes, with its usual message. A switch in Setup's Boost performance card, on by default, turns it off.
- **Franchise copies.** Before Play, changed Franchise saves are copied first and the newest 10 of each are kept.
  Setup's **Franchise copies** card lists the date and size of each copy, with **Put back**, which copies the Franchise that
  is there now first so it can itself be taken back. Only `BeAGM` Franchise saves are copied; rosters keep their own backups.

### Patch
- **Update files on Patch.** After a Check, **Save this update as a file** writes an `.otroster` file; later, on another
  roster or PC and also without internet, **Use an update file** shows the same changes and Apply works as always.
  **Check for today's update** goes back to live data.

### Suite
- **Three Suite safety fixes.** A scorebug an older Overtime wrote can be written again (**Write it again** when that is
  really what is in the game). Rolling back the US 1.60 update refuses while one of your Suite edits in it would be lost,
  and stops with a sentence if its edit list cannot be read. Saving team colours waits until unsaved Database edits of
  the game database are saved first.

### Suite and Mods
- **Undo and Mods leftovers.** Restore stock no longer asks a wrong "files changed" question or shows only "Something went wrong"
  after an undo could not be saved. Installs with every type ticked put back pictures the package writes over, such as
  goal-song menu pictures, and keep the package's roster database art. If portraits are in the package, an off-by-default
  **Even out player portraits** option shrinks only portraits whose first visible row is 1 to 9 while leaving cut-off
  portraits and those starting at row 10 or later alone; Revert still puts every file back.

### Prospects, roster and pictures
- **Prospect and roster bugs fixed.** Twins and players whose birthday differs between the game and an AHL list are no longer
  taken for one man or added twice; the prospects check has a **Cancel** button and says plainly when NHL.com sends bad data;
  existing stock prospects are never lowered by the update; and the card no longer says every prospect is in the roster when
  some were skipped.
- **Utah colours in a custom roster.** The Roster tab has a **Utah colours** button that writes Utah's colours into the open
  roster as one undoable edit. Press Save to keep it; it is never applied by itself.
- **Picture shape warning.** On Suite > Textures, a replacement picture of another shape says it will be stretched to fit
  before it is added.

Not checked in the game yet: hiding Overtime while playing; Franchise copies with a real Franchise save; update files with
live sites or on a second PC; the Suite safety fixes on a real game install; evened-out portraits from a real package; and
Utah colours in a custom roster.

## 0.1.39

### Teams (Suite)
- **A new Teams page** in Teams & DB. Pick a team and see its logos, center ice, crests, cards and menu pictures together, each
  with Replace, Export and Restore. The page says when other teams use the same logo or center line.
- **Team colours** for menus, TV graphics, overlays and the rink, saved together as one change.
- The database editor is still there, behind the **Database** switch at the top of the page.

### Your changes (Suite, Mods & restore)
- **Every Suite edit in one list,** with its date and its own **Restore**. Taking one out leaves the others in, also with a mod
  package installed. When a newer edit covers the same thing, the list says which one to restore first.
- "Undo last apply" is now called **Undo last change**.

### Fixed
- **Undo is safe when a game file is in use.** An undo that could not write every file left the game half changed, and Undo then
  refused for good. Now it puts everything back as it was, or says which button finishes it.
- The Scorebug page no longer shows a scorebug as "in the game" after it was undone.
- A database opened in Teams & DB before an Undo or another change can no longer be saved over the newer state.
- Text fields on several Suite pages were squashed in a small window.

Not checked in the game yet: the Teams page, team colours and restoring a single change.

## 0.1.37

### Jerseys (Suite)
- **A new Jerseys page.** Pick a team, see its jerseys, and work with one of them on the same page: no more trip to Textures.
- **3D view.** The jersey, pants and socks on the game's own models, with a name and number. Drag to turn it, use the wheel to
  zoom. Gloves, helmet and captain's letters are not in it, and arched names are drawn straight.
- **Unused jerseys.** Jerseys that are in the game's files but on no team's list have their own page.
- **Add to a team.** Any jersey of a known team can go on any team in the open roster, as a third or extra jersey, as one
  step that Undo takes back. Only the roster
  changes. Not checked in the game yet.
- **Replace, Export and Restore for each picture** of a jersey, with the same backups as the Textures page.

### Tuner
- **Presets.** Five small groups of settings, each with its own switch: hits without the lunge, freer skating on defense, fairer
  penalties, glass and interceptions, and looser puck with fresher goalies. They can be combined, and nothing reaches the game
  before Apply. The values are Sonku's (Hockey Modding Suite) and The Ice House's.

## 0.1.36

### Tuner
- **Plain names for the settings that are understood,** such as "Stick reach for a loose puck", with what is known of each. They
  come first, in their own group, **Best known**. The other settings keep the game's own names.
- **Search in your own words.** "stick reach", "tired goalies" or "slapper" finds the right settings, and so does the name in
  the game's code. The search also reads the game's own categories.

### Performance overlay
- **1% lows in the compact F9 view,** and in the summary of a session, together with the longest freezes and when they
  happened.

### Suite
- **Prime scorebug: the power play is drawn again once the circle has turned.** The label and time could sit too high until the
  penalty clock moved. The style has to be applied again. Not checked in the game yet.

### App
- **Overtime ends fully when it is closed.** A hidden copy could stay behind and keep the update button from replacing the app.
  The button now also checks for another running copy before it downloads.

### Tallcedar-native emulator 1.1.5
- **Less work for each frame, and a fix for vertical stripes after cutscenes:** two of HajDEO's changes (from PR #57 of their
  repository). Not measured in the game yet.
- **Slow memory steps are written to the diagnostic log,** to find the cause of the freeze at some faceoffs. That freeze is
  not fixed.
- The update button in the app does not replace the emulator. Copy `emulator\dist\nhl24.exe` from the ZIP, or use the whole ZIP.

## 0.1.35

### Suite
- **A scorebug style stays hidden until the game has sent the teams.** It showed AWAY and HOME in plain blue and red until the
  opening faceoff. The style that is already in the game keeps the old behaviour until it is applied again. Not checked in the
  game yet.
- **The jerseys button moved from Patch to Suite, Jerseys,** and only shows when the open roster's jersey list does not match
  the installed game's.

### Mods
- **The note that offers to put your edits back shows on the Mods tab only,** not on every tab.

### Tallcedar-native emulator 1.1.4
- **The chosen light colour comes back after a controller is switched off and on.** It is sent again every 6 seconds.
- **A texture the game is still writing while it is copied is read again.** The write was forgotten, which is the likely cause of
  jerseys that look blocky for a moment in the jersey menus. Neither fix is checked in the game yet.
- The update button in the app does not replace the emulator. Copy `emulator\dist\nhl24.exe` from the ZIP, or use the whole ZIP.

### Confirmed in the game since 0.1.34
- Jerseys from a mod package in Play Now and in a new Franchise (with a roster saved after the install), Tuner changes and Reset
  all, Florida's center ice logo, Put back, and the controller light.

## 0.1.34

### Jerseys from a mod package
- **Patch has "Use the game's jerseys".** Every roster keeps its own copy of the game's jersey list, so a roster saved before a
  mod package did not offer its jerseys. The button copies the installed game's list into the open roster, as one step for
  Undo. Players, ratings and lines stay as they are. After a Revert it takes the package's jerseys out again. A roster with the
  Utah colours keeps them.
- **New Suite page: Jerseys.** Pick a team and see its jerseys as pictures: which the open roster has, and which only the
  installed game has. Tick the ones you want and add them, for one team or for all. **Edit its pictures** opens Textures with
  just that jersey's files. Start a new Franchise afterwards: one you already started keeps its old list. Not checked in the
  game yet.

### Suite
- **New page: Tuner.** Search about 21,000 of the game's own gameplay settings (skating, shooting, passing, goalies, computer
  players, physics and more), change them within the game's own ranges and press Apply. The next start of the game uses them.
  Your game files are never changed, and Reset all takes everything back. A tuning can be saved as a small file and shared.
  It needs emulator 1.1.3. No change has been seen in play yet.
- **Center ice logos show for every team.** The 1.60 update has its own copy of eleven teams' logos: Winnipeg, Boston, Buffalo,
  Calgary, Dallas, Florida, Los Angeles, Montreal, Philadelphia, San Jose and Vegas. Overtime wrote the older copy, which the
  game does not use. Any other picture that the update also has is now read and written there too.

### Mods
- **Put my edits back.** When an install or a Revert takes your own edits off (center ice logos, scorebug, replaced pictures,
  Utah colours), a note says which, and one button puts the ones you tick back on the new files. It stays until you answer.

### Roster
- **Who holds a prospect's rights** shows on the card and in the list, for example "Rights: Detroit". A drafted player who is
  not signed sits on his junior or European club, so it looked as if the update had put him in the wrong place.
- **The search box no longer drops or brings back letters** while you type.

### Setup
- **The light on the controller can follow its battery,** in the same three colours as the battery line: Setup, Controllers,
  Lightbar. It needs emulator 1.1.3. Low now means 20 percent or less.

### Tallcedar-native emulator 1.1.3
- Reads the Tuner's file (`user\patches\nhl24.overtime.xml`) and can set the controller light by its battery. Without that file
  and that setting it does what 1.1.2 did.
- The update button in the app does not replace the emulator. Copy `emulator\dist\nhl24.exe` from the ZIP, or use the whole ZIP.
- To take a tuning off without the app, delete `user\patches\nhl24.overtime.xml` in the emulator's folder.

## 0.1.33

### Tallcedar-native emulator 1.1.2
- **The game no longer reads past the end of a texture that is only partly loaded.** With a mod package installed it closed
  while a game loaded, or while you looked through jerseys. The check for replaced textures did it. Not checked in the game yet.
- Two more fixes: data written back to memory that lies in several pieces now goes to the right place, and with the memory
  fix off, a buffer is given back only when the graphics card is done with it.
- The update button in the app does not replace the emulator. Copy `emulator\dist\nhl24.exe` from the ZIP, or use the whole ZIP.

### Center Ice
- **Every team's logo gets the right size.** The page looked for a blue circle. Vegas, Boston, Los Angeles and Florida have
  another colour there, so it measured the face-off spot or the arena's lettering. "Wrong size" no longer shows for them.

### Setup
- **Controller battery.** Setup shows how full each connected controller is, and whether it is charging, full or on battery:
  DualShock 4, DualSense and Xbox. On Bluetooth a PlayStation controller sends its level only once a program asks, as NHL 24
  does: press **Read level** to ask before that. Xbox controllers report four steps only. Press **Colours** to pick the line's colours.
- **The app starts again** when it reopens your last roster while the Utah colours are not on yet, for example after a Revert.
- **Utah textures never replace a texture of your own for good.** Your file is kept, and Restore leaves a file you put in later.

### Mods and Suite
- After an install or a Revert that changes jersey lists, a note says that custom rosters saved earlier keep the old lists.
- A game file that another program has open for a moment no longer stops an install.
- When an install stops, the files it had not written yet are left alone.
- An install and a Revert look again for a running game before they write, and wait for the PS4 emulator too.
- Revert also clears half-written copies that a power cut left behind, and a finished backup is never left half deleted.
- The US 1.60 update can only be rolled back after the mod package is reverted: its files would be deleted.
- The Utah colours go on after an install by type that leaves the teams' own art alone.

### Franchise ages
- Juniors the prospects update made younger for the draft are measured by their real birth date, so taking the ages back no
  longer moves them to a later draft.

## 0.1.32

### Mods
- **Scan a mod package and choose what to install.** Works for any `.cimspkg`: Overtime compares it with your original game
  files and lists what it holds by type, for example jerseys, portraits, goalie masks or ice. Only what you tick is
  installed. Rosters and ratings start unticked. The scan takes a minute or two, once per package.
- **"Some files differ from the stock game files" is fixed.** Overtime's own Utah colours and Suite edits, such as centre
  ice logos, change files a package needs. They no longer block a check, a scan or an install: Overtime looks under them,
  and takes them off by itself just before the package goes in. The question before the install names them.
- **Revert works after Suite edits on top of a package.** They are taken off first; before, Revert refused.
- When something else changed the game files, the message now says what to do.
- **The Mods and Suite pages are neutral.** Before you choose a package they say little, and they name no particular mod.
- The Utah team colours stay on when the installed types do not bring team colours of their own, and come back after a
  Revert. On a hilals or HajDEO build the page tells you to press Apply Utah update again.
- **A package that cannot be split safely says so,** for example one that deletes game files. It can then only be
  installed whole.
- **An unfinished Suite change in one game folder no longer touches another folder** when you press Undo last.
- When Revert cannot put a file back, it says why, for example that another program has it open.
- **Install leaves your Suite edits alone when they are not in the way.** Only edits the question names come off, and the
  message afterwards names them too. They stay on when the install is refused, for example because the game is running.
- **Undo last and Restore stock on the Suite tab never put older files over an installed package.** They ask you to revert
  the package first. Undo last also cleans up fully after an edit that stopped half way through writing.
- A damaged or hostile package can no longer make the scan fill the memory or the disk.

### Prospects
Read from a real 0.1.31 Franchise. The changes below have not been checked in the game yet.
- **Drafted players the game already had now belong to their NHL club,** such as Caleb Desnoyers, Cayden Lindstrom and Brady
  Martin. Apply Franchise ages first: on real dates they are left alone, and a note says so.
- **Missing first- and second-round picks are added,** such as Radim Mrtka.
- **Recent high picks on AHL clubs are no longer rated far too low,** so Franchise is less likely to release them. This
  step only raises ratings. It goes above the Ratings Model, because AHL numbers say little about NHL level.
- **Recent picks show their real draft** year, club, round and pick, instead of "undrafted".
- **Nobody is added twice** because his name is spelt two ways, and a prospect never gets the club of a veteran with a
  similar name.
- **Arizona's draft picks are Utah's.** Some were left out.
- A prospect made younger for the draft stays in his draft class when Franchise ages are applied or taken back.
- Players put back in the draft are listed with their draft class instead of "round 0, pick 0", and the card counts them.
- The first check reads about 100 more pages from NHL.com, then keeps them for a week.

## 0.1.31

### Prospects
- **Keep drafted players with their NHL club is now on by default.** It works in the game: a new Franchise kept 78 of the
  79 drafted prospects found on their NHL clubs. If you had it unticked, it stays unticked.
- **Traded prospects are with the right club.** Check reads from NHL.com who holds each player today, so Michael Hage is
  Detroit's and Will Zellers is Boston's. Nothing is kept up by hand. Without a connection you get the club that drafted
  them, and the card says so.
- **More drafted players.** Those our list did not have are added from NHL.com and rated on their pick and age.
- **Each club keeps its best 8 unsigned prospects.** The others go into the 2024 draft, so their names stay in the game.
- **Drafted and older prospects really reach the draft now.** Franchise sets the draft class by age, so some became free
  agents nobody could see. They are made younger where needed, and the list says by how many years.
- **Drafted players who are in the draft again are rated by the round they went in:** 3 overall more for the first round,
  2 for the second, 1 for the third. First-rounders are also a step surer.

### Roster update
- **Players without a contract get one.** Rookies such as Gavin McKenna were expiring free agents in Franchise. Now they
  have an entry-level contract at $900,000 with one to three seasons left, estimated from their age. Older NHL players
  without one get two seasons. Contracts that are there are not changed. Not checked in the game yet.

## 0.1.30

### Prospects
Three new options on the Prospects card, all off by default. They have not been checked in the game yet: try them on a
copy of your roster. With all three off, the bundled prospects are written exactly as in 0.1.29.
- **Keep drafted players with their NHL club.** Real players who are drafted but unsigned get their draft club, round,
  pick and year, instead of going into Franchise's next draft. NHL and AHL rosters do not change.
- **Order real prospects by public rankings.** Hands each draft class's own ratings out again in the order of the public
  rankings. No rating is added.
- **Make the strongest first-rounders surer.** Goes with the ranking order: one likelihood step for up to 32 players per
  class.
- **CSV folder:** a season with points but no goals and assists is rated on its points, where it counted as no scoring.

### Patch tab
- Putting a build update's files in goes on from where the download stopped on the progress bar.
- The green "already applied" line no longer shows for a comparison made before your last edit.
- The Tallcedar-native card compares a newer HajDEO with the HajDEO it is built from.

### Utah
- The Utah textures are installed when the app runs from source on Windows too. If the bundled textures are damaged, the
  app now says so; it used to skip them without a word.

## 0.1.29

### Patch tab
- **The progress bar never goes back.** It used to fall from about 80% to 15% when the NHL Edge numbers started. **Check**,
  **Update & save** and a game build update are now one bar each, from 0 to 100%.
- **Shorter notes.** One line each, in grey. The longer explanations are behind the **?** buttons.
- **A green line says when something is already applied,** so you know you do not need to run it again. This covers the
  roster update, Franchise ages and prospects.
- The Tallcedar-native card names the right HajDEO version.

## 0.1.28

### Textures
- **Browse the game's pictures by type and team,** with small previews and readable names. There are 12 types, such as team
  logos, jerseys, and arenas and ice, and every NHL team plus over 300 others. No file names needed.
- Search works inside the type and team you picked, and finds a team by its nickname. **Load more** replaces the limit of
  400 results.
- Technical layers (shine, bumps, masks) are hidden until you turn on **Show technical maps**.
- Crests that the game colours itself show their shape instead of a black square.
- When you click through pictures quickly, the last one you click is the one selected.
- After you change the game folder or build, the page no longer shows the old list.

### Tallcedar-native emulator 1.1.1
This is in the ZIP. The update button in the app replaces only the app.
- **Faster start.** The game's code is prepared on several processor cores, and saved shaders are read ahead.
- **Controller sticks and triggers go straight to the game.** They were smoothed over 33 ms before.
- Steadier frame pacing, and fewer waits when new textures load.
- Less processor use while the controller is read.
- The shader cache survives a crash and no longer keeps a processor core busy.
- Video memory is cleaned up more often when it is nearly full.
- Utah: a few more leftover Coyotes texts are renamed, and Phoenix-era names are kept.
- Fixes from shadPS4 for thread and memory handling.
- A game folder with accented letters in its path is found.

## 0.1.27

- **Scorebug preview logos are centred again.** The preview drew team logos smaller than the game does, which left them off
  to one side on ESPN+ and too small on Prime. It now uses the game's sizes for the team rows, the power play bar and
  the goal banner. The scorebug in the game was not affected.
- The logo size settings change the preview at every value. Before, most of the range looked the same.

## 0.1.26

### Franchise
- **Four real draft classes.** The prospects update now has 677 real players: 247 for the 2027 draft, 250 for 2028, 150
  for 2029 and 30 for 2030. A new Franchise gets them as its 2024 to 2027 drafts.
- **Prospects stay in Franchise.** They go to junior and European clubs. Franchise removes players on national teams,
  where many of them used to be.
- **New: Franchise ages** on the Patch tab. Franchise starts in 2023, so everybody was 3 years too young there. This moves
  the birth dates in the open roster to match. The app goes on showing real ages, and you can go back at any time.
- Prospects get their own country and, when the game has it, their own club. One who is in the game already under a
  slightly different birth date is updated, not added again.
- Prospects are rated on where scouts and drafts place them, with their scoring as a second opinion. There are fewer
  inflated stars, and many depth players are rated lower than before.

### Prospects from your own files
- **Add a CSV folder** on the prospects card puts your own prospects on top of the bundled ones. **Save CSV templates**
  puts the files to fill in into a folder you pick. Files saved by Excel work, and every problem is listed with its
  file, line and column.
- More leagues are rated with their own strength, among them the NHL, MHL, VHL, Slovak and ICE leagues.
- Jr. and names such as Van Vliet stay with the surname. A player spelled differently in the game is matched by birth
  date and first name.

### Ratings Model
- Each player keeps his own profile when the model writes his card: a sniper's wrist shot stays above his slap shot.
- A skater with no NHL Edge numbers keeps the skating on his card.
- Skating no longer reads low early in the season.

### Roster
- One roster update is now enough, also with ratings. Checking again no longer proposes to drop and sign the same goalies, and **Update &
  save** is greyed out when nothing is left to change.
- Rows you leave unticked stay that way after the update.
- Undoing a typed overall puts the attributes back exactly, also when you edited another player after it.
- The spreadsheet export has a Born column.

### Suite and Setup
- **Center Ice** places a new logo in the middle and at the right size. Before, blue in a logo or arena name could push it
  off-centre and leave a strip of the red line. The logo in the game and the new one are now side by side.
- **Textures** lists each file's name first, with its folder below.
- **Check Utah colours** in Setup says whether the Utah team colours are in your game files. It changes nothing.

## 0.1.25

### Ratings Model
- **Roster + ratings** now rates every NHL and AHL player from raw stats: MoneyPuck.com, NHL Edge, NHL.com and the AHL
  feed. This includes players with no rating anywhere else. The rating your roster had when you first used the app is
  only the starting point; it is adjusted for age. The model is built on the Centre Ice rating model ideas (see NOTICE.md).
- The numbers are fetched only when you press **Check**. Other leagues (ECHL, Europe, junior, free agents) are left as
  they are.
- A slump counts for 80% of the drop, and nobody falls more than 6 below the season's starting overall.
- A player with 3 or fewer games this season, or very little ice time in the last three seasons, is rated from earlier
  seasons and age, and is marked low confidence with the reason.
- Confidence is now high, medium or low in the Ratings Model list.
- If MoneyPuck.com is down, skaters are rated from NHL.com stats alone and marked medium at most. Goalies keep their
  roster rating then.
- AHL ratings are always marked low confidence. The AHL numbers move a rating by at most 3 points, and not at all for
  players well below the call-up range, so a young AHL player is not lifted to a call-up rating.
- The age growth bonus is decided one player at a time. A player the app has already rated keeps his original starting
  rating, so **Check** after a hand edit, a Franchise season or a restored save does not add growth again. A roster from
  the game's stock files still gets growth in preseason and in the first weeks of the season, and when only some clubs
  were applied.
- A rating you changed by hand, or that moved in Franchise, is replaced by the model's number only when the two differ
  by more than 1 point. After Franchise progression of 2 points or more, **Check** proposes to move those players back
  toward the model's number; untick them in the preview to keep the progression.
- A player with no NHL Edge numbers is rated with a fit made without them. A goalie with one to three games this season
  is rated from earlier seasons and his roster rating. A call-up or demotion between the NHL and the AHL keeps the
  player's starting rating. The saved ratings data of deleted roster slots is cleaned up.
- Players with no usable numbers keep their rating. The written overall still equals the overall NHL 24 works out from
  the attributes.
- On a test against a published rating list that was kept out of the fit, the average miss is about 1 point and 97% of
  players are within 3. Goalies are less close than skaters.

### Utah
- Utah team colours are now written to the game. The colour step used to check the wrong folder and skip itself. It now
  sets Utah blue in the game's databases and the Utah arena lights, in one change that can be undone. It needs the US
  1.60 update and the Oodle DLL.
- Only the Tallcedar-native build gets the Utah textures and colours automatically. **Apply Utah update to all builds**
  covers hilals, HajDEO and Tallcedar-native, with one line per build. A build with a problem gets its own line and the
  others are still done.
- Colours are applied to the game each build plays and remembered per game folder.
- **Restore stock Utah files** undoes every game folder the button changed, says what it restored, and keeps the Utah
  files off until you press Apply again. If a folder cannot be restored, it names that folder and keeps the record.
- Roster saves are never edited for Utah.
- A colour step that cannot work shows one plain problem on Setup and is not retried every few seconds. A game without
  the 1.60 update gets a note, not a warning.
- Installing a Centre Ice package replaces the roster databases, so press Apply again afterwards.

### Franchise-ready overalls
- NHL 24 Franchise works out every overall from the attributes. Overtime writes an overall only together with attributes
  that give it: card edits, new players, prospects and the Ratings Model. Typing an overall on a card moves the
  attributes to match.
- **Check roster...** has a **Make Franchise-ready** button for players whose overall would change in Franchise, as one
  Undo step. Rosters saved by older versions need it once.
- The Ratings Model and the prospects update leave fighting, discipline, aggression and faceoffs alone on existing
  players. **My edits** lists the overall that was written.

### Scorebug preview
- The live preview loads once and each change is swapped in without a reload. Show boxes, Animate, Whole screen, Dark
  background and the score, period and clock boxes respond at once.
- The preview pauses while another tab is showing. Quick clicks are handled one at a time, so none is lost.
- If the live preview cannot start, the box says so in words.

### Speed
- Applying a texture, Center Ice image, scorebug or team database change no longer reloads the game index first. This
  saves several seconds per change.
- The game index cache saves faster, with a checksum file. Texture previews are smaller and are served by address, not
  sent inside every update, so the texture and Center Ice pages are lighter. Table of contents checksums are cached.
- The moving light band stays still unless the window uses the graphics card, which lowers CPU use.
- The status line goes back to the usual tip after a texture preview, instead of staying on "Decoding texture...".

### Updating
- The in-app update restarts into a clean environment, so the new version opens without a "Failed to load Python DLL"
  box. After the restart the app says once that it was updated. If the update could not finish or the new version could
  not start, the message says so, and a leftover `OvertimeNHL24.exe.ot24-new` file is removed.
- If you started on 0.1.22 or older and the error box appears, click OK and start OvertimeNHL24.exe again. You are
  already updated and your rosters, saves and settings are untouched.
- Settings writes are retried 3 times when another program holds the file, and settings are written when you close the
  window.

## 0.1.24

- Updater restart verification release: same prospect update as 0.1.23; helper also clears
  `PYINSTALLER_RESET_ENVIRONMENT` and strips `_MEI...` PATH entries. Allows an install running 0.1.23 to test the fixed
  in-app updater end to end (0.1.23 -> 0.1.24 closes, replaces the exe and reopens automatically).

## 0.1.23

- **Prospects draft-calendar shift:** the game's Franchise calendar is fixed at 2024 (2023-24 start), so the real 2027
  class (including unsigned drafted amateurs folded into it, e.g. Michael Hage and Dean Letourneau) is written as the
  game's **2024** draft class (`YKzW=124`) and the 2028 class as **2025** (`YKzW=125`). Re-running on a 0.1.19–0.1.22
  save migrates old 127/128 rows to 124/125 in place.
- **Visible team rows for every prospect:** NCAA/USHL/NTDP and unmatched club players are placed on a country national
  junior/worlds/senior team, then Top Prospects, with capacity planning in preview/apply; team-0 key-only rows (dropped
  by Franchise/BeAGM) are no longer created. Existing team-0 entries are joined to teams on update and lines refilled;
  the update stays idempotent.
- **Draft-scale current-overall calibration:** `prospect_model` `prospects-0.2` adds `+6` to current overall for skaters
  and goalies to match the stock draft-class scale that the game's draft ranking follows; peaks, potential tiers/letters
  and the pre-NHL 85 / peak 94 caps are unchanged. Seed `model_outputs` regenerated.
- **Updater restart fix:** the PowerShell helper clears inherited PyInstaller variables (`_PYI_APPLICATION_HOME_DIR`,
  `_PYI_ARCHIVE_FILE`, `_PYI_PARENT_PROCESS_LEVEL`, `_PYI_SPLASH_IPC`, `_MEIPASS`, `_MEIPASS2`) and stale `_MEI` PATH
  entries before `Start-Process`, fixing the post-update “Failed to load Python DLL …python312.dll” error. Tested with a
  real helper launch that checks the child sees none of those variables.
- Patch prospect card note and docs updated (2024/2025 game classes, visible teams, migration instructions).

## 0.1.22

- **Emulator metadata:** Tallcedar-native build is now documented as **NHL24 PC v1.1.0** (FileVersion 1.1.0.0), with its
  own emulator version series separate from Overtime app versions. `emulator\dist` is synced with the standalone
  [tallcedar-iptv/NHL24-TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native) repository (renamed
  from `OT-NHL24-Memfix-Utah`), including its v1.1.0 binary (`3d4ae28e...`), README, marker and source patch.
- **NOTICE and .gitignore:** updated Tallcedar-native credits/repository links in both `NOTICE.md` files; `.gitignore`
  now excludes updater leftovers `*.ot24-new`, `*.ot24-replace` and `*.ot24-old`.
- No app behavior changes from 0.1.21.

## 0.1.21

- **In-app updater replaced the old helper flow:** the update helper now runs without `DETACHED_PROCESS`, stages the
  download beside the target and swaps it into `OvertimeNHL24.exe` with `Move-Item -Force`, retrying up to 120 seconds
  for the old process to exit. This fixes updates that left `OvertimeNHL24.exe.ot24-new` behind and needed a manual
  rename. Users on older builds must install 0.1.21 manually once; later in-app updates work normally.
- **Scorebug read speed and cancellation:** "Read from game" now uses the legacy index cache and an in-memory game
  index, loads the scorebug movie before warming the team-logo cache (logos warm in a background thread), reports
  progress, and checks cancellation while reading legacy files.
- **Cancel running work:** added Cancel to in-app update downloads (`appupdate_cancel`), Center Ice fetch
  (`centerice_net` reads in chunks and checks cancel), Patch "Update & save" (`can_cancel` for run), and Scorebug
  read/write capture paths.
- **Prospect goalie/WJC data support:** schema and `prospect_data` now accept optional goalie stats in regular-season
  and tournament rows (`sv_pct`, `shots_against`, `goals_against`, `saves`, `gaa`, `minutes`, wins/losses/OT losses/
  shutouts). WJC played rows with at least 3 games and SV% apply a shrunk save-percentage adjustment (up to +2.0 peak,
  0.4× current). Added `docs/PROSPECT_UPDATES.md` with the repeatable refresh playbook including WJC rosters and goalie
  stats. Seed ratings are unchanged; seed goalies still use the league baseline (58–59 current / 84–86 peak).
- Everything from 0.1.20 (prospect peak cap at 94; goalie baseline fix) and 0.1.19 (235-player 2027/2028 pack) is
  unchanged.

## 0.1.20

- **Prospect peak cap at 94:** projected peak/potential for all prospects is capped at 94 (down from 97). Daxon Rudolph
  moves 97 -> 94; mid-80s and 90+ ranges remain in use.
- **Goalie ratings fixed:** missing `sv_pct` was previously treated as 0.0, which rated seed goalies 44–46 OVR / 67–69
  peak. Missing save percentage now uses the league baseline with a warning; seed goalies now rate 58–59 current and
  84–86 peak.
- Everything from 0.1.19 (235-player 2027/2028 prospects pack, unsigned draftees in 2027, pre-NHL 85 current cap) and
  0.1.18 is unchanged.

## 0.1.19

- **Expanded prospects pack (235 players, 2027 + 2028 classes):** the bundled credited seed now has 141 undrafted
  2027 amateurs, 35 undrafted 2028 amateurs (CHL 2010/late-2009 class), and 59 unsigned drafted amateurs from 2023–2026
  folded into the 2027 draft class. Sources include CHL HockeyTech, College Hockey News, TSN, Daily Faceoff, Tankathon,
  USA Hockey NTDP, Swedish Ice Hockey Association, National League (Switzerland), Kärpät, Ilves, MHL/CSKA, Český hokej
  and HokejPortal.cz, all credited with per-fact provenance in the seed.
- **Roster apply:** the update evaluates 227 default-pool prospects (204 new + 23 existing stock updates): 192 are
  written into the 2027 class and 35 into the 2028 class. Michael Hage, Dean Letourneau, the expanded unsigned NCAA/CHL
  draftees and 2028 CHL class are included; 8 are skipped (7 missing exact birth date, 1 with fewer than 10 games), and
  a second apply makes no further changes.
- **Pre-NHL rating cap:** a prospect with zero NHL regular-season games has his current overall capped at 85 while in
  junior/NCAA/Europe; projected peak and potential tier/letter are not capped, and the cap no longer applies once he
  has played an NHL game.
- **Prospects update card:** renamed from "2027 Prospects update" to "Prospects update (experimental)", shows the
  draft classes found in the seed, adds the draft class to new-prospect rows, and keeps the off-by-default
  enable/Check/Apply/Undo flow. Code supports per-prospect draft class years (unsigned drafted amateurs -> 2027;
  undrafted 2028 -> 2028).
- Everything from 0.1.18 (AHL Update & save fix and review flow) and truthful Utah docs from `68a9487` is unchanged.

## 0.1.18

- **Fixed persistent Update & save differences:** after applying and saving a roster update, Patch could still show
  release/fill changes for AHL fringe goalies. `_farm_releases()` sent unlisted AHL goalies to free agents, dropping
  clubs below the 2-goalie minimum, and `_man()` immediately re-signed free-agent goalies (including the same
  players) to restore the floor; the next Check released them again, sometimes with number/rating changes when a
  goalie moved back into AHL scope. Releases in `nhl24_core/update.py` now keep each club's positional minimum
  (12 F, 6 D, 2 G): unlisted players beyond the minimum are still released weakest-first, while players needed for the
  minimum (including fillers) stay, so preview/apply/Check converges to 0 changes. Hand edits and skipped changes stay
  protected.
- **Update & save review flow:** `overtime_roster/app/rosterupdate_ctl.py` now includes ticked hand-edit conflicts in
  the one-click chosen gate (so a ticked conflict can be applied alone), counts only untaken conflicts as left for
  review, and skips saving/logging a fake update when Apply made no actual roster change.
- Tests added for AHL minimum/surplus/fill idempotency and for Update & save taking a conflict alone. Verified on a
  temp copy of a real save with cached data and saved bases: repeated apply cycles leave 0 changes and 0 conflicts.

## 0.1.17

- **2027 Prospects update UI in Patch:** new `prospectupdate_ctl.py` part (off by default) with slice
  `prospectupdate` and calls `prospectupdate_toggle`, `prospectupdate_check`, `prospectupdate_apply`,
  `prospectupdate_undo`; new Patch card showing enable, Check, counts (new/updated/same/skipped), change rows, skipped
  reasons, Apply and Undo. Uses the bundled 37-player seed and `nhl24_core` prospect model/data/apply engine on the
  open RosterCustom save; no network, no auto-check, Save/Undo through the normal roster flow. Tests cover the
  off-by-default switch, check/preview, apply and undo.
- `docs/PROSPECTS.md` updated: UI toggle now exposed; next steps are broader seed coverage (exact DOBs) and optional
  user-triggered refresh imports.

## 0.1.16

- **Utah colour-patch retry (red backgrounds NOT fixed):** when the automatic Utah run happened before the game folder
  was pointed at, team-colour patching was saved as `skipped` and never retried. Setup now retries the colour patch on
  startup, on Setup looks and after an auto update; it patches `nhl_game.db`, `initial_experience.db` and existing
  `RosterCustom*` saves (568 cells) through the normal backed-up Suite transaction and logs the result. **However, the
  in-game team-select, favourite-team and menu backgrounds still show Arizona red/maroon; this did not fix the Utah
  colours.** Utah naming, logos and textures are the working parts.
- **Utah naming:** the scorebug preview fallback team name is **Utah Mammoth** instead of Utah Hockey Club.
- **Scorebug previewer Utah asset fix:** team 22's stock game logo texture is the Arizona Coyotes logo, so the live
  preview (and exported logo cache) showed Arizona. `logo_png(22)` now uses the bundled Utah Mammoth logo decoded from
  `assets/utah/dc0c3002269e44ef.dds` (teamlogos/medium/t22) before the cached stock logo/fallback badge; other teams
  are unchanged. Preview logo responses use `Cache-Control: no-cache` so stale Arizona `t22.png` entries are not reused.
- **Center Ice apply:** Apply to this game now writes directly (still gated on game closed, backed up, read back and
  undoable) instead of requiring a second confirmation dialog; the 0.1.15 log showed the fetched Nashville slot was
  never written because that confirmation was missed.
- The live preview logo/message fixes and wrapped stat-label patch from 0.1.15 remain.

## 0.1.15

- **Scorebug live preview fixes:** the preview movies now draw team logos inside their frames: fallback badges are
  256x256 (not 128), ESPN/Prime preview queries cap row/goal/bar logo sizes to their layout frames (preview-only; user
  settings are unchanged), and the Prime goal-banner logo scale is fixed to fit its panel. The patched preview movies
  also include the 0.1.13 wrapped stat-label fix.
- **Message Show option:** selected Message now appears even when Goal or Power play / Penalty kill is selected:
  Message is applied before Goal, the preview movie skips the goal banner when a message/popup is selected, and a
  selected Message takes over the bottom bar from the PP/PK warning so it stays visible.
- Added tests for the 256px fallback badge, preview layout caps and Message/Goal state order.

## 0.1.14

- **Scorebug previewer (Phase 2):** bundled Ruffle plus the real ESPN+ and Prime SWF movies (`assets/scorebug/preview/`)
  with Show controls (Power play, Penalty kill, Shots, Player info, Goal, Message, Animate, Whole screen, Dark
  background), score/period/clock/team pickers and debounced reload; lazy-loaded only when the Scorebug page opens;
  served through a safe local route; no network.
- **Center Ice tab (Phase 2):** new Suite page for arena center logos (slots 0-33; Utah = 22) with stock/result
  previews, file import (PNG/JPG/JPEG/BMP/TGA/DDS), explicit Fetch from TheFaceoff.net (allow-listed hosts only, 10 s
  rate limit, local cache with `.source.txt` credit, personal use only), template check, apply, verify all slots and
  undo via the normal Suite transaction. Network is used only when Fetch is pressed; no fetch on startup or tab open.
- **Prospects update foundation (Phase 3, in progress):** bundled credited 37-player 2027 seed (27 undrafted 2027,
  9 drafted amateurs, 1 2028 context; 54 season rows, 11 WJC named), canonical prospects JSON schema, deterministic
  two-season NHLe/age/pedigree/WJC model, derived features, provenance-preserving merge, CSV template import, and a
  headless game-apply engine (`prospect_update.py`) that creates/updates default-pool prospects on the open roster
  (`YKzW=127`, `VrPQ=0` matching stock, team row or team-0 key only, no VoEQ; CHL lines refilled). Verified on a copy of
  a real `RosterCustom0` save: 18 new + 4 stock prospects updated, idempotent second plan, valid CRCs/values, HUD
  blocking problems none. The off-by-default Patch toggle/preview UI is the next step and is not exposed yet.
- Docs/notices updated for bundled Ruffle (MIT/Apache), TheFaceoff.net credit and the new Suite page; existing
  0.1.13 behaviour unchanged.

## 0.1.13

- Utah texture/logo fixes and colour-patch retry after 0.1.12 testing:
  - Team-colour edits are now applied after the game folder is pointed to in Setup: if the automatic Utah textures job
    ran before a game folder existed, Setup retries the colour part (`_retry_utah_colours`) once the game is pointed.
    **This does not fix the persistent red/Arizona backgrounds in game** — those remain red; the colour edits are an
    experimental reversible change only.
  - Existing `RosterCustom*` saves are patched too (`utah_colours.apply_to_saves`): the 568 team-colour cells for team
    22 are updated in saves with backup/readback through `nhl24_core.slots`; `Restore stock Utah files` reverses them.
    (BeAGM franchise saves are separate and keep their stored colours; red backgrounds still remain in game.)
  - Fixed malformed DDS headers in the 12 Utah logo additions (previous DX10 fourcc was 4 bytes early, so the emulator
    loaded them with dxgi 0 and drew corrupted red/green/black pixels in Division Realignment). All bundled DDS now have
    standard 148-byte DX10/128-byte legacy headers and decode cleanly.
  - Added 31 more valid Utah textures from the P1 candidate set (arena banners/tarps/scoreboard/wall/entrance/
    locker-room/conference logos, arena thumbnail, remaining team-logo/HUT slots and 5 team-select jersey thumbnails),
    bringing the bundle to 64 DDS files; manifest updated and pinned. `utah_bundle` tests check every file decodes. A
    team-select background image is included, but the game still shows red backgrounds.
  - Scorebug stat label now wraps onto two lines inside the pop-out/stat column (`multiline`, `wordWrap`, fixed font
    metrics; long labels such as FACEOFFS WON no longer clip or spill out); digits stay in the 0.1.12 positions.
    Ruffle previews verified; in-game retest still recommended.
  - Boston black-helmet observation investigated: not caused by 0.1.12 (same roster/equipment bytes and texture
    overrides as 0.1.11; all Boston skaters share the same helmet fields); treated as a base-game/new-player visual quirk.

## 0.1.12

- Scorebug already-in-game gate: after Write to game or Read from game, if the selected style and settings (or EA
  default and stock game) already match the game, the primary button is disabled and the page says
  "Current selection is already in the game (most recent write to the game)." Editing any setting or switching
  style re-enables it; EA default says "EA default is already in the game." Read from game is unchanged.
- Bundled scorebug stat-overlay fix: patched ESPN+ and Prime GFX movies no longer use the game's unstable freshly
  populated TextField height for `_shots` layout (numbers/label shifted up) and shrink long stat labels such as
  FACEOFFS WON to fit inside the shots column instead of being clipped/spilling onto the ice. Settings block is
  preserved; fingerprints updated.
- Utah textures are now bundled (no hilals download): `overtime_roster/assets/utah/` ships 45 DDS files with a pinned
  `manifest.json` (sizes/SHA-256) and `colours.json`. Setup copies/repairs them atomically into every
  hilals/Tallcedar-native `user\texture_override` (backing up colliding originals under `backups/utah/<build>/`). The
  logos/textures work in game; the red backgrounds remain unfixed.
  Additions include the remaining Coyotes UI logo tiers for division realignment (`extrasmall/t22` hash
  `5aa42af81034ef3d`, plus fallback/stylized/mono tiers) and a team-select city background image asset
  (`f4e69971545beac0`); the game still shows red backgrounds.
- Utah team-colour edit attempted (red backgrounds NOT fixed): Setup applies the bundled `#4D88C0` / `#18181A`
  team-colour edits to `nhl_game.db` and `initial_experience.db` in one Suite write transaction (US 01.00 + 1.60 gate,
  game closed, backup/readback/undo, preflight refusal on unexpected values). **This did not fix the persistent red
  team-select/menu backgrounds in game; they remain red.** `Restore stock Utah files` in Setup removes/restores the
  bundled textures and undoes the colour edits (refusing if a newer Suite change is in the way). Existing custom
  roster/franchise saves keep their own stored colours until re-saved/re-patched.
- Main `suite_t3db.parse_meta` note: colour edits use short field tags; existing saves/other mods are not silently
  touched.

## 0.1.11

- Scorebug now has three choices: **EA default**, **ESPN+** and **NHL on Prime Video**. New settings default to EA
  default; its settings card explains there is nothing to edit and its button is **Restore EA default**.
- Before the first custom scorebug write to a game folder, Overtime saves that game's original untouched
  `scoreclock.gfx` and `score_clock.gfx` separately under `%LOCALAPPDATA%\OvertimeNHL24\backups\scorebug-stock\` (hashes
  verified). Choosing **EA default → Restore EA default** puts both original EA movies back through the normal Suite
  backup/read-back/rollback transaction and creates an undo entry, without undoing texture/DB or other Overtime changes.
  If the game already has EA's scorebug it is a plain no-op; if an older version already changed the scorebug without
  saving the stock copy, Overtime tries the oldest active Suite snapshot and otherwise shows a plain message. Switching
  back to ESPN+/Prime works normally and keeps the saved EA default.
- Scorebug **Read from game** now recognises bundled ESPN+ / NHL on Prime Video movies even when they are not in the local
  cache or a style folder. `scorebug_style` preferences now accept `ea`; saved `espn`/`prime` choices stay selected.

## 0.1.10

- Scorebug style movies are now bundled with Overtime: `source/overtime_roster/assets/scorebug/score_clock_espn.gfx`
  (162,899 bytes, SHA-256 `6e8eb8f797629f354d03f0c3e34fa4110693cf317fc00f7b822ff6d5aeca1673`) and
  `score_clock_prime.gfx` (184,545 bytes, SHA-256 `718c2401608efd81db3eff0f9632933f5d0c030f616ca1ad994168708d9a14e2`)
  are in the repo and inside `OvertimeNHL24.exe`. Suite → Scorebug **Write to game** works out of the box without
  `CenterIceModdingSuite.exe`, without the Centre Ice `.cimspkg` package and without a game style movie; the Style
  movie card reports `Bundled with Overtime`. An optional style folder still overrides, and your own
  `CenterIceModdingSuite.exe` bundle or the game's legacy scoreclock movie remain optional fallbacks. Nothing is
  downloaded at runtime.
- The Centre Ice `.cimspkg` mod package remains optional (its 2026.12.15 release is rosters, lines, captains, goalie
  masks and gear); the scorebug styles are included here and apply through Suite → Scorebug. Everything else from
  0.1.9 is unchanged.

## 0.1.9

- Patch has exactly two modes again: **Roster update** and **Roster + ratings**. Roster + ratings applies today's NHL
  roster/line update and computes ratings for every NHL and AHL player in the open roster on a
  user-triggered Check (Ratings Model). NHL players use MoneyPuck.com public `seasonSummary` CSVs (current + prior seasons, cached per
  user), NHL Edge current-season skater numbers and NHL.com club stats; AHL players use the public AHL hockeytech feed
  (bootstrap seasons/teams, skaters and goalies for current + prior regular seasons, cached). Calibrated constants are
  embedded (no baseline/raw data committed); groups map to all 25 skater / 19 goalie card attributes and the proven
  overall (`floor((sum(weight * group) + 30) / 100)`) is written directly. ECHL, European, junior, legacy and
  free-agent players are left unchanged and counted separately as outside the model scope; the preview and modal show the
  total roster players evaluated, NHL/AHL modelled (NHL/AHL split) and other leagues unchanged; missing/thin raw data
  keeps the prior rating with a low-confidence reason. Old `ci` mode settings migrate to Roster + ratings and feed prefs
  are dropped. Offline calibration: skater 5-fold OOF MAE ~0.84 / 99% within +/-3;
  goalie LOO MAE ~0.81 / 99% within +/-3. Nothing is fetched at startup or on tab show, and nothing is applied without
  Apply; one undo step combining roster and rating changes. `ratings.json` is calibration-only: the app never reads,
  imports, ships or exposes it; the ratings-file picker/feed and third Patch mode are removed. Credit: **MoneyPuck.com** for the public CSVs (free for non-commercial
  use, listed public CSVs only, per-user local cache, no raw redistribution) and the **AHL hockeytech feed**. Known
  limits: hidden prior vectors/prior Edge are approximated; not an exact reproduction.
- AHL roster update defaults: **AHL clubs** and **New AHL players** are now on by default (saved settings migrate to
  on), and AHL players on no AHL list are released to free agents when the AHL feed was read, so stale AHL clubs are
  cleaned without relying on the Mods tab; the roster patch pipeline is independent of any mod package.
- Mods flow and Suite sync: Mods is ordered **1 Mod package → 2 Game / Check game → 3 Changes**; a confirmed fresh
  check shows **Game checked** and is not repeated until the package or target file stat changes; Install/Revert
  automatically notifies Suite (clears cached game facts/index/slots and shows *Suite synced*). Suite writes are allowed
  on top of an installed mod package with a layering note instead of a revert-first block. Suite Game shows **US 1.60
  already installed** and hides the install/choose UI when `game-UPDATE` 01.60 is present (rollback only with a backup).
  The Suite bundle index supports the real game (1.41M entries; caps 4M entries / 1.6 GB JSON / 192 MB gzip; non-bundle
  `layout.toc` skipped; linear cap accounting and scoped CAS handles): full index ~20-35 s, ~171k texture slots scanned in
  ~8-12 s with Oodle and cached. The selected Suite sub-tab now has a strong accent pill (and `index.html` links
  `mods.css`/`suite.css`); Scorebug wording makes clear the style movie is taken automatically from your own
  `CenterIceModdingSuite.exe` or the game's own movie (optional style folder override), never bundled or downloaded.
- New **Mods** tab after Strategy (non-team, Ctrl+6; Setup · Patch | Roster · Lines · Strategy | Mods): validates your own
  local Centre Ice `.cimspkg` (CIMSPKG1) strictly, shows its game and `game-UPDATE` files, and gates on game root, region,
  version (US `CUSA37933` 01.00 + US 1.60 update), stock hashes, game/launcher closed and free space on both drives.
- Mods installs and reverts through Overtime's own engine and backup in `%LOCALAPPDATA%\OvertimeNHL24\backups\mods`:
  per-entry progress and cancel, atomic temp + flush + replace writes, read-back SHA-256 verification, rollback on failure,
  interrupted-install recovery, clean revert to exact stock bytes, and its own stricter disk-headroom check (exact bytes
  plus formatted sizes; 2026.12.15 needs 18,453,971,227 bytes = 17.2 GB on the game drive and 3,552,709,687 bytes on the
  backup drive). Overtime never runs Centre Ice's installer, never reads/modifies/deletes `user\cims_mod_backup` (its
  presence is reported and blocks Apply), and never changes `game\eboot.bin`, `package.mft` or `sce_sys\` metadata.
- One whole package item only (2026.12.15 has no per-feature selection; no score-bug/visuals/Be A Pro goalie toggles).
  Synthetic test fixtures only: no game data, payloads, `.cimspkg`, PKGs or third-party binaries are shipped; no network
  is used by Mods.
- Credit: **Centre Ice Mods** for the `.cimspkg` format and engine ideas (independent reimplementation).
- Known limit: a real install needs the US 01.00 base plus US 1.60 `game-UPDATE` stock tree; without it the Mods tab
  refuses with a plain explanation and checks nothing.

- New **Suite** tab after Mods (non-team, Ctrl+7; Setup · Patch | Roster · Lines · Strategy | Mods | Suite), an
  independent stdlib reimplementation of the Centre Ice Modding Suite formats with credit to **Centre Ice Mods**:
  texture browser (search, PNG preview/export, replacement pictures and a Suite mod list), scorebug (ESPN+ 56 /
  NHL on Prime Video 52 settings, `.nhl24bug` packs, movie settings block read/write, in-game readout, schematic
  preview, apply via both scoreclock legacy movies with backup/read-back/rollback), generic T3DB roster database
  editor (loose `.db` always; five game databases from the game with CSV export/import and copy from `nhl_game` to
  the other four), mod list apply/undo/restore stock under `backups/suite`, and the `.cimspkg` builder + read-only
  inspect (installing a `.cimspkg` is on the Mods tab). Includes the **US 1.60 update helper**: install your own
  fake-signed US 1.60 PKG (CUSA37933, patch 01.60) or extracted `game-UPDATE` folder using the bundled emulator
  extractor, checking the 24 stock targets and swapping `game-UPDATE` atomically with rollback; `game\` is never
  changed; a retail Sony package gets the plain fake-signed-only message; no `NHL24PC Install.bat` dependency and
  no S: drive access; requires the game closed and about 6 GB free.
- Suite limits: US 01.00 base is read-only for game files (reads/previews/exports/loose DBs/packs/package build
  work); US 01.00 + US 1.60 allows gated writes; EU is read-only. No hollow inputs: the Oodle library
  (`oo2core_9_win64.dll`) is optional and discovered read-only next to Overtime or in your Centre Ice folder (never
  bundled/copied); the scorebug style movie is sourced from your own Centre Ice suite files (`CenterIceModdingSuite.exe`
  bundle `data/scorebug/score_clock_*.gfx`) or the game legacy scoreclock movie; `nhl_game-meta.xml`, pictures and
  packs are picked from your own files; team names/colours come from the open roster; missing inputs show plain
  messages. The Suite never uses the network. Not in this version: Convert 27 new-uniform install, roster sync (NHL
  API), contracts editing, center ice, ice hotspots, sounds, UI scripts. Credit for the formats and engine ideas:
  **Centre Ice Mods** (no Centre Ice binaries, game files or mod payloads are shipped). **MoneyPuck.com** is credited
  for the public `seasonSummary` CSVs used by the Centre Ice ratings mode (free for non-commercial use, listed public
  CSVs only, per-user local cache, raw data not redistributed).

## 0.1.8

- Launcher display: rosters opened from the **Tallcedar-native** build now show team 23 as **Utah Mammoth** (name `Utah`, full name `Utah Mammoth`, short `UTA`, Utah colours `#4D88C0` / `#18181A`) in the Roster, Lines, Strategy and Patch tabs and the team rail, matching the game's Utah rename on APP_VER 01.00/01.60. Display only: the roster save bytes and the packed Arizona team names are unchanged, and rosters opened from the hilals or HajDEO builds keep showing the roster's own names (Arizona). Tests added.

## 0.1.7

- The hilals build's Utah Mammoth rename now works on **APP_VER 01.00** as well as 01.60. hilals v1.0.2's `nhl24.exe` was rebuilt from its source with an APP_VER-aware branding hook (tries the 01.00 target `0x25e9580` first, then the 01.60 target `0x256cab0`, with the same 17-byte prologue check, and logs which APP_VER installed). All other hilals v1.0.2 code, its `launcher.exe` and DLLs are unchanged. The rebuilt exe is released as `hilals-nhl24-1.0.2-utah.exe` (SHA-256 `b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed`, 59,892,224 bytes) pinned in the app by direct URL; its GPL source patch is `emulator/hilals-1.0.2-utah.patch`.
- **Apply Utah update to all builds** (and the once-per-session automatic update when Setup opens) now also replaces the hilals build's `nhl24.exe` when the game's effective APP_VER (a `game-UPDATE`/`game-patch` overlay wins) is **01.00** and the file is hilals' shipped v1.0.2 exe (SHA-256 `a527ce47ab7d365bc936faf46c52416952b1b5da7eb0923cc6e72628150f09a3`). The pinned exe is downloaded to the cache, checked for size and SHA-256, staged and checked again, then swapped atomically after re-checking that the game is closed and the version/exe are unchanged; hilals' own file is kept once beside it as `nhl24.exe.hilals-1.0.2.stock` (manual rollback: copy it over `nhl24.exe` with the game closed).
- On **APP_VER 01.60** hilals' own shipped exe is left untouched (no ~60 MB download, no backup) - it already renames the team. Unknown/empty APP_VER, another hilals version or a modified exe are left as they are with a clear note. The Tallcedar-native `nhl24.exe` is never replaced or backed up; its bundled build is unchanged this round.
- Textures are still copied first and independently: an exe download or replace failure leaves the copied textures in place, reports tone caution and says hilals' `nhl24.exe` was not changed. A texture failure still fails the whole job as before. Automatic Utah now also triggers for a hilals build with missing `.dds` textures or a stock 01.00 exe that needs the rebuild; it skips while the game runs or the app is busy, and does not use up its once-per-session try then.
- Rebuilt hilals v1.0.2 exe tested at runtime on real APP_VER 01.00 (hook installed at `0x25e9580`, Arizona/Coyotes -> Utah/Mammoth UI strings, ~60 fps, no errors); the 01.60 hook is statically identical to the already-tested combined build's hook (no local 01.60 eboot exists, so no runtime 01.60 test is claimed). `docs/SETUP.md`, tests and the local hilals build updated.

## 0.1.6

- The Setup card's **Memory fix** switch now passes `NHLPORT_VRAM_GC=1` when on and `0` when off. The bundled Tallcedar-native `nhl24.exe` was rebuilt from the updated source: the default mask is `1` (superseded-image reclaim and the backported tiled-image download-back GC / edge hashes), `0` runs the v0.9.5 GC/download/edge-hash paths for a real A/B, and the experimental arena reclaim (bit 2, value `4`) is opt-in with its bind-batch wait chain starting only after it has queued an unbind. Patch, docs and tests updated to match.
- Fixed the Tallcedar-native build's Utah Mammoth branding on the **01.00** eboot. The UI-string hook was pinned to the 01.60 offset; `nhl24.exe` now tries both known APP_VER targets (01.00 and 01.60) with the same prologue check, so Arizona becomes Utah in game (team name, city, abbreviation, arena; the red background colours remain unfixed) on 01.00 as well as 01.60. `emulator\dist\nhl24.exe` and its source patch rebuilt.
- **Get Utah Mammoth pack** is now **Apply Utah update to all builds**: it copies the Mammoth `.dds` textures into every hilals-based build (hilals and the Tallcedar-native build), textures only — no roster file or custom roster slot is installed, and it uses textures already present instead of downloading when they exist. Renamed the card/notes and updated tests and docs.
- Patch tab: **Update & save** does Check, Apply and Save in one step; when no roster is open it lists this build's saved rosters to open directly; a note reminds that in NHL 24 the custom roster must be loaded under Customize Rosters and that a new Franchise/Season is needed for roster updates to apply.
- Tests and docs updated for the new Utah flow, one-click update and the 01.00/01.60 Utah branding hook.
- Fresh installs: the Tallcedar-native build gets the Utah Mammoth textures automatically the first time Setup opens when its `user\texture_override` has no `.dds` files (copied from another build or downloaded from hilals' release asset; textures only, no roster/custom-roster step). The Tallcedar-native `nhl24.exe` renames the team on 01.00 by itself. `emulator/dist/user/texture_override/` is now git-ignored (game art is never committed); README/setup docs updated to match.

## 0.1.5

- The included emulator build is now the **Tallcedar-native build**: HajDEO v0.9.5 with hilals' v1.0.2 features
  (DLSS, frame-rate cap, PS4 Pro, Utah Mammoth, texture overrides) and the VRAM reclaim memory fix, bundled in
  `emulator\dist` and picked first. Setup can still download hilals' or HajDEO's own build on demand.
- Renamed the earlier working name to **Tallcedar-native** throughout the app, docs and marker file.

## 0.1.4

- Setup's **Get Utah Mammoth pack** for the hilals build: downloads hilals' separate Utah Mammoth release asset from
  GitHub (checked against GitHub's sha256), unpacks it safely and in one step installs it into the hilals build —
  `user\texture_override\*.dds` (the Mammoth jerseys/logos) into that build's own `user` folder and the Utah roster
  into the next free custom roster slot (`RosterCustom0`..`9`). Existing rosters are never overwritten; if all slots
  are taken the textures are still installed and the message says so. The scripts in the pack are never run, nothing
  in `game\` or in the other builds is touched, and the textures and roster survive hilals build updates (updates
  replace program files only). The Setup card shows the installed pack's release, texture count and roster slot, and
  the game must be closed.

## 0.1.3

- Patch's Roster update card has **What to patch**: **Roster update** (today's NHL rosters, numbers and lines only —
  existing ratings stay as they are) or **Roster + ratings** (also the attribute-based rating refresh, approximate).
- **Check for updates** now also sits in the bottom bar on every tab, with the version you have beside it (the About
  window keeps its button too). It reads published GitHub Releases only, as before, and turns into **Update to X**
  when a newer one is out.
- Once a change is applied, a later Check says the roster is **up to date — changes already applied** instead of
  offering the same changes again. The rating refresh remembers each roster's ratings from before the refresh (per
  build and slot, in the app's settings, matching only while the rating is still what the refresh wrote): the
  attributes are now computed from shares that do not depend on the current attributes, so a second Check plans no
  rating change. A rating edited by hand or restored from a backup becomes the new starting point and is refreshed
  again.
- Rating model: defencemen keep much of their stored rating (85% of the model at 23 and under, 50% at 24-28, 35% at
  29 and over; a refresh lifts them at most 15 / 10 points and drops them at most 4 / 3 / 2) because a defenceman's
  defensive value is not in the numbers read here — a big offensive season lifts one without making him the league's
  best, and a good defensive defenceman (Slavin, K'Andre Miller, Pesce, Carlo) is no longer buried by a low-scoring
  year.
- **Nobody on an NHL club roster ends below 75.** A player the numbers cannot rate (too few NHL games, no type, no
  numbers, too few peers) but who is on an NHL roster is raised to 75 as well, with the same attribute shift and a low
  confidence note; it is never a bare overall.
- Goalies have their own age curve (declining from 33 and steep after 35), so an old goalie on a poor year drops
  further while a starter in his prime keeps his rating.

## 0.1.2

- About → **Check for updates** now reads **published GitHub Releases** only (the newest release with
  `OvertimeNHL24.exe` attached); a push to `main` no longer reaches users until it is released. The download is
  checked against the release's sha256.

## 0.1.1

- About → **Check for updates**: reads the app's GitHub repository (`tallcedar-iptv/Overtime-NHL24`, main branch),
  downloads the newer `OvertimeNHL24.exe`, checks it and replaces only the app exe.

## 0.1.0

The first version for NHL 24, made from Overtime 1.05.0 for NHL 19.

- Tabs: Setup, Patch, Roster, Lines, Strategy.
- Finds the hilals and HajDEO builds only inside its own folder and reads their versions, saves and settings; the
  HajDEO build with the memory fix (`emulator\dist`) is the default one. Setup can download a missing hilals or
  HajDEO build from its GitHub releases into this folder.
- One game folder for every build (`game\`): each build's `user\game_path.txt` points at it, each keeps its own
  saves, settings and shader cache.
- Patch: roster update to today's NHL rosters (NHL.com, Daily Faceoff, AHL; preview, apply, undo), the builds' releases
  from GitHub (Check, Update, Roll back, and Versions... to install any older release), and an off-by-default
  **Attribute-based rating refresh (approximate — not EA-accurate)**: attributes only, by position and playing type,
  from up to three seasons of NHL numbers and NHL Edge; players with too little data are skipped and listed.
- Its own settings, logs and backups in `%LOCALAPPDATA%\OvertimeNHL24`, apart from the NHL 19 app.
- Left out: online play, the server, replays, calendars, front office, jerseys, crash reports and
  the app's self-update. Nothing connects to the internet when the app starts.

Overtime's own history up to 1.05.0 is in its repository.
