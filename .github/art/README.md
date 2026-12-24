# Pictures of the profile page

| Picture | Where it comes from | How to change it |
|---|---|---|
| `media/header*.svg`, `media/hardware/*.svg` | Hidden-line drawings computed from the CAD of [Thrum](https://github.com/juw12/thrum), [Clink](https://github.com/juw12/pocket-pet) and [Earshot](https://github.com/juw12/earshot) | `python project_cad.py views.json projected.json`, then `python make_art.py projected.json fonts out` |
| `media/cards/*.webp` | The real app, or numbers from the project's own demo | `python card.py screenshot.png name light` and again with `dark` |
| `media/games/*.jpg` | Pictures from inside the games, 552 x 310 px. Concept art does not count | crop and save |

Every picture has a light and a dark version except the games. The colours are two themes from
[juw12/themes](https://github.com/juw12/themes): Trunnion Workshop (light) and Tolstack Blueprint (dark).
The type is IBM Plex. No emojis, no badges.
