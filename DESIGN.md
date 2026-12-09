---
name: ShaadiLens
description: A wall of hand-painted enamel signboards; each board carries one message.
colors:
  wall-yellow: "#f2be1a"
  plaque-yellow-hi: "#f7cd45"
  sign-black-wall: "#2b2823"
  enamel-black: "#161514"
  enamel-white: "#f4efe3"
  reject-red: "#c22a1a"
  keep-green: "#1f6e40"
  ultramarine: "#1f3a8f"
  mark-green: "#2f9a5c"
  ink-2-on-white: "#5a554d"
  ink-2-on-black: "#c9c2b3"
  ink-2-on-yellow-wall: "#3d3410"
  ink-2-on-red: "#ffe1d6"
  ink-2-on-green: "#d6f0df"
  ink-2-on-blue: "#d3dcf7"
typography:
  display:
    fontFamily: "Bungee, Barlow, system-ui, sans-serif"
    fontSize: "clamp(54px, 10.5vw, 132px)"
    fontWeight: 400
    lineHeight: 0.98
    letterSpacing: "0"
  headline:
    fontFamily: "Bungee, Barlow, system-ui, sans-serif"
    fontSize: "clamp(30px, 4.4vw, 54px)"
    fontWeight: 400
    lineHeight: 0.98
    letterSpacing: "0"
  sign-small:
    fontFamily: "Bungee, Barlow, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 400
    lineHeight: 1.1
  numeral:
    fontFamily: "Bungee, Barlow, system-ui, sans-serif"
    fontSize: "44px"
    fontWeight: 400
    lineHeight: 1
  hook:
    fontFamily: "Barlow, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(26px, 3vw, 36px)"
    fontWeight: 700
    lineHeight: 1.15
  title:
    fontFamily: "Barlow, Segoe UI, system-ui, sans-serif"
    fontSize: "23px"
    fontWeight: 700
    lineHeight: 1.2
  body:
    fontFamily: "Barlow, Segoe UI, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Barlow, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 700
rounded:
  kbd: "4px"
  tag: "6px"
  plaque: "8px"
  board: "10px"
spacing:
  keyline-gap: "10px"
  tag-gap: "10px"
  title-gap: "32px"
  rail-inset: "40px"
  board-padding: "clamp(28px, 4vw, 56px)"
  board-gap: "72px"
components:
  plaque-download:
    backgroundColor: "{colors.wall-yellow}"
    textColor: "{colors.enamel-black}"
    typography: "{typography.sign-small}"
    rounded: "{rounded.plaque}"
    padding: "18px 30px"
    height: "60px"
  plaque-download-hover:
    backgroundColor: "{colors.plaque-yellow-hi}"
    textColor: "{colors.enamel-black}"
  theme-button:
    backgroundColor: "transparent"
    textColor: "{colors.enamel-black}"
    rounded: "6px"
    padding: "8px 14px"
    height: "44px"
  name-plate:
    backgroundColor: "{colors.enamel-black}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.plaque}"
    padding: "10px 18px 10px 12px"
  board-white:
    backgroundColor: "{colors.enamel-white}"
    textColor: "{colors.enamel-black}"
    rounded: "{rounded.board}"
    padding: "{spacing.board-padding}"
  board-black:
    backgroundColor: "{colors.enamel-black}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.board}"
    padding: "{spacing.board-padding}"
  board-green:
    backgroundColor: "{colors.keep-green}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.board}"
    padding: "{spacing.board-padding}"
  board-red:
    backgroundColor: "{colors.reject-red}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.board}"
    padding: "{spacing.board-padding}"
  board-blue:
    backgroundColor: "{colors.ultramarine}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.board}"
    padding: "{spacing.board-padding}"
  tin-tag-front:
    backgroundColor: "{colors.enamel-black}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.tag}"
  tin-tag-keep:
    backgroundColor: "{colors.keep-green}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.tag}"
  tin-tag-reject:
    backgroundColor: "{colors.reject-red}"
    textColor: "{colors.enamel-white}"
    rounded: "{rounded.tag}"
---

# Design System: ShaadiLens

## Overview

**Creative North Star: "The Signboard Wall"**

The site is a wall hung with hand-painted enamel signboards. Each board carries one message, in flat paint, with a painted keyline set inside its edge and a screw at each corner. By day the wall is signal yellow; by night it is sign black. The boards keep their paint in both themes. Only the wall, the rail and the text painted directly on the wall change.

Depth comes from boards overlapping one another, never from cast shadow. One painted rail runs down the left side of the wall, and each board hangs from it on a short bracket. Lettering is sign-painter's work: heavy Bungee capitals with a hard painted drop line. Everything a visitor reads at length is set in Barlow. The palette is a small set of enamel paints, and the fill colours carry meaning. Green means keep, red means reject or a limit, and the yellow plaque is the download.

The world is not decorated with regional motifs. The signboard is the whole idiom; ceremony names appear in the copy because they are product truth, not as ornament.

**Key Characteristics:**
- Flat enamel boards with an inset painted keyline and four corner screws
- Depth only from overlapping boards, offset left or right of the column
- A single painted rail with a bracket per board
- Bungee sign lettering with a hard drop line; Barlow for reading
- Fill colour as law: green keep, red reject or limit, yellow download

## Colors

Six enamel paints on a two-state wall, with a matched secondary ink for every board colour.

### Primary
- **Signal Yellow** (wall-yellow): the daytime wall, the download plaque, and the keyline and screws on black and ultramarine boards. As a control fill it belongs to the download plaque alone.
- **Plaque Highlight** (plaque-yellow-hi): the download plaque's hover fill and nothing else.

### Secondary
- **Keep Green** (keep-green): the privacy promise board and the KEEP side of a tin tag, plus the kept count in the tally.
- **Reject Red** (reject-red): the limits board, the REJECT, BLUR and BLINK sides of a tin tag, the out count in the tally, and the drop line under lettering on black boards. Also the text-selection highlight.

### Tertiary
- **Ultramarine** (ultramarine): the get-started board. It carries no status meaning, so it is the board for neutral instructions.

### Neutral
- **Sign Black Wall** (sign-black-wall): the night wall. Warmer and lighter than the board black so black boards still read as objects on it.
- **Enamel Black** (enamel-black): black boards, the name plate, tag fronts, text on the yellow wall and on white boards.
- **Enamel White** (enamel-white): white boards and all text on dark boards. Off-white, never pure #fff.
- **Secondary inks**: each board paint has its own muted ink for supporting text (ink-2-on-white, ink-2-on-black, ink-2-on-red, ink-2-on-green, ink-2-on-blue), and the day wall has ink-2-on-yellow-wall for the footer. Supporting text never uses a grey borrowed from another surface.
- **Mark Green** (mark-green): only inside the logo mark and favicon. Boards and tags use keep-green.

### Named Rules
**The Colour Law Rule.** A green fill means keep, a red fill means reject or a limit, and a yellow control is the download. A new board takes black, white or ultramarine unless its content is a keep or a reject.

**The Paint, Not Pigment Rule.** Red, yellow and black drop lines under lettering are paint on the sign, not status. The colour law governs board and tag fills and status text; it does not govern the drop line.

**The Board Ink Rule.** Numerals, icons and secondary text on a board use that board's own foreground or secondary ink, never yellow or red, so status colours stay legible as status.

## Typography

**Display Font:** Bungee (with Barlow, system-ui)
**Body Font:** Barlow 400, 500 and 700 (with Segoe UI, system-ui)

**Character:** Bungee is the sign painter's brush: blocky, upright capitals that read across a street. Barlow is the small print on the board, a plain grotesque that stays readable at 15px on a phone. Both are self-hosted as WOFF2 in `docs/fonts/`, Latin and Latin Extended subsets, with Bungee preloaded.

### Hierarchy
- **Display** (Bungee 400, clamp(54px, 10.5vw, 132px), 0.98): the product name on the first board only. Drops to 9vw below 640px.
- **Headline** (Bungee 400, clamp(30px, 4.4vw, 54px), 0.98): one per board, max 18ch, with a drop line, balanced wrapping. Feature titles on the privacy and closing boards scale up (to 58px and 92px).
- **Sign small** (Bungee 400, 26px, 1.1): headings on small boards (the tag board, the limits board) and the plaque label at clamp(18px, 2vw, 22px).
- **Numeral** (Bungee 400, 44px, 1): step numbers on sequence boards, in the board's foreground. 40px on the get-started board.
- **Hook** (Barlow 700, clamp(26px, 3vw, 36px), 1.15): the one-line promise under the display name, max 22ch.
- **Title** (Barlow 700, 23px, 1.2 to 1.25): item headings inside boards; FAQ questions at 20px.
- **Body** (Barlow 400, 18px, 1.6; 17px below 640px): running text, max 46 to 64ch. Text inside boards drops to 17px.
- **Label** (Barlow 700, 15px): table headers, the tally, `kbd` and `code`. Fine print uses 15px at weight 400.

### Named Rules
**The Lettering Rule.** Bungee is for painted headings, the name plate, the plaque and numerals. Paragraphs, list items and questions are Barlow. Bungee is never set below 15px.

**The Drop Line Rule.** Board headlines carry a hard drop line at 0.06em down and right, with no blur. Red under white lettering on black, black under white lettering on green and ultramarine, yellow under black lettering on white.

## Layout

A single centred column, min(1180px, 100% minus 40px), with every board in one vertical grid with a 72px gap. The column is inset 40px on the left to leave room for the rail: an 8px painted bar at 8px from the left edge, with a 32px by 8px bracket that meets each board 48px from its top.

Boards are full-width by default. Variety comes from shifting a board off the column and letting it overlap its neighbour, not from new grids:
- A small board can paste over a corner of a larger one (the tag board over the first board's lower right, 380px wide, pulled 48px below it).
- Two boards can share a row with one pasted over the other (the green board over the red, which drops 120px and pads 80 to 110px on the left to clear the overlap).
- A board can be narrowed from one side (12% or 8% right margin) or offset from the left (18%) and pulled 112px down over the next board, whose top padding grows to 160px to clear it.

Inside boards, content uses plain grids: four columns for a sequence, three for short instructions, two for feature lines with a 56px gutter. Sequences are divided by 3px rules in the board's keyline colour; list lines by 2px dashed rules at 25% black.

At 1020px the first board and its tag board stack, side-by-side pairs stack with the second board offset 32px right and overlapping 32px, and four-column sequences go to two. At 640px the rail narrows to 6px with a 20px bracket and a 24px inset, board gaps drop to 56px, everything goes to one column, the plaque goes full width, wall links are hidden (the theme switch stays), and tables restack into one labelled block per row.

## Elevation & Depth

The system is flat. No board, plaque or tag casts a shadow. Depth is the order boards are hung in: a later or higher-z board sits on top of its neighbour and hides part of it, as one sign nailed over another.

The `box-shadow` property is used only for inset painted keylines, never for elevation.

### Shadow Vocabulary
- **Board keyline** (`box-shadow: inset 0 0 0 10px <board>, inset 0 0 0 13px <keyline>`): a 3px painted line 10px inside every board's edge.
- **Plaque keyline** (`box-shadow: inset 0 0 0 4px <yellow>, inset 0 0 0 6px <black>`): a 2px black line inside the download plaque.
- **Name-plate keyline** (`box-shadow: inset 0 0 0 3px <black>, inset 0 0 0 5px <yellow>`): a 2px yellow line inside the name plate.
- **Drop line** (`text-shadow: 0.06em 0.06em 0 <paint>`): the painted drop under sign lettering. Hard, unblurred.

### Named Rules
**The Overlap Rule.** If something must look in front, hang it over its neighbour. Never add a blurred or offset box shadow to a board, plaque or tag.

## Shapes

Gently rounded rectangles throughout, like pressed tin: boards at 10px, plaques and the name plate at 8px, tin tags and the theme switch at 6px, `kbd` at 4px. The rail has 4px rounded ends; the brackets are square. Each board has four 3px-radius screw heads 18px in from its corners, painted in the keyline colour. Tags are 4:3. There are no circles, pills or clipped shapes.

## Components

### Buttons
- **Download plaque:** a yellow enamel plate in Bungee with an arrow icon, 18px by 30px padding, at least 60px tall, 8px corners, a thin black inset keyline. It is the only yellow control on the page. Hover lifts it 2px and lightens it to plaque highlight over 180ms; press pushes it 1px down. Full width below 640px.
- **Theme switch:** a ghost button in Barlow 600 at 15px with a 2px border in the wall's text colour, 6px corners, 44px minimum height. Hover inverts it to wall-text fill with wall-coloured text. It cycles auto, light and dark and stores the choice.

### Cards / Containers
- **Enamel board:** the one container. 10px corners, flat paint, padding clamp(28px, 4vw, 56px), inset keyline and four screws. Five paints: white (black keyline), black (yellow keyline), green (white keyline), red (white keyline), ultramarine (yellow keyline). Each paint sets its own foreground, secondary ink and keyline, and every child inherits them.

### Navigation
- **Wall strip:** the name plate on the left (Bungee 18px, black with a yellow keyline, the four-square logo mark), Barlow links on the right in the wall's text colour with a 2px underline on hover, then the theme switch. Below 640px the links are hidden.

### Tin tags (signature)
A three-by-three grid of 4:3 black tags on a white board, each showing a frame number in Bungee and its ceremony in small Barlow. When the board is 40% in view, the tags flip on the Y axis one after another (700ms each, 140ms stagger, expo-out ease) to reveal KEEP on green or REJECT, BLUR or BLINK on red, each with a one-line reason. The kept-and-out tally fades in after the last flip. It runs once. Under reduced motion the tags are shown already flipped with the tally visible.

### Rail and brackets
The rail paints down the wall with scroll progress (scaled from the top, never below 8%), and each board's bracket paints out from the rail over 500ms when the board arrives. Under reduced motion the rail and every bracket are fully painted from the start.

### Comparison table
Barlow 17px, left-aligned, 2px rules at 18% enamel white, with the ShaadiLens row in bold foreground. Below 640px each row becomes a block: the tool name as a heading and each cell prefixed by its column label.

### FAQ
Native disclosure rows with Barlow 700 20px questions, a 2px rule between rows, and a plus icon in the board foreground that turns 45 degrees when open.

### Focus
A 3px solid outline offset 3px, in the wall's text colour on the wall and in the board's foreground on a board. The scrollbar is painted in wall-text on wall.

## Do's and Don'ts

### Do:
- **Do** put each new message on its own enamel board with the 13px inset keyline and four screws.
- **Do** create depth by overlapping boards and offsetting them left or right of the column.
- **Do** hang every board from the rail with a bracket.
- **Do** use keep-green fills only for keep and privacy promises, reject-red fills only for rejects and limits, and the yellow plaque only for the download.
- **Do** give numerals and icons on a board that board's own foreground colour.
- **Do** set headlines in Bungee with the hard drop line, and everything read at length in Barlow.
- **Do** keep board paints identical in light and dark themes; change only the wall, the rail and the wall text.
- **Do** show the tin-tag result immediately when reduced motion is requested, and paint the rail and brackets fully.

### Don't:
- **Don't** give a board, plaque or tag a blurred or offset box shadow; inset keylines and lettering drop lines are the only shadow uses.
- **Don't** paint any control other than the download plaque yellow.
- **Don't** use green or red as a board or tag fill for content that is not a keep, a promise, a reject or a limit.
- **Don't** set paragraphs, questions or list items in Bungee.
- **Don't** use pure white or pure black; use enamel white and enamel black.
- **Don't** add gradients, glass, glows or regional ornament (truck art, toran, bazaar motifs) to the wall or boards.
- **Don't** show sample frames or demo data without a caption saying they are illustrative.
