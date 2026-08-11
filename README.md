# AI Reel Generator

AI Reel Generator is a professional AI-assisted video editing system
designed to automatically create high-quality short-form reels from
music, images, and video clips.

The goal is not simply to concatenate clips. The system is designed to
behave like a professional video editor:

**Understand → Decide → Represent → Execute → Evaluate → Improve**

It analyzes the music, understands the available media, creates a
creative editing plan, builds a timeline, applies appropriate
edits/effects/transitions/audio/color treatment, renders the reel with
FFmpeg, evaluates the result, and can revise the plan when required.

------------------------------------------------------------------------

## 1. Project Vision

The system should eventually be able to:

-   Listen to a complete song and understand its structure.
-   Detect beats, BPM, rhythm, sections, energy, aggression, mood, and
    emotional changes.
-   Understand lyrics, words, sentences, and important moments in the
    song.
-   Analyze videos and images semantically.
-   Detect scenes, shots, objects, people, actions, motion, quality, and
    useful segments.
-   Select the best media for each part of the song.
-   Trim or adjust only the required portions of clips.
-   Synchronize cuts and visual changes with music.
-   Select transitions based on context instead of applying random
    transitions.
-   Apply keyframe-based effects such as zoom, pan, rotation, opacity,
    and movement.
-   Adjust video speed when appropriate.
-   Manage original video audio and music audio intelligently.
-   Perform audio ducking and dynamic volume changes.
-   Apply color correction and creative color grading when appropriate.
-   Apply visual effects when they improve the edit.
-   Build a structured timeline.
-   Render the final reel using FFmpeg.
-   Review the generated reel using an AI critic.
-   Automatically create a revision plan when the result can be
    improved.

The final objective is:

> Generate a reel that looks intentionally edited by a professional
> editor rather than automatically assembled by a script.

------------------------------------------------------------------------

# 2. Current Project Status

This project is being evolved from an existing working implementation.

Existing capabilities include:

-   Video/image analysis
-   Video segment analysis
-   Segment selection
-   Music/beat analysis
-   Reel planning
-   Transition engine
-   FFmpeg rendering
-   JSON-based analysis and planning outputs

Existing generated outputs include examples such as:

-   `output/beat_reel.mp4`
-   `output/mixed_media_reel.mp4`
-   `output/selected_media_reel.mp4`

The existing implementation must be preserved and migrated incrementally
into the new architecture.

**Important:** Do not rewrite working functionality unnecessarily.

------------------------------------------------------------------------

# 3. Architecture Philosophy

The architecture follows a modular-monolith-first approach.

We are not starting with many independent microservices.

Instead, the application is divided into clear modules so that heavy
components can later be extracted into workers/services without
redesigning the domain.

High-level flow:

``` text
                    User
                      |
                      v
                 React UI
                      |
                      v
                 API Layer
                      |
                      v
             Application Layer
                      |
          +-----------+-----------+
          |                       |
          v                       v
   Music Intelligence      Media Intelligence
          |                       |
          +-----------+-----------+
                      |
                      v
              Creative Director
                      |
                      v
                 Edit Planner
                      |
                      v
                  Timeline
                      |
                      v
              Editing Engines
          +-----------+-----------+
          |           |           |
        Video       Audio      Effects
          |           |           |
          +-----------+-----------+
                      |
                      v
                FFmpeg Renderer
                      |
                      v
                 AI Critic
                      |
              +-------+-------+
              |               |
             PASS            FAIL
              |               |
              v               v
            Final          Revision
                             |
                             v
                         Re-planning
```

------------------------------------------------------------------------

# 4. Core Pipeline

## Phase 1 --- Understand the Music

The music intelligence layer analyzes:

-   BPM
-   Beat positions
-   Downbeats
-   Rhythm
-   Song sections
-   Intro
-   Verse
-   Chorus
-   Bridge
-   Drop
-   Outro
-   Lyrics
-   Words
-   Sentences
-   Emotion
-   Energy
-   Aggression
-   Mood
-   Musical intensity
-   Significant moments

Example:

``` text
0-08 sec    Intro       Low energy
08-22 sec   Verse       Medium energy
22-38 sec   Chorus      High energy
38-44 sec   Drop        Very high energy
44-60 sec   Verse       Medium energy
```

The output becomes a structured `MusicAnalysis`.

------------------------------------------------------------------------

# 5. Phase 2 --- Understand the Media

Every image/video asset should be analyzed.

Possible analysis:

-   Duration
-   Resolution
-   FPS
-   Scene boundaries
-   Shot boundaries
-   Objects
-   People
-   Faces
-   Actions
-   Motion
-   Camera movement
-   Visual quality
-   Blur
-   Exposure
-   Composition
-   Subject position
-   Emotional cues
-   Semantic meaning
-   Interesting moments
-   Usable segments

Example:

``` text
video1.mp4

00:02-00:05
  Person walking
  High visual quality
  Medium motion
  Suitable for verse

00:08-00:11
  Person turns toward camera
  Strong visual moment
  Suitable for beat/drop
```

The output becomes a structured `MediaAnalysis`.

------------------------------------------------------------------------

# 6. Phase 3 --- Creative Director

The Creative Director combines music understanding and media
understanding.

It determines:

-   Overall reel concept
-   Story
-   Mood
-   Visual style
-   Editing pace
-   Clip progression
-   Emotional progression
-   Where to use fast cuts
-   Where to use longer shots
-   Where to use effects
-   Where to use transitions
-   Where to use keyframes
-   Where to emphasize lyrics
-   Where to use original video audio
-   Where to use music
-   Color treatment

Example:

``` text
Concept:
"High-energy cinematic journey"

Style:
Cinematic + energetic

First section:
Slow establishing shots

Chorus:
Faster cuts synchronized to beats

Drop:
Strong visual impact + speed ramp + punch zoom

Ending:
Longer emotional shot + music fade
```

The result is a `CreativeBrief`.

------------------------------------------------------------------------

# 7. Phase 4 --- Edit Planner

The Edit Planner converts the creative concept into an executable edit
plan.

Example:

``` text
Music:
00:00 - 00:05
    Clip A
    Duration: 5 sec
    Transition: Fade

Music:
00:05 - 00:07
    Clip B
    Duration: 2 sec
    Cut on beat

Music:
00:07 - 00:09
    Clip C
    Duration: 2 sec
    Zoom keyframe

Music:
00:09 - 00:12
    Clip D
    Duration: 3 sec
    Speed: 1.25x
```

The result is an `EditPlan`.

The AI should make decisions, but it should not directly generate
arbitrary FFmpeg commands.

------------------------------------------------------------------------

# 8. Phase 5 --- Timeline

The Timeline is the single source of truth for the edit.

Conceptually:

``` text
Timeline
|
+-- Video Track
|   +-- Clip A
|   +-- Clip B
|   +-- Clip C
|
+-- Audio Track
|   +-- Music
|   +-- Original Video Audio
|
+-- Text Track
|
+-- Effects
|
+-- Transitions
|
+-- Keyframes
```

Every operation should have an explicit time range.

------------------------------------------------------------------------

# 9. Keyframe System

Keyframes are first-class editing capabilities.

Supported properties can include:

-   Position X/Y
-   Scale
-   Rotation
-   Opacity
-   Blur
-   Brightness
-   Contrast
-   Saturation
-   Volume
-   Other effect parameters

Example:

``` text
00:00
scale = 1.00

00:03
scale = 1.08

00:05
scale = 1.15
```

This produces a controlled zoom instead of a static crop.

------------------------------------------------------------------------

# 10. Audio Intelligence

Audio should be treated as a separate editing system.

The system may decide that:

``` text
Music volume = 100%
Video audio = 0%
```

or:

``` text
Music volume = 70%
Video audio = 100%
```

or:

``` text
Music = 100%
Spoken dialogue detected
      |
      v
Music automatically ducks to 30%
      |
Dialogue ends
      |
      v
Music returns to 100%
```

Supported operations include:

-   Volume
-   Fade in
-   Fade out
-   Audio ducking
-   Mixing
-   Original audio preservation
-   Music/video synchronization

------------------------------------------------------------------------

# 11. Transition Intelligence

Transitions should be selected based on context.

Possible transitions:

-   Hard cut
-   Fade
-   Dissolve
-   Zoom
-   Slide
-   Whip
-   Motion-based transition
-   Beat transition

The system should not apply transitions simply because a transition is
available.

Example:

``` text
Emotional section
    -> Dissolve

Strong beat
    -> Hard cut

Beat drop
    -> Impact transition

Fast movement
    -> Motion/whip transition
```

------------------------------------------------------------------------

# 12. Effects

Effects are optional.

Possible effects:

-   Zoom
-   Camera shake
-   Motion blur
-   Glow
-   Flash
-   Blur
-   Speed ramp
-   Vignette
-   Light effects
-   Beat impact effects

The planner decides when an effect improves the edit.

------------------------------------------------------------------------

# 13. Color Processing

Color processing has two stages:

``` text
Color Correction
        +
Creative Color Grading
```

Correction can address:

-   Exposure
-   White balance
-   Contrast
-   Saturation

Creative grading can establish:

-   Cinematic mood
-   Warm mood
-   Cool mood
-   High-energy look
-   Dark dramatic look

Color grading should be applied only when appropriate.

------------------------------------------------------------------------

# 14. AI + Deterministic Processing

A major architectural principle is:

> AI decides. Deterministic engines execute.

For example:

``` text
AI:
"Use a 1.0 -> 1.12 zoom during the chorus."

        |

        v

Keyframe Engine:
Creates exact keyframes.

        |

        v

FFmpeg:
Executes the operation.
```

The AI should not be responsible for low-level video processing.

This makes the system:

-   More reliable
-   More testable
-   Easier to debug
-   Less expensive
-   More deterministic

------------------------------------------------------------------------

# 15. Kafka

Kafka is used for asynchronous, long-running workflows.

Important events can include:

``` text
reel.project.created

reel.asset.uploaded

reel.music.analysis.requested
reel.music.analysis.completed

reel.media.analysis.requested
reel.media.analysis.completed

reel.creative.brief.created

reel.edit.plan.created
reel.edit.plan.validated

reel.timeline.created

reel.render.requested
reel.render.completed
reel.render.failed

reel.review.requested
reel.review.completed

reel.revision.requested

reel.generation.completed
reel.generation.failed
```

Kafka should not be used for every function call.

It is primarily for:

-   Asynchronous workflows
-   Worker communication
-   Long-running jobs
-   Scaling
-   Backpressure
-   Event-driven processing

------------------------------------------------------------------------

# 16. Redis Cache

Redis is used to avoid repeating expensive work.

Content hashes should be used where possible.

Example:

``` text
File
 |
 v
SHA-256 hash
 |
 v
Redis
 |
 +-- Already analyzed?
       |
       +-- YES -> Reuse result
       |
       +-- NO  -> Analyze
```

Potential cache keys:

``` text
asset:{hash}:metadata
asset:{hash}:vision
asset:{hash}:segments

music:{hash}:analysis

project:{id}:creative-brief
project:{id}:edit-plan

render:{id}:status
```

Expensive deterministic operations should be cached whenever possible.

------------------------------------------------------------------------

# 17. Concurrency Strategy

Different workloads require different concurrency models.

## I/O-bound

Use:

-   Async processing
-   Thread pools

Examples:

-   AI API calls
-   File I/O
-   Database operations
-   Network operations

## CPU-bound

Use:

-   Multiprocessing
-   Process pools
-   Worker processes

Examples:

-   Frame extraction
-   Heavy video analysis
-   Image processing

## GPU-bound

Use:

-   Dedicated GPU workers

Examples:

-   Vision models
-   Image generation
-   Video generation
-   AI enhancement

------------------------------------------------------------------------

# 18. Parallel Media Analysis

Media analysis should be parallelized.

Instead of:

``` text
Video 1 -> analyze
Video 2 -> analyze
Video 3 -> analyze
```

use:

``` text
             Media Analysis
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
    Worker 1    Worker 2    Worker 3
    Video 1     Video 2     Video 3
       |           |           |
       +-----------+-----------+
                   |
                   v
              Aggregator
```

This can significantly reduce processing time.

------------------------------------------------------------------------

# 19. Rendering Workers

Rendering is resource-intensive.

Use controlled render workers:

``` text
Render Queue
    |
    +-- Render Worker 1
    +-- Render Worker 2
    +-- Render Worker 3
```

Do not start unlimited FFmpeg processes.

Worker count should depend on available:

-   CPU
-   RAM
-   GPU
-   Disk I/O

------------------------------------------------------------------------

# 20. Backpressure

If many users request reels:

``` text
100 render requests
        |
        v
      Kafka
        |
        v
   Render Queue
        |
        +-- Worker 1
        +-- Worker 2
        +-- Worker 3
        +-- Worker 4
```

Only a controlled number of jobs execute simultaneously.

This prevents:

-   CPU exhaustion
-   RAM exhaustion
-   FFmpeg process overload
-   Application crashes

------------------------------------------------------------------------

# 21. Database

PostgreSQL stores metadata and application state.

Possible tables:

``` text
projects
assets
music_analysis
media_analysis
creative_briefs
edit_plans
timelines
render_jobs
render_results
quality_reports
generation_jobs
```

Large media files should not normally be stored directly in PostgreSQL.

Use filesystem/object storage for:

``` text
original/
processed/
preview/
draft/
final/
```

------------------------------------------------------------------------

# 22. Project Structure

``` text
AI-Reel-Generator/
|
+-- input/
|
+-- output/
|
+-- src/
|   |
|   +-- api/
|   |
|   +-- application/
|   |   +-- orchestrator/
|   |   +-- project/
|   |   +-- analysis/
|   |   +-- planning/
|   |   +-- rendering/
|   |   +-- review/
|   |
|   +-- domain/
|   |   +-- project/
|   |   +-- asset/
|   |   +-- music/
|   |   +-- media/
|   |   +-- creative/
|   |   +-- editing/
|   |   +-- timeline/
|   |   +-- review/
|   |
|   +-- intelligence/
|   |   +-- music/
|   |   +-- media/
|   |   +-- creative/
|   |
|   +-- editing/
|   |   +-- timeline/
|   |   +-- video/
|   |   +-- audio/
|   |   +-- transitions/
|   |   +-- effects/
|   |   +-- color/
|   |
|   +-- rendering/
|   |   +-- ffmpeg/
|   |
|   +-- ai/
|   |   +-- providers/
|   |   +-- prompts/
|   |   +-- response_parser/
|   |
|   +-- review/
|   |
|   +-- infrastructure/
|   |   +-- kafka/
|   |   +-- cache/
|   |   +-- database/
|   |   +-- storage/
|   |   +-- workers/
|   |   +-- concurrency/
|   |   +-- logging/
|   |
|   +-- shared/
|
+-- tests/
|
+-- scripts/
|
+-- docs/
|
+-- docker/
|
+-- requirements.txt
+-- README.md
```

------------------------------------------------------------------------

# 23. Dependency Rule

The most important architectural rule:

``` text
API
 |
 v
Application
 |
 v
Domain
```

Infrastructure implements technical details around the domain.

The domain must NOT directly depend on:

-   FFmpeg
-   OpenAI/other AI providers
-   Redis
-   Kafka
-   PostgreSQL
-   HTTP
-   Filesystem implementations

Bad:

``` text
Domain
  |
  +--> FFmpeg
```

Good:

``` text
Domain
  |
  v
Application
  |
  v
Rendering Interface
  |
  v
FFmpeg Implementation
```

------------------------------------------------------------------------

# 24. Existing Code Migration Strategy

This project is being upgraded from an existing working implementation.

Migration must be incremental.

### Existing music code

``` text
src/music_analyzer.py
src/beat_detector.py
```

Target:

``` text
src/intelligence/music/
```

### Existing media code

``` text
src/media_analyzer.py
src/video_intelligence.py
src/video_segment_analyzer.py
src/media_selector.py
```

Target:

``` text
src/intelligence/media/
```

### Existing planning

``` text
src/reel_planner.py
```

Target:

``` text
src/intelligence/creative/
```

### Existing transitions

``` text
src/transition_engine.py
```

Target:

``` text
src/editing/transitions/
```

### Existing rendering

``` text
src/reel_renderer.py
```

Target:

``` text
src/rendering/ffmpeg/
```

Existing working entry points should be migrated carefully rather than
deleted immediately.

------------------------------------------------------------------------

# 25. Migration Rules

For every migration:

``` text
Move/refactor
      |
      v
Run tests
      |
      v
Generate existing reel
      |
      v
Compare output
      |
      v
Commit
      |
      v
Next module
```

The existing output must continue working after each major refactoring
step.

------------------------------------------------------------------------

# 26. Development Strategy

The implementation will be incremental.

## Phase 1 --- Foundation

-   Project structure
-   Domain models
-   Configuration
-   Logging
-   Error handling
-   Existing code migration

## Phase 2 --- Music Intelligence

-   BPM
-   Beats
-   Sections
-   Lyrics
-   Emotion
-   Energy
-   Aggression
-   Music analysis model

## Phase 3 --- Media Intelligence

-   Scene detection
-   Shot detection
-   Object/action detection
-   Motion analysis
-   Quality analysis
-   Segment scoring

## Phase 4 --- Creative Intelligence

-   Creative brief
-   Edit strategy
-   Clip selection
-   Beat/lyric matching
-   Transition decisions
-   Effect decisions

## Phase 5 --- Timeline

-   Video tracks
-   Audio tracks
-   Effects
-   Transitions
-   Keyframes
-   Audio operations

## Phase 6 --- Rendering

-   FFmpeg renderer
-   Filter generation
-   Audio mixing
-   Keyframes
-   Effects
-   Color grading

## Phase 7 --- Performance

-   Redis
-   Thread pools
-   Process pools
-   Worker architecture
-   Kafka events

## Phase 8 --- AI Critic

-   Reel evaluation
-   Quality scoring
-   Detect weak sections
-   Revision planning
-   Re-render

## Phase 9 --- Production

-   Docker
-   PostgreSQL
-   Kafka
-   Redis
-   Object storage
-   Worker scaling
-   Monitoring
-   Authentication
-   API/UI integration

------------------------------------------------------------------------

# 27. Local Development

The initial development environment should remain local-first.

Recommended local stack:

``` text
React
Python
FFmpeg
PostgreSQL
Redis
Kafka
Docker
Local AI models where practical
Cloud AI APIs only when beneficial
```

During early development, Kafka can remain optional while the
application boundaries are designed to be event-ready.

------------------------------------------------------------------------

# 28. Cost Optimization

The system should optimize for cost from the beginning.

Use deterministic/local processing whenever possible.

Use AI for decisions that actually benefit from intelligence.

Example:

``` text
Cheap deterministic processing
          |
          v
Candidate clips
          |
          v
AI reasoning
          |
          v
Final creative decision
```

Avoid sending every frame or every operation to an LLM.

Cache reusable analysis.

The primary variable costs at scale are expected to be:

-   AI inference
-   GPU compute
-   Video rendering compute
-   Storage
-   Bandwidth

Kafka, Redis, PostgreSQL, and FFmpeg are not expected to be the major
cost drivers at the beginning.

------------------------------------------------------------------------

# 29. Quality Philosophy

A successful render does not necessarily mean a good reel.

The system should evaluate:

### Technical quality

-   No corrupted frames
-   Correct duration
-   Correct audio
-   Correct resolution
-   No missing media
-   No FFmpeg errors

### Creative quality

-   Beat synchronization
-   Appropriate clip selection
-   Visual continuity
-   Pacing
-   Emotional consistency
-   Transition appropriateness
-   Effect appropriateness
-   Audio balance
-   Color consistency

A reel can pass technical validation but fail creative validation.

------------------------------------------------------------------------

# 30. Target End State

The final system should behave approximately like:

``` text
                SONG
                  |
                  v
        +-------------------+
        | Music Intelligence|
        +-------------------+
                  |
                  v
        +-------------------+
        | Media Intelligence|
        +-------------------+
                  |
                  v
        +-------------------+
        | Creative Director |
        +-------------------+
                  |
                  v
        +-------------------+
        |    Edit Planner   |
        +-------------------+
                  |
                  v
        +-------------------+
        |     Timeline      |
        +-------------------+
                  |
       +----------+----------+
       |          |          |
       v          v          v
     Video      Audio      Effects
       |          |          |
       +----------+----------+
                  |
                  v
             FFmpeg
                  |
                  v
             First Draft
                  |
                  v
             AI Critic
                  |
          +-------+-------+
          |               |
        Good            Improve
          |               |
          v               v
        FINAL         Revision Plan
                          |
                          v
                       Re-render
```

------------------------------------------------------------------------

# 31. Success Criteria

The project will be considered successful when it can take:

``` text
1 song
+
multiple videos/images
+
optional user preferences
```

and automatically produce a reel that:

1.  Understands the song.
2.  Understands the available media.
3.  Selects appropriate clips.
4.  Uses the right portions of clips.
5.  Synchronizes important edits with music.
6.  Uses appropriate transitions.
7.  Uses keyframes when beneficial.
8.  Manages music and original audio intelligently.
9.  Applies effects only when useful.
10. Applies suitable color treatment.
11. Produces a technically valid video.
12. Evaluates its own result.
13. Revises weak sections when necessary.
14. Produces a final professional-looking reel.

------------------------------------------------------------------------

## Development Principle

**Do not optimize for "more AI." Optimize for better decisions.**

The best architecture combines:

``` text
AI Intelligence
+
Computer Vision
+
Audio Analysis
+
Deterministic Video Engineering
+
FFmpeg
+
Caching
+
Parallel Processing
+
Event-Driven Workers
+
Quality Evaluation
```

The goal is to make the AI act like a **creative director and
professional editor**, while reliable software components execute those
decisions precisely.
