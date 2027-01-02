# Changelog

What changed in each release, in plain language — newest first. The detailed,
developer-facing history lives in [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

## [Unreleased]

<!-- Voice: short, plain, a little casual — what's new for a *user*, not a press
     release. Specs right (versions/platforms); drop the gloss + the internals.
     This block becomes the GitHub release notes; cut_release.sh stamps it into a
     dated version on release. One line per change where you can. Bold titles
     should stand alone: the Store "What's new" shows just the title (+ first
     sentence in --detail mode). -->

- **Your music on a car's screen.** On Linux, an app that drives one can browse
  your library, play from it, show the queue, and like or grey-list the song.
  "Shuffle all" is right at the top. It can start jellytoast without its
  window (`jellytoast --background`), so nothing needs opening first.
- **Play on a speaker, asked from another app.** A voice assistant or a home
  dashboard on the same machine can name a cast speaker and what to play there,
  and hears why if it can't. Phone layout only.
- **Music starts sooner on a slow line.** The spectrum bars fetch the song a
  second time; they now wait until the player has enough of it. And a song that
  is still loading no longer gets its sound output restarted.
- **Covers in other apps are always whole.** The lock screen or a car's screen
  could catch a cover half written and show none.
- **Links that open an album.** `jellytoast://album/ID` (also `artist` and
  `playlist`) shows it in jellytoast, from a home dashboard, a note or another
  app. It only shows it: a link never starts the music.
  `jellytoast://player` opens the player.
- **A grey list.** Long-press or right-click a song or album and pick "Add to
  grey list". It stays in your library, but shuffles, smart playlists and radio
  skip it. Pick it yourself and it plays as always. It's a playlist called
  "Grey list" on your server, so all your devices share it.
- **Navidrome knows when you pause.** On Navidrome versions that support it,
  "now playing" follows your pauses, jumps and stops instead of guessing.
- **Skipped songs no longer count as played.** On Navidrome and other Subsonic
  servers a play counts after half the song or 4 minutes.

## [0.3.0] — 2026-12-24

- **A new look: Terminal.** Monospace type, square boxes that fit together,
  and buttons and meters drawn in characters. You get it when you update.
  Prefer the old one? Settings → Display → Look → Classic, then restart.
- **Arrange the window your way.** In the Terminal look, right-click a block
  to hide it, move it or pop it out into its own window. Right-click the top
  bar for presets: Everything, Just music or Rice.
- **Autumn, a new theme.** Coffee brown, cream and rust, with a light twin
  called Paper. It works in both looks.
- **Album art in characters.** Six styles, drawn in your theme's colours,
  under Settings → Display → Album art.
- **Get around from the keyboard.** In the Terminal look, press `g` and then
  a letter: `g a` for Albums, `g s` for Songs, `g h` for Home. `/` searches.
- **Sign in with an API key.** On Navidrome 0.65 or newer, paste one where
  your password goes.
- **Tap an album's artist to open their page.** Back brings you to the album
  again.
- **Group casts hand the speakers their volume back.** Stopping a cast to a
  speaker group puts each speaker back to its own level.
- **A steadier visualizer.** It keeps moving when the song changes.
- **Your last song on the lock screen.** On Linux it comes back paused where
  you left off after a restart, instead of looking stopped.
- **Much faster on Linux phones.** On a OnePlus 6T the first screen is up in
  1.8 seconds instead of about 5. Scrolling and Now Playing take around half
  the work they did, and jellytoast uses less memory.
- **Everything in thumb reach on Linux phones.** In the Terminal look, search,
  menus and buttons sit at the bottom, and Now Playing has a visualizer and
  lyrics under the art.
- **Matches your phone's theme.** With a Sizzlin Fajita theme on Plasma
  Mobile, jellytoast takes its colours, shapes and font, and changes along
  with it. Turn the phone on its side and the list stays next to what you
  open.
- **No more KDE Wallet prompts on phones.** On Plasma Mobile and Phosh,
  jellytoast keeps your sign-in in its own encrypted settings.
- **No more crash at startup on Windows.** Now and then jellytoast closed again
  right after opening. The culprit was its own crash logger.
- **Tapping the icon brings jellytoast back.** On a Linux phone, opening it
  again shows the app that's already running, straight away.
- **Easier to stop casting on Linux phones.** The mini player shows where
  you're casting to, and one tap on the × in Now Playing stops it.
- **The right albums in the right spots.** After going back from an album,
  some spots in the grid could show the wrong one on Linux phones.
- **Taps and Back do what you'd expect on Linux phones.** A tap on the mini
  player no longer plays the song behind it, and Back closes an open menu
  first.
- **Clearer when your server can't be reached.** On Linux phones, pages say so
  and offer to try again instead of looking empty.
- **Songs in the right order on Jellyfin.** Sorted by title they really are
  now. Before, every album's first track came first.
- **Favorites stick on Jellyfin.** Marking a song while it played was
  forgotten a few seconds later. Going back to a song shows its heart
  right too.
- **Jellyfin counts every play.** Before, it could miss about half of them.
- **The equalizer's grid shows on dark themes.** Its lines and numbers were
  black on black.
- **Albums with several discs show which is which.** On Linux phones each
  disc now has its own heading.
- **The sign-in page stays readable.** Its text follows a switch between dark
  and light, and in a short window it scrolls instead of squashing the fields.
- **The Mac app opens again.** Since 0.2.3 the download from GitHub could stop
  at "jellytoast requires libmpv" and close.
- **The AppImage starts on bare-bones Linux setups.** It no longer needs a
  few small Wayland files from your system.
- **The new screens are in Spanish too.**
- **The Mac App Store version needs macOS 15 now.** The download from GitHub
  already did.

## [0.2.5] — 2026-10-28

- **Install and update through Flatpak.** Add jellytoast's own signed Flatpak
  repo once and updates show up in GNOME Software, KDE Discover or
  `flatpak update`. See wolfgangwarehaus.com/flatpak.
- **Tidier at small sizes.** Shrink jellytoast right down and the extra
  top-bar buttons tuck into a ⋮ menu instead of piling on top of each other,
  and Settings fits a narrow window without scrolling sideways.
- **More colour on phones.** Now Playing, album and artist pages take their
  colour from the art, covers pulse gently while they load, and you can pick
  your accent colour in Settings.
- **Frosted glass on phones.** The top bar, mini player and menus are frosted
  glass now, with your albums blurring underneath as you scroll. Turn it off
  under Settings → Frosted glass if your phone struggles.
- **The phone app fits your screen.** Home rows show whole albums, icons
  stay the right size on high-resolution phones (the cast menu was a mess),
  Radio's buttons fit small screens, and landscape puts the art beside the
  controls.
- **New art shows up on phones.** Swap an album or artist picture on your
  server and the phone app picks it up instead of keeping the old one.
- **Shuffle follows the page.** In a genre, the ⋮ menu's shuffle plays that
  genre ("Shuffle Indie").
- **A more consistent look.** Buttons are one size everywhere, every dialog
  puts Cancel first, and checkbox labels match the buttons beside them.
- **Artists without a photo** get a proper placeholder instead of a bright
  white star, and the Search page is titled "Search".
- **Spanish page titles.** The page name at the top of the window is
  translated now too.
- **Artist pages follow your library picker.** With only some libraries
  selected, an artist's page no longer shows albums from the ones you
  switched off.
- **No more doubled lists.** After your server's library changed, scrolling
  to the bottom of Artists or Albums could repeat the whole list.
- **Flatpak for ARM.** There's now an aarch64 Flatpak too, for Linux phones
  like the OnePlus 6T and ARM laptops.

## [0.2.4] — 2026-10-25

- **New phone interface.** On Plasma Mobile and Phosh jellytoast now opens a
  rebuilt touch-first app: smoother scrolling, swipe gestures, a Home page, search,
  lyrics, the queue (drag to reorder), playlists you can edit, internet
  radio, downloads, casting, EQ, crossfade and Last.fm / ListenBrainz. Prefer
  the old one? **Settings → Use the classic interface** and restart.
- **Install it on a Linux phone.** New instructions for Nura (formerly
  postmarketOS) and Arch Linux ARM, including a package for Alpine / Nura —
  see *Linux phones* in the README.
- **The phone interface speaks Spanish too.** All ~200 of its new strings are
  translated, so Spanish is complete again.
- **Music keeps playing when you close the phone app.** Close it mid-song and
  it carries on in the background; tap the app or the media controls to get
  it back. Close it while paused and it quits as before.
- **Easier sign-in.** Just type your server's address — jellytoast works out
  whether it's Jellyfin or Navidrome, adds the missing `http://` or port, and
  copes with a link pasted from your server's web page. If something's wrong,
  it says what: can't reach it, not a music server, or wrong password.
- **Album art shows up faster the first time.** A server that's slow to make
  thumbnails no longer leaves the grid blank for half a minute, art that
  fails to load is retried (on phones too), and albums without art just show
  the placeholder.
- **No more tray pop-up every launch.** On desktops without a system tray you
  get a one-time note instead.
- **Steadier speaker-group casting.** Casting to a group of speakers no
  longer stops after a song or two when the connection hiccups — it moves on
  to the next track, retries once if the group is briefly unreachable, and
  sends volume changes without flooding the speakers.
- **Smoother song changes when casting.** The next song now waits in the
  speaker's own queue, so speakers move on by themselves — no gap while the
  app hands over each track, and no stop if the app loses touch for a moment.
- **Speakers get their volume back.** When you stop casting (or quit, or
  the app crashes mid-cast), each speaker goes back to the level it had
  before — even one that was briefly offline when you stopped — so the TV
  isn't left too loud or too quiet.
- **Phosh support.** On Phosh phones jellytoast opens the new phone
  interface too, and notices when you dock.
- **A proper casting card on phones.** Tap the cast button for your
  speakers, TVs and groups (they're all listed now, and it scrolls). While
  casting you get a card with the speaker's own volume, each speaker's
  level in a group, and Stop casting. Now Playing shows where it's playing.
- **Listed as phone-friendly.** Software centres now show jellytoast as
  working on touch screens and phones.
- **Add songs to playlists.** Right-click (or long-press) a song, an album or
  a playlist and pick **Add to playlist** — any of your Navidrome / Jellyfin
  playlists, or **New playlist…** to start one. Also in the ⋮ menu on the
  phone's Now Playing.
- **Delete playlists.** Right-click a playlist (or long-press it on a phone)
  and pick **Delete playlist**. If it came from an .m3u file in your music
  folder, jellytoast says so — the server will bring it back at its next scan
  unless you remove the file. Playlists that aren't yours don't offer it.
- **Plain background on phones.** The frosted theme's grainy "glass"
  texture (used when real blur isn't available) is gone on a phone — just a
  clean, solid background.
- **Tidier menus on phones.** The view menu at the top is solid instead of
  see-through, and the top-bar buttons never get a purple outline on a phone
  (on desktop it only shows while you're using the keyboard).
- **Steady layout on phone Now Playing.** The cover, title, seek bar and
  buttons stay put between tracks — a long title or format line no longer
  nudges everything around.
- **Each song shows its own cover art.** On albums where songs carry their
  own embedded art (compilations, singles collections), Now Playing, the
  player bar and the lock screen now show each song's picture instead of
  the album's.
- **Albums open instantly.** Tapping an album now shows its cover, title and
  artist right away from what the library already loaded, instead of a blank
  "Loading…" while a busy server (say, Navidrome mid-scan) catches up.
- **No stray play buttons on phones.** Album covers no longer show their
  hover play button (or the heart / download corners) on a phone — tap an
  album to open it, long-press for its menu.
- **No more "not bit-perfect" pop-up.** It used to appear whenever other audio
  played at the same time.
- **Phone screens fit with wider fonts.** With some fonts (like DejaVu Sans)
  the player bar and a Settings page ran a little past the edge of a 360 px
  phone. Long titles now scroll instead of pushing the layout wider.
- **Font size changes apply right away, every time.** Changing the text size
  in Settings could occasionally redraw at the old size until a restart.
- **Faster start without a keyring.** On systems with no keyring service,
  jellytoast no longer waits half a second retrying it.

## [0.2.3] — 2026-10-20

- **Fits phones and narrow windows.** jellytoast now works down to 360 px
  wide — Plasma Mobile included: a compact player bar, a slimmer top bar,
  and a section picker in Settings. On desktop, the window can finally be
  made narrow.
- **Touchscreen support.** Flick to scroll, tap to open, long-press for the
  same menu a right-click gives. Touching a tile to scroll no longer opens
  it. Album and playlist menus now also have Play and Favorite.
- **Music no longer keeps your screen on.** On KDE, playing music used to
  stop the screen from dimming and locking — without actually preventing
  sleep. Now it's the other way round: the screen can turn off, and the
  computer stays awake while music plays.
- **Media controls open jellytoast.** Tapping jellytoast in Plasma's media
  controls (and on the Plasma Mobile lock screen) now opens the app on
  flatpak / deb / AppImage / AUR installs, with the right icon.
- **Closing on Plasma Mobile.** Swiping jellytoast away keeps the music
  playing in the background (tap the media controls to come back);
  with nothing playing it just closes. No more invisible tray icon there.
- **Easier to tap on phones.** On Plasma Mobile buttons are finger-sized and
  the top bar tucks its extras into a ⋮ menu. jellytoast follows your phone's
  own display scale. Settings, the smart playlist editor, the tag editor and
  the cast picker fit a phone screen too.
- **A new Now Playing on phones.** A big cover with the song, artist, heart
  and ⋮ beside it, a full-width seek bar, and big transport buttons. Lyrics,
  the visualizer and the queue each swap in for the cover from a row of
  buttons at the bottom; cast and the sleep timer live there too.
- **Smoother flick scrolling, and an A–Z bar that works by touch.** Flicks
  glide for a moment instead of crawling on for seconds. Slide a finger down
  the letter bar to scrub through your library, with a big letter showing
  where you are. On phones the bar stays a slim line with your position until
  you touch it, and album columns sit centred with bigger covers.
- **A proper mini player on phones.** The (now taller) player bar shows the song,
  artist and cover with play and next, and a thin progress line. Tap it (or
  swipe up) for Now Playing, where the full controls are.
- **Swipes and tidier taps on touchscreens.** Swipe up on the player bar
  for Now Playing; there, swipe sideways between Playing and Tracks, or down
  to close it. Tapping the volume button opens its slider. Buttons no longer
  stay highlighted or pop up tooltips after you tap them.
- **Back goes back from Radio, Downloads and Smart playlists.** It used to
  skip past the page you came from. The view picker at the top now also
  stays in step when you go back and forward.
- **Cover art on the lock screen, even offline.** The Plasma media controls
  and lock screen now get jellytoast's cached artwork, so it shows up without
  a trip to the server.
- **Covers no longer stay blank.** Album covers that were on screen while
  jellytoast sat in the background now load when you come back to it.
- **No more covers on the wrong albums while loading.** On first sign-in, art
  could land on the wrong albums until the library finished loading.
- **A loading spinner on first sign-in.** Loading a big library for the first
  time shows a spinner instead of an empty grid, so it doesn't look like the
  login failed.
- **Clearer cast failures.** When a TV or speaker can't reach your computer
  to fetch the music (usually a firewall), the error now says so and shows
  the exact command to allow it.
- **The album name dropdown stays centred.** It could drift off-centre in the
  top bar after the window was maximized.
- **macOS: Apple Silicon only from this version.** The Mac download now runs on
  Apple Silicon Macs (macOS 15+). Intel Macs stay on 0.2.2.

## [0.2.2] — 2026-10-05

- **Works with Jellyfin 12.** Jellyfin 12 turned off the old sign-in method
  jellytoast was using, so signing in to a 12.x server just failed. jellytoast
  now uses the current method, which works on older servers too (10.8 and up).
- **Synced lyrics win on Navidrome.** When a song has both plain lyrics and a
  synced lyrics file, jellytoast now shows the synced ones, so they follow
  along with the music instead of sitting still.
- **Sign in with Quick Connect.** On Jellyfin, skip the password: jellytoast
  shows a short code, you approve it from your phone or browser where you're
  already signed in, and you're in.
- **Word-by-word lyrics.** Lyrics with per-word timing now light up word by
  word as they're sung (Navidrome 0.63+ sidecar files, and Jellyfin's own
  word-timed lyrics).
- **Top songs on artist pages.** Artist pages open with the artist's most
  popular tracks — from Navidrome's charts, or your own most-played on
  Jellyfin. Click one to play from there.
- **Classical works and movements.** For classical tracks tagged with them,
  Now Playing shows the work and movement under the artist (Navidrome 0.63+).
- **Ready for future Jellyfin versions.** jellytoast now uses the API routes
  Jellyfin officially supports, ahead of the old ones being removed.
- **A "Copy diagnostics" button, for when you need to report something.**
  Settings → General now has a button that copies a short report — version,
  your OS and desktop, audio and theme details, recent log lines — straight to
  the clipboard, ready to paste into a bug report. Your password, access token
  and scrobbling keys are never in it, and the server address is trimmed to
  just the host. jellytoast also keeps a small rolling log file now (a few MB
  at most), so something that went wrong yesterday still leaves a trace today.
- **No stray keyboard highlight after clicking Home.** Coming back to the
  albums grid from the now-playing page with a mouse click left a keyboard
  focus ring sitting on the first album. The ring is a keyboard affordance, so
  it now only appears when you actually navigated by keyboard.
- **Album art keeps loading as you scroll.** The big one: past a certain point
  down a library, art simply stopped — always at the same album — and only a
  window resize brought it back. The app had lost track of which tiles were on
  screen once you scrolled, so it stopped asking for their art entirely.
  Fixed, along with the rest of the art pipeline: what you're looking at now
  loads first instead of queueing behind everything you scrolled past, art
  that failed during a server hiccup retries itself a minute later, and art
  that's loaded stays loaded. Scrolling is smoother too: covers are now
  decoded off the interface thread, and jellytoast holds far less memory when
  your server hands back full-size artwork.
- **Change a cover on your server and jellytoast notices.** Replacing an
  album's artwork used to leave the old cover showing indefinitely — the app
  had cached it under the album's id, which doesn't change when the art does.
  It now follows the version your server reports, so new art appears on its
  own. (First launch after updating re-fetches covers once.)
- **Stopping a cast can't freeze the app anymore.** Hitting Stop or Disconnect
  against a DLNA or Sonos speaker that had dropped off the network could hang
  the whole window for up to 10 seconds. The goodbye now happens in the
  background — the app moves on instantly.
- **Smart playlists see your whole library now.** On Subsonic/Navidrome, genre
  and year rules quietly stopped at the first 500 matches — big libraries lost
  the tail. They now page through everything.
- **Hearts you can trust.** If favoriting a track fails (server down, network
  blip), the heart flips back and tells you, instead of silently disagreeing
  with your server. Cover loading also survives rare startup failures without
  wedging a tile for the whole session, and cover memory now stays bounded on
  HiDPI screens.
- **A pile of small playback fixes.** Radio queues no longer sneak stale
  tracks into a playlist you just started; mute now sticks when pressed
  during a crossfade (and unmute restores the right volume); a rare
  double-audio echo during crossfades is gone; and desktop media controls
  (play/pause keys, the media widget) now recover on slow logins instead of
  staying dead for the session.
- **"Launch jellytoast at login" works in the Flatpak build.** In a sandbox the
  app couldn't write the file that starts it at login, so the toggle quietly
  did nothing. It now asks your desktop for permission the proper way — you may
  see a prompt the first time — and if you say no, the checkbox says no too.
  Nothing changes on other Linux setups; the old method is still the fallback.
- **Real frosted blur when you install with pip or pipx on KDE.** Those installs
  bring their own copy of Qt, which couldn't see KDE's blur plugin — so the app
  quietly settled for the imitation frost even on a blur-capable desktop. It
  finds the plugin now. (Distro packages, the Flatpak and the AppImage were
  never affected.)
- **jellytoast habla español.** The whole app is now translatable, with Spanish
  as the first language — sign-in, settings, the library, now playing, casting,
  downloads, the tray, all of it. There's a Language picker under Settings →
  Display (follows your system language by default). Native speakers: the
  Spanish is a first draft, and corrections — or whole new languages — are very
  welcome (see docs/TRANSLATING.md).

## [0.2.1] — 2026-07-14

- **Visualizer stops eating CPU when you look away.** The audio visualizer kept
  running in the background after you switched back to lyrics or left the
  now-playing screen — burning battery for nothing. It now runs only while it's
  actually on screen.
- **Big libraries: album art keeps loading instead of stalling.** On large
  collections served by a busy server, cover art could load a handful then stop
  (or blank out) — the server was choking on resizing every thumbnail. The app
  now notices a slow server and fetches the original art instead, so the grid
  fills in reliably.
- **Flatpak: no more see-through windows when blur is off.** On desktops where
  KDE's blur effect isn't running (hi, Steam Deck), the Flatpak painted clear
  glass over an unblurred desktop. It now detects that properly and falls back
  to the regular frosted look.
- **HTTPS servers play again on Flatpak and the Mac App Store build.** The
  audio engine in those two builds shipped without TLS, so a server behind
  https (reverse proxy, Tailscale, most remote setups) would browse fine but
  play nothing — silently. Both builds now speak https.
- **Flatpak: "Launch at login" actually launches at login.** The toggle wrote
  a startup entry pointing inside the sandbox, which the desktop couldn't run.
  It now writes the proper flatpak launch command.

## [0.2.0] — 2026-07-12

- **One download for every Mac.** macOS is now a single universal .dmg that
  runs natively on both Apple Silicon and Intel — no more picking the right
  one. Heads up: it now needs macOS 15 (Sequoia) or newer.
- **The Mac .dmg gets its glass back.** The direct-download build was missing
  the piece that powers native frosted blur, Control Center controls, and
  notifications (the App Store build had it all along). Now they match.
- **Native on Windows ARM.** There's now a real ARM64 build, so jellytoast
  runs at full speed on Snapdragon / ARM PCs instead of through emulation.
  One installer picks the right version for your PC automatically.
- **The library name shrinks before it collides.** With a couple of libraries
  selected, the title up top steps down ("Music Library +1", then "2
  libraries") instead of sliding under the Albums menu.
- **"Other audio is playing" matches the rest.** That little popup now wears
  the same frosted style as the app's other hover notes.
- **Windows scrobblers: reconnect once.** Windows now keeps your logins in its
  own secure store. Your server sign-in carries over automatically — but if you
  scrobble to ListenBrainz or Last.fm, you'll reconnect those one time after
  updating.
- **Offline mode actually stays offline.** With offline mode on, the app no
  longer quietly pings your server for play-progress or lyrics — and switching
  it on mid-song is steadier for it.

## [0.1.9] — 2026-07-10

- **Smart playlists respect your library picker.** With only some libraries
  selected, previews and Save & Play no longer sneak in tracks from the
  ones you deselected — fixed on both Jellyfin and Navidrome / Subsonic.

## [0.1.8] — 2026-07-06

- **Picking a few libraries now actually filters.** With 3+ libraries on
  the server, checking a subset in the Music dropdown used to quietly show
  everything (with an apologetic toast). Now Albums, Artists, Songs, and
  Suggestions really show just the libraries you picked — and on a Jellyfin
  server with several music libraries, "all" finally means all of them, not
  just the first one.
- **Smart playlists start much faster on Navidrome / Subsonic.** Hitting
  Play on a smart playlist could sit there for 10+ seconds while we fetched
  the library one album at a time; it now grabs songs in bulk (and in
  parallel where it can't). Bonus: playlists built on play count, rating,
  or artist/album text used to only see the first 500 albums of a big
  library — that limit is gone on Navidrome.
- **AppImage self-updates actually work now.** Every AppImage shipped an
  update feed pointing at a file we never uploaded, so AppImageUpdate always
  failed. Fixed from this release on — and since the feed watches the *latest*
  release, AppImages you already have start updating too.
- **Songs sorting fixed on Navidrome / Subsonic.** On big libraries your
  chosen sort only held within each 500-track chunk; it now applies to the
  whole list.
- **Repeat-all un-greys Next.** With repeat on, the OS media controls (KDE
  widget, Windows flyout / lock screen) no longer disable Next on the last
  track — it wraps, like it always did in-app.
- **Smart playlists are honest on Subsonic.** "Rating" and "Last played"
  rules can't match on Subsonic / Navidrome (the server doesn't send that
  data) — the editor now says so instead of quietly building a playlist
  that stays empty forever.
- **Tab works on the sign-in form.** It now hops straight down the fields
  to Sign in, and you can always see where it landed.
- **Smart playlist rules are back on Navidrome / Subsonic.** Adding or
  editing a rule quietly did nothing there — fixed, and the fields your
  server can't match now explain themselves on hover.
- **Small stuff.** Selecting several libraries (but not all) now tells you
  the filter isn't applied yet; the "Only download on Wi-Fi" checkbox is
  gone until it can actually pause anything; failed favorites / scrobbles
  now leave a trace in the log instead of vanishing.

## [0.1.7] — 2026-07-03

- **Themes.** Settings → Display now has a proper theme picker: Catppuccin
  (all four flavors), Dracula, Everforest, Gruvbox, Nord, One Dark, Rosé Pine,
  Solarized, and Tokyo Night, alongside the jellytoast look — each previewed
  with its own palette strip. Families with a dark and a light half can follow
  your system's light/dark setting, and a **glass opacity** slider tunes how
  deep the frosted look goes. Everything applies live, with a 10-second
  keep-or-revert prompt so a bad pick undoes itself.
- **Bring your own theme.** Import any base16 `.yaml` color scheme (there are
  hundreds in the community), or drop schemes into
  `~/.config/jellytoast/themes/` and they show up in the picker. If a file in
  that folder changes while it's your active theme, the app re-themes on the
  spot — so wallpaper-theming tools like matugen can drive jellytoast.
- **Follow your desktop.** **Follow system accent** adopts your OS accent color
  live — on KDE / GNOME, Windows, and macOS. And on Linux, **Follow pywal /
  wallust** re-themes the whole app every time your wallpaper changes.

## [0.1.6] — 2026-07-01

- **Font and size change live.** **Settings → Display → Font** lets you set the
  app's text to any font installed on your system (each previewed in itself;
  icons are unaffected), and both the **font** and the **font size** now apply
  **instantly** — no restart. Each change shows a 10-second "Keep or revert"
  prompt so a choice that doesn't work for you undoes itself, and that prompt
  always stays readable even if the font you picked isn't.
- **Square corners, if that's your thing.** A new **Settings → Display → Square
  corners** switch squares off every rounded corner in the app — windows, album
  art, players, dialogs, buttons, menus, the lot — for a sharper, boxier look.
  Genuinely round controls (the play button, sliders) stay round. Takes effect
  after a restart.
- **Big libraries load their album art reliably now.** On a large library
  (thousands of albums, especially on Subsonic / Navidrome) the cover grid could
  load a handful of covers and then stall, or all the art could blink out at once
  and come back — over and over. Three things were behind it: the loader flooded a
  busy server, a slow-but-alive server got mistaken for "offline" (which blanked
  the grid), and the on-disk cover cache was too small to keep a big library
  between launches. All fixed — covers fill in steadily and stay put, and ones you
  scroll past and back reload instantly.
- **Lighter still on huge track lists.** The Songs view caps the thumbnails it
  keeps in memory, so a library with tens of thousands of tracks no longer grows
  RAM the longer you scroll.

## [0.1.5] — 2026-06-29

- **Intel Mac support.** A native Intel (x86_64) `.dmg` now ships alongside the
  Apple Silicon one — grab the build for your chip. Both are signed + notarized.
  Needs macOS Sequoia (15) or newer on Intel, Sonoma (14) or newer on Apple Silicon.
- **Real frosted-glass blur on macOS.** The window now uses genuine native
  vibrancy — where it used to fall back to a near-opaque panel — and it stays put
  through resize, fullscreen, and focus changes.
- **Update notifications.** On manual installs (`.dmg` / `.deb` / AppImage /
  installer), jellytoast now quietly checks for a newer release and shows an
  "Update available" chip in the top bar — no more unknowingly running an old
  version. The Microsoft Store / Mac App Store builds update themselves and are
  left alone. You can turn the check off in Settings → General.
- **Snapcast removed.** It only ever *controlled* an existing Snapcast server — it
  couldn't play your library to one — so it's gone. Chromecast, AirPlay 2, DLNA,
  and Sonos are unchanged.
- **Casting is opt-in.** Nothing scans your network until you turn a protocol on in
  Settings → Casting; the cast button takes you there if nothing's enabled yet.
- **Lighter on big libraries.** The album grid no longer keeps every cover you've
  scrolled past in memory — it caps them and reloads from disk as needed, so a huge
  library won't balloon RAM.
- **The Songs view loads instantly again.** It re-renders from its saved cache
  instead of re-fetching the whole track list every time you open it.
- **Small polish.** Long titles that overflow now scroll with a soft fade instead
  of a hard cut, and a tile with no artwork shows a subtle placeholder glyph in
  place of a blank square.
- **Fixes.** The year no longer shows "None" for tracks without one; shuffle,
  repeat, and window position now stick when you quit from the tray; rewinding a
  track no longer skews your scrobbles; plus casting + reconnection robustness.

## [0.1.4] — 2026-06-26

- **macOS support** — a signed, notarized `.dmg` with the native niceties: media
  keys & Now Playing, real window blur (honoring Reduce Transparency), a native
  menu bar + Dock menu, integrated titlebar, notifications, and launch-at-login.
- An interrupted download no longer wedges the queue; on macOS the mini-player
  lands bottom-right and the app shows "jellytoast", not "Python".

## [0.1.3] — 2026-06-21

- **Universal-Linux AppImage** — one self-contained file that runs on any modern
  distro with no install and no root (it bundles its own mpv).
- **"Try a demo"** on the sign-in screen — explore jellytoast against a public,
  read-only server with one click, no server of your own needed.

## [0.1.2] — 2026-06-20

- **The Linux `.deb` now launches on X11 / XWayland** (it was missing part of the
  Qt xcb library closure — this also affected 0.1.0 and 0.1.1).
- Fixed a Jellyfin crash on tracks with an unknown duration; downloads no longer
  follow you across a sign-out / server switch; internet radio casts reliably to
  DLNA & Sonos.
- **Security:** the credential file is owner-only from the very first launch (Linux).

## [0.1.1] — 2026-06-17

- **The Linux `.deb` launches on modern Ubuntu (24.04 / 26.04)** — the v0.1.0
  package failed to start.
- Cast / AirPlay discovery no longer deadlocks on Python 3.14.
- Frosted glass + frameless chrome on GNOME and other non-KDE Wayland desktops.

## [0.1.0] — 2026-06-16

First release — a native, frosted-glass music player for Jellyfin and Subsonic /
Navidrome (Linux `.deb` + Windows).

- Two backends at full parity (Jellyfin + Subsonic / Navidrome).
- Bit-perfect, gapless playback via libmpv.
- Cast anywhere — Chromecast, AirPlay 2, DLNA, Sonos (plus a Snapcast control
  surface), with a built-in proxy for receivers the app can't reach directly.
- Real offline mode, a floating mini player, frosted-glass UI, media keys, tray,
  ListenBrainz scrobbling, smart playlists, an FFT visualizer, and Jellyfin tag editing.
