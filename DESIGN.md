# DESIGN

## 0. Story history (why there are two stories in the git log)

- **v1, "The Third Cup"** (26 Nov, 17:40 EAT): a grandchild abroad remembers her grandmother's coffee ceremony.
  Storyboard kept in `docs/storyboard-v1-the-third-cup.json`, radio cut in `outputs/final/archive/`. The radio cut was made
  but **never shown to testers**, so no feedback exists for it.
- **v2, "First Day"** (26 Nov, ~20:05 EAT): I decided to tell a traditional joke instead, set in an Addis Ababa Lada taxi.
  The audience and intent below were rewritten for v2 **before its narration or any picture was generated**.
  Everything from here on (both user tests) is about v2.

## 1. Audience and intent: "First Day" (written before generating)

**The story.** A passenger in the back of a blue-and-white Lada taxi in Addis spots a friend and taps the driver on the shoulder.
The driver screams, swerves across the road and barely stops. The passenger apologises. The trembling driver explains:
it is his first day driving a taxi. For twenty years before this, he drove a hearse.
It is a traditional joke with no known author, retold with local detail.

**Who watches.** Ethiopians in Addis and in the diaspora, 18 to 40, and their friends. People who grew up in Lada taxis
and who love a joke they can retell at the next coffee or family gathering.

**Where.** On a phone, in a vertical feed: TikTok, Instagram Reels, Telegram channels and WhatsApp forwards.
The 9:16 cut is the main one, and subtitles sit above the platform buttons.

**What they should feel at the end.** A real laugh at the punchline, then the pleasure of "I have to send this to someone".
Under the joke, a little homesickness for Addis streets: the jacarandas, the blue Ladas, the slow solemn drivers everyone has met.

**What they should understand.** Nothing deep, and that is the point: the joke works only if they understand the punchline the first time.
So: the clue (a silent, slow, solemn driver, white flowers on the dashboard) is planted early, and the punchline comes after a short silence.

**Define statement.** How might we retell a joke everyone has heard so that it feels like Addis, and still lands in 75 seconds on a phone with the sound on?

**Choices that follow from the audience.**
- Amharic narration by a playful storyteller voice, with English subtitles so friends who do not speak Amharic still get it.
- Comic timing comes first: the scream is a 4-second shot, the swerve is wide, the apology is a quiet beat, and the punchline gets a 1.2-second
  silence before it (`lead_in_s` on s10) and the score drops out (music cue at s10).
- Two characters only (passenger and driver), each with a fixed description and reference sheet, so they stay recognisable across 10 shots.
- Gouache with gentle caricature, not photo-real: comedy needs exaggerated faces, and nobody should mistake it for real dash-cam footage.
- The planted clue: the driver's white flowers on the dashboard (s03) return on the hearse roof (s10). That visual rhyme lets people who
  missed the clue get it on the second watch.
- Score: playful Ethio-jazz (vibraphone, walking bass, washint), the sound many people link to Addis, kept light and under the voice.

**Constraints.** 60 to 90 seconds, free tiers only, one evening. The TTS free tier is 10 calls per model per day (FAILURES.md F4), so the
storyboard has 10 shots: one call each.

## 2. User test 1: radio cut of "The Taxi Driver" (narration + score on black, with subtitles)

**What was tested:** `outputs/final/radio_cut.mp4` (80.7 s), sent to 3 people from the audience on 26 Nov evening.

**What they said** (summary relayed by me from the three testers; I did not keep their individual messages word for word):
> Mostly good and understandable, but the pronunciation is weak on some words.

**What I take from it**
- The story and the punchline work in audio only: the joke was understood without any pictures.
- The weak point is the TTS voice's Amharic pronunciation on some words, the same risk the brief warns about ("names and places are where TTS goes wrong most often").

**What I will change** (see section 4): the lines with the badly pronounced words are regenerated with a slower, clearer delivery instruction
and, where a word is still wrong, rewritten in simpler or more common Amharic wording with the same meaning.

**Limits of this test:** a summary, not quotes, and no per-tester detail. For test 2 I will keep each tester's reply.

## 3. User test 2: near-final film

**What was tested:** `outputs/final/the-taxi-driver_9x16.mp4` (79.6 s, with the test-1 pronunciation fixes), sent to 3 people from the audience on 26 Nov evening.

**What they said** (summary relayed by me from the three testers; individual replies not kept word for word):
> Everything looks good.

**What I take from it**
- No tester raised the three words from test 1 again, so the clearer delivery on s04 to s06 seems to have worked. I treat this as weak evidence: nobody was asked about those words directly.
- Nobody asked for a change, so **no storyboard change came out of test 2**. I did not invent one.

**Limits of this test:** a short summary from people I know; it says the film works, not why. A better test 2 would ask each person
where they laughed and whether they noticed the white-flower clue before the punchline (the questions are in my notes, but I did not get answers to each).

## 4. Storyboard changes caused by the tests

| change | shot | because | evidence |
|---|---|---|---|
| Testers named the weak words: **እንዲያቆምለት**, **ትከሻውን**, **በድንጋጤ** | s04, s05, s06 | user test 1 | this file, section 2 |
| Per-line delivery instruction "slowly and very clearly, pronouncing every syllable" added | s04, s05 | test 1: እንዲያቆምለት, ትከሻውን | `storyboard.json` → `narration.style` and `notes` on s04, s05 |
| Same for s06, then changed to "clearly ... second sentence with sudden alarm and fast": the slow version was 15.5 s and killed the scream | s06 | test 1: ትከሻውን, በድንጋጤ, and my own timing check | s06 `notes`; narration 6.9 s → 15.5 s → 5.9 s |
| The instruction cutter now chooses the pause by expected line length, because the longer test-1 instruction ran past the old 11 s window | all | side effect of the test-1 fix | `pipeline/narration.py`, EXPERIMENTS.md E14 |
