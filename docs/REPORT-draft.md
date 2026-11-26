# The Taxi Driver: report

_Draft for me to edit before submitting. Repo: https://github.com/Kad-19/the-heritage-short. Film: <9:16 LINK>, <16:9 LINK>._

## What I set out to make, and for whom

An 80-second film in Amharic with English subtitles. It retells a joke everyone in Addis has heard some version of:
a passenger in a blue-and-white Lada taxi taps the driver on the shoulder, the driver screams and nearly crashes,
and then explains it is his first day in a taxi. For twenty years he drove a hearse.

It is for Ethiopians in Addis and abroad, 18 to 40, watching on a phone. I wanted a real laugh at the end,
and the feeling of "I have to send this to someone". I wrote this down in DESIGN.md before generating anything for this story.

I started the evening with a different story, a quiet one about a grandmother's coffee ceremony. I switched to the joke
at about 20:00. I think a joke is a better fit for a phone feed, and it is a story people actually retell. That switch cost me
TTS quota (more below). The first storyboard is kept in `docs/`.

## What I learned from my audience

**Test 1 (radio cut, 3 people):** the joke worked as audio only. They understood it and got the punchline.
But they said the pronunciation was weak on some words, and named three: እንዲያቆምለት, ትከሻውን, በድንጋጤ.

What I changed: I regenerated those three lines (s04, s05, s06) with a slower, clearer delivery. The first try made s06
15.5 seconds long, and the scream lost all its energy. So I asked for clear words but a fast, alarmed second sentence: 5.9 s.
The changes are in DESIGN.md section 4 and in the `notes` of each shot.

I only kept a summary of test 1, not each person's words. That was a mistake, and for test 2 I kept their replies.

**Test 2 (near-final film, 3 people):** "everything looks good". Nobody raised the three words again, so the fix seems to have worked, but nobody was asked about them directly. No change came out of test 2, and I did not make one up. Again I only have a summary, which is the weakest part of my design process.

## The hardest problem

Gemini TTS read my English style instruction out loud before every Amharic line. My first radio cut was 185 seconds instead of 80.
At the same time I found out the free TTS tier allows only 10 requests per model per day, and I had used them.
So I could not just regenerate.

I measured the pauses in every audio file. Every one had the same shape: about 7 seconds of speech (the instruction),
a long pause, then the Amharic line. I added a step that cuts at that pause. It cost zero new calls and brought the cut to 79.5 s.
I checked that it cut in the right place by asking another model to transcribe the clips: no English was left.
Funny side result: the model wrote my Amharic in Arabic letters and said the language was "Arabic", once "Ainu".

Later, a longer instruction moved the pause past my search window, so now the cutter chooses the pause that leaves a clip
closest to the expected length of the line (0.13 s per Amharic character, measured).
FAILURES.md F3, F4 and EXPERIMENTS.md E2, E3, E11, E14.

## A suggested practice that beat my instinct

**A reference sheet before keyframes.** My instinct was to just describe the characters well in every prompt.
With the reference sheets, the driver has the same cap, moustache and cardigan in all his shots.
But the practice only worked after I changed it: passing the whole sheet made FLUX copy the sheet's layout
(two figures on a cream background) in 4 of 7 shots. Passing only the portrait half fixed it: 0 of 7. (EXPERIMENTS.md E5.)

## A suggested practice that did not work for me (yet)

**Generate narration line by line, one file per shot.** It is good for caching, and the walkthrough edit depends on it.
But on a free tier with 10 TTS requests per day, one call per line means one full narration pass per day.
I changed the script three times and burned through three TTS models and a second key. In the end the narration
came from two models. For the next film I would lock the text first, or generate the whole script in one call and split it. (FAILURES.md F13.)

## Ceiling work

- **Measuring music instead of guessing:** I generated 3 ACE-Step candidates per score on Kaggle and chose the one with the
  least energy in the voice band (300–3000 Hz) and the steadiest level. The Ethio-jazz caption gave much less voice-band energy
  than my first ambient caption (0.18 vs 0.40). (E8.)
- **Testing whether a model can check Amharic speech:** it cannot identify the language, though it hears the sounds. (E4.)
- **A pipeline that keeps going when providers fail:** model chains in the storyboard, a per-day quota detected and skipped instead of
  waited on, placeholders that are never cached, and content-addressed caching. After a 1.5-hour dropout and three story changes,
  re-runs cost a handful of calls (143 cache hits vs 121 generations in runs.jsonl).

## What I would build next

- Run Wan 2.2 on Kaggle for the three action shots (scream, swerve, hearse). I spent the GPU time on music instead.
- A one-call narration mode: the whole script in one TTS request, split on pauses, to fit the free tier.
- A small web page where a relative types a joke or a story in Amharic and gets a film back.
